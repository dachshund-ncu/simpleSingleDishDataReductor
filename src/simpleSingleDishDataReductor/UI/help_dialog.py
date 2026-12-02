"""Keyboard shortcut reference for the main application views."""

from PyQt6 import QtCore, QtGui, QtWidgets

from .icons import bind_icon


class HelpDialog(QtWidgets.QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Keyboard shortcuts")
        bind_icon(self, "gears-solid", window=True)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        contents = QtWidgets.QWidget()
        contents.setObjectName("shortcutReference")
        form = QtWidgets.QFormLayout(contents)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        native = QtGui.QKeySequence.SequenceFormat.NativeText
        fit_keys = [shortcut.key().toString(native) for shortcut in window.fit_order_shortcuts]
        for heading, rows in (
            ("Main window", (
                (window.load_file_menu_a.shortcut(), "Add observation archives"),
                (window.workspace_action.shortcut(), "Back to workspace from reduction or review"),
            )),
            ("Workspace table", (
                (QtGui.QKeySequence(QtCore.Qt.Key.Key_Return), "Start, resume or review the selected archive"),
            )),
            ("Scan selection", (
                (window.shrtPrevScan.key(), "Previous scan"),
                (window.shrtNextScan.key(), "Next scan"),
                (window.shrtAddToStack.key(), "Add scan to stack"),
                (window.shrtDiscardToStack.key(), "Discard scan"),
                (window.shrtAutoRedMode.key(), "Enter automatic selection mode"),
                (window.perform_auto_reduction_shortcut.key(), "Run automatic selection after setting a threshold"),
            )),
            ("Scan selection and polarization summary", (
                (window.shrtfitPolyMode.key(), "Enter baseline fitting mode"),
                (window.shrtremoveChansMode.key(), "Enter channel removal mode"),
                (f"{fit_keys[0]}–{fit_keys[8]}", "Fit with polynomial order 1–9"),
                (fit_keys[9], "Fit with polynomial order 10"),
            )),
            ("Polarization summary", (
                (window.shrtAutoRedMode.key(), "Enter zoom mode"),
                (window.setDefaultRangeOnPolEndShrt.key(), "Reset the spectrum plot range"),
                (window.shrtNextPol.key(), "Confirm the polarization summary"),
            )),
            ("Completed spectra and revision views", (
                (window.shrtReviewToWorkspace.key(), "Back to workspace"),
            )),
            ("Observation properties", (
                (window.advanced_properties_view.copy_shortcut.key(), "Copy selected cells"),
            )),
        ):
            label = QtWidgets.QLabel(heading)
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            form.addRow(label)
            for key, description in rows:
                shortcut_text = key.toString(native) if isinstance(key, QtGui.QKeySequence) else key
                form.addRow(shortcut_text, QtWidgets.QLabel(description))

        scroll = QtWidgets.QScrollArea()
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(contents)
        layout.addWidget(scroll)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        available = self.screen().availableGeometry()
        margins = layout.contentsMargins()
        scrollbar_width = scroll.verticalScrollBar().sizeHint().width()
        self.resize(
            min(available.width(), contents.sizeHint().width() + margins.left() + margins.right()
                + scrollbar_width),
            min(available.height() - 48, contents.sizeHint().height() + margins.top() + margins.bottom()
                + layout.spacing() + buttons.sizeHint().height()),
        )
