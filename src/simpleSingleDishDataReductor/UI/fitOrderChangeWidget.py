"""
VERY smol widget, that holds simple UI for changing fit order
"""

from PyQt6 import QtWidgets
from .ui_elements.customButton import custom_button

class changeOrder(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Baseline fit order")
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)

        self.cancel = custom_button("Cancel")
        self.apply = custom_button("Set", role="primary")
        self.textEdit = QtWidgets.QSpinBox(self)
        label = QtWidgets.QLabel("Polynomial order", self)
        label.setBuddy(self.textEdit)
        self.layout.addWidget(label, 0, 0, 1, 2)
        self.layout.addWidget(self.textEdit, 1, 0, 1, 2)
        self.layout.addWidget(self.cancel, 2,0)
        self.layout.addWidget(self.apply, 2,1)
        
    
    def setText(self, value):
        self.textEdit.setValue(value)
    
    def getValue(self):
        return int(self.textEdit.cleanText())
