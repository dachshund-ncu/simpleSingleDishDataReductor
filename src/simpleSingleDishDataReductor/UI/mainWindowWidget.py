"""
Class, that holds the Main Window of the program
Author: Michał Durjasz
Date: 8.03.2022
"""
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMenuBar

from simpleSingleDishDataReductor.UI.ui_elements import custom_menu

from .about import AboutDialog
from .appearance import APP_NAME, apply_theme, university_branding
from .moreEfficentFigureTemplate import templateFigurePG
from .calibrationUpdate import CalibrationUpdate
from .preferences import BbcPreferences, THEMES
from .scanStackingWidget import scanStackingWidget
from .polEndWidget import polEndWidget
from .finishWidget import finishWidgetP
from .fitOrderChangeWidget import changeOrder
from .manualCalCoeffSetter import changeCalCoeffWindow
from .ui_elements.custom_menu import CustomMenu
from .extended_inormation_widget import ObservationPropertiesDialog
from .help_dialog import HelpDialog
import numpy as np
import logging
from tarfile import TarError

from astropy.io.fits import VerifyError
import functools as fctls
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.numerics import channel_mask
from .icons import bind_icon, refresh_icon


logger = logging.getLogger(__name__)

class mainWindowWidget(QtWidgets.QMainWindow):
    # -- init --
    def __init__(
            self,
            software_path: str | None = None,
            target_filename: str | None = None,
            is_on_off: bool = False,
            calibrate: bool = True, *, preferences=None):
        super().__init__()
        self.setVisible(False)

        # -- initialize window name --
        self.setWindowTitle(APP_NAME)

        # -- initialize default parameters --
        self.__initialize_data_reduction_parameters()

        # -- parameters --
        self.software_path = software_path
        self.target_filename = None
        self._default_on_off = is_on_off
        self.calibrate = calibrate
        self.data = None
        self.preferences = BbcPreferences() if preferences is None else preferences
        self._selected_bbcs = self.preferences.load()
        self.theme = self.preferences.load_theme()
        apply_theme(self.theme)
        self._calibration_worker = None
        self._calibration_session = None
        self._close_after_refresh = False

        # -- initialize ui elements
        self.__declareAndPlaceButtons()
        self.__declareMenu()
        self.__declareAndPlaceCustomWidgets()
        self.__connectButtonsToSlots()
        self.download_caltabs_a.setEnabled(self.calibrate)


        bind_icon(self, "satellite-dish-solid", window=True)
        available = self.screen().availableGeometry()
        self.resize(min(1366, available.width()), min(780, available.height() - 48))
        self.setVisible(True)
        if target_filename is not None:
            self.__open_observation(target_filename, is_on_off)

    def closeEvent(self, event):
        if self._calibration_worker is not None:
            self._close_after_refresh = True
            self.statusBar().showMessage("Closing when the calibration update finishes…")
            event.ignore()
            return
        QtWidgets.QApplication.instance().quit()
        event.accept()

    @property
    def is_on_off(self) -> bool:
        return self._default_on_off if self.data is None else self.data.isOnOff

    @property
    def actualBBC(self) -> int:
        return self.data.actualBBC

    @property
    def BBCs(self) -> list[int]:
        return list(self.data.selection.bbcs)

    @property
    def lhcReduction(self) -> bool:
        return self.data.selection.polarization == "LHC"

    def __open_observation(self, filename: str, on_off: bool) -> bool:
        try:
            data = dataContainter(
                software_path=self.software_path,
                target_filename=filename,
                onOff=on_off,
                load_calibration=self.calibrate,
                bbcs=self._selected_bbcs,
            )
        except (OSError, EOFError, TarError, ValueError, LookupError, ImportError, AttributeError, TypeError) as exc:
            logger.exception("Could not load observation %s", filename)
            self.display_message(f"Could not load {filename}: {exc}")
            return False

        self.data = data
        self.target_filename = filename
        self.__initialize_data_reduction_parameters()
        scan = data.obs.scans[0]
        self.setWindowTitle(f"{scan.sourcename} {scan.isotime}")
        self.__display_initial_informations()
        return True

    def __initialize_data_reduction_parameters(self):
        self.actualScanNumber = 0
        self.timeInfoAlreadyPlotted = False
        self._manual_summary = set()
        self.mode: str | None = None

    def __display_initial_informations(self):
        if self.data is not None:
            self.__reset_ui()
            self.__plotTimeInfo()
            self.__plotScanNo(self.actualScanNumber)
            self.__setPolyFitMode()
            self.__add_bbc_menus()
            self.__connect_bbc_menus()
            self.__setCheckedBBCActions()
            self.advanced_properties_view.set_scans(self.data.obs.scans)
            self.__check_calibration_coverage()

    def __check_calibration_coverage(self):
        if not self.calibrate or self.data is None:
            return
        if not self.data.caltabs:
            self.display_caltab_prompt("Automatic calibration is unavailable for both polarizations. Would you like to download calibration tables?")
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
        self.__open_observation(absolute_path, self.is_on_off)

    @QtCore.pyqtSlot()
    def __reload_data(self) -> None:
        if self.target_filename is not None:
            self.__open_observation(self.target_filename, self.is_on_off)

    def __reset_ui(self) -> None:
        self.__delete_bbc_menus()
        self.scanStacker.finishPol.setText("Finish LHC")
        self.polEnd.goToNextPol.setText("Finish polarization")
        self.scanStacker.reset_plots()
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.scanStacker.perform_automated_reduction.setEnabled(False)
        self.scanStacker.autoThreshold = None
        self.__show_scan_stacker()


    def __show_scan_stacker(self):
        self.startup_view.hide()
        self.polEnd.setVisible(False)
        self.finishW.setVisible(False)
        self.scanStacker.setVisible(True)
        self.changeBbcLhc.setEnabled(self.lhcReduction or self.data.bbcs_used[0] is None)
        self.changeBbcRhc.setEnabled(True)
        self.scanStacker.backToLhc.setVisible(not self.lhcReduction)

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
        self.fit_order_shortcuts = [
            QtGui.QShortcut(QtGui.QKeySequence(key), self) for key in "123456789t"
        ]
        self.firstOrderFit = self.fit_order_shortcuts[0]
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
        The archive opener is visible until an observation loads.
        """
        self.startup_view = QtWidgets.QWidget()
        startup_layout = QtWidgets.QVBoxLayout(self.startup_view)
        startup_layout.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        title = QtWidgets.QLabel(APP_NAME)
        title.setObjectName("startupTitle")
        title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        open_archive = QtWidgets.QPushButton("Open observation archive…")
        open_archive.setProperty("role", "primary")
        open_archive.clicked.connect(self.__load_file_from_gui)
        startup_layout.addWidget(title)
        startup_layout.addWidget(open_archive, alignment=QtCore.Qt.AlignmentFlag.AlignHCenter)
        self.layout.addWidget(self.startup_view, 0, 1, 2, 1)
        self.scanStacker = scanStackingWidget()
        self.scanStacker.hide()
        self.polEnd = polEndWidget()
        self.finishW = finishWidgetP()
        self.orderChanger = changeOrder(self)
        self.calCoeffChanger = changeCalCoeffWindow(self)
        self.layout.addWidget(self.scanStacker, 0, 1, 2, 1)
        self.layout.addWidget(self.polEnd, 0, 1, 2, 1)
        self.layout.addWidget(self.finishW, 0, 1, 2, 1)
        self.advanced_properties_view = ObservationPropertiesDialog(self)
        self.about_view = AboutDialog(self)
        self.help_view = HelpDialog(self)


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
        self.show_advanced_informations_a = QtGui.QAction("Observation properties", self)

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
        self.reduction_help_action = QtGui.QAction("Reduction help", self)
        self.help_menu.addAction(self.about_menu_a)
        self.help_menu.addAction(self.reduction_help_action)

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
        appearance_menu = menubar.addMenu("Appearance")
        self.theme_actions = QtGui.QActionGroup(self)
        for theme in THEMES:
            action = appearance_menu.addAction(theme.capitalize())
            action.setCheckable(True)
            action.setChecked(theme == self.theme)
            self.theme_actions.addAction(action)
            action.triggered.connect(fctls.partial(self.__select_theme, theme))
        menubar.addMenu(self.help_menu)
        menubar.setCornerWidget(university_branding(menubar))

    def __select_theme(self, theme):
        if theme == self.theme:
            return
        apply_theme(theme)
        self.theme = theme
        for figure in self.findChildren(templateFigurePG):
            figure.set_theme(theme)
        refresh_icon(self, theme)
        for child in self.findChildren(QtWidgets.QWidget):
            refresh_icon(child, theme)
        for action in self.findChildren(QtGui.QAction):
            refresh_icon(action, theme)
        if not self.preferences.save_theme(theme):
            self.statusBar().showMessage("Could not save appearance preference.")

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
        self.scanStacker.backToLhc.clicked.connect(self.__return_to_lhc)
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
        self.reduction_help_action.triggered.connect(self.__show_help_dialog)

        # -- pol end widget --
        self.polEnd.backToPol.clicked.connect(self.__returnToScanEdit)
        self.polEnd.backToLhc.clicked.connect(self.__return_to_lhc)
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
        for order, shortcut in enumerate(self.fit_order_shortcuts, start=1):
            shortcut.activated.connect(fctls.partial(self.__set_fit_order, order))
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
        series = self.__scan_plot_series(plot_dictionary, categories, y_data)
        self.__draw_scan_series(plot_dictionary, x_data, series)

    @staticmethod
    def __scan_plot_series(keys, categories, spectrum):
        category_index = {"continuum": 0, "rfi": 1, "emission": 2, "edge": 3}
        return {
            key: np.where(categories == category_index[key], spectrum, np.nan)
            for key in keys
        }

    @staticmethod
    def __draw_scan_series(plots, channels, series):
        for key, plot in plots.items():
            plot.setData(channels, series[key])

    def __getCategoriesFromBounds(
            self,
            bounds: list[list[int]],
            x_data: np.ndarray):
        return np.where(channel_mask(len(x_data), bounds, offset=1), 0, 1)

    def __plotScanNo(self, scanNumber, fit=None):
        """Refresh the current scan, fit preview and stack diagnostics."""
        if self.data is None or not 0 <= scanNumber < len(self.data.obs.mergedScans):
            return

        raw = self.data.obs.mergedScans[scanNumber].pols[self.actualBBC - 1]
        channels = np.arange(1, raw.size + 1, dtype=float)
        categories = self.__getCategoriesFromBounds(self.data.fitBoundsChannels, channels)
        figure = self.scanStacker.newScanFigure
        plot_groups = (figure.fullYScanPlots, figure.zoomedYScanPlots)
        keys = figure.fullYScanPlots.keys() | figure.zoomedYScanPlots.keys()
        series = self.__scan_plot_series(keys, categories, raw)
        for plots in plot_groups:
            self.__draw_scan_series(plots, channels, series)

        try:
            if fit is None:
                fit = self.data.fitChebyForScan(self.actualBBC, self.data.fitOrder, scanNumber)
            polyTabX, polyTabY, residuals = fit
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
            rms = self.data.calculateFitRMS(raw - polyTabY)

        self.scanStacker.setVline(self.data.mergedTimeTab[scanNumber])
        # --
        stackPlot = self.data.stack_mean()
        if not stackPlot.size:
            self.scanStacker.finishPol.setEnabled(False)
            self.scanStacker.newStackedFigure.stackPlot.setData([])
        else:
            self.scanStacker.finishPol.setEnabled(True)
            self.scanStacker.newStackedFigure.stackPlot.setData(range(len(stackPlot)), stackPlot)
        # --
        pair = slice(2 * scanNumber, 2 * scanNumber + 2)
        bbc_index = self.actualBBC - 1
        self.scanStacker.setDots(
            self.data.timeTab[pair],
            self.data.tsysTab[bbc_index, pair],
            self.data.zTab[pair],
            self.data.totalFluxTab[bbc_index, scanNumber],
        )
        self.scanStacker.updateDataPlots()
        self.fit_rms = rms
        self.__updateLabel(self.data.calculateSNR(stackPlot))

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
        msgBox = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning,
                                       "Calibration coverage", text, parent=self)
        downloadBtn = msgBox.addButton("Download caltabs", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        cancelBtn = msgBox.addButton(QtWidgets.QMessageBox.StandardButton.Abort)
        msgBox.exec()
        if msgBox.clickedButton() == downloadBtn:
            self.download_caltabs()
        elif msgBox.clickedButton() == cancelBtn:
            return

    def display_message(self, text: str) -> None:
        msgBox = QtWidgets.QMessageBox(self)
        msgBox.setWindowTitle("Message")
        msgBox.setText(text)
        msgBox.exec()

    '''
    Methods below are being used as SLOTS
    '''
    @QtCore.pyqtSlot()
    def __nextScanSlot(self):
        if self.data is None: return
        self.__navigate_scan(1)

    @QtCore.pyqtSlot()
    def __prevScanSlot(self):
        self.__navigate_scan(-1)

    def __navigate_scan(self, step: int) -> None:
        if self.data is None:
            return
        self.actualScanNumber = (self.actualScanNumber + step) % len(self.data.obs.mergedScans)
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
        self.scanStacker.newOtherPropsFigure.setTotalFluxStacked(self.actualScanNumber)
        self.__after_scan_decision()

    def __after_scan_decision(self):
        if (self.data.selection.polarization not in self._manual_summary
                and self.data.scansInStack and self.data.checkIfAllScansProceeded()):
            self.__plotScanNo(self.actualScanNumber)
            self.__finishPol()
        else:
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
            self.data.calculateSpectrumFromStack(self.data.selection.polarization)
        except ValueError as exc:
            self.display_message(str(exc))
            return

        self.scanStacker.setVisible(False)
        self.polEnd.setVisible(True)
        self.polEnd.backToLhc.setVisible(not self.lhcReduction)
        (self.changeBbcLhc if self.lhcReduction else self.changeBbcRhc).setEnabled(False)
        self.polEnd.setPolyFitMode()
        self.polEnd.fitBoundChannels = []
        self.polEnd.removeChannelsTab = []
        self.polEnd.plotCalCoeffsTable([], [])
        self.data.available_calibration.pop(self.data.selection.polarization, None)
        self.__set_available_coefficient(None)
        self.__show_final_spectrum()
        if self.calibrate:
            self.__apply_table_calibration()

    def __set_available_coefficient(self, coefficient):
        if self.lhcReduction:
            self.data.calCoeffLHC = coefficient
        else:
            self.data.calCoeffRHC = coefficient

    def __prepare_table_calibration(self):
        try:
            table, source = self.data.prepare_table_calibration(self.lhcReduction, use_nearest=True)
        except ValueError as exc:
            self.polEnd.plotCalCoeffsTable([], [])
            self.statusBar().showMessage(str(exc))
            return False
        self.polEnd.plotCalCoeffsTable(*table.samples(self.lhcReduction))
        if source.method == "ENDPOINT":
            epochs, _ = table.samples(self.lhcReduction)
            pol = self.data.selection.polarization
            coefficient, _ = self.data.available_calibration[pol]
            self.statusBar().showMessage(
                f"{pol} coverage MJD {epochs[0]:g}–{epochs[-1]:g}. "
                f"Nearest available factor {coefficient:g} Jy/K at MJD {source.epochs[0]:g}."
            )
        return True

    def __apply_table_calibration(self):
        if self.__prepare_table_calibration():
            try:
                self.data.calibrate(self.lhcReduction)
            except ValueError as exc:
                self.statusBar().showMessage(str(exc))
        self.__show_final_spectrum()

    def __show_final_spectrum(self):
        pol = 'LHC' if self.lhcReduction else 'RHC'
        coefficient = self.data.applied_coefficients[pol]
        available = self.data.calCoeffLHC if self.lhcReduction else self.data.calCoeffRHC
        self.polEnd.plotSpectrum(self.data.velTab[self.actualBBC-1], self.data.finalFitRes)
        self.polEnd.context_label.setText(f"{pol} · BBC {self.actualBBC}")
        self.polEnd.setFluxLabel(coefficient)
        source = self.data.applied_provenance[pol]
        epoch = source.epochs[0] if source and source.method == "ENDPOINT" else self.data.obs.mjd
        self.polEnd.plotUsedCalCoeff(epoch, coefficient)
        self.polEnd.cancelCalibrations.setEnabled(coefficient is not None)
        self.polEnd.useCalibrations.setEnabled(available is not None and (coefficient != available or (
            pol in self.data.available_calibration and source != self.data.available_calibration[pol][1]
        )))


    @QtCore.pyqtSlot()
    def __save_scans_to_json(self):
        if self.data is not None:
            self.__export_json(self.data.export_scans)

    @QtCore.pyqtSlot()
    def __save_final_spectrum_to_json(self):
        if self.data is not None:
            self.__export_json(self.data.export_final_spectrum)

    def __export_json(self, export):
        try:
            filename = export()
        except (OSError, ValueError, TypeError) as exc:
            logger.exception("Could not export JSON")
            self.display_message(f"Could not export JSON: {exc}")
        else:
            self.display_message(f"Saved to {filename}")

    @QtCore.pyqtSlot()
    def __discardScan(self):
        if self.data is None or not self.scanStacker.isVisible():
            return
        self.data.discardFromStack(self.actualScanNumber)
        self.scanStacker.newOtherPropsFigure.setTotalFluxDiscarded(self.actualScanNumber)
        self.__after_scan_decision()

    @QtCore.pyqtSlot()
    def __setPolyFitMode(self):
        if self.data is None: return
        # self.scanStacker.polyFitMode = True
        self.scanStacker.set_mode("polyfit")
        self.mode = 'Polynomial fit'
        self.__updateLabel()

    @QtCore.pyqtSlot()
    def __setRemoveChansMode(self):
        if self.data is None: return
        self.scanStacker.set_mode("remove")
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.mode = 'Remove channels'
        self.__updateLabel()

    @QtCore.pyqtSlot()
    def __setAutoReductionMode(self):
        if self.data is None: return
        self.scanStacker.set_mode("auto")

        self.mode = 'AUTO'
        self.__updateLabel()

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
            fit = self.data.fitChebyForScan(self.actualBBC, self.data.fitOrder, self.actualScanNumber, bounds)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.display_message(str(exc))
            return
        self.data.fitBoundsChannels = bounds
        self.scanStacker.setBoundChannels(bounds)
        self.scanStacker.setFitDone()
        self.__plotScanNo(self.actualScanNumber, fit)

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
            self.data.clearStack(pol=self.data.selection.polarization, export=not self.lhcReduction)
        except (OSError, VerifyError, TypeError) as exc:
            logger.exception("Could not export FITS")
            self.display_message(f"Could not export FITS: {exc}")
            return
        except ValueError as exc:
            self.display_message(str(exc))
            return
        if self.lhcReduction:
            self.__open_scan_polarization("RHC")
        else:
            self.scanStacker.autoThreshold = None
            self.__finishDataReduction()

    def __open_scan_polarization(self, polarization):
        self.data.select_polarization(polarization)
        self.actualScanNumber = 0
        self.scanStacker.finishPol.setText(f"Finish {polarization}")
        self.polEnd.goToNextPol.setText(
            "Finish polarization" if self.lhcReduction else "Finish reduction"
        )
        self.calCoeffChanger.hide()
        self.polEnd.removeLines()
        self.scanStacker.autoThreshold = None
        self.scanStacker.perform_automated_reduction.setEnabled(False)
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.scanStacker.setFitDone()
        self.scanStacker.setRemoveDone()
        self.scanStacker.resetRemoveChans()
        self.__show_scan_stacker()
        self.__setPolyFitMode()
        self.__plotTimeInfo()
        self.__plotScanNo(self.actualScanNumber)
        self.__show_scan_decisions()

    @QtCore.pyqtSlot()
    def __return_to_lhc(self):
        if self.data is None or self.lhcReduction:
            return
        if not (self.scanStacker.isVisible() or self.polEnd.isVisible()):
            return
        if self.polEnd.isVisible() or any(status != "NOT_PROCEEDED" for status in self.data.scans_proceed):
            answer = QtWidgets.QMessageBox.question(
                self, "Return to LHC",
                "Returning to LHC will clear the current RHC scan decisions and any edits "
                "to the final RHC spectrum. The saved LHC result remains available until "
                "you finish its new reduction. Return to LHC?",
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No,
            )
            if answer != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        self._manual_summary.add("LHC")
        self.__open_scan_polarization("LHC")

    @QtCore.pyqtSlot()
    def __finishDataReduction(self):
        if self.data is None: return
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
            self.close()

    @QtCore.pyqtSlot()
    def __close_app_from_menu(self):
        self.close()

    @QtCore.pyqtSlot()
    def __returnToScanEdit(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        self._manual_summary.add(self.data.selection.polarization)
        self.calCoeffChanger.hide()
        self.__show_scan_stacker()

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

    def __bbcLhcHandler(self, index):
        self.__select_bbc("LHC", index, self.changeBBCLHCActions)

    def __bbcRhcHandler(self, index):
        self.__select_bbc("RHC", index, self.changeBBCRHCActions)

    def __select_bbc(self, polarization, index, actions):
        if self.data is None:
            return
        self.data.select_bbc(polarization, index + 1)
        self._selected_bbcs = self.data.selection.bbcs
        if not self.preferences.save(polarization, index + 1):
            self.statusBar().showMessage("Could not save BBC preferences.")
        for position, action in enumerate(actions):
            action.setChecked(position == index)
        if polarization == self.data.selection.polarization:
            self.scanStacker.autoThreshold = None
            self.scanStacker.newOtherPropsFigure.setTotalFluxDefaultBrush()
            self.scanStacker.perform_automated_reduction.setEnabled(False)
            self.actualScanNumber = 0
            self.__plotScanNo(self.actualScanNumber)
            self.__plotTimeInfo()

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
        self.data.available_calibration.pop(self.data.selection.polarization, None)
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
    def __set_fit_order(self, order: int) -> None:
        if self.data is not None:
            self.data.setFitOrder(order)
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
        if not self.calibrate or self.data is None or self._calibration_worker is not None:
            return
        self._calibration_session = self.data
        worker = CalibrationUpdate(self.data._calibration_service(), self)
        self._calibration_worker = worker
        worker.completed.connect(self.__calibration_updated)
        worker.finished.connect(self.__calibration_update_finished)
        self.download_caltabs_a.setEnabled(False)
        self.statusBar().showMessage("Updating calibration tables…")
        worker.start()

    @QtCore.pyqtSlot(object, str)
    def __calibration_updated(self, tables, error):
        if self._close_after_refresh:
            return
        if tables is None:
            availability = ("Existing calibration tables remain available."
                            if self.data.caltabs else "Automatic calibration is unavailable.")
            self.statusBar().showMessage(f"Calibration update failed. {error} {availability}")
            return
        if self.data is not self._calibration_session:
            self.statusBar().showMessage("Calibration cache updated for future observations.")
            return
        self.data.replace_calibration_tables(tables)
        self.statusBar().showMessage("Calibration tables updated.")
        if self.polEnd.isVisible():
            self.__prepare_table_calibration()
            detail = self.statusBar().currentMessage()
            if detail != "Calibration tables updated.":
                self.statusBar().showMessage(f"Calibration tables updated. {detail}")
            self.__show_final_spectrum()

    @QtCore.pyqtSlot()
    def __calibration_update_finished(self):
        self._calibration_worker.deleteLater()
        self._calibration_worker = None
        self._calibration_session = None
        self.download_caltabs_a.setEnabled(self.calibrate)
        if self._close_after_refresh:
            self.close()

    def __updateLabel(self, snr=None):
        if self.data is not None:
            rms = self.fit_rms
            snr = self.data.calculateSNR() if snr is None else snr
            tsys1 = self.data.obs.scans[2*self.actualScanNumber].tsys
            tsys2 = self.data.obs.scans[2*self.actualScanNumber + 1].tsys
            tsys = ((tsys1 + tsys2) / 2.0) / 1000.0
            # tmp
            #rms = 0.15
            #snr = 3.5
            self.scanStacker.context_label.setText(
                f"{self.data.selection.polarization} · BBC {self.actualBBC}"
            )
            self.scanStacker.setLabel(self.mode, self.data.fitOrder, round(rms,3), self.actualScanNumber+1, len(self.data.obs.mergedScans), round(snr,3), tsys, self.actualBBC)

    @QtCore.pyqtSlot()
    def toggle_on_off(self):
        on_off = self.is_on_off_action.isChecked()
        if self.target_filename is None:
            self._default_on_off = on_off
        elif not self.__open_observation(self.target_filename, on_off):
            self.is_on_off_action.setChecked(self.is_on_off)

    @QtCore.pyqtSlot()
    def __show_advanced_information_widget(self):
        self.advanced_properties_view.show()

    @QtCore.pyqtSlot()
    def __show_about_widget(self):
        self.about_view.setVisible(True)

    @QtCore.pyqtSlot()
    def __show_help_dialog(self):
        self.help_view.setVisible(True)
