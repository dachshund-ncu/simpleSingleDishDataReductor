'''
This class holds widget for polarization reduction end
'''


from PyQt6 import QtCore, QtWidgets, QtGui
from .ui_elements.customButton import custom_button
from .ui_elements.custom_widget import custom_widget
from .moreEfficentFigureTemplate import templateFigurePG
import pyqtgraph as pg
from .ui_elements.customLeftBarWidget import cWidget
from .ui_elements.horizontal_separator import CustomHorizontalSeparator
from .ui_elements.custom_widget import CustomWidgetSemiTransparent
from .icons import *

class polEndWidget(custom_widget):
    def __init__(self):
        '''
        Initializing the widget
        -> declare figures etc.
        '''
        super().__init__()
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)
        self.layout.setSpacing(5)
        self.layout.setContentsMargins(0,0,0,0)
        self.newPolEndFig = polEndFigurePG(self)
        self.calCoeffFig = calTabFigure(self)
        self.__wrapFiguresInWidgets()
        self.__declareNecessaryButtons()
        self.__addIconsToButtons()
        self.__placeNecessaryButtons()
        self.__setOtherBeginnerSettings()

        self.polyFitMode = True
        self.removeChannelsMode = False
        self.zoomMode = False

        self.__connectButtonsToSlots()

        # -- channel selector --
        self.fitDone = True
        self.removeDone = True
        self.zoomDone = True
        self.clickedOnce = False

        self.fitBoundChannels = []
        self.tmpChans = []
        self.removeChannelsTab = []

        self.newPolEndFig.pSpec.scene().sigMouseClicked.connect(self.__onClick)

    def plotSpectrum(self, x, y):
        self.newPolEndFig.plotSpectrum(x,y)

    def plotSpectrumWOAutoRange(self, x,y):
        self.newPolEndFig.plotSpecWOAutoRange(x,y)

    def plotCalCoeffsTable(self, x,y):
        self.calCoeffFig.plotCaltab(x,y)
    
    def plotUsedCalCoeff(self, x,y):
        self.calCoeffFig.plotUsedCalCoeff(x,y)

    def __declareNecessaryButtons(self):
        self.leftWidget = cWidget()#QtWidgets.QWidget()
        self.vboxLeftWidget = QtWidgets.QVBoxLayout(self.leftWidget)
        self.vboxLeftWidget.setContentsMargins(0,0,0,0)
        # buttons
        self.goToNextPol = custom_button("  Finish polarization")
        self.backToPol = custom_button("  Return to scan edit")
        self.cancelCalibrations = custom_button("  Cancel calibrations")
        self.useCalibrations = custom_button("  Use calibrations")
        self.setManualCal =  custom_button("  Set cal coeff manually")
        self.removeChannels = custom_button("  Remove channels")
        self.fitPolynomial = custom_button("  Fit Polynomial")
        self.performFit = custom_button("  Perform Fit")
        self.performRemoval = custom_button("  Perform removal")
        self.reverseChanges = custom_button("  Abandon changes")
        self.zoomButton = custom_button("  Zoom")
        self.setDefaultRangeButton = custom_button("  Set default range")
        self.save_to_json_btn = custom_button("Save to JSON")
        # buttons placing
        self.vboxLeftWidget.addWidget(self.goToNextPol)
        self.vboxLeftWidget.addWidget(self.backToPol)
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(self.fitPolynomial)
        self.vboxLeftWidget.addWidget(self.removeChannels)
        self.vboxLeftWidget.addWidget(self.zoomButton)
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(self.useCalibrations)
        self.vboxLeftWidget.addWidget(self.cancelCalibrations)
        self.vboxLeftWidget.addWidget(self.setManualCal)
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(self.setDefaultRangeButton)
        self.vboxLeftWidget.addWidget(self.reverseChanges)
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addSpacing(8)
        self.vboxLeftWidget.addWidget(self.performFit)
        self.vboxLeftWidget.addWidget(self.performRemoval)
        self.vboxLeftWidget.addStretch()
        # self.vboxLeftWidget.addWidget(self.save_to_json_btn)

    def __addIconsToButtons(self):
        self.backToPol.setIcon(rotate_icon)
        self.goToNextPol.setIcon(paper_plane)
        self.useCalibrations.setIcon(weight_white)
        self.cancelCalibrations.setIcon(weight_red)
        self.performRemoval.setIcon(minus_solid_icon)
        self.reverseChanges.setIcon(ban_icon)
        self.performFit.setIcon(confirmation_icon)
        self.setManualCal.setIcon(gears_icon)
        self.fitPolynomial.setIcon(chart_line_icon)
        self.removeChannels.setIcon(eraser_icon)
        self.zoomButton.setIcon(magn_glass_icon)
        self.setDefaultRangeButton.setIcon(house_icon)

    def __wrapFiguresInWidgets(self):
        self.newPolEndFigWidget = CustomWidgetSemiTransparent()
        layoutTMP = QtWidgets.QVBoxLayout(self.newPolEndFigWidget)
        layoutTMP.setContentsMargins(0,0,0,0)
        layoutTMP.addWidget(self.newPolEndFig)
        # --
        self.calCoeffFigWidget = CustomWidgetSemiTransparent()
        layoutTMP = QtWidgets.QVBoxLayout(self.calCoeffFigWidget)
        layoutTMP.setContentsMargins(0, 0, 0, 0)
        layoutTMP.addWidget(self.calCoeffFig)


    def __placeNecessaryButtons(self):
        self.layout.addWidget(self.leftWidget, 0,0, 4, 1)
        self.layout.addWidget(self.newPolEndFigWidget, 0,1,3,4)
        self.layout.addWidget(self.calCoeffFigWidget, 3,1,1,4)

        [self.layout.setRowStretch(i, 1) for i in range(self.layout.rowCount())]
        [self.layout.setColumnStretch(i, 1) for i in range(self.layout.columnCount())]

    def __setOtherBeginnerSettings(self):
        self.fitPolynomial.setCheckable(True)
        self.removeChannels.setCheckable(True)
        self.zoomButton.setCheckable(True)

    def __connectButtonsToSlots(self):
        self.fitPolynomial.clicked.connect(self.setPolyFitMode)
        self.removeChannels.clicked.connect(self.setRemoveChansMode)
        self.zoomButton.clicked.connect(self.setZoomMode)


    '''
    PRIVATE SLOTS:
    '''
    @QtCore.pyqtSlot()
    def setPolyFitMode(self):
        self.polyFitMode = True
        self.removeChannelsMode = False
        self.zoomMode = False
        self.fitPolynomial.setChecked(True)
        self.removeChannels.setChecked(False)
        self.zoomButton.setChecked(False)
        self.setFitDone()
        self.performRemoval.setVisible(False)
        self.performFit.setVisible(True)
        self.newPolEndFig.pSpec.setMouseEnabled(x=False, y=False)
        print("-----> Polynomial fit mode is ACTIVE!")
    @QtCore.pyqtSlot()
    def setRemoveChansMode(self):
        self.polyFitMode = False
        self.removeChannelsMode = True
        self.zoomMode = False
        self.fitPolynomial.setChecked(False)
        self.removeChannels.setChecked(True)
        self.zoomButton.setChecked(False)
        self.setRemoveDone()
        self.performRemoval.setVisible(True)
        self.performFit.setVisible(False)
        self.newPolEndFig.pSpec.setMouseEnabled(x=False, y=False)
        print("-----> Channel removal mode is ACTIVE!")
    @QtCore.pyqtSlot()
    def setZoomMode(self):
        self.polyFitMode = False
        self.removeChannelsMode = False
        self.zoomMode = True
        self.fitPolynomial.setChecked(False)
        self.removeChannels.setChecked(False)
        self.zoomButton.setChecked(True)
        self.setZoomDone()
        self.performRemoval.setVisible(False)
        self.performFit.setVisible(False)
        self.newPolEndFig.pSpec.setMouseEnabled(x=True, y=True)
        print("-----> Zoom mode is ACTIVE!")
    @QtCore.pyqtSlot()
    def setDefaultRange(self):
        """
        This method sets default range of the spectrum plot
        should be attatcheed to the button and shortcut 'b'
        """
        self.newPolEndFig.autoRangeSpectrumPlot()

    def __onClick(self, event):
        green = (0,150,0)
        red = (255, 127, 80)
        try:
            mp = self.newPolEndFig.pSpec.vb.mapSceneToView(event.scenePos())
            x = mp.x()
        except:
            return
        if x is None:
            return
        if self.polyFitMode:
            if self.fitDone:
                self.fitBoundChannels = []
                self.fitDone = False
            
            if not self.clickedOnce:
                self.tmpChans.append(x)
                self.clickedOnce = True
            else:
                self.tmpChans.append(x)
                self.fitBoundChannels.append(self.tmpChans)
                self.tmpChans = []
                self.clickedOnce = False
            self.newPolEndFig.drawVline(x, green)

        elif self.removeChannelsMode:
            if self.removeDone:
                self.removeChannelsTab = []
                self.removeDone = False
            if not self.clickedOnce:
                self.tmpChans.append(x)
                self.clickedOnce = True
            else:
                self.tmpChans.append(x)
                self.removeChannelsTab.append(self.tmpChans)
                self.tmpChans = []
                self.clickedOnce = False
            self.newPolEndFig.drawVline(x, red)

    def __resetClickable(self):
        self.removeLines()
        self.tmpChans = []
        self.clickedOnce = False

    def setFitDone(self):
        self.__resetClickable()
        self.fitDone = True
    def setRemoveDone(self):
        self.__resetClickable()
        self.removeDone = True
    def setZoomDone(self):
        self.__resetClickable()
        self.zoomDone = True

    def removeLines(self):
        self.newPolEndFig.clearVlines()

    def setFluxLabel(self, calCoeff):
        if calCoeff is None:
            self.newPolEndFig.setLabelY("Antenna Temperature (K)")
        else:
            self.newPolEndFig.setLabelY(f"Flux density (Jy), F = {calCoeff:g} × Ta")

class polEndFigurePG(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        self.__makeCrossHair()
        
        # -- private
        self.__vlineTab = []

    def __setUpNewFigure(self):
        self.pSpec = self.addPlot()
        self.pSpec.showGrid(x=True, y=True, alpha=0.2)
        cyan = (255,255,255)
        self.spectrumPlot = self.pSpec.plot([0,1], pen=cyan, name="specPlot")
        self.pSpec.setMouseEnabled(x=False, y=False)
        self.pSpec.setLabel(axis='bottom', text="Velocity (km/s)")
        # -
        self.pSpec.scene().setMoveDistance(100)
        # -
        cursor = QtGui.QCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.pSpec.setCursor(cursor)
        # -
        #self.pSpec.vb.autoRange(padding = 0.1, items=[self.spectrumPlot])

    def plotSpectrum(self, x, y):
        self.spectrumPlot.setData(x,y)
        self.pSpec.vb.autoRange(padding=0.05, items=[self.spectrumPlot])
    
    def autoRangeSpectrumPlot(self):
        self.pSpec.vb.autoRange(padding=0.05, items=[self.spectrumPlot])

    def plotSpecWOAutoRange(self, x,y):
        self.spectrumPlot.setData(x,y)
    
    def drawVline(self, pos, wcolor):
        penw = pg.mkPen(color=wcolor, width=3, style=QtCore.Qt.PenStyle.DashLine)
        self.__vlineTab.append(pg.InfiniteLine(pos=pos, angle=90.0, pen=penw))
        self.pSpec.addItem(self.__vlineTab[len(self.__vlineTab)-1] )

    def clearVlines(self):
        [self.pSpec.removeItem(i) for i in self.__vlineTab]
        self.__vlineTab = []
    
    def setLabelY(self, label):
        self.pSpec.setLabel(axis='left', text=label)
    
    def __makeCrossHair(self):
        penw = pg.mkPen(color=(128, 128, 128), width=2)
        self.xCross = pg.InfiniteLine(pos=0.0, angle=90.0, pen=penw)
        self.pSpec.addItem(self.xCross)
        self.pSpec.scene().sigMouseMoved.connect(self.__mouseMovedEvent)

    def __mouseMovedEvent(self, event):
        mp = self.pSpec.vb.mapSceneToView(event)
        x = mp.x()
        self.xCross.setValue(x)

class calTabFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        #self.setVisible(True)
    def __setUpNewFigure(self):
        self.pCalCoeffs = self.addPlot()
        self.pCalCoeffs.showGrid(x=True, y=True, alpha=0.2)
        # --
        cyan = (255,255,255)
        limePen = (255,0,0)
        # --
        self.caltabPlot = self.pCalCoeffs.plot([0], symbol='+', symbolSize=6, symbolBrush=cyan, pen=None)
        self.usedCalCoeffPlot = self.pCalCoeffs.plot([0], symbol='o', symbolSize=12, symbolBrush=limePen, pen=None)
        # --
        self.pCalCoeffs.setLabel(axis='bottom', text="MJD")
    def plotCaltab(self, x,y):
        self.caltabPlot.setData(x,y)
    
    def plotUsedCalCoeff(self, x,y):
        if y is None:
            self.usedCalCoeffPlot.setData([], [])
        else:
            self.usedCalCoeffPlot.setData([x], [y])