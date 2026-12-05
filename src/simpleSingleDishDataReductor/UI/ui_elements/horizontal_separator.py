from PyQt6 import QtWidgets


class CustomHorizontalSeparator(QtWidgets.QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("sectionDivider")
        self.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        self.setFixedHeight(1)
