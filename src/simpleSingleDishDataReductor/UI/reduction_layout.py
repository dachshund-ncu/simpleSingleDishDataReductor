"""Local scrolling for controls and secondary reduction plots."""

from PyQt6 import QtCore, QtWidgets

from .ui_elements.custom_widget import Panel


class ScrollArea(QtWidgets.QScrollArea):
    def __init__(self, content):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Ignored)
        self.setWidget(content)


class ToolArea(ScrollArea):
    def __init__(self, content):
        super().__init__(content)
        QtWidgets.QApplication.instance().focusChanged.connect(self._reveal)

    def _reveal(self):
        # Wait until newly added rows have been placed and the scroll range is known.
        QtCore.QTimer.singleShot(0, self._ensure_focus)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reveal()

    def _ensure_focus(self):
        focus = QtWidgets.QApplication.focusWidget()
        if focus and self.widget().isAncestorOf(focus):
            self.ensureWidgetVisible(focus, 0, 8)


def tool_column(sidebar):
    tools = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(tools)
    layout.setContentsMargins(0, 0, 0, 0)
    area = ToolArea(tools)
    sidebar.addWidget(area, 1)
    sidebar.parentWidget().setFixedWidth(220)
    return layout


class ScanPlots(ScrollArea):
    """Reuse the same plots and view boxes across layout changes."""

    def __init__(self, scan, diagnostics, stack, labels):
        content = QtWidgets.QWidget()
        self.grid = QtWidgets.QGridLayout(content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self.panels = [Panel(content=item) for item in (scan, diagnostics, stack, labels)]
        self.compact = None
        super().__init__(content)
        self.setMinimumWidth(280)  # Leave room for both axes even beside the controls.

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.width() < 740 or self.height() < 585
        if self.compact != compact:
            self.compact = compact
            for index, panel in enumerate(self.panels):
                self.grid.removeWidget(panel)
                row, column = (index, 0) if compact else divmod(index, 2)
                self.grid.addWidget(panel, row, column)
            self.grid.setColumnStretch(0, 3)
            self.grid.setColumnStretch(1, 0 if compact else 2)
            self.grid.setRowStretch(0, 2)
            self.grid.setRowStretch(1, 0 if compact else 1)
            self.panels[1].setMinimumHeight(340 if compact else 0)
            self.panels[2].setMinimumHeight(210 if compact else 0)
        self.panels[0].setMinimumHeight(max(205, min(self.height(), 520)) if compact else 0)
