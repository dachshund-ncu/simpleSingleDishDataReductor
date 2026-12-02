'''
This class holds last widget of them all:
fihishing widget
'''

from PyQt6 import QtCore, QtWidgets
from .ui_elements.customButton import custom_button
from .moreEfficentFigureTemplate import templateFigurePG
from .ui_elements.custom_widget import Panel
from .icons import bind_icon

def calibration_text(session, polarization):
    factor, source = session.saved_calibration[polarization]
    bbc = session.bbcs_used[0 if polarization == "LHC" else 1]
    details = f"{polarization} · BBC {bbc} · "
    if factor is None:
        return details + "uncalibrated (K)"
    details += f"{factor:g} Jy/K · {source.method if source else 'MANUAL'}"
    if source and source.coverage is not None:
        start, end = source.coverage
        details += f" · coverage {start:.6f}–{end:.6f} MJD"
    if source and source.method == "ENDPOINT" and source.epochs is not None:
        details += f" · endpoint MJD {source.epochs[0]:.6f}"
    return details + f" · observation MJD {session.obs.mjd:.6f}"


class finishWidgetP(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setVisible(False)
        self.layout = QtWidgets.QVBoxLayout(self)
        self.layout.setSpacing(8)
        self.layout.setContentsMargins(8, 8, 8, 8)
        self.fig = newFinishFigure(self)
        self.__declareButtons()
        self.__addIconsToButtons()
        self.__placeSpectrum()
    
    def __declareButtons(self):
        self.endDataReduction = custom_button("  End data reduction", role="primary")
        self.endDataReduction.setToolTip("Back to workspace (P)")
        self.show_lhc = custom_button("Edit &LHC")
        self.show_rhc = custom_button("Edit &RHC")
        self.properties = custom_button("Observation &properties")

    def __addIconsToButtons(self):
        bind_icon(self.endDataReduction, "flag-checkered-solid")
        bind_icon(self.show_lhc, "chart-line-solid")
        bind_icon(self.show_rhc, "chart-line-solid")
        bind_icon(self.properties, "gears-solid")

    def __placeSpectrum(self):
        self.gridWarning = QtWidgets.QLabel()
        self.gridWarning.setObjectName("gridWarning")
        self.gridWarning.setWordWrap(True)
        self.gridWarning.hide()
        self.layout.addWidget(self.gridWarning)
        self.layout.addWidget(Panel(content=self.fig), 1)
        details = Panel()
        details_layout = QtWidgets.QVBoxLayout(details)
        details_layout.setContentsMargins(8, 6, 8, 6)
        self.export_path = QtWidgets.QLineEdit()
        self.export_path.setReadOnly(True)
        self.export_path.setAccessibleName("Exported FITS path")
        path_row = QtWidgets.QHBoxLayout()
        label = QtWidgets.QLabel("Exported FITS")
        label.setBuddy(self.export_path)
        path_row.addWidget(label)
        path_row.addWidget(self.export_path, 1)
        details_layout.addLayout(path_row)
        self.calibration = QtWidgets.QLabel()
        self.calibration.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.calibration.setWordWrap(True)
        self.calibration.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        details_layout.addWidget(self.calibration)
        self.layout.addWidget(details)
    
    def plotPols(self, lhc_vels, rhc_vels, I, V, LHC, RHC):
        self.fig.plotI.setData(lhc_vels, I)
        self.fig.plotV.setData(lhc_vels, V)
        self.fig.plotRHC.setData(rhc_vels, RHC)
        self.fig.plotLHC.setData(lhc_vels, LHC)
    
    def setYlabel(self, label):
        self.fig.setYLabel(label)

class newFinishFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
    
    def __setUpNewFigure(self):
        self.p = self.add_themed_plot()
        self.add_legend(self.p)
        self.plotI = self.curve(self.p, [0, 1], "spectrum", name="I")
        self.plotV = self.curve(self.p, [0, 1], "blue", name="V")
        self.plotLHC = self.curve(self.p, [0, 1], "fit", name="LHC")
        self.plotRHC = self.curve(self.p, [0, 1], "accepted", name="RHC")
        self.p.setLabel(axis='bottom', text='Velocity (km/s)')
        # --
        self.p.scene().setMoveDistance(100)

    def setYLabel(self, label):
        self.p.setLabel(axis='left', text=label)
