"""Application identity and attribution."""

from PyQt6 import QtCore, QtGui, QtWidgets

from .appearance import APP_NAME, application_release, university_branding
from .icons import bind_icon


class AboutDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._links = []
        self.setWindowTitle("About")
        bind_icon(self, "gears-solid", window=True)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(university_branding(self), alignment=QtCore.Qt.AlignmentFlag.AlignLeft)

        title = QtWidgets.QLabel(APP_NAME)
        title.setObjectName("aboutTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        release = QtWidgets.QLabel(f"Version {application_release()}")
        release.setObjectName("aboutVersion")
        layout.addWidget(release)

        description = QtWidgets.QLabel(
            "Scientific software for interactive reduction of single-dish radio "
            "astronomical observations obtained with the NCU 32-m radio telescope, "
            "supporting frequency-switch and on-off observing modes."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        details = QtWidgets.QFormLayout()
        details.addRow("Author", QtWidgets.QLabel("Michał Durjasz"))
        repository = "https://github.com/dachshund-ncu/simpleSingleDishDataReductor"
        for title, url, label in (
            ("Contact", "mailto:md@astro.umk.pl", "md@astro.umk.pl"),
            ("Project", repository, "GitHub repository"),
            ("License", f"{repository}/blob/HEAD/LICENSE", "MIT License"),
        ):
            link = QtWidgets.QLabel()
            self._links.append((link, url, label))
            link.setOpenExternalLinks(True)
            link.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextBrowserInteraction)
            details.addRow(title, link)
        layout.addLayout(details)
        self._update_links()
        layout.addStretch()

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        width = min(460, self.screen().availableGeometry().width())
        self.resize(width, layout.totalHeightForWidth(width))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._update_links()

    def _update_links(self):
        color = self.palette().color(QtGui.QPalette.ColorRole.Link).name()
        for link, url, label in self._links:
            link.setText(f'<a href="{url}" style="color: {color}">{label}</a>')
