"""Common widget surfaces styled by the application stylesheet."""

from PyQt6 import QtCore, QtWidgets

class Panel(QtWidgets.QWidget):
    def __init__(self, *args, surface="panel"):
        super().__init__(*args)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        self.setProperty("appSurface", surface)
