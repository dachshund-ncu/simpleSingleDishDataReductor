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

from .interval_editor import IntervalEditor
from .reduction_layout import ScanPlots, tool_column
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
        self.layout.setContentsMargins(8, 8, 8, 8)
        self.newScanFigure = newScanStackingFigure()
        self.newStackedFigure = stackedSpectrumFigure()
        self.newOtherPropsFigure = otherPropsFigure()
        self.__declareNecessaryButtons()
        self.__addIconsToButtons()
        self.__placeNecessaryButtons()
        self.__defaultSettings()


        # -------------------------
        self.clickedOnce: bool = False
        self.fitDone: bool = True
        self.fitBoundsChannels = []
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
        self.vboxLeftWidget.setSpacing(3)
        self.nextPrevScanLayout = QtWidgets.QHBoxLayout()
        # buttons
        self.addToStack = custom_button("  Accept pair")
        self.discardFromStack = custom_button("  Reject pair", role="danger")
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
        self.finishPol = custom_button("  Review stack", role="primary")
        self.addToStack.setToolTip("Accept this pair into the stack and advance (K).")
        self.discardFromStack.setToolTip("Reject this pair, removing any contribution, and advance (D).")
        self.removeFromStack.setToolTip("Remove the accepted pair, mark it rejected and stay here.")
        self.finishPol.setToolTip("Review the stack before confirming this polarization.")
        self.backToLhc = custom_button("Return to LHC")
        self.backToLhc.hide()
        # labels
        # -- scan properties --
        self.grid_labels = QtWidgets.QGridLayout()
        self.grid_labels.setContentsMargins(4, 4, 4, 4)
        self.grid_labels.setHorizontalSpacing(0)
        self.grid_labels.setColumnStretch(0, 1)
        self.grid_labels.setColumnStretch(1, 1)
        self.props_labels = [
            QtWidgets.QLabel(text) for text in
            ("Mode", "—", "Scan", "—", "Fit order", "—", "Fit residual RMS", "—", "Stack SNR", "—")
        ]
        self.props_labels[8].setToolTip("Peak of the running stack divided by historical edge RMS")
        # -- BBC --
        self.bbc_labels = [
            QtWidgets.QLabel(text) for i in range(1, 5) for text in (f"BBC {i}", "—")
        ]

        # labels placing
        for i in range(len(self.props_labels)):
            self.grid_labels.addWidget(self.props_labels[i], int(i/2), int(i%2))

        self.bbc_rows = []
        for i in range(0, len(self.bbc_labels), 2):
            row = QtWidgets.QWidget()
            row.setObjectName("bbcRow")
            row.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
            columns = QtWidgets.QHBoxLayout(row)
            columns.setContentsMargins(4, 0, 4, 0)
            columns.setSpacing(0)
            for label in self.bbc_labels[i:i + 2]:
                columns.addWidget(label, 1)
            self.bbc_rows.append(row)
            self.grid_labels.addWidget(row, i // 2 + 5, 0, 1, 2)
        self.tsysLimit = QtWidgets.QDoubleSpinBox()
        self.tsysLimit.setDecimals(3)
        self.tsysLimit.setRange(0, 1e6)
        self.tsysLimit.setSuffix(" K")
        self.tsysLimit.setSpecialValueText("Automatic")
        self.tsysLimit.setKeyboardTracking(False)
        self.tsysLimit.setToolTip(
            "Maximum per raw scan for this polarization. Set 0 for automatic by transition. "
            "Hard rejections cannot be overridden."
        )
        label = QtWidgets.QLabel("Tsys limit")
        label.setBuddy(self.tsysLimit)
        self.grid_labels.addWidget(label, 9, 0)
        self.grid_labels.addWidget(self.tsysLimit, 9, 1)
        self.tsysStatus = QtWidgets.QLabel()
        self.tsysStatus.setWordWrap(True)
        self.grid_labels.addWidget(self.tsysStatus, 10, 0, 1, 2)
        self.labelsWidget = QtWidgets.QWidget()
        self.labelsWidget.setLayout(self.grid_labels)

        self.perform_automated_reduction.setEnabled(False)

        # buttons placing
        def spacer():
            s = QtWidgets.QWidget()
            s.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                            QtWidgets.QSizePolicy.Policy.Preferred)
            return s
        self.scanTbar.addAction(self.prevScan)
        self.scanTbar.addWidget(spacer())
        self.next_pending = QtWidgets.QPushButton("Next pending")
        self.next_pending.setToolTip("Go to the next pair without a decision, wrapping at the end.")
        self.scanTbar.addWidget(self.next_pending)
        self.scanTbar.addWidget(spacer())
        self.scanTbar.addAction(self.nextScan)

        self.context_label = QtWidgets.QLabel("Open an observation")
        self.context_label.setObjectName("reductionContext")
        self.vboxLeftWidget.addWidget(self.context_label)
        self.progress = QtWidgets.QLabel()
        self.progress.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.progress.setWordWrap(True)
        self.vboxLeftWidget.addWidget(self.progress)
        self.prevScan.setToolTip("Previous scan (Left)")
        self.nextScan.setToolTip("Next scan (Right)")
        self.vboxLeftWidget.addWidget(self.scanTbar)
        self.revision_details = QtWidgets.QLabel()
        self.revision_details.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.revision_details.setWordWrap(True)
        self.revision_details.hide()
        self.decisions = QtWidgets.QWidget()
        decisions = QtWidgets.QVBoxLayout(self.decisions)
        decisions.setContentsMargins(0, 0, 0, 0)
        decisions.setSpacing(3)
        decisions.addWidget(self.revision_details)
        decisions.addWidget(self.addToStack)
        decisions.addWidget(self.discardFromStack)
        decisions.addWidget(self.removeFromStack)
        self.vboxLeftWidget.addWidget(self.decisions)
        self.tools = tools = tool_column(self.vboxLeftWidget)
        tools.addWidget(self.finishPol)
        tools.addWidget(CustomHorizontalSeparator())
        tools.addWidget(self.fitPolynomial)
        tools.addWidget(self.removeChannels)
        tools.addWidget(self.automaticReduction)
        tools.addWidget(CustomHorizontalSeparator())
        self.intervals = IntervalEditor(
            self, self.newScanFigure, "fitBoundsChannels", "Channel (one-based)", self.performPolyFit
        )
        tools.addWidget(self.intervals.toggle)
        tools.addWidget(self.intervals)
        tools.addWidget(self.performPolyFit)
        tools.addWidget(self.performRemoval)
        tools.addWidget(self.cancelRemoval)
        tools.addWidget(self.perform_automated_reduction)
        tools.addStretch()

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
        self.layout.addWidget(self.leftWidget, 0, 0)
        self.plots = ScanPlots(self.newScanFigure, self.newOtherPropsFigure,
                               self.newStackedFigure, self.labelsWidget)
        self.layout.addWidget(self.plots, 0, 1)
        self.layout.setColumnStretch(1, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # At very low heights let decisions scroll with the tools. Keep the
        # pair number and arrows pinned and never reparent an edited field.
        pinned = self.height() >= 310
        target = self.vboxLeftWidget if pinned else self.tools
        if target.indexOf(self.decisions) < 0:
            target.insertWidget(2 if pinned else 0, self.decisions)
            self.decisions.show()

    def set_mode(self, mode: Literal["polyfit", "remove", "auto"]) -> None:
        self.tmpChans = []
        self.clickedOnce = False
        match mode:
            case "polyfit":
                self.__set_polyfit_mode()
            case "remove":
                self.__set_remove_mode()
            case "auto":
                self.__set_auto_mode()
        self.intervals.reset()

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

    # ---- clicking and fitting ----
    def __onClick(self, event):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        axis = self.newScanFigure.fullYScanPlots["continuum"].xData
        if axis is None or not len(axis):
            return
        x = self.newScanFigure.channel_at(event.scenePos())
        if x is not None and isfinite(x):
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
        self.intervals.click(x)

    def __makeAfterClickActionOnAutoPlot(self, y):
            self.autoThreshold = y
            self.newOtherPropsFigure.colorizePoints(self.autoThreshold)
            self.perform_automated_reduction.setEnabled(True)

    def reset_plots(self):
        self.newOtherPropsFigure.clear_plots()

    def removeLines(self):
        self.newScanFigure.clearVlines()

    def setFitDone(self):
        self.intervals.reset()
        self.removeLines()
        self.tmpChans = []
        self.clickedOnce = False
        self.fitDone = True
    
    def setRemoveDone(self):
        self.intervals.reset()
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

        # --- properties ---
        self.props_labels[1].setText(mode)
        self.props_labels[3].setText(str(int(scanNo)) + ' / ' + str(int(scanMax)))
        self.props_labels[5].setText(str(int(polyOrder)))
        self.props_labels[7].setText(str(fitRms))
        self.props_labels[9].setText(str(SNR) if isfinite(SNR) else "Unavailable")

        for bbc, row in enumerate(self.bbc_rows):
            name, value = self.bbc_labels[bbc * 2:bbc * 2 + 2]
            value.setText(f"{TSys[bbc]:.2f} K" if abs(TSys[bbc]) < 1e5 else f"{TSys[bbc]:g} K")
            active = bbc + 1 == BBC_number
            hot = TSys[bbc] > 990
            set_style_property(row, "activeBbc", active)
            set_style_property(row, "hotBbc", hot)
            for label in (name, value):
                set_style_property(label, "activeBbc", active)
                set_style_property(label, "hotBbc", hot)
