"""In-application reference for the interactive reduction workflow."""

from importlib.resources import files

from PyQt6 import QtWidgets

from .icons import bind_icon


class HelpDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Reduction help")
        bind_icon(self, "gears-solid", window=True)
        layout = QtWidgets.QVBoxLayout(self)
        navigation = QtWidgets.QHBoxLayout()
        sections = QtWidgets.QComboBox(self)
        self.browser = QtWidgets.QTextBrowser(self)
        self.browser.setHtml(files(__package__).joinpath("help", "reduction.html").read_text(
            encoding="utf-8"
        ))
        for title, anchor in (
            ("Getting started", "start"),
            ("Opening observations", "open"),
            ("Observing modes", "modes"),
            ("BBC and polarization selection", "bbc"),
            ("Scan navigation", "navigation"),
            ("Scan acceptance and rejection", "decisions"),
            ("Threshold-based automatic scan selection", "automatic"),
            ("Baseline fitting", "baseline"),
            ("Channel removal and interpolation", "channels"),
            ("Stack and final spectrum editing", "stack"),
            ("Calibration", "calibration"),
            ("FITS and JSON export", "export"),
            ("Keyboard shortcuts", "shortcuts"),
            ("Warnings and troubleshooting", "warnings"),
        ):
            sections.addItem(title, anchor)
        sections.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        sections.setMinimumContentsLength(18)
        sections.activated.connect(lambda index: self.browser.scrollToAnchor(sections.itemData(index)))
        label = QtWidgets.QLabel("&Go to section")
        label.setBuddy(sections)
        navigation.addWidget(label)
        navigation.addWidget(sections, 1)
        layout.addLayout(navigation)
        layout.addWidget(self.browser)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        available = self.screen().availableGeometry()
        self.resize(min(700, available.width()), min(650, available.height() - 48))
