"""
Class, that holds the Main Window of the program
Author: Michał Durjasz
Date: 8.03.2022
"""
from PyQt6 import QtWidgets, QtGui, QtCore
from PyQt6.QtWidgets import QMenuBar

from simpleSingleDishDataReductor.UI.ui_elements import custom_menu

from ..data.mode import LABELS, details, resolve
from .about import AboutDialog
from .application_updates import ApplicationUpdateChecker, open_release_url
from .automation_dialog import AutomationDialog, AutomationProgress, AutomationWorker
from .appearance import apply_theme, university_branding
from .moreEfficentFigureTemplate import templateFigurePG
from .calibrationUpdate import CalibrationUpdate
from .preferences import BbcPreferences, THEMES
from .scanStackingWidget import scanStackingWidget
from .polEndWidget import polEndWidget
from .finishWidget import calibration_text, finishWidgetP
from .fitOrderChangeWidget import changeOrder
from .manualCalCoeffSetter import changeCalCoeffWindow
from .ui_elements.custom_menu import CustomMenu
from .ui_elements.custom_widget import Panel
from .extended_inormation_widget import ObservationPropertiesDialog
from .help_dialog import HelpDialog
import numpy as np
import logging
from datetime import timedelta
from math import ceil
from pathlib import Path
from uuid import UUID

from astropy.io.fits import VerifyError
import functools as fctls
from simpleSingleDishDataReductor.data.calibration_cache import CHECK_INTERVAL, RETRY_INTERVAL, CalibrationCache
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.exports import fits_filename, observation_stem
from simpleSingleDishDataReductor.data.review import BaselineSettings
from simpleSingleDishDataReductor.data.workspace import Lifecycle, Stage, Workspace
from .icons import application_icon, bind_icon, refresh_icon
from .update_menu import UpdateMenu
from .workspace_state import ScanPreview, ViewState, restore_fields, restore_ranges, save_fields, save_ranges
from .workspace_view import WorkspaceView
from .recent_workspaces import RecentWorkspacesDialog
from ..application import APP_NAME
from ..data.workspace_history import WorkspaceRecord, workspace_settings


logger = logging.getLogger(__name__)

SCAN_FIELDS = ("fitBoundsChannels", "removeChannelsTab", "tmpChans", "clickedOnce",
               "fitDone", "removeDone", "autoThreshold")
SCAN_DECISIONS = {"ADDED": "Accepted", "DISCARDED": "Rejected", "NOT_PROCEEDED": "Pending"}
SUMMARY_FIELDS = ("fitBoundChannels", "removeChannelsTab", "tmpChans", "clickedOnce",
                  "fitDone", "removeDone", "zoomDone")


class _SessionContextLabel(QtWidgets.QLabel):
    def paintEvent(self, event):
        bounds = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), QtCore.Qt.TextElideMode.ElideRight, bounds.width())
        painter = QtGui.QPainter(self)
        self.style().drawItemText(painter, bounds, int(self.alignment()), self.palette(),
                                  self.isEnabled(), text, self.foregroundRole())


class mainWindowWidget(QtWidgets.QMainWindow):
    # -- init --
    def __init__(
            self,
            software_path: str | None = None,
            target_filename: str | None = None,
            is_on_off: bool | None = None,
            calibrate: bool = True, *, preferences=None, target_filenames=(), output_directory=None, history=None):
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
        destination = Path.cwd() if output_directory is None else Path(output_directory)
        self.workspace = Workspace(destination, calibrate=calibrate)
        self._history = history
        self._workspace_record = WorkspaceRecord.new()
        self._automation_options = None
        self._saved_workspace = workspace_settings(self.workspace, self._default_on_off, None)
        self.active_entry = None
        self._view_states: dict[UUID, ViewState] = {}
        self._loading = False
        self._automation_worker = None
        self._close_after_automation = False
        self._model_dialog = None
        self._close_after_model_operation = False
        self.preferences = BbcPreferences() if preferences is None else preferences
        self._selected_bbcs = self.preferences.load()
        self.theme = self.preferences.load_theme()
        apply_theme(self.theme)
        self._calibration_worker = None
        sources = Path(self.software_path) / "caltabPaths.ini" if self.software_path is not None else None
        self._calibration_cache = CalibrationCache(sources=sources)
        self._calibration_import_open = False
        self._calibration_timer = QtCore.QTimer(self)
        self._calibration_timer.setSingleShot(True)
        self._calibration_timer.timeout.connect(self._check_calibration_updates)
        self._calibration_session = None
        self._close_after_refresh = False
        self._application_update = ApplicationUpdateChecker(self)
        self._application_update.release_changed.connect(self._notify_application_update)
        self._application_update.manual_feedback.connect(self._show_application_update_feedback)
        self._application_update.manual_release.connect(self._show_release_notice)
        self._application_release = None

        # -- initialize ui elements
        self.__declareAndPlaceButtons()
        self.__declareMenu()
        self.__declareAndPlaceCustomWidgets()
        self.__connectButtonsToSlots()

        self.setWindowIcon(application_icon())
        available = self.screen().availableGeometry()
        self.resize(min(1366, available.width()), min(780, available.height() - 48))
        geometry = self.preferences.load_window_geometry()
        if geometry:
            self.restoreGeometry(geometry)
        self.setVisible(True)
        self.show_workspace()
        initial = [target_filename] if target_filename is not None else []
        initial.extend(target_filenames)
        if initial:
            self.add_archives(initial, open_single=True)
        elif self._history is not None:
            self._offer_recent_workspaces()

    def _offer_recent_workspaces(self):
        records = self._history.load()
        if not records:
            return
        dialog = RecentWorkspacesDialog(self, self._history, records, self.workspace.output_directory)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted and dialog.record is not None:
            self._workspace_record = dialog.record
            self.workspace, self._default_on_off, self._automation_options = dialog.record.restore(
                self.workspace.output_directory, calibrate=self.workspace.default_calibrate,
                on_off=self._default_on_off, bbcs=self._selected_bbcs,
            )
            self.startup_view.workspace = self.workspace
            with QtCore.QSignalBlocker(self.startup_view.disable_calibration):
                self.startup_view.disable_calibration.setChecked(not self.workspace.default_calibrate)
            self._saved_workspace = None
            self.show_workspace()
        dialog.deleteLater()

    def _save_workspace(self):
        if self._history is None:
            return
        settings = workspace_settings(self.workspace, self._default_on_off, self._automation_options)
        if settings == self._saved_workspace:
            return
        try:
            self._workspace_record = self._history.save(self._workspace_record, settings)
        except OSError:
            logger.warning("Could not save recent workspace", exc_info=True)
        else:
            self._saved_workspace = settings

    def closeEvent(self, event):
        if self._automation_worker is not None:
            self._close_after_automation = True
            self._automation_progress.reject()
            event.ignore()
            return
        if self._loading:
            event.ignore()
            return
        unfinished = [entry for entry in self.workspace.entries.values()
                      if entry.status is Lifecycle.IN_PROGRESS]
        if unfinished and not (self._close_after_refresh or self._close_after_model_operation):
            count = len(unfinished)
            if not self._confirm("Close workspace",
                                 f"Close the workspace and discard {count} unfinished reduction(s)?"):
                event.ignore()
                return
        if self._calibration_worker is not None:
            self._close_after_refresh = True
            self.setEnabled(False)
            self.statusBar().showMessage("Closing when the calibration update finishes…")
            event.ignore()
            return
        if self._model_dialog is not None and self._model_dialog.busy:
            self._close_after_model_operation = True
            self.setEnabled(False)
            self.statusBar().showMessage("Closing when the model operation finishes…")
            event.ignore()
            return
        self._calibration_timer.stop()
        self._application_update.stop()
        self._save_workspace()
        self.preferences.save_window_geometry(self.saveGeometry())
        event.accept()

    def _confirm(self, title, message):
        buttons = QtWidgets.QMessageBox.StandardButton
        return QtWidgets.QMessageBox.question(self, title, message, buttons.Yes | buttons.No,
                                               buttons.No) == buttons.Yes

    @property
    def is_on_off(self) -> bool | None:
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

    def add_archives(self, paths, *, open_single=False):
        if self._loading or self._close_after_refresh:
            return
        was_empty = not self.workspace.entries
        added, duplicates = self.workspace.add(
            paths, on_off=self._default_on_off, bbcs=self._selected_bbcs,
        )
        if added:
            self._save_workspace()
        if open_single and was_empty and len(added) == 1:
            self.enter_observation(added[0])
        elif added:
            self.show_workspace()
        if duplicates:
            names = ", ".join(str(path) for path in duplicates)
            self.statusBar().showMessage(f"Already in the workspace: {names}")

    def _load_session(self, archive, on_off, calibrate, bbcs):
        return dataContainter(
            software_path=self.software_path, target_filename=str(archive), onOff=on_off,
            load_calibration=calibrate, bbcs=bbcs,
        )

    def _initialize_entry(self, entry, **options):
        previous = entry.session
        loaded = self._run_with_loading(entry, lambda: entry.initialize(self._load_session, **options))
        if loaded and entry.session is not previous:
            self._detach_calibration_session(previous)
        return loaded

    def reduce_observation(self, entry, plans=None, *, provider=None, destination=None, allow_grid_mismatch=False,
                           force_overwrite=False):
        """Run supplied decisions for a workspace row and make it available for Review."""
        if self._loading or self._close_after_refresh:
            return False
        succeeded = self._run_with_loading(entry, lambda: self.workspace.reduce(
            entry, plans, provider=provider, destination=destination, allow_grid_mismatch=allow_grid_mismatch,
            loader=self._load_session, force_overwrite=force_overwrite,
        ), action="reduce")
        if self.active_entry is None:
            self.startup_view.set_entries(self.workspace.entries.values(), select=entry.id)
        self._save_workspace()
        return succeeded

    @QtCore.pyqtSlot(object)
    def _start_automation(self, entries):
        if self._loading or self._close_after_refresh or self.active_entry is not None:
            return
        dialog = AutomationDialog(self, entries, self.workspace.output_directory, self._automation_options)
        accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        if accepted:
            options = dialog.options
        dialog.deleteLater()
        if not accepted:
            return

        self._automation_options = options
        self._save_workspace()
        snapshot = self.workspace.automation_snapshot(entries, options.bbcs)
        self._automation_entries = {entry.archive: entry for entry in entries}
        self._automation_pending = set(self._automation_entries)
        self.startup_view.batch_summary.hide()
        self._automation_progress = AutomationProgress(self)
        worker = AutomationWorker(snapshot, options, self._load_session, self)
        self._automation_worker = worker
        self._loading = True
        self.startup_view.set_automation_running(True)
        self._automation_progress.cancel_requested.connect(worker.cancelled.set)
        worker.progress.connect(self._automation_update)
        worker.finished.connect(self._automation_finished)
        self._automation_progress.show()
        worker.start()

    @QtCore.pyqtSlot(object)
    def _automation_update(self, update):
        self._automation_progress.update_progress(update)
        entry = self._automation_entries[update.entry.archive]
        if update.outcome == "completed":
            self.workspace.adopt_automation(entry, update.entry, identity=update.product_identity)
            self._save_workspace()
        elif update.outcome == "failed":
            entry.automation_cancelled = False
            entry.automation_error = update.message
            entry.automation_issue = update.issue
            entry.automation_mode = update.mode_info
        if update.outcome is not None:
            if update.outcome != "cancelled":
                self._automation_pending.discard(entry.archive)
            self.startup_view.set_entries(self.workspace.entries.values(), select=entry.id)

    @QtCore.pyqtSlot()
    def _automation_finished(self):
        worker = self._automation_worker
        self._automation_worker = None
        self._loading = False
        self.startup_view.set_automation_running(False)
        self._automation_progress.done(QtWidgets.QDialog.DialogCode.Accepted)
        self._automation_progress.deleteLater()
        worker.deleteLater()
        for archive in self._automation_pending:
            entry = self._automation_entries[archive]
            entry.automation_cancelled = worker.result is not None
            entry.automation_error = "Cancelled" if entry.automation_cancelled else worker.error
            entry.automation_issue = entry.automation_mode = None
        total = len(self._automation_entries)
        cancelled = len(self._automation_pending) if worker.result is not None else 0
        failed = sum(bool(e.automation_error) for e in self._automation_entries.values()) - cancelled
        review = sum(bool(e.completion_warnings) for e in self._automation_entries.values() if not e.automation_error)
        success = total - cancelled - failed - review
        summary = (f"Last batch · Total {total} · Successful {success} · With warnings {review} · "
                   f"Failed {failed} · Cancelled {cancelled}")
        self._automation_entries.clear()
        self.startup_view.set_entries(self.workspace.entries.values())
        self.startup_view.batch_summary.setText(summary)
        self.startup_view.batch_summary.show()
        self.statusBar().showMessage("Cancelled automatic reduction" if cancelled else "", 4000)
        if worker.result is None:
            self.display_message(f"Automatic reduction failed. {worker.error}")
        if self._close_after_automation:
            self._close_after_automation = False
            self.close()

    def _run_with_loading(self, entry, operation, *, action="load"):
        self._loading = True
        self.export_error_label.hide()
        self.export_error_label.clear()
        self._show_calibration_warning("")
        self.loading_archive.setText(entry.filename)
        self.loading_notice.show()
        self.top_bar.show()
        self.statusBar().showMessage(f"Loading {entry.filename}…")
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            QtWidgets.QApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
            operation()
        except Exception as exc:
            logger.exception("Could not %s observation %s", action, entry.archive)
            error = f"Could not {action} {entry.filename}: {exc}"
        else:
            return True
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.loading_notice.hide()
            self.top_bar.setVisible(self.active_entry is not None)
            self._loading = False
            self.statusBar().clearMessage()
        if self.active_entry is not None:
            self._update_context()
        self.display_message(error)
        return False

    def enter_observation(self, entry):
        if self._loading or self._close_after_refresh or entry is self.active_entry:
            return
        fresh = entry.session is None
        if fresh and entry.status is Lifecycle.COMPLETED:
            return
        if fresh and not self._initialize_entry(entry):
            if self.active_entry is None:
                self.startup_view.set_entries(self.workspace.entries.values(), select=entry.id)
            return
        if self.active_entry is not None:
            self._suspend_observation()
        else:
            self.startup_view.remember_position()
        self._bind_entry(entry, fresh=fresh)
        if fresh:
            self.__check_calibration_coverage()

    def _bind_entry(self, entry, *, fresh):
        self.active_entry = entry
        self.data = entry.session
        self.target_filename = str(entry.archive)
        self.calibrate = entry.programmatic_table_calibration if entry.programmatic else entry.calibrate
        self.__initialize_data_reduction_parameters()
        self.startup_view.hide()
        self.scanStacker.set_revision_mode(False)
        self.review_final.hide()
        self.review_lhc.hide()
        self.review_rhc.hide()
        self.finishW.hide()
        self.polEnd.hide()
        self.scanStacker.hide()
        self.__delete_bbc_menus()
        self.advanced_properties_view.set_scans(self.data.obs.scans)
        state = self._view_states.setdefault(entry.id, ViewState())
        self.advanced_properties_view.table.verticalScrollBar().setValue(state.properties_scroll)
        self.advanced_properties_view.table.clearSelection()
        if entry.status is Lifecycle.COMPLETED or entry.stage is Stage.FINAL:
            self.__finishDataReduction()
        else:
            self._revision_view = self.data.revision_polarization is not None
            self.scanStacker.set_revision_mode(self._revision_view)
            self._rebuild_bbc_menus()
            stage = entry.stage
            self.__reset_ui()
            if fresh:
                self.__setPolyFitMode()
                self.__plotTimeInfo()
                self.__plotScanNo(self.actualScanNumber)
            else:
                entry.stage = stage
                self._restore_view(self._reduction_view_state())
                # Keep an explicit summary, revision or unfinished interval on its own pair.
                if (stage is Stage.SCANS and not self._revision_view
                        and not state.scan_lines and self.data.scans_proceed[self.actualScanNumber] != "NOT_PROCEEDED"):
                    self._next_pending()
        self._update_context()
        self.workspace_back.setFocus()

    def __initialize_data_reduction_parameters(self):
        self.actualScanNumber = 0
        self.timeInfoAlreadyPlotted = False
        self._manual_summary = set()
        self.mode: str | None = None
        self._scan_preview = None
        self._revision_view = False

    def _plots(self):
        scan = self.scanStacker.newScanFigure
        diagnostics = self.scanStacker.newOtherPropsFigure
        return dict(scan_top=scan.pTop, scan_zoom=scan.pZoom, stack=self.scanStacker.newStackedFigure.p,
                    temperature=diagnostics.pTSys, amplitude=diagnostics.pTotal,
                    final_edit=self.polEnd.newPolEndFig.pSpec, calibration=self.polEnd.calCoeffFig.pCalCoeffs,
                    final=self.finishW.fig.p)

    def _reduction_view_state(self):
        state = self._view_states[self.active_entry.id]
        if self._revision_view:
            state = state.polarization_views.setdefault(self.data.selection.polarization, ViewState())
        return state

    def _save_reduction_view(self, state):
        scan, summary = self.scanStacker, self.polEnd
        state.stage = self.active_entry.stage
        state.scan_index = self.actualScanNumber
        state.manual_summary = self._manual_summary.copy()
        state.scan_mode = "auto" if scan.autoRedMode else "remove" if scan.removeChannelsMode else "polyfit"
        state.scan_selection = save_fields(scan, SCAN_FIELDS)
        state.scan_lines = scan.newScanFigure.selection_lines()
        state.amplitude_roles = scan.newOtherPropsFigure.amplitude_roles()
        state.summary_mode = "zoom" if summary.zoomMode else "remove" if summary.removeChannelsMode else "fit"
        state.summary_selection = save_fields(summary, SUMMARY_FIELDS)
        state.summary_lines = summary.newPolEndFig.selection_lines()
        plots = self._plots()
        # Hidden summary plots can still hold another polarization’s ranges.
        if not summary.isVisible():
            plots.pop("final_edit")
            plots.pop("calibration")
        state.ranges.update(save_ranges(plots))
        state.preview = self._scan_preview
        state.status_message = self.statusBar().currentMessage()

    def _suspend_observation(self):
        entry = self.active_entry
        state = self._view_states[entry.id]
        state.properties_scroll = self.advanced_properties_view.table.verticalScrollBar().value()
        if self.finishW.isVisible():
            state.ranges.update(save_ranges({"final": self.finishW.fig.p}))
        else:
            self._save_reduction_view(self._reduction_view_state())
        self.orderChanger.hide()
        self.calCoeffChanger.hide()
        self.advanced_properties_view.hide()

    def _restore_view(self, state):
        self.actualScanNumber = state.scan_index
        self._manual_summary = state.manual_summary.copy()
        scan, summary = self.scanStacker, self.polEnd
        scan.set_mode(state.scan_mode)
        self.mode = {"auto": "AUTO", "remove": "Remove channels", "polyfit": "Polynomial fit"}[state.scan_mode]
        restore_fields(scan, state.scan_selection)
        for position, role in state.scan_lines:
            scan.newScanFigure.drawVline(position, role)
        self.__plotTimeInfo()
        if state.amplitude_roles:
            scan.newOtherPropsFigure.restore_amplitude_roles(state.amplitude_roles)
        else:
            self.__show_scan_decisions()
        scan.perform_automated_reduction.setEnabled(scan.autoThreshold is not None)
        self.__plotScanNo(self.actualScanNumber, preview=state.preview)
        summary_modes = dict(fit=summary.setPolyFitMode, remove=summary.setRemoveChansMode, zoom=summary.setZoomMode)
        summary_modes[state.summary_mode]()
        restore_fields(summary, state.summary_selection)
        for position, role in state.summary_lines:
            summary.newPolEndFig.drawVline(position, role)
        if self.active_entry.stage is Stage.SUMMARY:
            self._show_summary_view()
            self.__show_final_spectrum(autorange="final_edit" not in state.ranges)
        self.statusBar().showMessage(state.status_message)
        restore_ranges(self._plots(), state.ranges)

    @QtCore.pyqtSlot()
    def show_workspace(self):
        if self._loading or self._close_after_refresh:
            return
        if self.active_entry is not None:
            self._suspend_observation()
        self.active_entry = self.data = self.target_filename = None
        self.calibrate = self.workspace.default_calibrate
        self._scan_preview = None
        self._revision_view = False
        for view in (self.scanStacker, self.polEnd, self.finishW):
            view.hide()
        self.startup_view.set_entries(self.workspace.entries.values())
        self.startup_view.show()
        self.startup_view.table.setFocus()
        self._update_context()
        self.statusBar().clearMessage()

    def _reset_entry(self, entry):
        if entry.status is Lifecycle.NOT_STARTED or self._loading or self._close_after_refresh:
            return
        message = f"Reset {entry.filename}?"
        if entry.session is not None:
            message += " All retained reduction progress and drafts will be lost."
        message += " Published FITS and JSON files will stay on disk."
        if not self._confirm("Reset reduction", message):
            return
        if entry is self.active_entry:
            self.show_workspace()
        self._detach_calibration_session(entry.session)
        self.startup_view.remember_position()
        self.workspace.reset(entry)
        self._save_workspace()
        self._view_states.pop(entry.id, None)
        self.startup_view.set_entries(self.workspace.entries.values(), select=entry.id)

    def _remove_entry(self, entry):
        if self._loading or self._close_after_refresh:
            return
        if entry.session is not None and not self._confirm(
                "Remove observation", f"Remove {entry.filename} and discard its retained session?"):
            return
        self._detach_calibration_session(entry.session)
        self.startup_view.remember_position()
        self.workspace.remove(entry)
        self._save_workspace()
        self._view_states.pop(entry.id, None)
        self.startup_view.set_entries(self.workspace.entries.values())

    def _relocate_entry(self, entry):
        if self._loading or self._close_after_refresh:
            return
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Locate observation archive", str(entry.archive.parent), "Observation archives (*.tar.bz2)"
        )
        if not filename:
            return
        try:
            self.workspace.relocate(entry, Path(filename))
        except (OSError, RuntimeError, ValueError) as exc:
            self.display_message(str(exc))
            return
        self.startup_view.set_entries(self.workspace.entries.values(), select=entry.id)
        self._save_workspace()

    def _update_context(self):
        self._save_workspace()
        entry = self.active_entry
        combined = entry is not None and self.finishW.isVisible()
        unpublished = combined and entry.fits_path is None
        in_progress = entry is not None and entry.status is Lifecycle.IN_PROGRESS and not combined
        editing = in_progress or self._revision_view
        self.context_bar.setVisible(entry is not None)
        self.top_bar.setVisible(entry is not None or self._loading)
        self.reload_file_menu_a.setEnabled(in_progress and not self._revision_view)
        self.workspace_action.setEnabled(entry is not None)
        self.shrtReviewToWorkspace.setEnabled(
            entry is not None and (combined or self._revision_view)
        )
        self.changeOrderAction.setEnabled(editing)
        self.edge_fraction_action.setEnabled(editing)
        self.save_scans_to_json_a.setEnabled(editing)
        self.show_advanced_informations_a.setEnabled(entry is not None)
        self.mode_actions[self._default_on_off if entry is None else entry.on_off].setChecked(True)
        for shortcut in self.edit_shortcuts:
            shortcut.setEnabled(editing)
        for shortcut in (self.shrtNextScan, self.shrtPrevScan):
            shortcut.setEnabled(entry is not None)
        if entry is None:
            self.setWindowTitle(APP_NAME)
            self.changeBbcLhc.setEnabled(False)
            self.changeBbcRhc.setEnabled(False)
            return
        if not editing:
            self.changeBbcLhc.setEnabled(False)
            self.changeBbcRhc.setEnabled(False)
        stage = entry.stage_label
        if entry.status is Lifecycle.COMPLETED:
            status = "Completed with warning" if entry.completion_warnings else "Completed"
            stage = f"{status} · {stage}"
        if self._revision_view:
            if in_progress:
                stage = f"Revision · {stage}"
            pol = self.data.selection.polarization
            self.review_final.setVisible(not self.data.revised_polarizations)
            self.review_lhc.setVisible(pol != "LHC")
            self.review_rhc.setVisible(pol != "RHC")
        info = entry.mode_info
        context = f"{info['label']} · {entry.source} · {entry.filename} · {stage}"
        self.context_label.setText(context)
        self.context_label.setToolTip(f"{context}\n{entry.archive}\n{details(info)}")
        self.setWindowTitle(f"{entry.source} · {stage}")
        if self.polEnd.isVisible():
            stage_warning = self._calibration_coverage_warning()
        elif self.finishW.isVisible():
            stage_warning = "\n".join(entry.calibration_warnings.values())
        else:
            stage_warning = ""
        self._show_calibration_warning(stage_warning)
        show_export_error = bool((editing or unpublished) and entry.export_error)
        self.export_error_label.setText(f"FITS export failed. {entry.export_error}" if show_export_error else "")
        self.export_error_label.setVisible(show_export_error)
        self.fits_destination_button.setVisible(
            unpublished or (editing and self.polEnd.isVisible() and (self._revision_view or not self.lhcReduction))
        )
        self.fits_destination_button.setText("Publish FITS…" if unpublished else "Choose FITS destination…")
        return_to_lhc = editing and not self.lhcReduction and not self._revision_view
        self.scanStacker.backToLhc.setVisible(return_to_lhc and self.scanStacker.isVisible())
        self.polEnd.backToLhc.setVisible(return_to_lhc and self.polEnd.isVisible())
        self.polEnd.backToPol.setVisible(self.polEnd.isVisible())
        for button in self._combined_navigation:
            button.setVisible(self.finishW.isVisible())
        self.session_actions.setVisible(
            any(not button.isHidden() for button in self.session_actions.findChildren(QtWidgets.QPushButton))
        )
        if self.fits_destination_button.isVisible():
            self.fits_destination_button.setToolTip(str(entry.fits_destination or self._default_fits_path()))
        if self.polEnd.isVisible():
            self.polEnd.goToNextPol.setText(
                "Retry FITS export" if entry.export_error else
                f"Confirm {self.data.selection.polarization}"
            )

    def __check_calibration_coverage(self):
        if not self.calibrate or self.data is None:
            return
        eligible = [(pol, bbc) for pol, bbc in zip(("LHC", "RHC"), self.BBCs) if self.data.supports_table(bbc)]
        if not eligible:
            return
        if not self.data.caltabs:
            targets = ", ".join(f"{pol} (BBC {bbc})" for pol, bbc in eligible)
            self.display_caltab_prompt(
                f"Automatic calibration is unavailable for {targets}. Would you like to download calibration tables?"
            )
            return

        warnings = []
        date = self.data.obs.mjd
        for pol, bbc in eligible:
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
                    f"{pol} (BBC {bbc}) does not cover observation MJD {date:.6f}. "
                    f"Coverage is MJD {epochs[0]:g} to {epochs[-1]:g}.\n"
                    f"Will use the nearest coefficient ({coefficient:g}) from MJD {used_epoch:g}."
                )
        if warnings:
            self.display_caltab_prompt("\n\n".join(warnings + ["Would you like to update the calibration tables?"]))

    @QtCore.pyqtSlot()
    def __load_file_from_gui(self) -> None:
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Add observation archives", "", "Observation archives (*.tar.bz2)"
        )
        if paths:
            self.add_archives(paths)

    @QtCore.pyqtSlot()
    def __reload_data(self) -> None:
        self._reinitialize_active()

    def _reinitialize_active(self, *, on_off=None):
        entry = self.active_entry
        if entry is None or entry.fits_path is not None or self._loading:
            return
        if not self._confirm("Reinitialize observation",
                             f"Reinitialize {entry.filename} and discard its current reduction?"):
            return
        if self._initialize_entry(entry, reload=True, on_off=on_off, calibrate=self.calibrate):
            self._view_states[entry.id] = ViewState()
            self.orderChanger.hide()
            self.calCoeffChanger.hide()
            self.advanced_properties_view.hide()
            self._bind_entry(entry, fresh=True)
            self.__check_calibration_coverage()

    def __reset_ui(self) -> None:
        self.polEnd.goToNextPol.setText(f"Confirm {self.data.selection.polarization}")
        self.scanStacker.setFitDone()
        self.scanStacker.setRemoveDone()
        self.scanStacker.resetRemoveChans()
        self.polEnd.setPolyFitMode()
        self.polEnd.fitBoundChannels = []
        self.polEnd.removeChannelsTab = []
        self.polEnd.plotCalCoeffsTable([], [])
        for name, plot in self._plots().items():
            if name in ("stack", "temperature", "amplitude", "calibration", "final"):
                plot.enableAutoRange()
        self.scanStacker.reset_plots()
        self.scanStacker.setBoundChannels(self.data.fitBoundsChannels)
        self.scanStacker.perform_automated_reduction.setEnabled(False)
        self.scanStacker.autoThreshold = None
        self.__show_scan_stacker()


    def __show_scan_stacker(self):
        self.active_entry.stage = Stage.SCANS
        self.startup_view.hide()
        self.polEnd.setVisible(False)
        self.finishW.setVisible(False)
        self.scanStacker.setVisible(True)
        self.changeBbcLhc.setEnabled(self.lhcReduction or self.data.bbcs_used[0] is None)
        self.changeBbcRhc.setEnabled(not self._revision_view or not self.lhcReduction)
        self._update_context()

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
        self.layout.setRowStretch(1, 1)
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
        self.shrtReviewToWorkspace = QtGui.QShortcut(QtGui.QKeySequence('p'), self)
        self.shrtremoveChansMode = QtGui.QShortcut(QtGui.QKeySequence('r'), self)
        self.shrtfitPolyMode = QtGui.QShortcut(QtGui.QKeySequence('f'), self)
        self.shrtAutoRedMode = QtGui.QShortcut(QtGui.QKeySequence('i'), self)
        self.setDefaultRangeOnPolEndShrt = QtGui.QShortcut(QtGui.QKeySequence('b'), self)
        self.perform_auto_reduction_shortcut = QtGui.QShortcut(QtGui.QKeySequence('a'), self)
        self.edit_shortcuts = [
            *self.fit_order_shortcuts, self.shrtAddToStack, self.shrtDiscardToStack,
            self.shrtNextPol, self.shrtremoveChansMode, self.shrtfitPolyMode, self.shrtAutoRedMode,
            self.setDefaultRangeOnPolEndShrt, self.perform_auto_reduction_shortcut,
        ]

    def __declareAndPlaceCustomWidgets(self):
        """
        Declares custom widgets, defined in separate files
        The archive opener is visible until an observation loads.
        """
        self.context_bar = Panel()
        self.context_bar.setObjectName("reductionContextBar")
        self.context_bar.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)
        row = QtWidgets.QHBoxLayout(self.context_bar)
        row.setContentsMargins(8, 6, 8, 6)
        self.workspace_back = QtWidgets.QPushButton("Back to &workspace")
        self.workspace_back.setToolTip("Drafts stay in this running application only. Restarting keeps published FITS files.")
        self.workspace_back.setProperty("role", "primary")
        bind_icon(self.workspace_back, "house-solid", on_accent=True)
        self.workspace_back.clicked.connect(self.show_workspace)
        row.addWidget(self.workspace_back)
        self.context_label = _SessionContextLabel()
        self.context_label.setObjectName("workspaceContext")
        self.context_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.context_label.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        row.addWidget(self.context_label, 1)
        self.session_actions = QtWidgets.QWidget()
        self.session_actions.setProperty("reductionSidebar", True)
        session_layout = QtWidgets.QHBoxLayout(self.session_actions)
        session_layout.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.session_actions)
        self.export_error_label = QtWidgets.QLabel()
        self.export_error_label.setObjectName("gridWarning")
        self.export_error_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.export_error_label.setWordWrap(True)
        self.export_error_label.hide()
        self.calibration_warning_label = QtWidgets.QLabel()
        self.calibration_warning_label.setObjectName("gridWarning")
        self.calibration_warning_label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.calibration_warning_label.setWordWrap(True)
        self.calibration_warning_label.hide()
        self.top_bar = QtWidgets.QWidget()
        top_layout = QtWidgets.QVBoxLayout(self.top_bar)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.addWidget(self.context_bar)
        top_layout.addWidget(self.export_error_label)
        top_layout.addWidget(self.calibration_warning_label)

        self.loading_notice = Panel()
        loading_layout = QtWidgets.QVBoxLayout(self.loading_notice)
        loading_title = QtWidgets.QLabel("Loading observation data…")
        loading_title.setObjectName("workspaceContext")
        loading_layout.addWidget(loading_title)
        self.loading_archive = QtWidgets.QLabel()
        self.loading_archive.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.loading_archive.setWordWrap(True)
        loading_layout.addWidget(self.loading_archive)
        progress = QtWidgets.QProgressBar()
        progress.setObjectName("archiveLoadingProgress")
        progress.setAccessibleName("Loading observation data")
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        loading_layout.addWidget(progress)
        self.loading_notice.hide()
        top_layout.addWidget(self.loading_notice)
        self.layout.addWidget(self.top_bar, 0, 0)

        self.startup_view = WorkspaceView(self.workspace)
        self.startup_view.changed.connect(self._save_workspace)
        self.startup_view.relocate_requested.connect(self._relocate_entry)
        self.startup_view.add_requested.connect(self.__load_file_from_gui)
        self.startup_view.open_requested.connect(self.enter_observation)
        self.startup_view.remove_requested.connect(self._remove_entry)
        self.startup_view.reset_requested.connect(self._reset_entry)
        self.startup_view.automation_requested.connect(self._start_automation)
        self.layout.addWidget(self.startup_view, 1, 0)
        self.scanStacker = scanStackingWidget()
        self.scanStacker.hide()
        self.polEnd = polEndWidget()
        self.finishW = finishWidgetP()
        self.finishW.show_lhc.clicked.connect(lambda: self._open_polarization_revision("LHC"))
        self.finishW.show_rhc.clicked.connect(lambda: self._open_polarization_revision("RHC"))
        self.finishW.properties.clicked.connect(self.__show_advanced_information_widget)
        self._combined_navigation = (
            self.finishW.show_lhc, self.finishW.show_rhc, self.finishW.properties, self.finishW.endDataReduction,
        )
        for button in (self.polEnd.backToPol, self.scanStacker.backToLhc, self.polEnd.backToLhc,
                       *self._combined_navigation):
            button.hide()
            session_layout.addWidget(button)
        self.review_final = QtWidgets.QPushButton("&Final spectra")
        bind_icon(self.review_final, "chart-line-solid")
        self.review_final.clicked.connect(self.__finishDataReduction)
        self.review_final.hide()
        session_layout.addWidget(self.review_final)
        self.review_lhc = QtWidgets.QPushButton("Edit &LHC")
        self.review_rhc = QtWidgets.QPushButton("Edit &RHC")
        for button, pol in ((self.review_lhc, "LHC"), (self.review_rhc, "RHC")):
            bind_icon(button, "chart-line-solid")
            button.clicked.connect(fctls.partial(self._open_polarization_revision, pol))
            button.hide()
            session_layout.addWidget(button)
        self.fits_destination_button = QtWidgets.QPushButton("Choose FITS destination…")
        self.fits_destination_button.clicked.connect(self._set_fits_destination)
        bind_icon(self.fits_destination_button, "paper-plane-regular")
        self.fits_destination_button.hide()
        session_layout.addWidget(self.fits_destination_button)
        self.orderChanger = changeOrder(self)
        self.calCoeffChanger = changeCalCoeffWindow(self)
        self.layout.addWidget(self.scanStacker, 1, 0)
        self.layout.addWidget(self.polEnd, 1, 0)
        self.layout.addWidget(self.finishW, 1, 0)
        self.advanced_properties_view = ObservationPropertiesDialog(self)
        self.about_view = AboutDialog(self)
        self.help_view = HelpDialog(self)


    def _rebuild_bbc_menus(self):
        self.__delete_bbc_menus()
        self.__add_bbc_menus()
        self.__connect_bbc_menus()
        self.__setCheckedBBCActions()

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
                action.deleteLater()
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
        self.edge_fraction_action = self.advanced_menu.addAction("Baseline edge exclusion…")
        self.edge_fraction_action.triggered.connect(self.__set_edge_exclusion)
        self.reset_baseline = self.advanced_menu.addAction("Refit with default continuum")
        self.reset_baseline.triggered.connect(self.__refit_default)
        self.advanced_menu.addAction("Model bundles…", self._show_model_bundles)
        # Submenus for BBC
        self.changeBbcLhc = self.advanced_menu.addMenu("BBC for LHC")
        self.changeBbcRhc = self.advanced_menu.addMenu("BBC for RHC")
        for menu in (self.changeBbcLhc, self.changeBbcRhc):
            menu.setProperty("roundedSelection", True)

        self.changeBBCLHCActions = []
        self.changeBBCRHCActions = []

        # -- advanced tinkers --
        mode_menu = self.advanced_menu.addMenu("Observing mode")
        group = QtGui.QActionGroup(mode_menu)
        self.mode_actions = {}
        for request, name in LABELS.items():
            action = mode_menu.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, value=request: self.change_mode(value))
            group.addAction(action)
            self.mode_actions[request] = action

        # -- Caltab and JSON loading
        self.advanced_menu.addSeparator()
        self.download_caltabs_a = QtGui.QAction("Download caltabs", self)
        self.load_caltabs_a = QtGui.QAction("Load caltabs manually…", self)
        self.save_scans_to_json_a = QtGui.QAction("Save scans to json", self)
        self.show_advanced_informations_a = QtGui.QAction("Observation properties", self)

        self.advanced_menu.addAction(self.show_advanced_informations_a)
        self.advanced_menu.addAction(self.download_caltabs_a)
        self.advanced_menu.addAction(self.load_caltabs_a)
        calibration_menu = self.advanced_menu.addMenu("Calibration update settings")
        self.auto_caltabs_a = calibration_menu.addAction("Automatically check for calibration table updates")
        self.auto_caltabs_a.setCheckable(True)
        self.auto_caltabs_a.setChecked(self.preferences.load_calibration_updates())
        self.auto_caltabs_a.toggled.connect(self._set_calibration_updates)
        calibration_menu.addSeparator()
        self._calibration_checked_a = calibration_menu.addAction("")
        self._calibration_updated_a = calibration_menu.addAction("")
        self._calibration_checked_a.setEnabled(False)
        self._calibration_updated_a.setEnabled(False)
        calibration_menu.aboutToShow.connect(self._show_calibration_freshness)
        self.advanced_menu.addSeparator()
        self.advanced_menu.addAction(self.save_scans_to_json_a)

    def _model_bundles(self):
        if self._model_dialog is None:
            from .model_bundles_dialog import ModelBundlesDialog

            self._model_dialog = ModelBundlesDialog(self)
            self._model_dialog.update_changed.connect(self._notify_model_update)
            self._model_dialog.idle.connect(self._model_operation_finished)
        return self._model_dialog

    def check_model_updates(self):
        if self.isVisible():
            self._model_bundles().check_for_updates()

    def _notify_model_update(self, installed, release):
        self._updates_menu.set_release(self._updates_menu.models, "Segmentation model", installed,
                                       release.version if release is not None else None, "Open Model bundles.")

    def check_application_updates(self):
        if self.isVisible():
            self._application_update.check()

    def _check_application_updates_manually(self):
        self._show_application_update_feedback("Checking for application updates…")
        self._application_update.check(manual=True)

    def _notify_application_update(self, release):
        self._application_release = release
        self._updates_menu.set_release(self._updates_menu.application, "Application",
                                       self._application_update.installed,
                                       release.version if release is not None else None,
                                       "Open the official release page.")

    def _show_release_notice(self):
        QtWidgets.QToolTip.hideText()
        if self.isVisible() and self._application_release is not None:
            button = self._updates_menu
            button.menu().popup(button.mapToGlobal(button.rect().bottomLeft()))

    def _open_application_release(self):
        if self._application_release is not None:
            url = self._application_update.release_url(self._application_release)
            open_release_url(self, url, self._release_open_failed)

    def _release_open_failed(self, url):
        box = QtWidgets.QMessageBox(self)
        box.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setWindowTitle("SSDDR update")
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        box.setText("Could not open the release page. Copy the address into your browser.")
        box.setInformativeText(url)
        box.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
                                    | QtCore.Qt.TextInteractionFlag.TextSelectableByKeyboard)
        box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Close)
        copy = box.addButton("Copy link", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(url))
        box.open()

    def _show_application_update_feedback(self, message):
        if self.isVisible():
            menu_bar = self.menuBar()
            bounds = menu_bar.actionGeometry(self.help_menu.menuAction())
            QtWidgets.QToolTip.showText(menu_bar.mapToGlobal(bounds.bottomLeft()), message, menu_bar, bounds)

    def _model_operation_finished(self):
        if self._close_after_model_operation:
            self.close()

    def _show_model_bundles(self):
        if self._loading:
            return
        dialog = self._model_bundles()
        if not dialog.busy:
            dialog.refresh()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def __declare_file_menu(self) -> None:
        # declare
        self.file_menu = CustomMenu("File", self)
        self.file_menu.setTitle("File")  # Set the visible name on the bar
        self.file_menu.setToolTip("File options")
        # declare actions
        self.load_file_menu_a = QtGui.QAction("Add observation archives…", self)
        self.load_file_menu_a.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        self.workspace_action = QtGui.QAction("Back to workspace", self)
        self.workspace_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+W"))
        bind_icon(self.workspace_action, "house-solid")
        self.workspace_action.triggered.connect(self.show_workspace)
        self.reload_file_menu_a = QtGui.QAction("Reload archive", self)
        self.quit_file_menu_a = QtGui.QAction("Quit", self)
        # add to menu
        self.file_menu.addAction(self.load_file_menu_a)
        self.file_menu.addAction(self.workspace_action)
        self.file_menu.addAction(self.reload_file_menu_a)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.quit_file_menu_a)

    def __declare_help_menu(self) -> None:
        self.help_menu = CustomMenu("Help", self)
        self.about_menu_a = QtGui.QAction("About", self)
        self.reduction_help_action = QtGui.QAction("Keyboard shortcuts…", self)
        self.help_menu.addAction(self.about_menu_a)
        self.help_menu.addAction(self.reduction_help_action)
        self.help_menu.addAction("Check for application updates…",
                                 self._check_application_updates_manually)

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
        corner = QtWidgets.QWidget(menubar)
        layout = QtWidgets.QHBoxLayout(corner)
        layout.setContentsMargins(0, 0, 0, 0)
        self._updates_menu = UpdateMenu(corner, open_release=self._open_application_release,
                                        open_models=self._show_model_bundles)
        layout.addWidget(self._updates_menu, alignment=QtCore.Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(university_branding(corner))
        menubar.setCornerWidget(corner)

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
        """Check the selected BBC action for each polarization."""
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
        self.scanStacker.tsysLimit.valueChanged.connect(self._change_tsys_limit)
        self.scanStacker.next_pending.clicked.connect(self._next_pending)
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
        self.finishW.endDataReduction.clicked.connect(self.show_workspace)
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
        self.shrtReviewToWorkspace.activated.connect(self.show_workspace)
        self.shrtremoveChansMode.activated.connect(self.__shrtRemWrapper)
        self.shrtfitPolyMode.activated.connect(self.__shrtPolyWrapper)
        self.shrtAutoRedMode.activated.connect(self.__shrtAutoWrapper)
        self.setDefaultRangeOnPolEndShrt.activated.connect(self.__setAutoRangeOnPolEndPlot)
        self.download_caltabs_a.triggered.connect(self.download_caltabs)
        self.load_caltabs_a.triggered.connect(self.load_caltabs_manually)
        self.save_scans_to_json_a.triggered.connect(self.__save_scans_to_json)
        self.show_advanced_informations_a.triggered.connect(self.__show_advanced_information_widget)
        self.polEnd.save_to_json_btn.clicked.connect(self.__save_final_spectrum_to_json)

        # -- connect actions --
        self.load_file_menu_a.triggered.connect(self.__load_file_from_gui)
        self.reload_file_menu_a.triggered.connect(self.__reload_data)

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

    def __plotScanNo(self, scanNumber, fit=None, *, preview=None, baseline=None):
        """Draw a scan from the active session, or rebind its retained preview."""
        if self.data is None or not 0 <= scanNumber < len(self.data.obs.mergedScans):
            return
        raw = self.data.scan_samples(self.actualBBC, scanNumber)
        if preview is None:
            if baseline is None and fit is None and self._revision_view:
                baseline = self.data.scan_review_baseline(scanNumber)
            if baseline is not None and self.scanStacker.fitDone:
                self.scanStacker.setBoundChannels(baseline.bounds)
            try:
                if fit is None:
                    if baseline is None:
                        fit = self.data.scan_fit(self.actualBBC, self.data.fitOrder, scanNumber)
                    else:
                        fit = self.data.scan_fit(
                            self.actualBBC, baseline.order, scanNumber, baseline.bounds,
                            edge_fraction=baseline.edge_fraction,
                        )
                rms = self.data.calculateFitRMS(fit.fit.residual)
            except (ValueError, np.linalg.LinAlgError) as exc:
                self.statusBar().showMessage(str(exc))
                fit, rms = None, np.nan
            else:
                self.statusBar().clearMessage()
            stack = self.data.stack_mean()
            preview = ScanPreview(fit, rms, stack, self.data.calculateSNR(stack), baseline)
        self._scan_preview = preview
        if preview.fit is not None:
            origin = self.data.scan_origin
            if preview.baseline is not None:
                proposal = self.data.scan_proposal(scanNumber)
                origin = "Model" if proposal and proposal.model and proposal.baseline == preview.baseline else "Saved"
            self._show_support(preview.fit.fit.coverage, origin)
        labels = self.data.scan_segmentation(scanNumber) if self._revision_view else None
        self._draw_scan_spectra(raw, preview.fit, preview.stack, labels=labels)
        self._draw_scan_diagnostics(scanNumber, self.actualBBC)
        self.scanStacker.finishPol.setEnabled(bool(preview.stack.size))
        self.scanStacker.updateDataPlots()
        self.fit_rms = preview.rms
        self.__updateLabel()
        if self._revision_view:
            self._update_context()

    def _draw_scan_spectra(self, raw, fit, stack, *, labels=None):
        channels = np.arange(1, raw.size + 1, dtype=float) if fit is None else fit.channels
        samples = np.zeros(raw.size, dtype=bool) if fit is None else fit.fit.mask
        categories = np.where(samples, 0, 1)
        figure = self.scanStacker.newScanFigure
        keys = figure.fullYScanPlots.keys() | figure.zoomedYScanPlots.keys()
        series = self.__scan_plot_series(keys, categories, raw)
        for plots in (figure.fullYScanPlots, figure.zoomedYScanPlots):
            self.__draw_scan_series(plots, channels, series)
        figure.set_segmentation(channels, raw, labels)

        for curve in (figure.fitChebyPlot, figure.fitChebyPlotShadow):
            if fit is None:
                curve.setData([])
            else:
                curve.setData(fit.channels, fit.fit.baseline)
        stack_figure = self.scanStacker.newStackedFigure
        if fit is None:
            stack_figure.spectrumToStackPlot.setData([])
        else:
            stack_figure.spectrumToStackPlot.setData(np.arange(fit.contribution.size), fit.contribution)
        stack_figure.stackPlot.setData(np.arange(stack.size), stack)

    def _draw_scan_diagnostics(self, scan_number, bbc):
        self.scanStacker.setVline(self.data.mergedTimeTab[scan_number])
        pair = slice(2 * scan_number, 2 * scan_number + 2)
        bbc_index = bbc - 1
        self.scanStacker.setDots(
            self.data.timeTab[pair],
            self.data.tsysTab[bbc_index, pair],
            self.data.zTab[pair],
            self.data.totalFluxTab[bbc_index, scan_number],
        )

    def __plotTimeInfo(self, *, bbc=None):
        '''
        It plots info about Tsys vs time and total flux vs time
        It is meant to be called only once per pol
        '''
        bbc_index = (self.actualBBC if bbc is None else bbc) - 1
        tmptsys = []
        tmptime = []
        for i in self.data.tsysTab:
            tmptsys.extend(i)
            tmptime.extend(self.data.timeTab)

        self.scanStacker.newOtherPropsFigure.tsysPlot.setData(tmptime, tmptsys)
        self.scanStacker.newOtherPropsFigure.actualTsysPlot.setData(self.data.timeTab, self.data.tsysTab[bbc_index])

        for i in range(len(self.data.totalFluxTab[bbc_index])):
            if not self.timeInfoAlreadyPlotted:
                self.scanStacker.newOtherPropsFigure.appendToTotalFluxPool(self.data.mergedTimeTab[i], self.data.totalFluxTab[bbc_index][i])
            else:
                self.scanStacker.newOtherPropsFigure.setDataForIndex(i, self.data.mergedTimeTab[i], self.data.totalFluxTab[bbc_index][i])
        self.timeInfoAlreadyPlotted = True

    def display_caltab_prompt(self, text: str) -> None:
        """Offer a calibration table download when coverage needs attention."""
        if not self.calibrate:
            return
        dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning,
                                        "Calibration coverage", text, parent=self)
        download = dialog.addButton("Download caltabs", QtWidgets.QMessageBox.ButtonRole.ActionRole)
        skip = dialog.addButton("Skip calibration download", QtWidgets.QMessageBox.ButtonRole.RejectRole)
        dialog.setEscapeButton(skip)
        dialog.exec()
        if dialog.clickedButton() == download:
            self.download_caltabs()

    def display_message(self, text: str) -> None:
        msgBox = QtWidgets.QMessageBox(self)
        msgBox.setWindowTitle("Message")
        msgBox.setTextFormat(QtCore.Qt.TextFormat.PlainText)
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

    def _next_pending(self):
        decisions = self.data.scans_proceed
        for offset in range(1, len(decisions)):
            index = (self.actualScanNumber + offset) % len(decisions)
            if decisions[index] == "NOT_PROCEEDED":
                self.__navigate_scan(offset)
                return

    def __navigate_scan(self, step: int) -> None:
        if self.data is None or not self.scanStacker.isVisible():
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
            baseline = self._scan_preview.baseline if self._scan_preview is not None else None
            self.data.addToStack(self.actualScanNumber, baseline=baseline)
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
        if self._revision_view and self.data.has_editable_final:
            ranges = self._reduction_view_state().ranges
            self._show_summary_view()
            self.__show_final_spectrum(autorange="final_edit" not in ranges)
            restore_ranges({"final_edit": self.polEnd.newPolEndFig.pSpec}, ranges)
            return
        try:
            self.data.calculateSpectrumFromStack(self.data.selection.polarization)
        except ValueError as exc:
            self.display_message(str(exc))
            return

        self._show_summary_view()
        self.polEnd.setPolyFitMode()
        self.polEnd.fitBoundChannels = []
        self.polEnd.removeChannelsTab = []
        self.data.available_calibration.pop(self.data.selection.polarization, None)
        self.__set_available_coefficient(None)
        if self.calibrate:
            if self._revision_view and not self.data.revision_needs_calibration:
                self.__prepare_table_calibration()
            else:
                self.__apply_table_calibration()
        self.__show_final_spectrum()
        self.data.revision_needs_calibration = False

    def _show_summary_view(self):
        self.active_entry.stage = Stage.SUMMARY
        self.scanStacker.hide()
        self.polEnd.newPolEndFig.reset_curve_visibility()
        self.polEnd.show()
        (self.changeBbcLhc if self.lhcReduction else self.changeBbcRhc).setEnabled(False)
        self._update_context()

    def __set_available_coefficient(self, coefficient):
        if self.lhcReduction:
            self.data.calCoeffLHC = coefficient
        else:
            self.data.calCoeffRHC = coefficient

    def __prepare_table_calibration(self):
        if not self.data.supports_table():
            return False
        try:
            table, source = self.data.prepare_table_calibration(self.lhcReduction, use_nearest=True)
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            return False
        if source.method == "ENDPOINT":
            self.statusBar().showMessage(self._endpoint_message(self.data, source, table))
        return True

    def _calibration_table_samples(self):
        source = self.data.applied_provenance[self.data.selection.polarization]
        if source is not None and source.table_samples is not None:
            return source.table_samples
        if not self.calibrate or not self.data.supports_table():
            return (), ()
        try:
            index = self.data.findProperCaltabIndex()
        except ValueError:
            return (), ()
        if index is None:
            return (), ()
        table = self.data.caltabs[index]
        pol_index = self.data.selection.index
        if source is not None and source.epochs is not None and (
            source.table, source.checksum, source.generation
        ) != (table.identities[pol_index], table.checksums[pol_index], table.generation):
            return (), ()
        return table.samples(self.lhcReduction)

    @staticmethod
    def _endpoint_message(session, source, table):
        pol = session.selection.polarization
        epochs, _ = table.samples(pol == "LHC")
        coefficient, _ = session.available_calibration[pol]
        return (
            f"{pol} coverage MJD {epochs[0]:g}–{epochs[-1]:g}. "
            f"Nearest available factor {coefficient:g} Jy/K at MJD {source.epochs[0]:g}."
        )

    def __apply_table_calibration(self):
        if self.__prepare_table_calibration():
            try:
                self.data.calibrate(self.lhcReduction)
            except ValueError as exc:
                self.statusBar().showMessage(str(exc))

    def _show_calibration_warning(self, message):
        self.calibration_warning_label.setText(message)
        self.calibration_warning_label.setVisible(bool(message))

    def _calibration_coverage_warning(self):
        pol = self.data.selection.polarization
        date = self.data.obs.mjd
        if not np.isfinite(date):
            return ""
        source = self.data.applied_provenance[pol]
        endpoint_used = source is not None and source.method == "ENDPOINT"
        if source is not None and source.coverage is not None:
            lower, upper = source.coverage
        elif endpoint_used:
            return (
                f"{pol}: observation MJD {date:.6f} is outside calibration coverage. "
                f"Applied factor from MJD {source.epochs[0]:.6f}."
            )
        else:
            epochs, _ = self._calibration_table_samples()
            if not len(epochs):
                return ""
            lower, upper = epochs[0], epochs[-1]
        if lower <= date <= upper:
            return ""
        message = (
            f"{pol}: observation MJD {date:.6f} is outside calibration coverage "
            f"({lower:.6f}–{upper:.6f})."
        )
        if endpoint_used:
            coefficient = self.data.applied_coefficients[pol]
            message += f" Applied {coefficient:g} Jy/K from MJD {source.epochs[0]:.6f}."
        return message

    def _show_support(self, support, origin):
        warning = "Review extrapolation · " if support.risky else ""
        self.statusBar().showMessage(
            f"{warning}{origin} · order {support.order} · {support.count}/{support.size} channels "
            f"within {support.first}–{support.last} · {support.outside_fraction:.1%} extrapolated"
        )

    def __show_final_spectrum(self, *, autorange=True):
        from ncu_salsa_rt4.reduction import channel_mask, final_spectrum_noise

        pol = 'LHC' if self.lhcReduction else 'RHC'
        coefficient = self.data.applied_coefficients[pol]
        available = self.data.calCoeffLHC if self.lhcReduction else self.data.calCoeffRHC
        axis = self.data.velTab[self.actualBBC - 1]
        result = self.data.finalFitRes
        self.polEnd.context_label.setText(f"{pol} · BBC {self.actualBBC}")
        noise = final_spectrum_noise(result)
        unit = "K" if coefficient is None else "Jy"
        value = f"{noise:.4g} {unit}" if np.isfinite(noise) else "Unavailable"
        self.polEnd.noise_label.setText(f"Pooled noise σ · {value}")
        proposal = self.data.final_proposal
        original, labels, notes = None, None, []
        if self.data.original_final_input is not None:
            original_bbc, spectrum = self.data.original_final_input
            if original_bbc == self.actualBBC:
                original, labels = spectrum, proposal.labels
            else:
                notes.append(f"Original segmentation belongs to BBC {original_bbc}.")
        if proposal is not None and proposal.reason:
            notes.append(proposal.reason)
        elif proposal is not None and proposal.labels is None:
            notes.append("This final proposal has no segmentation labels.")
        trace = self.data.final_fit_trace
        coverage = self.data.final_fit_coverage
        if coverage is not None:
            self._show_support(coverage, self.data.final_origin)
        elif "extrapolated" in self.statusBar().currentMessage():
            self.statusBar().clearMessage()
        if proposal is not None and trace is None and not proposal.reason:
            notes.append("No final baseline fit applied.")
        rfi = [interval for edit in self.data.final_edit_steps if not isinstance(edit, BaselineSettings)
               for interval in edit]
        self.polEnd.newPolEndFig.set_final_review(
            axis, original, labels, trace, 1. if coefficient is None else coefficient,
            result, channel_mask(len(axis), rfi),
        )
        if autorange:
            self.polEnd.plotSpectrum(axis, result)
        else:
            self.polEnd.plotSpectrumWOAutoRange(axis, result)
        lines = notes
        if proposal is not None:
            proposed = ([proposal.rfi] if proposal.rfi else []) + ([proposal.baseline] if proposal.baseline else [])
            for title, edits in (("Original final proposal", proposed),
                                 ("Current final edits", self.data.final_edit_steps)):
                lines.append(title if edits else f"{title} · No spectral edits")
                for edit in edits:
                    if isinstance(edit, BaselineSettings):
                        lines.append(
                            f"Baseline order {edit.order}, edge exclusion {edit.edge_fraction:.3%} per side, "
                            f"zero-based half-open continuum ranges {edit.bounds}"
                        )
                    else:
                        lines.append(f"RFI removal, zero-based inclusive ranges {edit}")
            factor = "K" if proposal.coefficient is None else f"{proposal.coefficient:g} Jy/K"
            lines.append(f"Original calibration · {factor}")
            if proposal.model is not None:
                lines.append(f"Model · {proposal.model.describe()}")
        self.polEnd.context_label.setToolTip("\n".join(lines))
        self.polEnd.setFluxLabel(coefficient)
        source = self.data.applied_provenance[pol]
        self.polEnd.plotCalCoeffsTable(*self._calibration_table_samples())
        self.polEnd.plotUsedCalCoeff(self.data.obs.mjd, coefficient)
        self._show_calibration_warning(self._calibration_coverage_warning())
        self.polEnd.cancelCalibrations.setEnabled(coefficient is not None)
        self.polEnd.useCalibrations.setEnabled(available is not None and (coefficient != available or (
            pol in self.data.available_calibration and source != self.data.available_calibration[pol][1]
        )))
        if self._revision_view:
            self._update_context()


    @QtCore.pyqtSlot()
    def __save_scans_to_json(self):
        if self.data is not None:
            self.__export_json(self.data.export_scans, observation_stem(self.data.obs) + "_scans.json")

    @QtCore.pyqtSlot()
    def __save_final_spectrum_to_json(self):
        if self.data is not None:
            stem = observation_stem(self.data.obs)
            self.__export_json(self.data.export_final_spectrum, f"{stem}_BBC_{self.actualBBC}.json")

    def __export_json(self, export, filename):
        target = self._resolve_destination(self.workspace.output_directory / filename, "JSON")
        if target is None:
            return
        destination, overwrite = target
        try:
            filename = export(destination=destination, overwrite=overwrite)
        except (OSError, ValueError, TypeError) as exc:
            logger.exception("Could not export JSON")
            self.display_message(f"Could not export JSON: {exc}")
        else:
            self.workspace.record_product(self.active_entry, Path(filename))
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
    def __set_edge_exclusion(self):
        if self.data is None:
            return
        percent, accepted = QtWidgets.QInputDialog.getDouble(
            self, "Baseline edge exclusion",
            "Percent excluded per side on subsequent fits (at least one channel)",
            self.data.edge_fraction * 100, 0, 49.999, 3,
        )
        if accepted:
            self.data.set_edge_fraction(round(percent / 100, 5))
            if self.scanStacker.isVisible():
                baseline = self._scan_preview.baseline if self._scan_preview is not None else None
                if baseline is not None:
                    baseline = BaselineSettings(baseline.order, baseline.bounds, self.data.edge_fraction)
                self.__plotScanNo(self.actualScanNumber, baseline=baseline)

    @QtCore.pyqtSlot()
    def __refit_default(self):
        if self.data is None:
            return
        if self.scanStacker.isVisible():
            self.__fitAndPlot(default=True)
        elif self.polEnd.isVisible():
            self.__fitToFinalSpectum(default=True)

    @QtCore.pyqtSlot()
    def __fitAndPlot(self, *, order=None, default=False):
        if self.data is None:
            return
        if not default and not self.scanStacker.intervals.complete():
            self.statusBar().showMessage("Complete both interval bounds.")
            return
        from ncu_salsa_rt4.reduction import default_scan_ranges

        if not default and self.scanStacker.clickedOnce and not self.scanStacker.fitDone:
            self.statusBar().showMessage("Complete the continuum interval before fitting.")
            return
        selection = self.scanStacker.fitBoundsChannels
        origin = "Manual" if not self.scanStacker.fitDone or selection != self.data.fitBoundsChannels else self.data.scan_origin
        if default:
            size = self.data.scan_samples(self.actualBBC, self.actualScanNumber).size
            selection = default_scan_ranges(size, on_off=self.data.isOnOff)
            origin = "Default"
        retained = self._scan_preview.baseline if self._scan_preview is not None else None
        bounds = self.__scan_channel_ranges(selection) if selection else (
            self.data.fitBoundsChannels if retained is None else [list(interval) for interval in retained.bounds]
        )
        if not bounds:
            self.statusBar().showMessage("The selected intervals contain no channel centres.")
            return
        order = self.data.fitOrder if order is None else order
        try:
            fit = self.data.scan_fit(self.actualBBC, order, self.actualScanNumber, bounds)
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.statusBar().showMessage(getattr(exc, "diagnostic", str(exc)))
            return
        self.data.setFitOrder(order)
        self.data.set_scan_fit_bounds(bounds, origin=origin)
        self.scanStacker.setBoundChannels(bounds)
        self.scanStacker.setFitDone()
        baseline = None
        if self._revision_view and self.active_entry.programmatic:
            baseline = BaselineSettings(order, tuple(map(tuple, bounds)), self.data.edge_fraction)
        self.__plotScanNo(self.actualScanNumber, fit, baseline=baseline)

    def __scan_channel_ranges(self, selection):
        size = self.data.scan_samples(self.actualBBC, self.actualScanNumber).size
        return self.scanStacker.selectedChannelRanges(selection, size)

    @QtCore.pyqtSlot()
    def __removeAndPlot(self):
        if self.data is None:
            return
        if not self.scanStacker.intervals.complete():
            self.statusBar().showMessage("Complete both interval bounds.")
            return
        try:
            bounds = self.__scan_channel_ranges(self.scanStacker.removeChannelsTab)
            self.data.remove_channels(self.actualBBC, self.actualScanNumber, bounds)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.scanStacker.setRemoveDone()
        self.__show_scan_decisions()
        baseline = self._scan_preview.baseline if self._scan_preview is not None else None
        self.__plotScanNo(self.actualScanNumber, baseline=baseline)

    @QtCore.pyqtSlot()
    def __cancelRemoval(self):
        if self.data is None: return
        self.data.cancel_removal(self.actualBBC, self.actualScanNumber)
        self.scanStacker.setRemoveDone()
        self.__show_scan_decisions()
        baseline = self._scan_preview.baseline if self._scan_preview is not None else None
        self.__plotScanNo(self.actualScanNumber, baseline=baseline)

    @QtCore.pyqtSlot()
    def __fitToFinalSpectum(self, *, default=False):
        if self.data is None:
            return
        if not default and not self.polEnd.intervals.complete():
            self.statusBar().showMessage("Complete both interval bounds.")
            return
        try:
            ranges = None
            if default:
                from ncu_salsa_rt4.reduction import default_final_ranges
                ranges = default_final_ranges(self.data.finalFitRes.size)
            elif self.polEnd.clickedOnce and not self.polEnd.fitDone:
                self.statusBar().showMessage("Complete the continuum interval before fitting.")
                return
            elif self.polEnd.fitBoundChannels:
                bounds = self.data.convertVelsToChannels(self.actualBBC - 1, self.polEnd.fitBoundChannels)
                if not bounds:
                    self.statusBar().showMessage("The selected intervals contain no velocity samples.")
                    return
                ranges = [(first, last + 1) for first, last in bounds]
            self.data.fitChebyToFinalSpec(self.actualBBC, ranges, origin="Default" if default else "Manual")
        except (ValueError, np.linalg.LinAlgError) as exc:
            self.statusBar().showMessage(getattr(exc, "diagnostic", str(exc)))
            return
        self.polEnd.fitBoundChannels = []
        self.polEnd.setFitDone()
        self.__show_final_spectrum(autorange=False)

    @QtCore.pyqtSlot()
    def __removeOnFinalSpectrum(self):
        if self.data is None:
            return
        if not self.polEnd.intervals.complete():
            self.statusBar().showMessage("Complete both interval bounds.")
            return
        try:
            bounds = self.data.convertVelsToChannels(self.actualBBC - 1, self.polEnd.removeChannelsTab)
            self.data.removeChansOnFinalSpectrum(bounds)
        except ValueError as exc:
            self.display_message(str(exc))
            return
        self.polEnd.setRemoveDone()
        self.__show_final_spectrum(autorange=False)

    @QtCore.pyqtSlot()
    def __cancelChangesOnFinalSpectrum(self):
        if self.data is None: return
        self.data.cancelChangesFinal()
        self.polEnd.setRemoveDone()
        self.__show_final_spectrum(autorange=False)

    def _default_fits_path(self):
        return self.workspace.output_directory / fits_filename(self.data.obs)

    def _choose_destination(self, initial, format_name):
        extension = format_name.lower()
        selected, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, f"Choose {format_name} destination", str(initial),
            f"{format_name} files (*.{extension})",
            options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite,
        )
        if not selected:
            return None
        path = Path(selected)
        return path if path.suffix.casefold() == f".{extension}" else path.with_name(path.name + f".{extension}")

    def _resolve_destination(self, destination, format_name):
        while destination is not None:
            destination = destination.absolute()
            try:
                canonical = destination.resolve()
            except (OSError, RuntimeError) as exc:
                self.display_message(f"Could not resolve {destination}: {exc}")
                destination = self._choose_destination(destination, format_name)
                continue
            owner = self.workspace.product_owner(canonical)
            another_owner = owner is not None and owner != self.active_entry.id
            if self.workspace.is_input_archive(canonical):
                self.display_message(f"{destination} belongs to an input archive. Choose a different destination.")
            elif format_name != "FITS" and another_owner:
                self.display_message(f"{destination} belongs to another workspace product. "
                                     "Choose a different destination.")
            elif (format_name == "FITS" and owner == self.active_entry.id and self._revision_view
                  and not self.active_entry.programmatic):
                return destination, True
            elif destination.exists() or destination.is_symlink():
                buttons = QtWidgets.QMessageBox.StandardButton
                conflict = QtWidgets.QMessageBox(self)
                conflict.setWindowTitle(f"{format_name} destination exists")
                conflict.setTextFormat(QtCore.Qt.TextFormat.PlainText)
                message = f"{destination} already exists."
                if another_owner:
                    message += "\nReplacing this file also removes it from the previous reduction."
                conflict.setText(message)
                choose = conflict.addButton("Choose another destination…", QtWidgets.QMessageBox.ButtonRole.ActionRole)
                replace = conflict.addButton("Replace existing file", QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
                cancel = conflict.addButton(buttons.Cancel)
                conflict.setDefaultButton(choose)
                conflict.setEscapeButton(cancel)
                conflict.exec()
                if conflict.clickedButton() is replace:
                    return destination, True
                if conflict.clickedButton() is not choose:
                    return None
            else:
                return destination, False
            destination = self._choose_destination(destination, format_name)
        return None

    def _set_fits_destination(self):
        entry = self.active_entry
        if entry is not None and self.finishW.isVisible() and entry.fits_path is None:
            selected = self._choose_destination(entry.fits_destination or self._default_fits_path(), "FITS")
            if selected is not None:
                try:
                    if self._publish_active_fits(selected):
                        self.finishW.export_path.setText(str(entry.fits_path))
                except (OSError, VerifyError, TypeError, ValueError) as exc:
                    logger.exception("Could not export FITS")
                    self.display_message(f"Could not export FITS: {exc}")
                self._update_context()
            return
        if entry is not None and self.polEnd.isVisible() and (self._revision_view or not self.lhcReduction):
            selected = self._choose_destination(entry.fits_destination or self._default_fits_path(), "FITS")
            if selected is not None:
                entry.fits_destination = selected
                self._save_workspace()
                self.fits_destination_button.setToolTip(str(selected))

    def _publish_active_fits(self, destination):
        target = self._resolve_destination(destination, "FITS")
        if target is None:
            return False
        destination, overwrite = target
        self.active_entry.fits_destination = destination
        self.workspace.publish_fits(self.active_entry, destination, force_overwrite=overwrite)
        return True

    @QtCore.pyqtSlot()
    def __goToNextPol(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        entry = self.active_entry
        pol = self.data.selection.polarization
        revised = not self._revision_view or pol in self.data.revised_polarizations
        warning = self._calibration_coverage_warning() if revised else ""
        state = self._view_states[entry.id].polarization_views.setdefault(pol, ViewState())
        self._save_reduction_view(state)
        if self._revision_view and not self.data.revised_polarizations:
            self.__finishDataReduction()
            return
        try:
            if self._revision_view:
                self.data.confirm_revision(pol)
                remaining = self.data.unconfirmed_revisions
                if remaining:
                    if revised:
                        self._retain_calibration_warning(pol, warning)
                    self._open_polarization_revision(next(p for p in ("LHC", "RHC") if p in remaining))
                    return
            if self.lhcReduction and not self._revision_view:
                self.data.clearStack(pol="LHC")
            else:
                if not self._publish_active_fits(entry.fits_destination or self._default_fits_path()):
                    return
        except (OSError, VerifyError, TypeError) as exc:
            logger.exception("Could not export FITS")
            self._update_context()
            self.display_message(f"Could not export FITS: {exc}")
            return
        except ValueError as exc:
            self._update_context()
            self.display_message(str(exc))
            return
        if revised:
            self._retain_calibration_warning(pol, warning)
        state.stage = Stage.SCANS
        if entry.status is Lifecycle.COMPLETED:
            root = self._view_states[entry.id]
            root.combined = None
            for view in root.polarization_views.values():
                view.stage = Stage.SCANS
            self.scanStacker.autoThreshold = None
            self.__finishDataReduction()
        else:
            self.__open_scan_polarization("RHC")

    def _retain_calibration_warning(self, pol, warning):
        if warning:
            self.active_entry.calibration_warnings[pol] = warning
        else:
            self.active_entry.calibration_warnings.pop(pol, None)

    def __open_scan_polarization(self, polarization):
        self.data.select_polarization(polarization)
        self.active_entry.export_error = None
        self.actualScanNumber = 0
        self.polEnd.goToNextPol.setText(f"Confirm {polarization}")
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
        if self.data is None or self._revision_view or self.lhcReduction:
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
        entry = self.active_entry
        if (entry is None or self.data.revised_polarizations
                or not (entry.fits_path is not None or entry.stage is Stage.FINAL or self._revision_view)):
            return
        if self._revision_view and self.data.revision_polarization is not None:
            self._save_reduction_view(self._reduction_view_state())
        entry.stage = Stage.FINAL
        self.polEnd.hide()
        self.scanStacker.hide()
        self._revision_view = False
        self.review_final.hide()
        self.review_lhc.hide()
        self.review_rhc.hide()
        state = self._view_states[entry.id]
        if state.combined is None:
            state.combined = self.data.getFinalPols()
        I, V, LHC, RHC = state.combined
        lhc_bbc, rhc_bbc = self.data.bbcs_used
        lhc_grid = self.data.velTab[lhc_bbc - 1]
        rhc_grid = self.data.velTab[rhc_bbc - 1]
        self.finishW.plotPols(lhc_grid, rhc_grid, I, V, LHC, RHC)
        differences = self.data.final_grid_differences()
        entry.grid_warning = "LHC and RHC spectral grids differ." if differences is not None else None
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
        if self.data.saved_calibration["LHC"][0] is not None:
            self.finishW.setYlabel("Flux density (Jy)")
        else:
            self.finishW.setYlabel("Antenna temperature (K)")
        self.finishW.export_path.setText(str(entry.fits_path) if entry.fits_path else "FITS output was replaced or removed.")
        self.finishW.calibration.setText("\n".join(calibration_text(self.data, pol) for pol in ("LHC", "RHC")))
        self.finishW.fig.p.enableAutoRange()
        self.finishW.show()
        restore_ranges({"final": self.finishW.fig.p}, state.ranges)
        self._update_context()

    def _open_polarization_revision(self, polarization):
        entry = self.active_entry
        if entry is None or not (entry.fits_path is not None or self.finishW.isVisible() or self._revision_view):
            return
        root = self._view_states[entry.id]
        if self.finishW.isVisible():
            root.ranges.update(save_ranges({"final": self.finishW.fig.p}))
        elif self._revision_view:
            self._save_reduction_view(self._reduction_view_state())
        self.orderChanger.hide()
        self.calCoeffChanger.hide()
        self.data.open_revision(polarization)
        self._revision_view = True
        self._rebuild_bbc_menus()
        self.scanStacker.set_revision_mode(True)
        state = self._reduction_view_state()
        state.manual_summary.add(polarization)
        if not self.data.has_editable_final:
            state.stage = Stage.SCANS
        self.timeInfoAlreadyPlotted = False
        self.__reset_ui()
        entry.stage = state.stage
        self._restore_view(state)
        self.workspace_back.setFocus()
        self._update_context()

    @QtCore.pyqtSlot()
    def __close_app_from_menu(self):
        self.close()

    @QtCore.pyqtSlot()
    def __returnToScanEdit(self):
        if self.data is None or not self.polEnd.isVisible():
            return
        self._manual_summary.add(self.data.selection.polarization)
        self.active_entry.export_error = None
        self.calCoeffChanger.hide()
        state = self._reduction_view_state()
        state.ranges.update(save_ranges({"final_edit": self.polEnd.newPolEndFig.pSpec}))
        self.__show_scan_stacker()

    @QtCore.pyqtSlot()
    def __cancelFitOrderChange(self):
        self.orderChanger.setVisible(False)

    @QtCore.pyqtSlot()
    def __changeFitOrder(self):
        if self.data is None: return
        order = self.orderChanger.getValue()
        self.orderChanger.setVisible(False)
        if self._revision_view and self.active_entry.programmatic:
            self.__fitAndPlot(order=order)
        else:
            self.data.setFitOrder(order)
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
        if self.data is None or (self._revision_view and polarization != self.data.selection.polarization):
            return
        if self._revision_view and self.actualBBC == index + 1:
            return
        self.data.select_bbc(polarization, index + 1)
        self._save_workspace()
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
            if self._revision_view and self.active_entry.programmatic and self.scanStacker.isVisible():
                self.__fitAndPlot(order=order)
            else:
                self.data.setFitOrder(order)
                self.__updatePlotAfterFitOrderChange()
            if self._revision_view:
                self._update_context()

    @QtCore.pyqtSlot(float)
    def _change_tsys_limit(self, value):
        if self.data is not None:
            self.data.set_tsys_limit(value)
            self.__show_scan_decisions()
            self.__plotScanNo(self.actualScanNumber)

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
            failure = next((check.summary for check in self.data.tsys_checks(self.actualScanNumber)
                            if check.reason), "")
            self.display_message(failure or "No scan passed the automatic selection threshold.")
        return accepted

    def __show_scan_decisions(self, decisions=None):
        if decisions is None:
            decisions = self.data.scans_proceed
        figure = self.scanStacker.newOtherPropsFigure
        figure.setTotalFluxDefaultBrush()
        for index, status in enumerate(decisions):
            if status == 'ADDED':
                figure.setTotalFluxStacked(index)
            elif status == 'DISCARDED':
                figure.setTotalFluxDiscarded(index)


    def _show_calibration_freshness(self):
        checked, updated = self._calibration_cache.freshness()
        for action, label, date in ((self._calibration_checked_a, "Last successful remote check", checked),
                                    (self._calibration_updated_a, "Last table update", updated)):
            display = date.strftime("%Y-%m-%d %H:%M UTC") if date else "Unknown"
            action.setText(f"{label}: {display}")

    def _set_calibration_updates(self, enabled):
        if not self.preferences.save_calibration_updates(enabled):
            self.statusBar().showMessage("Could not save calibration update preference.")
        if enabled:
            self.start_calibration_updates()
        else:
            self._calibration_timer.stop()

    def start_calibration_updates(self):
        self._schedule_calibration_check(timedelta(0))

    def _schedule_calibration_check(self, delay):
        if self.auto_caltabs_a.isChecked() and self.isVisible() and not self._close_after_refresh:
            self._calibration_timer.start(ceil(delay.total_seconds() * 1000))

    def _check_calibration_updates(self):
        if (not self.auto_caltabs_a.isChecked() or not self.isVisible()
                or self._close_after_refresh or self._close_after_model_operation):
            return
        if self._loading or self._calibration_worker is not None or self._calibration_import_open:
            self._schedule_calibration_check(timedelta(minutes=1))
            return
        self._start_calibration_update(CalibrationUpdate(self._calibration_cache, self, automatic=True), None)

    @QtCore.pyqtSlot()
    def download_caltabs(self):
        if self._calibration_worker is not None or self._calibration_import_open:
            return
        cache, session = self._calibration_update_target()
        self._start_calibration_update(CalibrationUpdate(cache, self), session)

    def _calibration_update_target(self):
        entry = self.active_entry
        session = entry.session if entry is not None and entry.status is Lifecycle.IN_PROGRESS else None
        cache = self.data._calibration_service() if self.data is not None else self._calibration_cache
        return cache, session

    @QtCore.pyqtSlot()
    def load_caltabs_manually(self):
        if self._calibration_worker is not None or self._calibration_import_open:
            return
        self._calibration_import_open = True
        try:
            self._prepare_caltab_import()
        finally:
            self._calibration_import_open = False

    def _prepare_caltab_import(self):
        cache, session = self._calibration_update_target()
        directory = QtWidgets.QFileDialog.getExistingDirectory(self, "Select calibration table directory")
        if not directory:
            return
        try:
            prepared = cache.prepare_import(directory)
        except (OSError, ValueError) as exc:
            self.display_message(f"Calibration import failed. {exc}")
            return
        lines = []
        for band in prepared["bands"]:
            low, high = band["bounds_ghz"]
            lines.append(f"{band['label']} ({low:g}–{high:g} GHz)")
            for pol, member in zip(("LHC", "RHC"), band["tables"], strict=True):
                first, last = member["coverage_mjd"]
                lines.append(f"{pol} {member['name']}   MJD {first:.6f}–{last:.6f}")
            lines.append("")
        lines.append("Import these calibration tables?")
        if self._confirm("Load caltabs manually", "\n".join(lines)):
            self._start_calibration_update(CalibrationUpdate(cache, self, prepared_import=prepared), session)

    def _start_calibration_update(self, worker, session):
        self._calibration_session = session
        self._calibration_worker = worker
        worker.completed.connect(self.__calibration_updated)
        worker.finished.connect(self.__calibration_update_finished)
        self.download_caltabs_a.setEnabled(False)
        self.load_caltabs_a.setEnabled(False)
        if not worker.automatic:
            self.statusBar().showMessage("Updating calibration tables…")
        worker.start()

    def _detach_calibration_session(self, session):
        if self._calibration_session is session:
            self._calibration_session = None

    @QtCore.pyqtSlot(object, str)
    def __calibration_updated(self, tables, error):
        manual = self._calibration_worker.prepared_import is not None
        if not manual and tables is not None:
            self._schedule_calibration_check(CHECK_INTERVAL)
        session = self._calibration_session
        if self._close_after_refresh:
            return
        if manual and tables is None:
            self.display_message(f"Calibration import failed. {error}")
            return
        entry = None
        if session is not None:
            entry = next((entry for entry in self.workspace.entries.values() if entry.session is session), None)
        if tables is None:
            message = f"Calibration update failed. {error}"
            if session is not None:
                message += (" Existing calibration tables remain available." if session.caltabs
                            else " Automatic calibration is unavailable.")
            if entry is not None and entry is not self.active_entry:
                self._view_states[entry.id].status_message = message
            if self.active_entry is None or self.active_entry is entry:
                self.statusBar().showMessage(message)
            return
        if entry is None or entry.status is not Lifecycle.IN_PROGRESS:
            self.statusBar().showMessage("Calibration cache updated for future observations.")
            return
        session.replace_calibration_tables(tables)
        if entry is not self.active_entry:
            state = self._view_states[entry.id]
            if session.revision_polarization is not None:
                state = state.polarization_views[session.revision_polarization]
            state.status_message = "Calibration tables updated."
            if entry.stage is Stage.SUMMARY and session.supports_table():
                lhc = session.selection.polarization == "LHC"
                try:
                    table, source = session.prepare_table_calibration(lhc, use_nearest=True)
                except ValueError as exc:
                    state.status_message = f"Calibration tables updated. {exc}"
                else:
                    if source.method == "ENDPOINT":
                        state.status_message += " " + self._endpoint_message(session, source, table)
            if self.active_entry is None:
                self.statusBar().showMessage(f"Calibration tables updated for {entry.filename}.")
            return
        self.statusBar().showMessage("Calibration tables updated.")
        if self.polEnd.isVisible():
            plots = self._plots()
            ranges = save_ranges(plots)
            self.__prepare_table_calibration()
            detail = self.statusBar().currentMessage()
            if detail != "Calibration tables updated.":
                self.statusBar().showMessage(f"Calibration tables updated. {detail}")
            self.__show_final_spectrum()
            restore_ranges(plots, ranges)

    @QtCore.pyqtSlot()
    def __calibration_update_finished(self):
        worker = self._calibration_worker
        self._calibration_worker = None
        self._calibration_session = None
        if worker.automatic:
            self._schedule_calibration_check(worker.next_check or RETRY_INTERVAL)
        worker.deleteLater()
        self.download_caltabs_a.setEnabled(True)
        self.load_caltabs_a.setEnabled(True)
        if self._close_after_refresh:
            self.close()

    def __updateLabel(self):
        if self.data is not None and self._scan_preview is not None:
            rms = self.fit_rms
            snr = self._scan_preview.snr
            checks = self.data.tsys_checks(self.actualScanNumber)
            with QtCore.QSignalBlocker(self.scanStacker.tsysLimit):
                self.scanStacker.tsysLimit.setValue(self.data.max_tsys_k or 0)
            status = self.scanStacker.tsysStatus
            status.setToolTip("\n".join(check.summary for check in checks))
            status.setText("\n".join(
                f"#{c.reading.scan_index + 1} {c.reading.measured_k:g} / {c.limit_k:g} K "
                f"({c.origin}) {c.reason}" for c in checks
            ))
            tsys = self.data.tsysTab[:, 2*self.actualScanNumber:2*self.actualScanNumber + 2].mean(axis=1)
            decisions = self.data.scans_proceed
            pending = decisions.count("NOT_PROCEEDED")
            current = decisions[self.actualScanNumber]
            self.scanStacker.context_label.setText(
                f"{self.data.selection.polarization} · BBC {self.actualBBC} · Pair {self.actualScanNumber + 1}/{len(decisions)}"
            )
            self.scanStacker.progress.setText(
                f"{SCAN_DECISIONS[current]} · {len(self.data.scansInStack)} accepted\n"
                f"{len(decisions) - pending} decided · {pending} pending"
            )
            self.scanStacker.next_pending.setEnabled(pending > int(current == "NOT_PROCEEDED"))
            self.scanStacker.removeFromStack.setEnabled(current == "ADDED")
            baseline = self._scan_preview.baseline
            order = self.data.fitOrder if baseline is None else baseline.order
            self.scanStacker.setLabel(self.mode, order, round(rms,3), self.actualScanNumber+1, len(self.data.obs.mergedScans), round(snr,3), tsys, self.actualBBC)
            if self._revision_view:
                decision = SCAN_DECISIONS[self.data.scans_proceed[self.actualScanNumber]]
                details = [f"{decision} · {len(self.data.scansInStack)} accepted"]
                reason = self.data.scan_rejection_reason(self.actualScanNumber)
                if reason:
                    details.append(reason)
                proposal = self.data.scan_proposal(self.actualScanNumber)
                if proposal is not None:
                    original = "accepted" if proposal.accepted else "rejected"
                    details.append(f"Original proposal: {original}")
                    if proposal.reason and proposal.reason != reason:
                        details.append(proposal.reason)
                    if self.data.scan_was_overridden(self.actualScanNumber):
                        details.append("Edited in review")
                self.scanStacker.revision_details.setText("\n".join(details))
                bounds = self.data.fitBoundsChannels if baseline is None else baseline.bounds
                fraction = self.data.edge_fraction if baseline is None else baseline.edge_fraction
                rfi = self.data.scan_rfi_edits(self.actualScanNumber)
                self.scanStacker.revision_details.setToolTip(
                    f"Preview continuum (one-based inclusive): {bounds}\n"
                    f"Edge exclusion: {fraction:.3%} per side (minimum one channel)\n"
                    f"Applied scan RFI (one-based inclusive): {rfi or 'None'}"
                    + (f"\nModel · {proposal.model.describe()}"
                       if proposal is not None and proposal.model is not None else "")
                )

    def change_mode(self, request):
        entry = self.active_entry
        if self._loading:
            return
        if entry is None:
            self._default_on_off = request
            self._save_workspace()
            return
        self.mode_actions[entry.on_off].setChecked(True)
        if entry.on_off is request:
            return
        previous = self.data
        changed = resolve(request, previous.detection).effective != previous.mode_choice.effective
        pending = not self.scanStacker.fitDone or not self.scanStacker.removeDone or self.scanStacker.clickedOnce
        if changed and (pending or previous.has_mode_work or entry.stage is not Stage.SCANS) and not self._confirm(
            "Change observing mode", "Discard scan decisions, edits, calibration and results and restart "
            "from the original pairs? Published FITS files will be kept."
        ):
            return
        try:
            candidate = previous.with_mode(request)
            if changed:
                candidate.scan_fit(candidate.actualBBC, candidate.fitOrder, 0)
        except Exception as exc:
            self.display_message(f"Could not change observing mode: {exc}")
            return
        entry.on_off = request
        entry.mode_override = True
        if changed:
            self._detach_calibration_session(previous)
            self.workspace.reset(entry)
            entry.session = candidate
            self._view_states[entry.id] = ViewState()
            self.orderChanger.hide()
            self.calCoeffChanger.hide()
            self.advanced_properties_view.hide()
            self._bind_entry(entry, fresh=True)
        else:
            self._update_context()

    @QtCore.pyqtSlot()
    def __show_advanced_information_widget(self):
        if self.data is not None:
            self.advanced_properties_view.show()

    @QtCore.pyqtSlot()
    def __show_about_widget(self):
        self.about_view.setVisible(True)

    @QtCore.pyqtSlot()
    def __show_help_dialog(self):
        self.help_view.setVisible(True)
