"""Local model bundle controls for the Advanced menu."""

from PyQt6 import QtCore, QtWidgets

from ..ml.bundles import BundleManager


class ModelBundlesDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Model bundles")
        self.manager = BundleManager()
        layout = QtWidgets.QVBoxLayout(self)
        self.summary = QtWidgets.QLabel()
        self.summary.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.summary.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)

        actions = QtWidgets.QHBoxLayout()
        layout.addLayout(actions)
        install_dir = QtWidgets.QPushButton("Install folder…")
        install_dir.clicked.connect(self._install_directory)
        actions.addWidget(install_dir)
        install_zip = QtWidgets.QPushButton("Install ZIP…")
        install_zip.clicked.connect(self._install_zip)
        actions.addWidget(install_zip)
        self.rollback = QtWidgets.QPushButton("Roll back")
        self.rollback.clicked.connect(lambda: self._change(self.manager.rollback))
        actions.addWidget(self.rollback)
        self.restore = QtWidgets.QPushButton("Restore factory")
        self.restore.clicked.connect(lambda: self._change(self.manager.restore_factory))
        actions.addWidget(self.restore)
        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self._refresh()

    def _refresh(self):
        try:
            status = self.manager.status()
        except (OSError, ValueError) as exc:
            self.summary.setText(str(exc))
            self.rollback.setEnabled(False)
            self.restore.setEnabled(True)
            return
        origin = "Factory model bundle" if status.factory else "User-installed model bundle"
        previous = f"\nPrevious version {status.previous.version}" if status.previous else ""
        self.summary.setText(f"{origin}\n{status.active.describe()}{previous}")
        self.rollback.setEnabled(status.previous is not None)
        self.restore.setEnabled(not status.factory)

    def _change(self, operation, *args):
        try:
            operation(*args)
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self, "Model bundle", str(exc))
        self._refresh()

    def _install_directory(self):
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose model bundle folder")
        if directory:
            self._change(self.manager.install, directory)

    def _install_zip(self):
        archive, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose model bundle ZIP", filter="ZIP files (*.zip)")
        if archive:
            self._change(self.manager.install, archive)
