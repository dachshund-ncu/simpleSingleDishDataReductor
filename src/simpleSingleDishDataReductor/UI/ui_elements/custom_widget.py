"""Common widget surfaces styled by the application stylesheet."""

from PyQt6 import QtCore, QtWidgets

class Panel(QtWidgets.QWidget):
    def __init__(self, *args, content=None):
        super().__init__(*args)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        self.setProperty("appSurface", "panel")
        if content is not None:
            layout = QtWidgets.QVBoxLayout(self)
            layout.setContentsMargins(4, 4, 4, 4)
            layout.addWidget(content)
