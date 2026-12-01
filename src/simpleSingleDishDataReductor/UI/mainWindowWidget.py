"""
Class, that holds the Main Window of the program
Author: Michał Durjasz
Date: 8.03.2022
"""
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMenuBar

from simpleSingleDishDataReductor.UI.ui_elements import custom_menu

from .scanStackingWidget import scanStackingWidget
from .polEndWidget import polEndWidget
from .finishWidget import finishWidgetP
from .fitOrderChangeWidget import changeOrder
from .manualCalCoeffSetter import changeCalCoeffWindow
from .ui_elements.custom_menu import CustomMenu
from .ui_elements import style_sheet
from .extended_inormation_widget import extended_information_widget
import numpy as np
import sys
import functools as fctls
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.numerics import channel_mask
from simpleSingleDishDataReductor.UI.icons import satellite_dish
from simpleSingleDishDataReductor.UI import about_text_for_widget, shortcuts_text_for_widget


# -- class definition starts here --
class mainWindowWidget(QtWidgets.QMainWindow):
    # -- init --
    def __init__(
            self,
            software_path: str | None = None,
            target_filename: str | None = None,
            is_on_off: bool = False,
            calibrate: bool = True):
        super().__init__()
        self.setVisible(False)
        self.setStyleSheet(style_sheet)

        # -- initialize window name --
        self.setWindowTitle("Simple single dish data reductor")

        # -- initialize default parameters --
        self.__initialize_data_reduction_parameters()

        # -- parameters --
        self.software_path = software_path
        self.target_filename = target_filename
        self.is_on_off = is_on_off
        self.calibrate = calibrate
        self.data = self.__load_data_from_filename(
            software_path=self.software_path,
            target_filename=self.target_filename,
            is_on_off=self.is_on_off)

        # -- initialize ui elements
        self.__declareAndPlaceButtons()
        self.__declareMenu()
        self.__declareAndPlaceCustomWidgets()
        self.__connectButtonsToSlots()


        self.setWindowIcon(satellite_dish)
        self.resize(1366, 720)
        self.setVisible(True)
        self.__display_initial_informations()

    def closeEvent(self, event):
        QtWidgets.QApplication.instance().quit()
        event.accept()

    def __load_data_from_filename(
            self,
            software_path: str | None = None,
            target_filename: str | None = None,
            is_on_off: bool = False) -> dataContainter | None:
        if software_path is None:
            return None
        if target_filename is None:
            return None
        data = dataContainter(
            software_path=software_path,
            target_filename=target_filename,
            onOff=is_on_off,
            load_calibration=self.calibrate)
        self.__initialize_data_reduction_parameters()
        data.setActualBBC(self.actualBBC)
        # -- set window parameters --
        self.setWindowTitle(f"{data.obs.scans[0].sourcename} {data.obs.scans[0].isotime}")
        return data

    def __set_window_title(self):
        if self.data is not None:
            self.setWindowTitle("Data reduction: " \
                                + self.data.obs.scans[0].sourcename \
                                + " " \
                                + self.data.obs.scans[0].isotime)

    def __initialize_data_reduction_parameters(self):
        self.BBCs = [3,2]
        self.bbcindex = 0
        self.lhcReduction = True
        self.actualScanNumber = 0
        self.actualBBC = self.BBCs[0]
        self.timeInfoAlreadyPlotted = False
        self.mode: str | None = None

    def __display_initial_informations(self):
        if self.data is not None:
            self.__reset_ui()
            self.maximumScanNumber = len(self.data.obs.mergedScans)
            self.__plotTimeInfo()
            self.__plotScanNo(self.actualScanNumber)
            self.__setPolyFitMode()
            self.__add_bbc_menus()
            self.__connect_bbc_menus()
            self.__setCheckedBBCActions()
            self.__set_advanced_label()
            self.__check_calibration_coverage()

    def __check_calibration_coverage(self):
        if not self.calibrate or self.data is None:
            return
        if not self.data.caltabs:
            self.display_caltab_prompt("Seems there are no downloaded caltabs. Would you like to download them?")
            return

        warnings = []
        date = self.data.obs.mjd
        for pol, bbc in zip(('LHC', 'RHC'), self.BBCs):
            lhc = pol == 'LHC'
            try:
                table, coefficient = self.data.findCalCoefficients(lhc, use_nearest=True, bbc=bbc)
            except ValueError as exc:
                warnings.append(f"{pol}: {exc}")
                continue
            epochs, _ = table.samples(lhc)
            if not epochs[0] <= date <= epochs[-1]:
                used_epoch = epochs[0] if date < epochs[0] else epochs[-1]
                warnings.append(
                    f"{table.label} ({pol}, BBC {bbc}) does not cover observation MJD {date:.6f}. "
                    f"Coverage is MJD {epochs[0]:g} to {epochs[-1]:g}.\n"
                    f"Will use the nearest coefficient ({coefficient:g}) from MJD {used_epoch:g}."
                )
        if warnings:
            self.display_caltab_prompt("\n\n".join(warnings + ["Would you like to update the calibration tables?"]))

    @QtCore.pyqtSlot()
    def __load_file_from_gui(self) -> None:
        # 'self' is usually your QMainWindow or QWidget
        file_filter = "Observation archive (*.tar.bz2);;All files (*.*)"

        # getOpenFileName returns a tuple: (absolute_path, selected_filter)
        absolute_path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            caption="Select archive (.tar.bz2)",
            directory="",
            filter=file_filter,
            initialFilter="Observation archive (*.tar.bz2)"
        )

        if not absolute_path: return
        self.target_filename = absolute_path
        self.data = self.__load_data_from_filename(
            software_path=self.software_path,
            target_filename=self.target_filename,
            is_on_off=self.is_on_off)
        self.__display_initial_informations()

    @QtCore.pyqtSlot()
    def __reload_data(self) -> None:
        self.data = self.__load_data_from_filename(
            software_path=self.software_path,
            target_filename=self.target_filename,
            is_on_off=self.is_on_off)
        self.__display_initial_informations()


    def __reset_ui(self) -> None:
        self.__delete_bbc_menus()
        self.lhcReduction = True
        self.scanStacker.finishPol.setText("  Finish LHC")
        self.polEnd.goToNextPol.setText("  Finish polarization")
        self.changeBbcLhc.setEnabled(True)
        self.changeBbcRhc.setEnabled(True)
        self.scanStacker.reset_plots()
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.scanStacker.perform_automated_reduction.setEnabled(False)
        self.scanStacker.autoThreshold = None
        self.__show_scan_stacker()


    def __show_scan_stacker(self):
        self.polEnd.setVisible(False)
        self.finishW.setVisible(False)
        self.scanStacker.setVisible(True)

    def __declareAndPlaceButtons(self):
        """
        This methood will declare and place buttons correctly. There
        is also declared layout (QGrid) and primary widget(window), so watch out for that.
        Maybe it would be better to declare it separately?
        Buttons will be placed in the groupBoxes
        """
        # layouts
        self.window = QtWidgets.QWidget(self)
        self.setCentralWidget(self.window)
        self.layout = QtWidgets.QGridLayout(self.window)
        # shortcuts
        self.firstOrderFit = QtGui.QShortcut(QtGui.QKeySequence('1'), self)
        self.secondOrderFit = QtGui.QShortcut(QtGui.QKeySequence('2'), self)
        self.thirdOrderFit = QtGui.QShortcut(QtGui.QKeySequence('3'), self)
        self.fourthOrderFit = QtGui.QShortcut(QtGui.QKeySequence('4'), self)
        self.fifthtOrderFit = QtGui.QShortcut(QtGui.QKeySequence('5'), self)
        self.sixthOrderFit = QtGui.QShortcut(QtGui.QKeySequence('6'), self)
        self.seventhOrderFit = QtGui.QShortcut(QtGui.QKeySequence('7'), self)
        self.eighthOrderFit = QtGui.QShortcut(QtGui.QKeySequence('8'), self)
        self.ninthOrderFit = QtGui.QShortcut(QtGui.QKeySequence('9'), self)
        self.tenthOrderFit = QtGui.QShortcut(QtGui.QKeySequence('t'), self)
        self.shrtAddToStack = QtGui.QShortcut(QtGui.QKeySequence('k'), self)
        self.shrtDiscardToStack = QtGui.QShortcut(QtGui.QKeySequence('d'), self)
        self.shrtNextScan = QtGui.QShortcut(QtGui.QKeySequence('right'), self)
        self.shrtPrevScan = QtGui.QShortcut(QtGui.QKeySequence('left'), self)
        self.shrtNextPol = QtGui.QShortcut(QtGui.QKeySequence('n'), self)
        self.shrtEndRed = QtGui.QShortcut(QtGui.QKeySequence('p'), self)
        self.shrtremoveChansMode = QtGui.QShortcut(QtGui.QKeySequence('r'), self)
        self.shrtfitPolyMode = QtGui.QShortcut(QtGui.QKeySequence('f'), self)
        self.shrtAutoRedMode = QtGui.QShortcut(QtGui.QKeySequence('i'), self)
        self.setDefaultRangeOnPolEndShrt = QtGui.QShortcut(QtGui.QKeySequence('b'), self)
        self.perform_auto_reduction_shortcut = QtGui.QShortcut(QtGui.QKeySequence('a'), self)

    def __declareAndPlaceCustomWidgets(self):
        """
        Declares custom widgets, defined in separate files
        Only self.scanStacker should be visible at the start of the program
        """
        self.scanStacker = scanStackingWidget()
        self.polEnd = polEndWidget()
        self.finishW = finishWidgetP()
        self.orderChanger = changeOrder()
        self.calCoeffChanger = changeCalCoeffWindow()
        self.layout.addWidget(self.scanStacker, 0, 1, 2, 1)
        self.layout.addWidget(self.polEnd, 0, 1, 2, 1)
        self.layout.addWidget(self.finishW, 0, 1, 2, 1)
        self.advanced_properties_view = extended_information_widget()
        self.about_view = extended_information_widget()
        self.shortcuts_view = extended_information_widget()
        self.about_view.set_text(about_text_for_widget)
        self.shortcuts_view.set_text(shortcuts_text_for_widget)


    def __add_bbc_menus(self):
        if self.data is not None:
            for i in range(len(self.data.obs.mergedScans[0].pols)):
                lhc_action = QtGui.QAction(f"BBC {i + 1}", self)
                rhc_action = QtGui.QAction(f"BBC {i + 1}", self)

                lhc_action.setCheckable(True)
                rhc_action.setCheckable(True)

                self.changeBBCLHCActions.append(lhc_action)
                self.changeBBCRHCActions.append(rhc_action)

                self.changeBbcLhc.addAction(lhc_action)
                self.changeBbcRhc.addAction(rhc_action)

    def __delete_bbc_menus(self):
        """
        Cleans up BBC actions from the UI, disconnects triggers,
        and clears the tracking lists.
        """
        # Helper to clean a specific menu and its tracking list
        def reset_menu(menu_widget: custom_menu, actions_list):
            for action in actions_list:
                menu_widget.removeAction(action)
            actions_list.clear()
        reset_menu(self.changeBbcLhc, self.changeBBCLHCActions)
        reset_menu(self.changeBbcRhc, self.changeBBCRHCActions)

    def __declare_advanced_menu(self) -> None:
        self.advanced_menu = CustomMenu("Advanced", self)
        self.advanced_menu.setTitle("Advanced")  # Set the visible name on the bar
        self.advanced_menu.setToolTip("Advanced settings")
        # Change Fit Order Action
        self.changeOrderAction = QtGui.QAction("Change fit order", self)
        self.advanced_menu.addAction(self.changeOrderAction)
        # Submenus for BBC
        self.changeBbcLhc = self.advanced_menu.addMenu("BBC for LHC")
        self.changeBbcRhc = self.advanced_menu.addMenu("BBC for RHC")

        self.changeBBCLHCActions = []
        self.changeBBCRHCActions = []

        # -- advanced tinkers --
        self.is_on_off_action = QtGui.QAction("On-off data reduction", self)
        self.is_on_off_action.setCheckable(True)
        self.is_on_off_action.setChecked(self.is_on_off)

        # -- Caltab and JSON loading
        self.advanced_menu.addAction(self.is_on_off_action)
        self.advanced_menu.addSeparator()
        self.download_caltabs_a = QtGui.QAction("Download caltabs", self)
        self.save_scans_to_json_a = QtGui.QAction("Save scans to json", self)
        self.show_advanced_informations_a = QtGui.QAction("Show advanced informations", self)

        self.advanced_menu.addAction(self.show_advanced_informations_a)
        self.advanced_menu.addAction(self.download_caltabs_a)
        self.advanced_menu.addSeparator()
        self.advanced_menu.addAction(self.save_scans_to_json_a)


    def __declare_file_menu(self) -> None:
        # declare
        self.file_menu = CustomMenu("File", self)
        self.file_menu.setTitle("File")  # Set the visible name on the bar
        self.file_menu.setToolTip("File options")
        # declare actions
        self.load_file_menu_a = QtGui.QAction("Load archive", self)
        self.reload_file_menu_a = QtGui.QAction("Reload archive", self)
        self.quit_file_menu_a = QtGui.QAction("Quit", self)
        # add to menu
        self.file_menu.addAction(self.load_file_menu_a)
        self.file_menu.addAction(self.reload_file_menu_a)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.quit_file_menu_a)

    def __declare_help_menu(self) -> None:
        self.help_menu = CustomMenu("Help", self)
        self.about_menu_a = QtGui.QAction("About", self)
        self.shortcuts_menu_a = QtGui.QAction("Shortcuts", self)
        self.help_menu.addAction(self.about_menu_a)
        self.help_menu.addAction(self.shortcuts_menu_a)

    def __declareMenu(self):
        """
        This method declares the menu and adds it to the window's Menu Bar
        """
        # Create the menu bar (or get the existing one)
        menubar: QMenuBar = self.menuBar()
        # -- advanced menu --
        self.__declare_advanced_menu()
        self.__declare_file_menu()
        self.__declare_help_menu()

        menubar.addMenu(self.file_menu)
        menubar.addMenu(self.advanced_menu)
        menubar.addMenu(self.help_menu)

    def __setCheckedBBCActions(self):
        """
        This method sets checked actions for BBCs
        We want only the 1 BBC per pol to be checked
        We manage that by executing the code below
        self.BBCs is the list of used BBCs: by default these are [1,2]
        """
        if self.data is not None:
            self.changeBBCLHCActions[self.BBCs[0]-1].setChecked(True)
            self.changeBBCRHCActions[self.BBCs[1]-1].setChecked(True)


    def __connectButtonsToSlots(self):
        """
        This method connects buttons and actions to the corresponding slots
        """
        # -- file menu --
        self.quit_file_menu_a.triggered.connect(self.__close_app_from_menu)
        # -- scan stacker --
        self.scanStacker.nextScan.triggered.connect(self.__nextScanSlot)
        self.scanStacker.prevScan.triggered.connect(self.__prevScanSlot)
        self.scanStacker.addToStack.clicked.connect(self.__addToStackSlot)
        self.scanStacker.removeFromStack.clicked.connect(self.__deleteFromStackSlot)
        self.scanStacker.finishPol.clicked.connect(self.__finishPol)
        self.scanStacker.fitPolynomial.clicked.connect(self.__setPolyFitMode)
        self.scanStacker.removeChannels.clicked.connect(self.__setRemoveChansMode)
        self.scanStacker.automaticReduction.clicked.connect(self.__setAutoReductionMode)
        self.scanStacker.discardFromStack.clicked.connect(self.__discardScan)
        self.scanStacker.performPolyFit.clicked.connect(self.__fitAndPlot)
        self.scanStacker.performRemoval.clicked.connect(self.__removeAndPlot)
        self.scanStacker.cancelRemoval.clicked.connect(self.__cancelRemoval)
        self.scanStacker.perform_automated_reduction.clicked.connect(self.__perform_auto_reduction)
        # -- about menu --
        self.about_menu_a.triggered.connect(self.__show_about_widget)
        self.shortcuts_menu_a.triggered.connect(self.__show_shortcuts_widget)

        # -- pol end widget --
        self.polEnd.backToPol.clicked.connect(self.__returnToScanEdit)
        self.polEnd.goToNextPol.clicked.connect(self.__goToNextPol)
        self.polEnd.performFit.clicked.connect(self.__fitToFinalSpectum)
        self.polEnd.performRemoval.clicked.connect(self.__removeOnFinalSpectrum)
        self.polEnd.reverseChanges.clicked.connect(self.__cancelChangesOnFinalSpectrum)
        self.polEnd.cancelCalibrations.clicked.connect(self.__uncalibrateData)
        self.polEnd.useCalibrations.clicked.connect(self.__calibrateData)
        self.polEnd.setManualCal.clicked.connect(self.__showManualCalCoeffWidget)
        self.polEnd.setDefaultRangeButton.clicked.connect(self.__setAutoRangeOnPolEndPlot)
        self.calCoeffChanger.apply.clicked.connect(self.__setCalCoeffManually)
        # -- both stacker and end widget --
        self.changeOrderAction.triggered.connect(self.__showFitOrderWidget)
        self.orderChanger.cancel.clicked.connect(self.__cancelFitOrderChange)
        self.orderChanger.apply.clicked.connect(self.__changeFitOrder)
        # -- finish widget --
        self.finishW.endDataReduction.clicked.connect(self.__closeApp)
        # -- fit shortcuts --
        self.firstOrderFit.activated.connect(self.__setFirstOrderPoly)
        self.secondOrderFit.activated.connect(self.__setsecondOrderPoly)
        self.thirdOrderFit.activated.connect(self.__setThirdOrderPoly)
        self.fourthOrderFit.activated.connect(self.__setFourthOrderPoly)
        self.fifthtOrderFit.activated.connect(self.__setFifthOrderPoly)
        self.sixthOrderFit.activated.connect(self.__setSixthOrderPoly)
        self.seventhOrderFit.activated.connect(self.__setSeventhOrderPoly)
        self.eighthOrderFit.activated.connect(self.__setEightOrderPoly)
        self.ninthOrderFit.activated.connect(self.__setNinthOrderPoly)
        self.tenthOrderFit.activated.connect(self.__setTenthOrderPoly)
        # -- automated shortducts --
        self.perform_auto_reduction_shortcut.activated.connect(self.__perform_auto_reduction)
        # -- THIS (or in more phythonic language: self) --
        self.shrtAddToStack.activated.connect(self.__addToStackSlot)
        self.shrtDiscardToStack.activated.connect(self.__discardScan)
        self.shrtNextScan.activated.connect(self.__nextScanSlot)
        self.shrtPrevScan.activated.connect(self.__prevScanSlot)
        self.shrtNextPol.activated.connect(self.__goToNextPol)
        self.shrtEndRed.activated.connect(self.__closeApp)
        self.shrtremoveChansMode.activated.connect(self.__shrtRemWrapper)
        self.shrtfitPolyMode.activated.connect(self.__shrtPolyWrapper)
        self.shrtAutoRedMode.activated.connect(self.__shrtAutoWrapper)
        self.setDefaultRangeOnPolEndShrt.activated.connect(self.__setAutoRangeOnPolEndPlot)
        self.download_caltabs_a.triggered.connect(self.download_caltabs)
        self.save_scans_to_json_a.triggered.connect(self.__save_scans_to_json)
        self.show_advanced_informations_a.triggered.connect(self.__show_advanced_information_widget)
        self.polEnd.save_to_json_btn.clicked.connect(self.__save_final_spectrum_to_json)

        # -- connect actions --
        self.load_file_menu_a.triggered.connect(self.__load_file_from_gui)
        self.reload_file_menu_a.triggered.connect(self.__reload_data)
        self.is_on_off_action.triggered.connect(self.toggle_on_off)

    def __connect_bbc_menus(self):
        # --- Menu  - selecting BBCs ---
        for i in range(len(self.changeBBCLHCActions)):
            self.changeBBCLHCActions[i].triggered.connect(fctls.partial(self.__bbcLhcHandler, i))
        for i in range(len(self.changeBBCRHCActions)):
            self.changeBBCRHCActions[i].triggered.connect(fctls.partial(self.__bbcRhcHandler, i))

    def plot_spectral_data(
            self,
            plot_dictionary,
            categories: np.ndarray,
            x_data: np.ndarray,
            y_data: np.ndarray):
        category_d = {
            "continuum": 0,
            "rfi": 1,
            "emission": 2,
            "edge": 3
        }
        # set data for keys
        y_data_dict = {}
        for key in plot_dictionary.keys():
            tmp_y = y_data.copy()
            tmp_y[categories != category_d[key]] = np.nan
            y_data_dict[key] = tmp_y
        # plot data
        for key in plot_dictionary.keys():
            plot_dictionary[key].setData(
                x_data,
                y_data_dict[key]
            )

    def __getCategoriesFromBounds(
            self,
            bounds: list[list[int]],
            x_data: np.ndarray):
        return np.where(channel_mask(len(x_data), bounds, offset=1), 0, 1)

    def __plotScanNo(self, scanNumber):
        """
        It plots scan of the number, given in the argument
        WHAT IT DOES:
        -> fits the polynomial (right before plottng)
        -> puts on the graphs:
        --> merged scan
        --> zoomed merged scan + poly fit
        --> resulting spectrum
        -> also marks, which Z, Tsys and Total Flux we are at
        """
        if self.data is None: return
        if not 0 <= scanNumber < len(self.data.obs.mergedScans):
            return

        noOfChannels = len(self.data.obs.mergedScans[scanNumber].pols[0])
        channelTab = np.linspace(1, noOfChannels, noOfChannels)
        # self.scanStacker.newScanFigure.fullYScanPlot.setData(channelTab, self.data.obs.mergedScans[scanNumber].pols[self.actualBBC-1])
        # self.scanStacker.newScanFigure.zoomedYScanPlots["continuum"].setData(channelTab, self.data.obs.mergedScans[scanNumber].pols[self.actualBBC-1])
        self.plot_spectral_data(
            plot_dictionary = self.scanStacker.newScanFigure.fullYScanPlots,
            categories = self.__getCategoriesFromBounds(self.data.fitBoundsChannels, channelTab),
            x_data = channelTab,
            y_data = self.data.obs.mergedScans[scanNumber].pols[self.actualBBC-1]
        )
        self.plot_spectral_data(
            plot_dictionary = self.scanStacker.newScanFigure.zoomedYScanPlots,
            categories = self.__getCategoriesFromBounds(self.data.fitBoundsChannels, channelTab),
            x_data = channelTab,
            y_data = self.data.obs.mergedScans[scanNumber].pols[self.actualBBC-1]
        )
        # ------------

        #print(self.data.fitBoundsChannels)
        try:
            polyTabX, polyTabY, residuals = self.data.fitChebyForScan(
                self.actualBBC, self.data.fitOrder, scanNumber
            )
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.statusBar().showMessage(str(exc))
            self.scanStacker.newScanFigure.fitChebyPlot.setData([])
            self.scanStacker.newScanFigure.fitChebyPlotShadow.setData([])
            self.scanStacker.newStackedFigure.spectrumToStackPlot.setData([])
            rms = np.nan
        else:
            self.statusBar().clearMessage()
            self.scanStacker.newScanFigure.fitChebyPlot.setData(polyTabX, polyTabY)
            self.scanStacker.newScanFigure.fitChebyPlotShadow.setData(polyTabX, polyTabY)
            self.scanStacker.newStackedFigure.spectrumToStackPlot.setData(np.arange(len(residuals)), residuals)
            raw = self.data.obs.mergedScans[scanNumber].pols[self.actualBBC - 1]
            rms = self.data.calculateFitRMS(raw - polyTabY)

        self.scanStacker.setVline(self.data.mergedTimeTab[self.actualScanNumber])
        # --
        stackPlot = self.data.stack_mean()
        if not stackPlot.size:
            self.scanStacker.finishPol.setEnabled(False)
            self.scanStacker.newStackedFigure.stackPlot.setData([])
        else:
            self.scanStacker.finishPol.setEnabled(True)
            self.scanStacker.newStackedFigure.stackPlot.setData(range(len(stackPlot)), stackPlot)
        # --
        timesDot = [self.data.timeTab[2* self.actualScanNumber], self.data.timeTab[2 * self.actualScanNumber+1]]
        tsysDot = [self.data.tsysTab[self.actualBBC-1][2 * self.actualScanNumber], self.data.tsysTab[self.actualBBC-1][2 * self.actualScanNumber + 1] ]
        totalFluxDot = self.data.totalFluxTab[self.actualBBC-1][self.actualScanNumber]
        zDot = [self.data.zTab[2 * self.actualScanNumber], self.data.zTab[2 * self.actualScanNumber+1] ]
        self.scanStacker.setDots(timesDot, tsysDot, zDot, totalFluxDot )
        self.scanStacker.updateDataPlots()
        self.fit_rms = rms
        self.__updateLabel()



    def __plotTimeInfo(self):
        '''
        It plots info about Tsys vs time and total flux vs time
        It is meant to be called only once per pol
        '''
        tmptsys = []
        tmptime = []
        for i in self.data.tsysTab:
            tmptsys.extend(i)
            tmptime.extend(self.data.timeTab)

        self.scanStacker.newOtherPropsFigure.tsysPlot.setData(tmptime, tmptsys)
        self.scanStacker.newOtherPropsFigure.actualTsysPlot.setData(self.data.timeTab, self.data.tsysTab[self.actualBBC-1])

        for i in range(len(self.data.totalFluxTab[self.actualBBC-1])):
            if not self.timeInfoAlreadyPlotted:
                self.scanStacker.newOtherPropsFigure.appendToTotalFluxPool(self.data.mergedTimeTab[i], self.data.totalFluxTab[self.actualBBC-1][i])
            else:
                self.scanStacker.newOtherPropsFigure.setDataForIndex(i, self.data.mergedTimeTab[i], self.data.totalFluxTab[self.actualBBC-1][i])
        self.timeInfoAlreadyPlotted = True

    def display_caltab_prompt(self, text: str) -> None:
        '''
        Displays caltab propt if there is no caltab loaded
        '''
        if not self.calibrate:
            return
        msgBox = QtWidgets.QMessageBox()
        downloadBtn = msgBox.addButton("Download caltabs", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        cancelBtn = msgBox.addButton(QtWidgets.QMessageBox.StandardButton.Abort)
        msgBox.setText(text)
        msgBox.exec()
        if msgBox.clickedButton() == downloadBtn:
            self.download_caltabs()
        elif msgBox.clickedButton() == cancelBtn:
            return

    def display_message(self, text: str) -> None:
        msgBox = QtWidgets.QMessageBox()
        msgBox.setWindowTitle("Message")
        msgBox.setText(text)
        msgBox.exec()

    def __display_download_caltabs_propmpt(self, isSuccess: bool):
        '''
        Meant to be triggered only after the caltabs are downloaded
        Use with caution
        '''

        msgBox = QtWidgets.QMessageBox()
        if isSuccess:
            text = "Downloaded caltabs:"
            for c in self.data.caltabs:
                text += f"\n{c.label}, MJD {c.getMinEpoch()} -->  {c.getMaxEpoch()}"
        else:
            text = "Failed to download caltabs. Check internet connection or \"caltabPaths.ini\""
        msgBox.setText(text)
        msgBox.exec()
    '''
    Methods below are being used as SLOTS
    '''
    @QtCore.pyqtSlot()
    def __nextScanSlot(self):
        if self.data is None: return
        if self.actualScanNumber+1 < self.maximumScanNumber:
            self.actualScanNumber += 1
        else:
            self.actualScanNumber = 0

        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __prevScanSlot(self):
        if self.data is None: return
        if self.actualScanNumber-1 >= 0:
            self.actualScanNumber -= 1
        else:
            self.actualScanNumber = self.maximumScanNumber-1

        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __perform_auto_reduction(self) -> None:
        if not self.scanStacker.isVisible(): return
        if self.scanStacker.autoThreshold is None:
            return
        if not self.scanStacker.autoRedMode:
            return
        flag = self.doAutoReduction()
        if flag:
            self.__finishPol()
            return

    @QtCore.pyqtSlot()
    def __addToStackSlot(self) -> None:
        """
        Adds to stack of reduced spectra
        'STACK' is being averaged, what gives better and better SNR with every addition
        """
        if self.data is None: return
        if not self.scanStacker.isVisible():
            return
        try:
            self.data.addToStack(self.actualScanNumber)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.display_message(str(exc))
            return
        if self.data.checkIfAllScansProceeded():
            self.scanStacker.newOtherPropsFigure.setTotalFluxStacked(self.actualScanNumber)
            self.__plotScanNo(self.actualScanNumber)
            self.__finishPol()
        else:
            #print(f'Setting stacked {self.actualScanNumber}')
            self.scanStacker.newOtherPropsFigure.setTotalFluxStacked(self.actualScanNumber)
            self.__nextScanSlot()

    @QtCore.pyqtSlot()
    def __deleteFromStackSlot(self):
        if self.data is None: return
        self.data.deleteFromStack(self.actualScanNumber)
        self.scanStacker.newOtherPropsFigure.setTotalFluxDiscarded(self.actualScanNumber)
        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __finishPol(self):
        if self.data is None:
            return
        try:
            self.data.calculateSpectrumFromStack('LHC' if self.lhcReduction else 'RHC')
        except ValueError as exc:
            self.display_message(str(exc))
            return

        self.scanStacker.setVisible(False)
        self.polEnd.setVisible(True)
        (self.changeBbcLhc if self.lhcReduction else self.changeBbcRhc).setEnabled(False)
        self.polEnd.setPolyFitMode()
        self.polEnd.fitBoundChannels = []
        self.polEnd.removeChannelsTab = []
        self.polEnd.plotCalCoeffsTable([], [])
        self.__set_available_coefficient(None)
        self.__show_final_spectrum()
        if self.calibrate:
            self.__apply_table_calibration()

    def __set_available_coefficient(self, coefficient):
        if self.lhcReduction:
            self.data.calCoeffLHC = coefficient
        else:
            self.data.calCoeffRHC = coefficient

    def __apply_table_calibration(self):
        try:
            table, coefficient = self.data.findCalCoefficients(self.lhcReduction, use_nearest=True)
            self.data.calibrate(self.lhcReduction, coefficient)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            return
        self.__set_available_coefficient(coefficient)
        self.polEnd.plotCalCoeffsTable(*table.samples(self.lhcReduction))
        self.__show_final_spectrum()

    def __show_final_spectrum(self):
        pol = 'LHC' if self.lhcReduction else 'RHC'
        coefficient = self.data.applied_coefficients[pol]
        available = self.data.calCoeffLHC if self.lhcReduction else self.data.calCoeffRHC
        self.polEnd.plotSpectrum(self.data.velTab[self.actualBBC-1], self.data.finalFitRes)
        self.polEnd.setFluxLabel(coefficient)
        self.polEnd.plotUsedCalCoeff(self.data.obs.mjd, coefficient)
        self.polEnd.cancelCalibrations.setEnabled(coefficient is not None)
        self.polEnd.useCalibrations.setEnabled(coefficient is None and available is not None)


    @QtCore.pyqtSlot()
    def __save_scans_to_json(self):
        """
        Simply save loaded scans to txt file
        """
        if self.data is None: return
        saved_filename = self.data.save_scans_to_json()
        self.display_message(text=f"Saved scans to file:{saved_filename}")

    @QtCore.pyqtSlot()
    def __save_final_spectrum_to_json(self):
        if self.data is None: return
        saved_filename  = self.data.save_final_spectrum_to_json()
        self.display_message(text=f"Saved final spectrum to file:{saved_filename}")

    @QtCore.pyqtSlot()
    def __discardScan(self):
        if self.data is None or not self.scanStacker.isVisible():
            return
        self.data.discardFromStack(self.actualScanNumber)
        self.scanStacker.newOtherPropsFigure.setTotalFluxDiscarded(self.actualScanNumber)
        if self.data.checkIfAllScansProceeded():
            self.__plotScanNo(self.actualScanNumber)
            self.__finishPol()
        else:
            self.__nextScanSlot()

    @QtCore.pyqtSlot()
    def __setPolyFitMode(self):
        if self.data is None: return
        # self.scanStacker.polyFitMode = True
        self.scanStacker.set_mode("polyfit")
        self.mode = 'Polynomial fit'
        self.__updateLabel()
        print("-----> Polynomial fit mode is ACTIVE!")

    @QtCore.pyqtSlot()
    def __setRemoveChansMode(self):
        if self.data is None: return
        self.scanStacker.set_mode("remove")
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.mode = 'Remove channels'
        self.__updateLabel()
        print("-----> Channel removal mode is ACTIVE!")

    @QtCore.pyqtSlot()
    def __setAutoReductionMode(self):
        if self.data is None: return
        self.scanStacker.set_mode("auto")

        self.mode = 'AUTO'
        self.__updateLabel()
        print("-----> Auto reduction mode is ACTIVE!")

    @QtCore.pyqtSlot()
    def __shrtPolyWrapper(self):
        if self.data is None: return
        if self.scanStacker.isVisible():
            self.__setPolyFitMode()
        elif self.polEnd.isVisible():
            self.polEnd.setPolyFitMode()

    @QtCore.pyqtSlot()
    def __shrtRemWrapper(self):
        if self.data is None: return
        if self.scanStacker.isVisible():
            self.__setRemoveChansMode()
        elif self.polEnd.isVisible():
            self.polEnd.setRemoveChansMode()

    @QtCore.pyqtSlot()
    def __shrtAutoWrapper(self):
        if self.data is None: return
        if self.scanStacker.isVisible():
            self.__setAutoReductionMode()
        elif self.polEnd.isVisible():
            self.polEnd.setZoomMode()

    @QtCore.pyqtSlot()
    def __fitAndPlot(self):
        if self.data is None:
            return
        selection = self.scanStacker.fitBoundsChannels
        bounds = self.__scan_channel_ranges(selection) if selection else self.data.fitBoundsChannels
        if not bounds:
            self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
            self.scanStacker.setFitDone()
            return
        try:
            self.data.fitChebyForScan(self.actualBBC, self.data.fitOrder, self.actualScanNumber, bounds)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.display_message(str(exc))
            return
        self.data.fitBoundsChannels = bounds
        self.scanStacker.setBoundChannels(bounds)
        self.scanStacker.setFitDone()
        self.__plotScanNo(self.actualScanNumber)

    def __scan_channel_ranges(self, selection):
        scan = self.data.obs.mergedScans[self.actualScanNumber]
        size = len(scan.pols[self.actualBBC - 1])
        return self.scanStacker.selectedChannelRanges(selection, size)

    @QtCore.pyqtSlot()
    def __removeAndPlot(self):
        if self.data is None:
            return
        try:
            bounds = self.__scan_channel_ranges(self.scanStacker.removeChannelsTab)
            self.data.remove_channels(self.actualBBC, self.actualScanNumber, bounds)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.scanStacker.setRemoveDone()
        self.__show_scan_decisions()
        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __cancelRemoval(self):
        if self.data is None: return
        self.data.cancel_removal(self.actualBBC, self.actualScanNumber)
        self.scanStacker.setRemoveDone()
        self.__show_scan_decisions()
        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __fitToFinalSpectum(self):
        if self.data is None:
            return
        try:
            ranges = None
            if self.polEnd.fitBoundChannels:
                bounds = self.data.convertVelsToChannels(self.actualBBC - 1, self.polEnd.fitBoundChannels)
                if not bounds:
                    self.polEnd.fitBoundChannels = []
                    self.polEnd.setFitDone()
                    return
                ranges = [(first, last + 1) for first, last in bounds]
            self.data.fitChebyToFinalSpec(self.actualBBC, ranges)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.display_message(str(exc))
            return
        if ranges is not None:
            self.data.finalFitBoundChannels = ranges
        self.polEnd.setFitDone()
        self.polEnd.plotSpectrum(self.data.velTab[self.actualBBC-1], self.data.finalFitRes)

    @QtCore.pyqtSlot()
    def __removeOnFinalSpectrum(self):
        if self.data is None:
            return
        try:
            bounds = self.data.convertVelsToChannels(self.actualBBC - 1, self.polEnd.removeChannelsTab)
            self.data.removeChansOnFinalSpectrum(bounds)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.polEnd.setRemoveDone()
        self.polEnd.plotSpectrumWOAutoRange(self.data.velTab[self.actualBBC-1], self.data.finalFitRes)

    @QtCore.pyqtSlot()
    def __cancelChangesOnFinalSpectrum(self):
        if self.data is None: return
        self.data.cancelChangesFinal()
        self.polEnd.setRemoveDone()
        self.polEnd.plotSpectrum(self.data.velTab[self.actualBBC-1], self.data.finalFitRes)

    @QtCore.pyqtSlot()
    def __goToNextPol(self):
        if self.data is None: return
        if not self.polEnd.isVisible():
            return
        try:
            self.data.clearStack(pol='LHC' if self.lhcReduction else 'RHC')
        except ValueError as exc:
            self.display_message(str(exc))
            return
        if self.lhcReduction:
            self.scanStacker.finishPol.setText("  Finish RHC")
            self.polEnd.goToNextPol.setText("  Finish reduction")
            self.lhcReduction = False
            self.scanStacker.autoThreshold = None
        else:
            self.__finishDataReduction()
            self.scanStacker.autoThreshold = None
            return

        self.scanStacker.perform_automated_reduction.setEnabled(False)
        self.bbcindex += 1
        self.actualBBC = self.BBCs[self.bbcindex]
        self.data.setActualBBC(self.actualBBC)
        self.actualScanNumber = 0
        # --- UI ---
        self.polEnd.setVisible(False)
        self.scanStacker.removeLines()
        self.polEnd.removeLines()
        # self.layout.removeWidget(self.polEnd)
        # self.layout.addWidget(self.scanStacker)
        self.__plotTimeInfo()
        self.__plotScanNo(self.actualScanNumber)
        self.scanStacker.setVisible(True)
        # ---------
        self.scanStacker.newOtherPropsFigure.setTotalFluxDefaultBrush()

    @QtCore.pyqtSlot()
    def __finishDataReduction(self):
        if self.data is None: return
        # save fits file
        print("-----------------------------------------")
        self.data.saveReducedDataToFits()
        print("-----> Done!")
        print("-----------------------------------------")
        # disappear
        self.polEnd.setVisible(False)
        # self.layout.removeWidget(self.polEnd)
        # plot
        I,V, LHC, RHC = self.data.getFinalPols()
        lhc_bbc, rhc_bbc = self.data.bbcs_used
        lhc_grid = self.data.velTab[lhc_bbc - 1]
        rhc_grid = self.data.velTab[rhc_bbc - 1]
        self.finishW.plotPols(lhc_grid, rhc_grid, I, V, LHC, RHC)
        differences = self.data.final_grid_differences()
        self.finishW.gridWarning.setVisible(differences is not None)
        if differences is not None:
            dv, df = differences
            message = (
                f"LHC BBC {lhc_bbc} and RHC BBC {rhc_bbc} have different spectral grids. "
                "Stokes I and V use the LHC reference axis and are calculated channel by "
                "channel without spectral alignment. Combined products may be affected."
            )
            if np.isfinite(dv):
                message += f" Maximum velocity difference: {dv:.6g} km/s."
                steps = np.abs(np.diff(lhc_grid))
                if steps.size and np.isfinite(steps).all() and (steps > 0).all():
                    message += f" This is {dv / np.median(steps):.6g} median LHC channel spacings."
            if np.isfinite(df):
                message += f" Maximum frequency difference: {df:.6g} MHz."
            self.finishW.gridWarning.setText(message)
        # appear
        # self.layout.addWidget(self.finishW)
        # -- calibration handling --
        if self.data.applied_coefficients['LHC'] is not None:
            self.finishW.setYlabel("Flux density (Jy)")
        else:
            self.finishW.setYlabel("Antenna temperature (K)")
        self.finishW.setVisible(True)

    @QtCore.pyqtSlot()
    def __closeApp(self):
        if self.finishW.isVisible():
            print("-----> This is the end. Bye!")
            print("-----------------------------------------")
            sys.exit()

    @QtCore.pyqtSlot()
    def __close_app_from_menu(self):
        sys.exit()

    @QtCore.pyqtSlot()
    def __returnToScanEdit(self):
        if self.data is None: return
        #UI
        self.polEnd.setVisible(False)
        (self.changeBbcLhc if self.lhcReduction else self.changeBbcRhc).setEnabled(True)
        self.scanStacker.setVisible(True)

    @QtCore.pyqtSlot()
    def __cancelFitOrderChange(self):
        self.orderChanger.setVisible(False)

    @QtCore.pyqtSlot()
    def __changeFitOrder(self):
        if self.data is None: return
        self.data.setFitOrder(self.orderChanger.getValue())
        self.orderChanger.setVisible(False)
        self.__plotScanNo(self.actualScanNumber)

    @QtCore.pyqtSlot()
    def __showFitOrderWidget(self):
        if self.data is None: return
        self.orderChanger.setText(self.data.fitOrder)
        self.orderChanger.setVisible(True)

    @QtCore.pyqtSlot()
    def __bbcLhcHandler(self, index):
        if self.data is None: return
        for i in range(len(self.changeBBCLHCActions)):
            if i != index:
                self.changeBBCLHCActions[i].setChecked(False)
        self.changeBBCLHCActions[index].setChecked(True)
        self.BBCs[0] = index+1

        if self.lhcReduction:
            self.actualBBC = self.BBCs[0]
            self.data.setActualBBC(self.actualBBC)
            self.scanStacker.autoThreshold = None
            self.scanStacker.newOtherPropsFigure.setTotalFluxDefaultBrush()
            self.scanStacker.perform_automated_reduction.setEnabled(False)
            self.data.clearStackedData()
            self.actualScanNumber = 0
            self.__plotScanNo(self.actualScanNumber)
            self.__plotTimeInfo()
        print(f'-----> BBC for LHC set to {index+1}')

    @QtCore.pyqtSlot()
    def __bbcRhcHandler(self, index):
        if self.data is None: return
        for i in range(len(self.changeBBCRHCActions)):
            if i != index:
                self.changeBBCRHCActions[i].setChecked(False)
        self.changeBBCRHCActions[index].setChecked(True)
        self.BBCs[1] = index+1

        if not self.lhcReduction:
            self.actualBBC = self.BBCs[1]
            self.data.setActualBBC(self.actualBBC)
            self.scanStacker.autoThreshold = None
            self.scanStacker.newOtherPropsFigure.setTotalFluxDefaultBrush()
            self.scanStacker.perform_automated_reduction.setEnabled(False)
            self.data.clearStackedData()
            self.actualScanNumber = 0
            self.__plotScanNo(self.actualScanNumber)
            self.__plotTimeInfo()
        print(f'-----> BBC for RHC set to {index+1}')

    @QtCore.pyqtSlot()
    def __uncalibrateData(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        self.data.uncalibrate(self.lhcReduction)
        self.__show_final_spectrum()

    @QtCore.pyqtSlot()
    def __calibrateData(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        try:
            self.data.calibrate(self.lhcReduction)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.__show_final_spectrum()

    @QtCore.pyqtSlot()
    def __showManualCalCoeffWidget(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        coefficient = self.data.calCoeffLHC if self.lhcReduction else self.data.calCoeffRHC
        self.calCoeffChanger.setText(coefficient if coefficient is not None else 1.)
        self.calCoeffChanger.setVisible(True)

    @QtCore.pyqtSlot()
    def __setCalCoeffManually(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        coefficient = self.calCoeffChanger.getValue()
        try:
            self.data.calibrate(self.lhcReduction, coefficient)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.__set_available_coefficient(coefficient)
        self.__show_final_spectrum()
        self.calCoeffChanger.setVisible(False)

    # Keyboard shortcuts

    @QtCore.pyqtSlot()
    def __updatePlotAfterFitOrderChange(self):
        if self.data is None: return
        if self.scanStacker.isVisible():
            self.__fitAndPlot()
        elif self.polEnd.isVisible():
            self.__fitToFinalSpectum()

    @QtCore.pyqtSlot()
    def __setAutoRangeOnPolEndPlot(self):
        '''
        Sets auto range on polEndPlot
        '''
        if self.polEnd.isVisible():
            self.polEnd.setDefaultRange()
    @QtCore.pyqtSlot()
    def __setFirstOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(1)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setsecondOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(2)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setThirdOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(3)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setFourthOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(4)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setFifthOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(5)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setSixthOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(6)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setSeventhOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(7)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setEightOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(8)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setNinthOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(9)
        self.__updatePlotAfterFitOrderChange()
    @QtCore.pyqtSlot()
    def __setTenthOrderPoly(self):
        if self.data is None: return
        self.data.setFitOrder(10)
        self.__updatePlotAfterFitOrderChange()


    @QtCore.pyqtSlot()
    def doAutoReduction(self):
        if self.data is None or self.scanStacker.autoThreshold is None:
            return False
        try:
            accepted = self.data.auto_select(self.scanStacker.autoThreshold)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.display_message(str(exc))
            return False
        self.__show_scan_decisions()
        self.__plotScanNo(self.actualScanNumber)
        if not accepted:
            self.display_message("No scan passed the automatic selection threshold.")
        return accepted

    def __show_scan_decisions(self):
        figure = self.scanStacker.newOtherPropsFigure
        figure.setTotalFluxDefaultBrush()
        for index, status in enumerate(self.data.scans_proceed):
            if status == 'ADDED':
                figure.setTotalFluxStacked(index)
            elif status == 'DISCARDED':
                figure.setTotalFluxDiscarded(index)


    @QtCore.pyqtSlot()
    def download_caltabs(self):
        """
        Downloads caltabs
        """
        if self.data is None: return
        success = self.data.download_caltabs()
        self.__display_download_caltabs_propmpt(success)
        if success and self.calibrate and self.polEnd.isVisible():
            self.__apply_table_calibration()

    def __updateLabel(self):
        if self.data is not None:
            rms = self.fit_rms
            snr = self.data.calculateSNR()
            tsys1 = self.data.obs.scans[2*self.actualScanNumber].tsys
            tsys2 = self.data.obs.scans[2*self.actualScanNumber + 1].tsys
            tsys = ((tsys1 + tsys2) / 2.0) / 1000.0
            # tmp
            #rms = 0.15
            #snr = 3.5
            self.scanStacker.setLabel(self.mode, self.data.fitOrder, round(rms,3), self.actualScanNumber+1, len(self.data.obs.mergedScans), round(snr,3), tsys, self.actualBBC)

    @QtCore.pyqtSlot()
    def toggle_on_off(self):
        self.is_on_off = self.is_on_off_action.isChecked()
        self.__reload_data()

    @QtCore.pyqtSlot()
    def __show_advanced_information_widget(self):
        self.advanced_properties_view.setVisible(True)

    @QtCore.pyqtSlot()
    def __show_about_widget(self):
        self.about_view.setVisible(True)

    @QtCore.pyqtSlot()
    def __show_shortcuts_widget(self):
        self.shortcuts_view.setVisible(True)

    def __set_advanced_label(self):
        if self.data is None: return
        scans_sorted = sorted(self.data.obs.scans, key=lambda s: s.mjd, reverse=False)
        time_begin = scans_sorted[0].isotime
        time_end = scans_sorted[-1].isotime
        label = ""
        label += f"Source: {self.data.obs.scans[0].sourcename}\n"
        label += f"UTC Start: {time_begin}\n"
        label += f"UTC End: {time_end}\n"
        label += f"No. of scans: {len(scans_sorted)}\n"
        label += f"Rest frequencies: \n"
        for bbc_index, bbc_restf in enumerate(self.data.obs.scans[0].rest):
            label += f"   BBC{bbc_index+1}: {bbc_restf} MHz\n"
        label += f"Coordinates: \n"
        label += f"    RA: {self.data.obs.scans[0].rah:02.0f}h{self.data.obs.scans[0].ram:02.0f}m{self.data.obs.scans[0].ras:02.0f}s\n"
        label += f"    DEC: {self.data.obs.scans[0].decd:02.0f}d{self.data.obs.scans[0].decm:02.0f}m{self.data.obs.scans[0].decs:02.0f}s\n"

        scans_sorted_z = sorted(self.data.obs.scans, key=lambda s: s.EL, reverse=False)
        el_min = scans_sorted_z[0].EL
        el_max = scans_sorted_z[-1].EL
        label += f"Elevation angle: {el_min:.2f} : {el_max:.2f} deg\n"

        scans_sorted_az = sorted(self.data.obs.scans, key=lambda s: s.AZ, reverse=False)
        az_min = scans_sorted_az[0].AZ
        az_max = scans_sorted_az[-1].AZ
        label += f"Azimuth angle: {az_min:.2f} : {az_max:.2f} deg\n"
        self.advanced_properties_view.set_text(label)
