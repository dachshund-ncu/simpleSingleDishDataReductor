"""
Class, that holds the scan stacking widget:
-> plotting actual scans
-> plotting stacked spectrum
-> plotting z(t), tsys(t), total flux(t)
-> labels: scans, tsys, rms, snr, peak
"""

from math import ceil, floor, isfinite

from PyQt6 import QtCore, QtWidgets
from PyQt6.QtGui import QAction

from .ui_elements.custom_widget import Panel
from .ui_elements.customButton import custom_button
from .ui_elements.horizontal_separator import CustomHorizontalSeparator
from .scanStackerElements import newScanStackingFigure, stackedSpectrumFigure, otherPropsFigure
from .icons import bind_icon
from .appearance import set_style_property
from typing import Literal


class scanStackingWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        """
        initializing the widget:
        -> will initialize the layout
        -> will declare necessary widgets and place them correctly
        """
        super().__init__(parent)
        self.setVisible(False)
        self.layout = QtWidgets.QGridLayout(self)
        self.layout.setSpacing(8)
        self.layout.setContentsMargins(0,0,0,0)
        self.newScanFigure = newScanStackingFigure()
        self.newStackedFigure = stackedSpectrumFigure()
        self.newOtherPropsFigure = otherPropsFigure()
        self.__declareNecessaryButtons()
        self.__addIconsToButtons()
        self.__wrapFiguresInWidgets()
        self.__placeNecessaryButtons()
        self.__defaultSettings()


        # -------------------------
        self.clickedOnce: bool = False
        self.fitDone: bool = True
        self.fitBoundsChannels = [
            [10, 824],
            [1224, 2872],
            [3272, 4086]
        ]
        self.tmpChans = []
        # -------------------------

        self.removeDone: bool = True
        self.removeChannelsTab: list = []
        self.polyFitMode: bool = True
        self.removeChannelsMode: bool = False
        self.autoRedMode:bool = False
        
        self.newScanFigure.pTop.scene().sigMouseClicked.connect(self.__onClick)
        self.newOtherPropsFigure.pTotal.scene().sigMouseClicked.connect(self.__onClickAuto)
        # -- for auto threshold --
        self.autoThreshold: float | None = None
        self.set_mode("polyfit")
        self.setVisible(True)

    def set_revision_mode(self, enabled):
        self.revision_details.setVisible(enabled)
        for plot in (self.newScanFigure.pTop, self.newScanFigure.pZoom, self.newStackedFigure.p,
                     self.newOtherPropsFigure.pTSys, self.newOtherPropsFigure.pTotal):
            plot.setMouseEnabled(x=enabled, y=enabled)
        if not enabled:
            self.newScanFigure.pTop.disableAutoRange()
            self.newScanFigure.pZoom.disableAutoRange()

    def updateDataPlots(self):
        self.newScanFigure.drawData()

    def setVline(self, time, ):
        # --
        self.newOtherPropsFigure.tsysVline.setValue(time)
        self.newOtherPropsFigure.totalFluxVline.setValue(time)
    
    def setDots(self, time, ampTsys, zDot, totalFluxDot ):
        # --
        self.newOtherPropsFigure.dot1Tsys.setData([time[0]], [ampTsys[0]])
        self.newOtherPropsFigure.dot2Tsys.setData([time[1]], [ampTsys[1]])
        self.newOtherPropsFigure.dotTF.setData([time[1]], [totalFluxDot])
    
    def __declareNecessaryButtons(self):
        self.scanTbar = QtWidgets.QToolBar()
        self.leftWidget = QtWidgets.QWidget()
        self.leftWidget.setProperty("reductionSidebar", True)
        self.vboxLeftWidget = QtWidgets.QVBoxLayout(self.leftWidget )
        self.vboxLeftWidget.setContentsMargins(0,0,0,0)
        self.nextPrevScanLayout = QtWidgets.QHBoxLayout()
        # buttons
        self.addToStack = custom_button(f"  Add to stack")
        self.discardFromStack = custom_button("  Discard from stack", role="danger")
        self.removeFromStack = custom_button("  Remove from stack", role="danger")
        self.removeChannels = custom_button("  Remove channels")
        self.performRemoval = custom_button("  Perform Removal")
        self.cancelRemoval = custom_button("  Cancel Removal")
        self.performPolyFit = custom_button("  Perform Polyfit")
        self.fitPolynomial = custom_button("  Fit polynomial mode")
        self.automaticReduction = custom_button("  Automatic mode")
        self.perform_automated_reduction = custom_button(" Process scans")
        self.nextScan = QAction("", self.scanTbar)
        self.prevScan = QAction("", self.scanTbar)
        self.finishPol = custom_button("  Finish LHC", role="primary")
        self.backToLhc = custom_button("Return to LHC")
        self.backToLhc.hide()
        # labels
        # -- scan properties --
        self.grid_labels = QtWidgets.QGridLayout()
        self.grid_labels.setHorizontalSpacing(0)
        self.props_labels = [
            QtWidgets.QLabel(text) for text in
            ("Mode", "—", "Scan", "—", "Fit order", "—", "Fit RMS", "—", "Signal-to-noise", "—")
        ]
        # -- BBC --
        self.bbc_labels = [
            QtWidgets.QLabel(text) for i in range(1, 5) for text in (f"BBC {i}", "—")
        ]

        # labels placing
        for i in range(len(self.props_labels)):
            self.grid_labels.addWidget(self.props_labels[i], int(i/2), int(i%2))

        for i in range(len(self.bbc_labels)):
            label = self.bbc_labels[i]
            label.setObjectName("bbcCell")
            self.grid_labels.addWidget(label, i // 2 + 5, i % 2)

        self.perform_automated_reduction.setEnabled(False)

        # buttons placing
        def spacer():
            s = QtWidgets.QWidget()
            s.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                            QtWidgets.QSizePolicy.Policy.Preferred)
            return s
        self.scanTbar.addAction(self.prevScan)
        self.scanTbar.addWidget(spacer())
        self.scanTbar.addAction(self.nextScan)

        self.context_label = QtWidgets.QLabel("Open an observation")
        self.context_label.setObjectName("reductionContext")
        self.vboxLeftWidget.addWidget(self.context_label)
        self.prevScan.setToolTip("Previous scan (Left)")
        self.nextScan.setToolTip("Next scan (Right)")
        self.vboxLeftWidget.addWidget(self.scanTbar)
        self.revision_details = QtWidgets.QLabel()
        self.revision_details.setWordWrap(True)
        self.revision_details.hide()
        self.vboxLeftWidget.addWidget(self.revision_details)
        self.vboxLeftWidget.addWidget(self.addToStack)
        self.vboxLeftWidget.addWidget(self.discardFromStack)
        self.vboxLeftWidget.addWidget(self.removeFromStack)
        self.vboxLeftWidget.addWidget(self.finishPol)
        self.vboxLeftWidget.addWidget(self.backToLhc)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.fitPolynomial)
        self.vboxLeftWidget.addWidget(self.removeChannels)
        self.vboxLeftWidget.addWidget(self.automaticReduction)
        self.vboxLeftWidget.addWidget(CustomHorizontalSeparator())
        self.vboxLeftWidget.addWidget(self.performPolyFit)
        self.vboxLeftWidget.addWidget(self.performRemoval)
        self.vboxLeftWidget.addWidget(self.cancelRemoval)
        self.vboxLeftWidget.addWidget(self.perform_automated_reduction)
        self.vboxLeftWidget.addStretch()

    def __addIconsToButtons(self):
        bind_icon(self.addToStack, "check-solid")
        bind_icon(self.discardFromStack, "xmark-solid")
        bind_icon(self.nextScan, "arrow-right-solid")
        bind_icon(self.prevScan, "arrow-left-solid")
        bind_icon(self.removeFromStack, "trash-can-solid")
        bind_icon(self.fitPolynomial, "chart-line-solid")
        bind_icon(self.removeChannels, "eraser-solid")
        bind_icon(self.automaticReduction, "robot-solid")
        bind_icon(self.performRemoval, "minus-solid")
        bind_icon(self.cancelRemoval, "ban-solid")
        bind_icon(self.performPolyFit, "check-solid")
        bind_icon(self.finishPol, "flag-checkered-solid")
        bind_icon(self.perform_automated_reduction, "check-solid")

    def __placeNecessaryButtons(self):
        # layouts placing
        self.layout.addWidget(self.leftWidget, 0, 0, 3, 1)
        self.layout.addWidget(self.newScanFigureWidget, 0, 1, 2,1)
        self.layout.addWidget(self.newStackedFigureWidget, 2, 1, 1, 1)
        self.layout.addWidget(self.newOtherPropsFigureWidget, 0, 2, 2, 1)
        self.layout.addWidget(self.labelsWidget, 2,2, 1,1)

        self.layout.setColumnStretch(0,0)
        self.layout.setColumnStretch(1,3)
        self.layout.setColumnStretch(2,2)
        [self.layout.setRowStretch(i, 1) for i in range(self.layout.rowCount())]

    def set_mode(self, mode: Literal["polyfit", "remove", "auto"]) -> None:
        match mode:
            case "polyfit":
                self.__set_polyfit_mode()
            case "remove":
                self.__set_remove_mode()
            case "auto":
                self.__set_auto_mode()

    def __set_polyfit_mode(self):
        self.performRemoval.setVisible(False)
        self.cancelRemoval.setVisible(False)
        self.performPolyFit.setVisible(True)
        self.perform_automated_reduction.setVisible(False)

        self.polyFitMode = True
        self.removeChannelsMode = False
        self.autoRedMode = False

        if not self.fitPolynomial.isChecked():
            self.fitPolynomial.setChecked(True)
        self.removeChannels.setChecked(False)
        self.automaticReduction.setChecked(False)
        self.removeLines()
        self.newOtherPropsFigure.yTFCross.setVisible(False)

    def __set_remove_mode(self):
        self.performRemoval.setVisible(True)
        self.cancelRemoval.setVisible(True)
        self.performPolyFit.setVisible(False)
        self.perform_automated_reduction.setVisible(False)

        self.polyFitMode = False
        self.removeChannelsMode = True
        self.autoRedMode = False

        if not self.removeChannels.isChecked():
            self.removeChannels.setChecked(True)
        self.fitPolynomial.setChecked(False)
        self.automaticReduction.setChecked(False)
        self.removeLines()
        self.newOtherPropsFigure.yTFCross.setVisible(False)
        self.resetRemoveChans()
        self.removeLines()

    def __set_auto_mode(self):
        self.performRemoval.setVisible(False)
        self.cancelRemoval.setVisible(False)
        self.performPolyFit.setVisible(False)
        self.perform_automated_reduction.setVisible(True)

        self.polyFitMode = False
        self.removeChannelsMode = False
        self.autoRedMode = True

        if not self.automaticReduction.isChecked():
            self.automaticReduction.setChecked(True)
        self.fitPolynomial.setChecked(False)
        self.removeChannels.setChecked(False)
        self.removeLines()
        self.newOtherPropsFigure.yTFCross.setVisible(True)

    def __defaultSettings(self):
        self.fitPolynomial.setCheckable(True)
        self.removeChannels.setCheckable(True)
        self.automaticReduction.setCheckable(True)
        self.fitPolynomial.setChecked(True)

    def __wrapFiguresInWidgets(self):
        """
        Simply wraps transparent figures in custom widgets
        """
        self.newScanFigureWidget = Panel(surface="view")
        layoutNSFW = QtWidgets.QVBoxLayout(self.newScanFigureWidget)
        layoutNSFW.setContentsMargins(6, 6, 6, 6)
        layoutNSFW.addWidget(self.newScanFigure)
        self.newStackedFigureWidget = Panel(surface="view")
        layoutNSFW = QtWidgets.QVBoxLayout(self.newStackedFigureWidget)
        layoutNSFW.setContentsMargins(6, 6, 6, 6)
        layoutNSFW.addWidget(self.newStackedFigure)
        self.newOtherPropsFigureWidget = Panel(surface="view")
        layoutNSFW = QtWidgets.QVBoxLayout(self.newOtherPropsFigureWidget)
        layoutNSFW.setContentsMargins(6, 6, 6, 6)
        layoutNSFW.addWidget(self.newOtherPropsFigure)
        # ----------
        self.labelsWidget = Panel(surface="view")
        self.labelsWidget.setLayout(self.grid_labels)

    # ---- clicking and fitting ----
    def __onClick(self, event):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        axis = self.newScanFigure.fullYScanPlots["continuum"].xData
        if axis is None or not len(axis):
            return
        point = self.newScanFigure.pTop.vb.mapSceneToView(event.scenePos())
        x = point.x()
        if isfinite(x):
            self.__makeAfterClickActionOnSpectrumPlot(x)

    def selectedChannelRanges(self, ranges, channel_count):
        """Intersect clicked intervals with the one-based channel grid."""
        selected = []
        for first, last in ranges:
            lower, upper = sorted((first, last))
            start = max(1, ceil(lower))
            end = min(channel_count, floor(upper))
            if start <= end:
                selected.append([start, end])
        return selected

    def __onClickAuto(self, event):
        if self.autoRedMode and event.button() == QtCore.Qt.MouseButton.LeftButton:
            mp = self.newOtherPropsFigure.pTotal.vb.mapSceneToView(event.scenePos())
            self.__makeAfterClickActionOnAutoPlot(mp.y())

    def __makeAfterClickActionOnSpectrumPlot(self, x):
        if self.polyFitMode:
            if self.fitDone:
                self.fitBoundsChannels = []
                self.fitDone = False

            if not self.clickedOnce:
                self.tmpChans.append(x)
                self.clickedOnce = True
            else:
                self.tmpChans.append(x)
                self.fitBoundsChannels.append(self.tmpChans)
                self.tmpChans = []
                self.clickedOnce = False
            self.newScanFigure.drawVline(x, "accepted")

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
            self.newScanFigure.drawVline(x, "removal")

    def __makeAfterClickActionOnAutoPlot(self, y):
            self.autoThreshold = y
            self.newOtherPropsFigure.colorizePoints(self.autoThreshold)
            self.perform_automated_reduction.setEnabled(True)

    def reset_plots(self):
        self.newOtherPropsFigure.clear_plots()

    def removeLines(self):
        self.newScanFigure.clearVlines()

    def setFitDone(self):
        self.removeLines()
        self.tmpChans = []
        self.clickedOnce = False
        self.fitDone = True
    
    def setRemoveDone(self):
        self.removeLines()
        self.tmpChans = []
        self.clickedOnce = False
        self.removeDone = True
    
    def setBoundChannels(self, bChns):
        self.fitBoundsChannels = [list(bounds) for bounds in bChns]
    
    def resetRemoveChans(self):
        self.removeChannelsTab = []

    def setLabel(self, mode, polyOrder, fitRms, scanNo, scanMax, SNR, TSys, BBC_number):
        """
        Simple sets label accordong to scan properties
        TODO: refactoring needed!!!
        """

        if fitRms > 999999.0:
            fitRms = 'inf'

        for i in range(len(TSys)):
            if TSys[i] > 1000.0:
                TSys[i] = 1000.0
        # --- properties ---
        self.props_labels[1].setText(mode)
        self.props_labels[3].setText(str(int(scanNo)) + ' / ' + str(int(scanMax)))
        self.props_labels[5].setText(str(int(polyOrder)))
        self.props_labels[7].setText(str(fitRms))
        self.props_labels[9].setText(str(SNR))

        for index, label in enumerate(self.bbc_labels):
            bbc = index // 2
            if index % 2:
                label.setText(f"{TSys[bbc]:.2f} K")
            set_style_property(label, "activeBbc", bbc + 1 == BBC_number)
            set_style_property(label, "hotBbc", TSys[bbc] > 990)
