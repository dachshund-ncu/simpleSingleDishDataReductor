"""
VERY smol widget, that holds simple UI for changing cal coefficient
"""
from sys import float_info

from PyQt6 import QtWidgets
from .ui_elements.customButton import custom_button


class changeCalCoeffWindow(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Manual calibration")
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)
        self.cancel = custom_button("Cancel")
        self.apply = custom_button("Set", role="primary")
        self.textEdit = QtWidgets.QDoubleSpinBox(self)
        self.textEdit.setDecimals(12)
        self.textEdit.setMaximum(float_info.max)
        label = QtWidgets.QLabel("Coefficient (Jy/K)", self)
        label.setBuddy(self.textEdit)
        self.layout.addWidget(label, 0, 0, 1, 2)
        self.layout.addWidget(self.textEdit, 1, 0, 1, 2)
        self.layout.addWidget(self.cancel, 2,0)
        self.layout.addWidget(self.apply, 2,1)
        self.cancel.clicked.connect(self.__disappearThis)
    
    def setText(self, value):
        self.textEdit.setValue(value)
    
    def getValue(self):
        return self.textEdit.value()

    def __disappearThis(self):
        self.setVisible(False)
