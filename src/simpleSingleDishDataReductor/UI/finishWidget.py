'''
This class holds last widget of them all:
fihishing widget
'''

from PyQt6 import QtWidgets
from .ui_elements.customButton import custom_button
from .moreEfficentFigureTemplate import templateFigurePG
from .ui_elements.custom_widget import Panel
from .icons import bind_icon

class finishWidgetP(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)
        self.layout.setSpacing(5)
        self.layout.setContentsMargins(0,0,0,0)
        #self.fig = finishFigure()
        self.fig = newFinishFigure(self)
        #self.NT = NavigationToolbar(self.fig, self)
        self.__declareButtons()
        self.__addIconsToButtons()
        self.__wrapFiguresInWidgets()
        self.__placeEv()
    
    def __declareButtons(self):
        self.leftWidget = QtWidgets.QWidget()
        self.leftWidget.setProperty("reductionSidebar", True)
        self.leftWLayout = QtWidgets.QVBoxLayout(self.leftWidget)
        self.leftWidget.setContentsMargins(0,0,0,0)
        # --
        self.endDataReduction = custom_button("  End data reduction", role="primary")
        # --
        self.leftWLayout.addWidget(self.endDataReduction)
        self.leftWLayout.addStretch()

    def __addIconsToButtons(self):
        bind_icon(self.endDataReduction, "flag-checkered-solid")

    def __wrapFiguresInWidgets(self):
        self.figWidget = Panel()
        layoutTmp = QtWidgets.QVBoxLayout(self.figWidget)
        layoutTmp.setContentsMargins(3, 3, 3, 3)
        self.gridWarning = QtWidgets.QLabel()
        self.gridWarning.setObjectName("gridWarning")
        self.gridWarning.setWordWrap(True)
        self.gridWarning.hide()
        layoutTmp.addWidget(self.gridWarning)
        layoutTmp.addWidget(self.fig)


    def __placeEv(self):
        self.layout.addWidget(self.leftWidget, 0,0)
        self.layout.addWidget(self.figWidget, 0,1)
        self.layout.setColumnStretch(0,0)
        self.layout.setColumnStretch(1,5)
    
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
