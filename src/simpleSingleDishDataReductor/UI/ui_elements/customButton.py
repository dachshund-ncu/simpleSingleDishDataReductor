from PyQt6 import QtWidgets


class custom_button(QtWidgets.QPushButton):
    def __init__(self, text, *, role=None):
        super().__init__(text.strip())
        self.setProperty("sidebarAction", True)
        if role:
            self.setProperty("role", role)
