"""Model bundle controls for the Advanced menu."""

import logging

from PyQt6 import QtCore, QtWidgets

from ..ml.bundles import BundleManager
from ..ml.repository import ModelRepository, RepositoryError, latest_compatible_release
from .icons import bind_icon


logger = logging.getLogger(__name__)


class _ModelOperation(QtCore.QThread):
    completed = QtCore.pyqtSignal(object, str)
    progress = QtCore.pyqtSignal(str, int, int)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            result = self.operation(self.progress.emit)
        except Exception as exc:
            logger.debug("Model bundle operation failed", exc_info=True)
            self.completed.emit(None, str(exc) or type(exc).__name__)
        else:
            self.completed.emit(result, "")


class ModelBundlesDialog(QtWidgets.QDialog):
    update_changed = QtCore.pyqtSignal(str, object)
    idle = QtCore.pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Model bundles")
        bind_icon(self, "robot-solid", window=True)
        self.manager = BundleManager()
        self.repository = ModelRepository()
        self.latest = None
        self._status = None
        self._worker = None
        self._migrating = False
        self._deferred_check = None

        layout = QtWidgets.QVBoxLayout(self)
        self.summary = self._label(layout, selectable=True)
        self.remote_summary = self._label(layout, selectable=True)
        self.feedback = self._label(layout)
        self.progress = QtWidgets.QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)

        remote_actions = QtWidgets.QHBoxLayout()
        layout.addLayout(remote_actions)
        self.check = self._button(remote_actions, "Check for updates", "magnifying-glass-plus-solid",
                                  lambda: self.check_for_updates(manual=True))
        self.download = self._button(remote_actions, "Download and install…", "robot-solid", self._install_remote,
                                     primary=True)
        remote_actions.addStretch()

        local_actions = QtWidgets.QHBoxLayout()
        layout.addLayout(local_actions)
        self.install_dir = self._button(local_actions, "Install folder…", "gears-solid", self._install_directory)
        self.install_zip = self._button(local_actions, "Install ZIP…", "gears-solid", self._install_zip)
        self.rollback = self._button(local_actions, "Roll back", "rotate-left-solid",
                                     lambda: self._change(self.manager.rollback, "Roll back to the previous model bundle?"))
        self.restore = self._button(local_actions, "Restore factory", "house-solid",
                                    lambda: self._change(self.manager.restore_factory, "Restore factory models?"))

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        if self.manager.migration_pending():
            self._migrating = True
            self._start(lambda _: self.manager.migrate(), "Migrating installed model bundles…",
                        self._migration_complete)
        else:
            self.refresh()

    @staticmethod
    def _label(layout, *, selectable=False):
        label = QtWidgets.QLabel()
        label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        if selectable:
            label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(label)
        return label

    @staticmethod
    def _button(layout, title, icon, action, *, primary=False):
        button = QtWidgets.QPushButton(title)
        button.setAutoDefault(False)
        if primary:
            button.setProperty("role", "primary")
        bind_icon(button, icon, on_accent=primary)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    @property
    def busy(self):
        return self._worker is not None

    def _update(self):
        if self.latest is not None and self._status is not None:
            try:
                if self.latest.is_newer_than(self._status.active.version):
                    return self.latest
            except RepositoryError:
                pass
        return None

    def refresh(self):
        if self._migrating:
            return
        try:
            self._status = self.manager.status()
        except (OSError, ValueError) as exc:
            self._status = None
            self.summary.setText(str(exc))
        else:
            status = self._status
            origins = {"factory": "Factory model bundle", "local": "User-installed model bundle",
                       "remote": "Remote model bundle"}
            previous = f"\nPrevious version {status.previous.version}" if status.previous else ""
            self.summary.setText(f"{origins[status.source]}\n{status.active.describe()}{previous}")
        if self.latest is None:
            self.remote_summary.clear()
        else:
            release = self.latest
            description = f"\n{release.description}" if release.description else ""
            published = release.published_at.strftime("%Y-%m-%d")
            self.remote_summary.setText(f"Latest compatible remote version {release.version} · "
                                        f"Published {published} UTC{description}")
        self.remote_summary.setVisible(self.latest is not None)
        self._sync_actions()
        update = self._update()
        self.update_changed.emit(self._status.active.version if update is not None else "", update)

    def _sync_actions(self):
        for button in (self.check, self.install_dir, self.install_zip):
            button.setEnabled(not self.busy)
        self.download.setEnabled(not self.busy and self._update() is not None)
        self.rollback.setEnabled(not self.busy and self._status is not None and self._status.previous is not None)
        self.restore.setEnabled(not self.busy and (self._status is None or not self._status.factory))

    def _start(self, operation, message, completed):
        if self.busy:
            return
        worker = _ModelOperation(operation, self)
        self._worker = worker
        self._sync_actions()
        self._show_progress(message, 0, 0)
        worker.progress.connect(self._show_progress)
        worker.completed.connect(completed)
        worker.finished.connect(self._finished)
        worker.start()

    @QtCore.pyqtSlot(str, int, int)
    def _show_progress(self, message, received, total):
        self.feedback.setText(message)
        self.progress.setRange(0, total)
        self.progress.setValue(received)
        self.progress.show()

    @QtCore.pyqtSlot()
    def _finished(self):
        self._worker.deleteLater()
        self._worker = None
        self.progress.hide()
        self._sync_actions()
        self.idle.emit()
        if self._deferred_check is not None:
            manual = self._deferred_check
            self._deferred_check = None
            if self.parent().isVisible():
                self.check_for_updates(manual=manual)

    @QtCore.pyqtSlot(object, str)
    def _migration_complete(self, _result, error):
        self._migrating = False
        self.feedback.setText(error)
        self.refresh()

    def check_for_updates(self, *, manual=False):
        if self.busy:
            if self._migrating:
                self._deferred_check = manual
            return
        self._manual_check = manual
        self._start(lambda _: latest_compatible_release(self.repository.fetch()), "Checking for model updates…",
                    self._checked)

    @QtCore.pyqtSlot(object, str)
    def _checked(self, latest, error):
        if error:
            self.refresh()
            self.feedback.setText(f"Could not check for model updates. {error}" if self._manual_check else "")
            return
        self.latest = latest
        self.refresh()
        update = self._update()
        if update is not None:
            message = f"Version {update.version} is available."
        elif self._status is None:
            message = "Restore factory models or install a valid local bundle before checking the active version."
        elif latest is None:
            message = "No compatible stable releases are available."
        else:
            try:
                latest.is_newer_than(self._status.active.version)
            except RepositoryError:
                message = "The active bundle has a legacy version label that cannot be compared."
            else:
                message = "No model updates are available."
        self.feedback.setText(message if self._manual_check or update is not None else "")

    def _confirm(self, message):
        buttons = QtWidgets.QMessageBox.StandardButton
        return QtWidgets.QMessageBox.question(self, "Model bundles", message, buttons.Yes | buttons.No,
                                               buttons.No) == buttons.Yes

    def _install_remote(self):
        release = self._update()
        if not self.busy and release is not None and self._confirm(
                f"Download and activate segmentation models version {release.version}?"):
            self._start(lambda progress: self.repository.install(release, self.manager, progress=progress),
                        "Preparing download…", self._changed)

    def _change(self, operation, prompt, *args):
        if not self.busy and self._confirm(prompt):
            self._start(lambda _: operation(*args), "Validating model bundle…", self._changed)

    @QtCore.pyqtSlot(object, str)
    def _changed(self, identity, error):
        self.refresh()
        if error:
            self.feedback.setText(f"Could not change the active model bundle. {error}")
        else:
            self.feedback.setText(f"Version {identity.version} is active.")

    def _install_directory(self):
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose model bundle folder")
        if directory:
            self._change(self.manager.install, "Validate and activate the selected model bundle?", directory)

    def _install_zip(self):
        archive, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose model bundle ZIP", filter="ZIP files (*.zip)")
        if archive:
            self._change(self.manager.install, "Validate and activate the selected model bundle?", archive)
