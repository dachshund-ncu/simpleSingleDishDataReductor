'''
This class holds widget for polarization reduction end
'''


from math import isfinite

from PyQt6 import QtCore, QtWidgets, QtGui
from .ui_elements.customButton import custom_button
from .moreEfficentFigureTemplate import templateFigurePG
from .plot_style import SEGMENTATION_STYLES, set_segmentation_points
from .ui_elements.horizontal_separator import CustomHorizontalSeparator
from .ui_elements.custom_widget import Panel
from .icons import bind_icon

class polEndWidget(QtWidgets.QWidget):
    def __init__(self):
        '''
        Initializing the widget
        -> declare figures etc.
        '''
        super().__init__()
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)
        self.layout.setSpacing(8)
        self.layout.setContentsMargins(8, 8, 8, 8)
        self.newPolEndFig = polEndFigurePG(self)
        self.calCoeffFig = calTabFigure(self)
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
        self.leftWidget = QtWidgets.QWidget()#QtWidgets.QWidget()
        self.leftWidget.setProperty("reductionSidebar", True)
        self.vboxLeftWidget = QtWidgets.QVBoxLayout(self.leftWidget)
        self.vboxLeftWidget.setContentsMargins(0,0,0,0)
        # buttons
        self.goToNextPol = custom_button("  Finish polarization", role="primary")
        self.backToPol = custom_button("  Return to scan edit")
        self.backToLhc = custom_button("Return to LHC")
        self.backToLhc.hide()
        self.cancelCalibrations = custom_button("  Cancel calibrations", role="danger")
        self.useCalibrations = custom_button("  Use calibrations")
        self.setManualCal =  custom_button("  Set cal coeff manually")
        self.removeChannels = custom_button("  Remove channels")
        self.fitPolynomial = custom_button("  Fit Polynomial")
        self.performFit = custom_button("  Perform Fit")
        self.performRemoval = custom_button("  Perform removal")
        self.reverseChanges = custom_button("  Abandon changes", role="danger")
        self.zoomButton = custom_button("  Zoom")
        self.setDefaultRangeButton = custom_button("  Set default range")
        self.save_to_json_btn = custom_button("Save to JSON")
        self.context_label = QtWidgets.QLabel()
        self.context_label.setObjectName("reductionContext")
        self.vboxLeftWidget.addWidget(self.context_label)
        self.noise_label = QtWidgets.QLabel()
        self.noise_label.setWordWrap(True)
        self.noise_label.setToolTip("Pooled standard deviation in the two final-spectrum edge windows")
        self.vboxLeftWidget.addWidget(self.noise_label)
        # buttons placing
        self.vboxLeftWidget.addWidget(self.goToNextPol)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.fitPolynomial)
        self.vboxLeftWidget.addWidget(self.removeChannels)
        self.vboxLeftWidget.addWidget(self.zoomButton)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.useCalibrations)
        self.vboxLeftWidget.addWidget(self.cancelCalibrations)
        self.vboxLeftWidget.addWidget(self.setManualCal)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.setDefaultRangeButton)
        self.vboxLeftWidget.addWidget(self.reverseChanges)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.performFit)
        self.vboxLeftWidget.addWidget(self.performRemoval)
        self.vboxLeftWidget.addStretch()
        # self.vboxLeftWidget.addWidget(self.save_to_json_btn)

    def __addIconsToButtons(self):
        bind_icon(self.backToPol, "rotate-left-solid")
        bind_icon(self.goToNextPol, "paper-plane-regular")
        bind_icon(self.useCalibrations, "weight-scale-solid-white")
        bind_icon(self.cancelCalibrations, "weight-scale-solid-red")
        bind_icon(self.performRemoval, "minus-solid")
        bind_icon(self.reverseChanges, "ban-solid")
        bind_icon(self.performFit, "check-solid")
        bind_icon(self.setManualCal, "gears-solid")
        bind_icon(self.fitPolynomial, "chart-line-solid")
        bind_icon(self.removeChannels, "eraser-solid")
        bind_icon(self.zoomButton, "magnifying-glass-plus-solid")
        bind_icon(self.setDefaultRangeButton, "house-solid")

    def __placeNecessaryButtons(self):
        self.layout.addWidget(self.leftWidget, 0,0, 4, 1)
        self.layout.addWidget(Panel(content=self.newPolEndFig), 0, 1, 3, 1)
        self.layout.addWidget(Panel(content=self.calCoeffFig), 3, 1)

        [self.layout.setRowStretch(i, 1) for i in range(self.layout.rowCount())]
        self.layout.setColumnStretch(1, 1)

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
        self.newPolEndFig.set_zoom_enabled(False)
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
        self.newPolEndFig.set_zoom_enabled(False)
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
        self.newPolEndFig.set_zoom_enabled(True)
    @QtCore.pyqtSlot()
    def setDefaultRange(self):
        """
        This method sets default range of the spectrum plot
        should be attatcheed to the button and shortcut 'b'
        """
        self.newPolEndFig.autoRangeSpectrumPlot()

    def __onClick(self, event):
        if event.isAccepted():
            return
        plot = self.newPolEndFig.pSpec
        position = event.scenePos()
        legend = plot.legend
        if legend.isVisible() and legend.sceneBoundingRect().contains(position):
            for sample, label in legend.items:
                if label.sceneBoundingRect().contains(position):
                    sample.mouseClickEvent(event)
                    break
            return
        x = plot.vb.mapSceneToView(position).x()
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
            self.newPolEndFig.drawVline(x, "accepted")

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
            self.newPolEndFig.drawVline(x, "removal")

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
        self.reset_curve_visibility()
        
        # -- private
        self.__vlineTab = []

    def __setUpNewFigure(self):
        self.pSpec = self.add_themed_plot()
        self.original_plot = self.curve(self.pSpec, [], "muted", ignore_bounds=True)
        self.spectrumPlot = self.curve(self.pSpec, [0, 1], "spectrum")
        self.polynomial_plot = self.curve(self.pSpec, [], "fit", width=2, ignore_bounds=True)
        self.segmentation_points = [
            self.point_curve(self.pSpec, [], role, size=4, ignore_bounds=True) for _, role in SEGMENTATION_STYLES
        ]
        self.fit_samples_plot = self.point_curve(self.pSpec, [], "fit", symbol="x", size=8, ignore_bounds=True)
        self.rfi_samples_plot = self.point_curve(self.pSpec, [], "removal", symbol="d", size=8, ignore_bounds=True)
        self._review_overlays = (
            self.original_plot, self.polynomial_plot, self.fit_samples_plot, self.rfi_samples_plot,
            *self.segmentation_points,
        )
        self.add_legend(self.pSpec, offset=(-12, 12))
        self.set_zoom_enabled(False)
        self.pSpec.setLabel(axis='bottom', text="Velocity (km/s)")
        # -
        self.pSpec.scene().setMoveDistance(100)
        # -
        cursor = QtGui.QCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.pSpec.setCursor(cursor)

    def reset_curve_visibility(self):
        self.spectrumPlot.show()
        self.xCross.hide()
        for item in self._review_overlays:
            item.hide()

    def plotSpectrum(self, x, y):
        self.spectrumPlot.setData(x,y)
        self.autoRangeSpectrumPlot()
    
    def set_zoom_enabled(self, enabled):
        # Mouse zoom is independent of continuous auto-ranging.
        if not enabled:
            self.pSpec.disableAutoRange()
        self.pSpec.setMouseEnabled(x=enabled, y=enabled)
        self.pSpec.setMenuEnabled(enabled)

    def autoRangeSpectrumPlot(self):
        self.pSpec.vb.autoRange(padding=0.05, items=(self.spectrumPlot, *self._review_overlays))

    def set_final_review(self, axis, original, labels, trace, scale, result, rfi_mask):
        if original is None:
            self.original_plot.setData([], [])
        else:
            original = original * scale
            self.original_plot.setData(axis, original)
        set_segmentation_points(self.segmentation_points, axis, original, labels)
        self.rfi_samples_plot.setData(axis[rfi_mask], result[rfi_mask])
        if trace is None:
            self.polynomial_plot.setData([], [])
            self.fit_samples_plot.setData([], [])
        else:
            self.polynomial_plot.setData(axis, trace.polynomial * scale)
            self.fit_samples_plot.setData(axis[trace.mask], trace.spectrum[trace.mask] * scale)

        legend = self.pSpec.legend
        entries = [(self.spectrumPlot, "Current spectrum")]
        if original is not None:
            entries.append((self.original_plot, "Original stack"))
        if labels is not None:
            entries.extend((item, f"Predicted {name.lower()}")
                           for item, (name, _) in zip(self.segmentation_points, SEGMENTATION_STYLES, strict=True))
        if trace is not None:
            entries.extend(((self.fit_samples_plot, "Samples used in last fit"),
                            (self.polynomial_plot, "Last fitted polynomial")))
        if rfi_mask.any():
            entries.append((self.rfi_samples_plot, "Applied RFI channels"))
        if entries != [(sample.item, label.text) for sample, label in legend.items]:
            legend.clear()
            for item, name in entries:
                legend.addItem(item, name)

    def plotSpecWOAutoRange(self, x,y):
        self.spectrumPlot.setData(x,y)
    
    def drawVline(self, pos, role):
        self.__vlineTab.append(self.marker(self.pSpec, pos, role, dashed=True))

    def selection_lines(self):
        return tuple((line.value(), self._colored_items[line][0]) for line in self.__vlineTab)

    def clearVlines(self):
        [self.pSpec.removeItem(i) for i in self.__vlineTab]
        self.__vlineTab = []
    
    def setLabelY(self, label):
        self.pSpec.setLabel(axis='left', text=label)
    
    def __makeCrossHair(self):
        self.xCross = self.marker(self.pSpec, 0.0, "cursor")
        self.pSpec.scene().sigMouseMoved.connect(self.__mouseMovedEvent)

    def __mouseMovedEvent(self, event):
        mp = self.pSpec.vb.mapSceneToView(event)
        x = mp.x()
        self.xCross.setValue(x)
        self.xCross.show()

class calTabFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        #self.setVisible(True)
    def __setUpNewFigure(self):
        self.pCalCoeffs = self.add_themed_plot()
        self.caltabPlot = self.point_curve(self.pCalCoeffs, [0], "spectrum", symbol="+")
        self.usedCalCoeffPlot = self.point_curve(self.pCalCoeffs, [], "fit", size=10)
        self.pCalCoeffs.setLabel(axis='bottom', text="MJD · highlighted point at observation epoch")
        self.pCalCoeffs.setLabel(axis='left', text="Jy/K")
    def plotCaltab(self, x,y):
        self.caltabPlot.setData(x,y)
    
    def plotUsedCalCoeff(self, x,y):
        if y is None or not isfinite(x):
            self.usedCalCoeffPlot.setData([], [])
        else:
            self.usedCalCoeffPlot.setData([x], [y])
