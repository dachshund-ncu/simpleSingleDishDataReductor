from pathlib import Path
from threading import Event
from time import monotonic
from types import SimpleNamespace

import numpy as np
import pytest
from astropy.io import fits

from simpleSingleDishDataReductor.data import exports
from simpleSingleDishDataReductor.data.caltabClass import caltab
from simpleSingleDishDataReductor.data.workspace import Lifecycle, Stage


@pytest.fixture(scope="module")
def workspace_app():
    # Keep Qt alive across plot creation and destruction. Each test owns its windows.
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def workspace_gui(workspace_app, tmp_path, monkeypatch):
    from PyQt6 import sip

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = workspace_app
    windows, calls, messages = [], [], []
    archives = [str(tmp_path / filename) for filename in ("alpha.tar.bz2", "beta.tar.bz2", "gamma.tar.bz2")]

    for archive in archives:
        Path(archive).touch()

    def read(filename, on_off):
        calls.append((filename, on_off))
        channel = np.arange(4096.)
        mjd = 60000.
        pairs = []
        scans = []
        for pair in range(3):
            values = np.array([
                channel / 16 + (pair + bbc + 1) * np.sin(channel / (3 + bbc))
                for bbc in range(4)
            ])
            pairs.append(SimpleNamespace(pols=values, backupPols=values.copy(), mjd=mjd + pair / 1440))
            for _ in range(2):
                scans.append(SimpleNamespace(
                    sourcename="Same source", isotime="2023-02-25T00:00:00",
                    mjd=mjd + len(scans) / 1440, NNch=len(channel),
                    rest=np.arange(6600., 6604.), bw=np.full(4, 4.), vlsr=np.arange(4.),
                    tsys=np.full(4, 1000. * (pair + 1)), AZ=45., EL=60.,
                    rah=1, ram=2, ras=3, decd=4, decm=5, decs=6,
                ))
        return SimpleNamespace(scans=scans, mergedScans=pairs, mjd=mjd, isOnOff=on_off)

    monkeypatch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", read)
    monkeypatch.setattr(mainWindowWidget, "display_message", lambda _, message: messages.append(message))
    monkeypatch.setattr(mainWindowWidget, "display_caltab_prompt", lambda *_: None)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def open_window(paths=None, *, calibrate=False, history=None):
        window = mainWindowWidget(
            target_filenames=archives if paths is None else paths, calibrate=calibrate,
            output_directory=tmp_path, preferences=BbcPreferences(tmp_path / "preferences.ini"), history=history,
        )
        monkeypatch.setattr(window, "_confirm", lambda *_: True)
        windows.append(window)
        app.processEvents()
        return window

    yield SimpleNamespace(open=open_window, app=app, archives=archives, calls=calls, messages=messages)
    for window in windows:
        if window._model_dialog is not None and window._model_dialog.busy:
            wait_for_model_operation(window._model_dialog)
        window.close()
        app.processEvents()
        sip.delete(window)


def select_row(window, index):
    view = window.startup_view
    view.table.setCurrentCell(index, 0)
    view.open.click()


def test_interactive_scan_science_and_refit_boundaries(workspace_gui, monkeypatch):
    from legacy_numerics import fit_rms
    from ncu_salsa_rt4 import reduction

    from simpleSingleDishDataReductor.data import salsa_backend

    calls = {name: [] for name in ("prepare_observation", "fit_scan_residual", "fold_frequency_switch",
                                   "interpolate_channels", "fit_rms", "peak_snr")}

    def observe(module, name):
        original = getattr(module, name)

        def invoke(*args, **kwargs):
            result = original(*args, **kwargs)
            calls[name].append((args, result))
            return result

        monkeypatch.setattr(module, name, invoke)

    observe(salsa_backend, "prepare_observation")
    for name in tuple(calls)[1:]:
        observe(reduction, name)

    window = workspace_gui.open()
    assert not calls["prepare_observation"]
    select_row(window, 0)
    session = window.data
    bbc = session.actualBBC
    prepared = session.prepared_observation
    original = prepared.pair(0).row(bbc).copy()
    assert len(calls["prepare_observation"]) == len(calls["fit_scan_residual"]) == 1
    assert np.shares_memory(prepared.pair(0).row(bbc), session.obs.mergedScans[0].pols)
    with pytest.raises(ValueError, match="WRITEABLE"):
        session.obs.mergedScans[0].pols.setflags(write=True)

    redraw = window._mainWindowWidget__plotScanNo
    redraw(0)
    assert len(calls["fit_scan_residual"]) == 1
    window.scanStacker.fitBoundsChannels = [[1.1, 200], [220.1, 220.9], [3900, 4096]]
    window._mainWindowWidget__fitAndPlot(order=3)
    assert len(calls["fit_scan_residual"]) == 2
    args, fit = calls["fit_scan_residual"][-1]
    assert args[1:3] == (((2, 200), (3900, 4096)), 3)
    assert window._scan_preview.fit is fit
    assert calls["fit_rms"][-1][0][0] is fit.fit.residual
    assert window._scan_preview.rms == calls["fit_rms"][-1][1]
    assert window._scan_preview.rms == fit_rms(fit.fit.residual)
    assert calls["fold_frequency_switch"][-1][1] is fit.contribution

    window.scanStacker.addToStack.click()
    assert window.actualScanNumber == 1 and len(calls["fit_scan_residual"]) == 3
    assert session.scansInStack == [0]
    assert np.shares_memory(session.stack[0], fit.contribution)
    np.testing.assert_array_equal(window._scan_preview.stack, calls["peak_snr"][-1][0][0])
    assert window._scan_preview.snr == calls["peak_snr"][-1][1]
    window.scanStacker.discardFromStack.click()
    assert session.scans_proceed[1] == "DISCARDED"
    assert window.actualScanNumber == 2 and len(calls["fit_scan_residual"]) == 4
    window._mainWindowWidget__nextScanSlot()
    assert window.actualScanNumber == 0 and len(calls["fit_scan_residual"]) == 5

    window.scanStacker.removeChannelsTab = [[110, 115]]
    window._mainWindowWidget__removeAndPlot()
    first_edit = session.scan_samples(bbc, 0)
    assert not np.array_equal(first_edit, original)
    assert session.scansInStack == [] and session.scans_proceed[0] == "NOT_PROCEEDED"
    assert window.scanStacker.progress.text() == "Pending · 0 accepted\n1 decided · 2 pending"
    assert len(calls["interpolate_channels"]) == 1 and len(calls["fit_scan_residual"]) == 6
    assert calls["fit_scan_residual"][-1][0][0] is first_edit

    window.scanStacker.removeChannelsTab = [[117, 121]]
    window._mainWindowWidget__removeAndPlot()
    assert calls["interpolate_channels"][-1][0][0] is first_edit
    assert len(calls["fit_scan_residual"]) == 7
    assert session.scan_rfi_edits(0) == (((110, 115),), ((117, 121),))
    window._mainWindowWidget__cancelRemoval()
    np.testing.assert_array_equal(session.scan_samples(bbc, 0), original)
    np.testing.assert_array_equal(prepared.pair(0).row(bbc), original)
    assert not session.scan_rfi_edits(0) and len(calls["fit_scan_residual"]) == 8

    window.changeBBCLHCActions[0].trigger()
    assert session.actualBBC == 1
    np.testing.assert_array_equal(calls["fit_scan_residual"][-1][0][0], prepared.pair(0).row(1))
    np.testing.assert_array_equal(session.velTab[0], prepared.bbc(1).grid.velocity_kms)
    assert len(calls["fit_scan_residual"]) == 9
    assert len(calls["prepare_observation"]) == len(workspace_gui.calls) == 1


def test_final_science_paths_preserve_confirmed_product_on_failed_revision(workspace_gui, tmp_path):
    from hashlib import sha256
    from unittest.mock import patch

    from ncu_salsa_rt4 import calibration, reduced_fits, reduction
    from ncu_salsa_rt4.reduced_product import ReducedProduct
    from simpleSingleDishDataReductor.data import salsa_backend

    window = workspace_gui.open()
    select_row(window, 0)
    entry, session = window.active_entry, window.data
    tables = []
    for member in ("CALTAB_L1", "CALTAB_R1"):
        text = "9999 1\n10001 3\n"
        tables.append(dict(name=member, text=text, url=None, sha256=sha256(text.encode()).hexdigest()))
    session.replace_calibration_tables((caltab.from_text("CALTAB_M", (6., 7.), tables, "frozen-generation"),))
    baseline = ((20, 200), (800, 1000))
    path = tmp_path / "finished.fits"

    with (patch.object(reduction, "stack_mean", wraps=reduction.stack_mean) as mean,
          patch.object(reduction, "fit_baseline", wraps=reduction.fit_baseline) as fit,
          patch.object(reduction, "interpolate_channels", wraps=reduction.interpolate_channels) as interpolate,
          patch.object(reduction, "edge_rms", wraps=reduction.edge_rms) as rms,
          patch.object(calibration, "table_calibration", wraps=calibration.table_calibration) as lookup,
          patch.object(calibration, "apply_calibration", wraps=calibration.apply_calibration) as scale,
          patch.object(reduced_fits, "write_reduced_fits", wraps=reduced_fits.write_reduced_fits) as writer):
        session.setFitOrder(2)
        session.addToStack(1)
        session.addToStack(0)
        session.calculateSpectrumFromStack("LHC")
        assert session.scansInStack == [1, 0]
        assert mean.call_count == 1
        assert mean.call_args.args[0] is session.stack
        session.removeChansOnFinalSpectrum(((500, 503),))
        assert interpolate.call_count == 1
        before_baseline = session.finalFitRes.copy()
        session.fitChebyToFinalSpec(session.actualBBC, baseline)
        once = session.finalFitRes.copy()
        session.fitChebyToFinalSpec(session.actualBBC, baseline)
        np.testing.assert_array_equal(session.finalFitRes, once)
        assert len(session.final_edit_steps) == 2
        assert mean.call_count == 1
        np.testing.assert_array_equal(fit.call_args.args[1], before_baseline)
        session.removeChansOnFinalSpectrum(((510, 513),))
        session.fitChebyToFinalSpec(session.actualBBC, baseline)
        assert session.final_edit_steps[:2] == (((500, 503),), ((510, 513),))
        assert len(session.final_edit_steps) == 3
        assert interpolate.call_args.args[0] is not once
        np.testing.assert_array_equal(interpolate.call_args.args[0], before_baseline)
        once = session.finalFitRes.copy()
        assert np.isfinite(session.alternateRMSCalc(once)) and rms.call_count == 1
        _, source = session.prepare_table_calibration()
        assert source.scientific.factor == 2. and lookup.call_count == 1
        session.calibrate()
        session.calibrate(coefficient=3.)
        calibrated_input = scale.call_args.args[0]
        np.testing.assert_array_equal(calibrated_input.samples, once)
        session.calibrate()
        assert scale.call_args.args[0] is calibrated_input
        session.clearStack("LHC")
        session.select_polarization("RHC")
        session.addToStack(0)
        session.calculateSpectrumFromStack("RHC")
        session.calibrate(False, 2.)
        with patch.object(salsa_backend, "fit_scan_row", side_effect=AssertionError("Unexpected scan refit")):
            window.workspace.publish_fits(entry, path)
        product = session._combined_product
        i, v, lhc, rhc = session.getFinalPols()
        assert isinstance(product, ReducedProduct) and writer.call_count == 1
        assert entry.status is Lifecycle.COMPLETED
        assert writer.call_args.args[0] is product and "profile" not in writer.call_args.kwargs
        np.testing.assert_array_equal(i, lhc / 2 + rhc / 2)
        np.testing.assert_array_equal(v, (rhc - lhc) / 2)

        original = path.read_bytes()
        with patch.object(calibration, "apply_calibration", side_effect=AssertionError("Recalibrated on reopen")):
            session.open_revision("LHC")
            np.testing.assert_array_equal(session.finalFitRes, lhc)
        session.calibrate(coefficient=4.)
        session.confirm_revision("LHC")
        with patch.object(reduced_fits, "write_reduced_fits", side_effect=OSError("staged write failed")) as failed:
            with pytest.raises(OSError, match="staged write failed"):
                window.workspace.publish_fits(entry, path, force_overwrite=True)
            failed.assert_called_once()
            assert isinstance(failed.call_args.args[0], ReducedProduct) and "profile" not in failed.call_args.kwargs
        assert path.read_bytes() == original
        assert session._combined_product is product
        assert entry.status is Lifecycle.IN_PROGRESS and window.workspace.product_owner(path) == entry.id
        window.workspace.publish_fits(entry, path, force_overwrite=True)
        assert entry.status is Lifecycle.COMPLETED
        assert session._combined_product.rhc is product.rhc
        with fits.open(path) as hdus:
            assert hdus[1].header["CALCOEF1"] == 4.
            assert hdus[1].header["CALCOEF2"] == 2.


def accept_and_summarize(window):
    data = window.data
    data.fitBoundsChannels = [[1, 18], [42, 64]]
    data.setFitOrder(2)
    window.scanStacker.addToStack.click()
    window.scanStacker.discardFromStack.click()
    window.scanStacker.finishPol.click()
    assert window.polEnd.isVisible()


def finish_observation(window, *, manual=False):
    for pol in ("LHC", "RHC"):
        assert window.data.selection.polarization == pol
        accept_and_summarize(window)
        if manual:
            window.polEnd.setManualCal.click()
            window.calCoeffChanger.setText(2. if pol == "LHC" else 3.)
            window.calCoeffChanger.apply.click()
        window.polEnd.goToNextPol.click()


@pytest.fixture(params=[None, "DejaVu Sans"], ids=["system-font", "dejavu-sans"])
def narrow_layout_font(request, workspace_gui):
    from PyQt6.QtGui import QFont

    app = workspace_gui.app
    original = app.font()
    if request.param is not None:
        # Match the 12 px DejaVu Sans metrics that exposed the CI width limits.
        font = QFont(request.param)
        font.setPixelSize(12)
        app.setFont(font)
    try:
        yield
    finally:
        app.setFont(original)


def assert_buttons_fit(container, buttons):
    from PyQt6.QtCore import QRect

    occupied = []
    for button in buttons:
        assert button.isVisible()
        assert button.width() >= button.sizeHint().width()
        assert button.height() >= button.sizeHint().height()
        bounds = QRect(button.mapTo(container, button.rect().topLeft()), button.size())
        assert container.rect().contains(bounds)
        assert all(not bounds.intersects(other) for other in occupied)
        occupied.append(bounds)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.usefixtures("narrow_layout_font")
def test_reduction_panels_and_single_row_summary_navigation(workspace_gui, theme):
    from PyQt6.QtGui import QColor
    from PyQt6.QtWidgets import QPushButton

    from simpleSingleDishDataReductor.UI.appearance import COLORS

    window = workspace_gui.open()
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    select_row(window, 0)
    scan = window.scanStacker
    workspace_gui.app.processEvents()
    def check_panels(stage, *contents):
        assert stage.property("appSurface") is None
        surface = scan.plots.widget() if stage is scan else stage
        panels = {content.parentWidget() for content in contents}
        assert len(panels) == len(contents)
        for width in (1600, 800):
            window.resize(width, 900)
            workspace_gui.app.processEvents()
            assert window.width() == width
            for panel in panels:
                assert surface.rect().contains(panel.geometry())
                assert all(not panel.geometry().intersects(other.geometry()) for other in panels - {panel})
        for panel in panels:
            assert panel.isVisible() and panel.parentWidget() is surface
            assert panel.property("appSurface") == "panel"
            pixmap = panel.grab()
            scale = pixmap.devicePixelRatio()
            assert pixmap.toImage().pixelColor(round(panel.width() / 2 * scale), round(2 * scale)) == QColor(
                COLORS[theme]["panel"]
            )

    check_panels(scan, scan.newScanFigure, scan.newOtherPropsFigure, scan.newStackedFigure, scan.labelsWidget)
    assert scan.leftWidget.parentWidget() is scan
    assert scan.leftWidget.property("appSurface") is None

    accept_and_summarize(window)
    summary = window.polEnd
    workspace_gui.app.processEvents()
    check_panels(summary, summary.newPolEndFig, summary.calCoeffFig)
    assert summary.leftWidget.parentWidget() is summary
    assert summary.leftWidget.property("appSurface") is None
    window.polEnd.goToNextPol.click()
    accept_and_summarize(window)
    window.context_label.setText("Long observation name " * 40)
    window.export_error_label.setText("FITS export failed. " * 20)
    window.export_error_label.show()
    header = window.context_bar
    controls = [button for button in header.findChildren(QPushButton) if button.isVisible()]
    assert window.workspace_back in controls
    assert window.workspace_back.property("role") == "primary"
    assert window.polEnd.backToPol in controls
    assert window.fits_destination_button in controls
    heights = []
    widths = []
    for width in (1600, 800):
        window.resize(width, 900)
        workspace_gui.app.processEvents()
        heights.append(header.height())
        widths.append(window.context_label.width())
        assert_buttons_fit(header, controls)
        assert all(abs(button.mapTo(header, button.rect().center()).y() - header.rect().center().y()) <= 1
                   for button in controls)
        assert window.export_error_label.geometry().top() > header.geometry().bottom()
    assert heights[0] == heights[1]
    assert widths[0] > widths[1] > 0
    assert window.context_label.fontMetrics().horizontalAdvance(window.context_label.text()) > widths[1]
    summary.goToNextPol.click()
    workspace_gui.app.processEvents()
    combined = window.finishW
    check_panels(combined, combined.fig, combined.calibration)
    assert combined.export_path.parentWidget() is combined.calibration.parentWidget()
    assert_buttons_fit(header, (window.workspace_back, combined.show_lhc, combined.show_rhc,
                                combined.properties, combined.endDataReduction))
    assert window.context_label.contentsRect().width() >= window.context_label.fontMetrics().horizontalAdvance("…")


def test_lazy_selection_duplicate_add_and_retry(workspace_gui, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QFileDialog

    gui = workspace_gui
    window = gui.open()
    first, second, third = window.workspace.entries.values()
    assert window.startup_view.isVisible()
    assert gui.calls == []
    window.startup_view.table.setCurrentCell(1, 0)
    window.startup_view.mode.setCurrentIndex(1)
    assert second.on_off and not first.on_off
    window.startup_view.table.setCurrentCell(0, 0)
    window.activateWindow()
    window.startup_view.table.setFocus()
    gui.app.processEvents()
    QTest.keyClick(window.startup_view.table, Qt.Key.Key_Return)
    assert gui.calls == [(gui.archives[0], False)]
    first_session = window.data
    QTest.keyClick(window, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert window.startup_view.isVisible()
    select_row(window, 1)
    assert gui.calls[-1] == (gui.archives[1], True)
    assert first.session is first_session and third.session is None
    extra = str(Path(gui.archives[0]).with_name("additional.tar.bz2"))
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args: ([gui.archives[0], extra], ""))
    window.load_file_menu_a.trigger()
    assert "Already in the workspace" in window.statusBar().currentMessage()
    assert len(window.workspace.entries) == 4 and len(gui.calls) == 2

    with monkeypatch.context() as patch:
        def unreadable(*args):
            raise OSError("Unreadable archive")

        patch.setattr(window, "_load_session", unreadable)
        select_row(window, 2)
        assert window.startup_view.isVisible()
        assert third.load_error == "Unreadable archive"
        assert third.status is Lifecycle.NOT_STARTED
        assert "Retry" in window.startup_view.open.text().replace("&", "")
        assert first.session is first_session
    select_row(window, 2)
    assert third.status is Lifecycle.IN_PROGRESS
    assert third.load_error is None


def test_first_observation_never_shows_an_error_banner(workspace_gui):
    from PyQt6.QtCore import QEvent, QObject
    from PyQt6.QtWidgets import QLabel

    shown_banners = []

    class BannerObserver(QObject):
        def eventFilter(self, widget, event):
            if (event.type() == QEvent.Type.Show and isinstance(widget, QLabel)
                    and widget.objectName() == "gridWarning"):
                shown_banners.append(widget.text())
            return False

    gui = workspace_gui
    observer = BannerObserver()
    gui.app.installEventFilter(observer)
    try:
        window = gui.open(gui.archives[:1])
    finally:
        gui.app.removeEventFilter(observer)
    assert gui.calls == [(gui.archives[0], False)]
    assert window.scanStacker.isVisible()
    assert gui.messages == []
    assert shown_banners == []


def test_archive_loading_feedback_is_visible_during_read(workspace_gui, monkeypatch):
    from PyQt6.QtWidgets import QProgressBar

    window = workspace_gui.open()
    first, *_ = window.workspace.entries.values()
    load = window._load_session
    attempts = []
    errors = []

    def observe_loading(archive, *options):
        assert window.loading_notice.isVisible()
        assert window.export_error_label.isHidden()
        assert window.export_error_label.text() == ""
        assert window.calibration_warning_label.isHidden()
        assert window.calibration_warning_label.text() == ""
        assert window.loading_archive.text() == first.filename
        progress = window.loading_notice.findChild(QProgressBar, "archiveLoadingProgress")
        assert progress.isVisible()
        assert (progress.minimum(), progress.maximum()) == (0, 0)
        assert archive == first.archive
        attempts.append(archive)
        if len(attempts) == 1:
            raise OSError("Unreadable archive")
        return load(archive, *options)

    def verify_error(message):
        assert not window.loading_notice.isVisible()
        errors.append(message)

    monkeypatch.setattr(window, "_load_session", observe_loading)
    monkeypatch.setattr(window, "display_message", verify_error)
    window.export_error_label.setText("Stale export error")
    window.export_error_label.show()
    window._show_calibration_warning("Stale calibration warning")
    select_row(window, 0)
    assert window.startup_view.isVisible()
    assert first.load_error == "Unreadable archive"
    assert errors == [f"Could not load {first.filename}: Unreadable archive"]
    select_row(window, 0)
    assert window.scanStacker.isVisible()
    assert not window.loading_notice.isVisible()
    window.workspace_back.click()
    select_row(window, 0)
    assert len(attempts) == 2
    assert len(errors) == 1
    assert not window.loading_notice.isVisible()


def test_review_filter_preserves_auto_scope(workspace_gui, monkeypatch):
    from PyQt6.QtWidgets import QDialog, QPlainTextEdit

    window = workspace_gui.open()
    first, blocked, last = window.workspace.entries.values()
    blocked.automation_error = "No scans accepted for RHC."
    blocked.automation_issue = "RHC · BBC 4 · No accepted pairs"
    view = window.startup_view
    view.set_entries(window.workspace.entries.values())
    view.needs_review.click()
    assert view.entries == [blocked] and view.diagnostics.text() == "Review RHC"
    details = []
    monkeypatch.setattr(QDialog, "exec", lambda dialog: details.append(dialog.findChild(QPlainTextEdit).toPlainText()))
    view.diagnostics.click()
    assert len(details) == 1 and blocked.filename in details[0]
    assert "RHC · BBC 4" in details[0] and "Start manual reduction from LHC" in details[0]
    assert all(entry.session is None for entry in (first, blocked, last))
    view.automation_requested.disconnect()
    calls = []
    view.automation_requested.connect(calls.append)
    view.automate_all.click()
    assert calls == [[first, blocked, last]]
    view.all_observations.click()
    assert view.entries == [first, blocked, last] and view._selected() is blocked


def test_pair_progress_and_next_pending(workspace_gui):
    window = workspace_gui.open()
    select_row(window, 0)
    scan = window.scanStacker
    session = window.data
    session.fitBoundsChannels = [[1, 20], [40, 64]]
    session.setFitOrder(2)
    for pol in ("LHC", "RHC"):
        assert session.selection.polarization == pol
        assert scan.progress.text() == "Pending · 0 accepted\n0 decided · 3 pending"
        scan.addToStack.click()
        assert "1 accepted" in scan.progress.text()
        scan.discardFromStack.click()
        assert scan.progress.text() == "Pending · 1 accepted\n2 decided · 1 pending"
        scan.nextScan.trigger()
        assert scan.progress.text().startswith("Accepted")
        window.workspace_back.click()
        select_row(window, 0)
        assert window.actualScanNumber == 2 and window.data is session
        scan.nextScan.trigger()
        scan.removeFromStack.click()
        assert scan.progress.text() == "Rejected · 0 accepted\n2 decided · 1 pending"
        assert not scan.removeFromStack.isEnabled()
        scan.next_pending.click()
        assert window.actualScanNumber == 2
        scan.nextScan.trigger()
        scan.addToStack.click()
        assert session.scansInStack == [0]
        scan.next_pending.click()
        scan.discardFromStack.click()
        assert window.polEnd.isVisible()
        assert window.polEnd.goToNextPol.text() == f"Confirm {pol}"
        window.workspace_back.click()
        select_row(window, 0)
        assert window.polEnd.isVisible() and session.selection.polarization == pol
        window.polEnd.backToPol.click()
        assert "3 decided · 0 pending" in scan.progress.text()
        assert not scan.next_pending.isEnabled()
        scan.finishPol.click()
        if pol == "LHC":
            window.polEnd.goToNextPol.click()


def test_resume_all_four_stages_without_refitting(workspace_gui, monkeypatch):
    gui = workspace_gui
    window = gui.open()
    first, second, _ = window.workspace.entries.values()
    select_row(window, 0)
    session = window.data

    def suspend_and_resume(stage):
        assert first.stage is stage
        expected_ranges = window._plots()[range_name].viewRange()
        preview = window._scan_preview
        with monkeypatch.context() as patch:
            def unexpected(*args, **kwargs):
                pytest.fail("Resuming should reuse the retained fit and stack preview")

            patch.setattr(session, "scan_fit", unexpected)
            patch.setattr(session, "stack_mean", unexpected)
            window.workspace_back.click()
            select_row(window, 1)
            assert window.data is second.session
            if second.session.fitOrder != 1:
                second.session.fitBoundsChannels = [[1, 25], [35, 64]]
                second.session.setFitOrder(1)
                window.scanStacker.discardFromStack.click()
            assert second.session.scans_proceed[0] == "DISCARDED"
            gui.app.processEvents()
            window.workspace_back.click()
            select_row(window, 0)
            gui.app.processEvents()
        assert window.data is session
        assert first.stage is stage
        assert window._scan_preview is preview
        np.testing.assert_allclose(window._plots()[range_name].viewRange(), expected_ranges, atol=1e-10)

    for polarization in ("LHC", "RHC"):
        assert session.selection.polarization == polarization
        session.fitBoundsChannels = [[1, 20], [40, 64]]
        session.setFitOrder(2)
        window.scanStacker.addToStack.click()
        assert session.scansInStack == [0]
        scan_widget = window.scanStacker
        range_name = "scan_zoom"
        scan_widget.automaticReduction.click()
        scan_widget._scanStackingWidget__makeAfterClickActionOnAutoPlot(1e99)
        scan_widget.newOtherPropsFigure.setTotalFluxDiscarded(0)
        roles = scan_widget.newOtherPropsFigure.amplitude_roles()
        suspend_and_resume(Stage.SCANS)
        assert scan_widget.autoRedMode and scan_widget.autoThreshold == 1e99
        assert scan_widget.newOtherPropsFigure.amplitude_roles() == roles
        scan_widget.removeChannels.click()
        window.scanStacker._scanStackingWidget__makeAfterClickActionOnSpectrumPlot(14.)
        window.scanStacker._scanStackingWidget__makeAfterClickActionOnSpectrumPlot(16.)
        window.scanStacker._scanStackingWidget__makeAfterClickActionOnSpectrumPlot(18.)
        assert window.actualScanNumber == 1
        range_name = "scan_zoom"
        window._plots()[range_name].setRange(xRange=(9, 41), yRange=(-5, 6), padding=0)
        suspend_and_resume(Stage.SCANS)
        assert window.actualScanNumber == 1
        assert window.scanStacker.removeChannelsMode
        assert window.scanStacker.removeChannelsTab == [[14., 16.]]
        assert window.scanStacker.tmpChans == [18.]
        assert window.scanStacker.clickedOnce
        assert window.scanStacker.newScanFigure.selection_lines() == (
            (14., "removal"), (16., "removal"), (18., "removal"),
        )
        window.scanStacker.performRemoval.click()
        window.scanStacker.discardFromStack.click()
        window.scanStacker.finishPol.click()

        data = window.data
        interval = sorted(data.velTab[window.actualBBC - 1, 9:13])
        window.polEnd.setRemoveChansMode()
        window.polEnd.removeChannelsTab = [[interval[0], interval[-1]]]
        window.polEnd.performRemoval.click()
        edited = session.finalFitRes.copy()
        window.polEnd.setManualCal.click()
        window.calCoeffChanger.setText(2.)
        window.calCoeffChanger.apply.click()
        window.polEnd.tmpChans = [interval[0]]
        window.polEnd.clickedOnce = True
        window.polEnd.newPolEndFig.drawVline(interval[0], "removal")
        range_name = "final_edit"
        window._plots()[range_name].setRange(xRange=(interval[0], interval[-1]), yRange=(-3, 4), padding=0)
        suspend_and_resume(Stage.SUMMARY)
        assert window.polEnd.isVisible() and window.polEnd.removeChannelsMode
        assert window.polEnd.tmpChans == [interval[0]]
        assert window.polEnd.clickedOnce
        assert session.scansInStack == [0]
        assert session.scans_proceed == ["ADDED", "DISCARDED", "NOT_PROCEEDED"]
        np.testing.assert_array_equal(session.finalFitRes, 2 * edited)
        assert session.applied_coefficients[polarization] == 2.
        assert session.selection.bbcs == (3, 4)
        if polarization == "RHC":
            assert session.bbcs_used == [3, None]
            assert session.finalLHC.size
        window.polEnd.goToNextPol.click()
    assert first.status is Lifecycle.COMPLETED
    assert len(gui.calls) == 2


def test_export_failure_retry_completed_review_and_theme(workspace_gui, monkeypatch):
    gui = workspace_gui
    window = gui.open()
    one, two, three = window.workspace.entries.values()
    select_row(window, 1)
    window.workspace_back.click()
    select_row(window, 0)
    real_publish = exports.publish
    attempts = []

    def fail_once(*args, **options):
        attempts.append(args[0])
        if len(attempts) == 1:
            raise OSError("disk full")
        return real_publish(*args, **options)

    monkeypatch.setattr(exports, "publish", fail_once)
    finish_observation(window, manual=True)
    assert one.status is Lifecycle.IN_PROGRESS
    assert "disk full" in one.export_error
    assert one.fits_path is None and one.fits_destination is not None
    data = one.session
    left, right = data.finalLHC.copy(), data.finalFitRes.copy()
    window.workspace_back.click()
    assert "FITS export failed" in window.startup_view.table.item(0, 4).text()
    select_row(window, 1)
    assert window.data is two.session
    for theme in ("light", "dark"):
        next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
        assert window.scanStacker.isVisible()
    window.workspace_back.click()
    select_row(window, 0)
    assert "Retry" in window.polEnd.goToNextPol.text()
    window.polEnd.goToNextPol.click()
    assert one.status is Lifecycle.COMPLETED and one.fits_path.exists()
    assert two.status is Lifecycle.IN_PROGRESS and three.status is Lifecycle.NOT_STARTED
    np.testing.assert_array_equal(data.finalLHC, left)
    np.testing.assert_array_equal(data.finalRHC, right)
    with fits.open(one.fits_path) as product:
        assert product[1].header["CALCOEF1"] == 2.
        assert product[1].header["CALCOEF2"] == 3.

    def unexpected(*args, **kwargs):
        pytest.fail("Reviewing finalized data must not recompute or publish")

    for name in ("calibrate", "clearStack", "getFinalPols"):
        monkeypatch.setattr(data, name, unexpected)
    window.workspace_back.click()
    for theme in ("light", "dark"):
        next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
        assert window.startup_view.isVisible()
        assert all(state in window.startup_view.summary.text() for state in ("Not started 1", "In progress 1",
                                                                              "Completed with warning 1"))
    select_row(window, 0)
    assert window.finishW.isVisible()
    assert window.finishW.export_path.text() == str(one.fits_path)
    assert "MANUAL" in window.finishW.calibration.text()
    np.testing.assert_array_equal(window.finishW.fig.plotI.yData, left / 2 + right / 2)
    np.testing.assert_array_equal(window.finishW.fig.plotV.yData, (right - left) / 2)
    stacker = window.scanStacker
    window.finishW.show_lhc.click()
    assert stacker.isVisible() and stacker.addToStack.isEnabled()
    assert window.firstOrderFit.isEnabled()
    stacker.newStackedFigure.p.setYRange(-3, 5, padding=0)
    review_range = stacker.newStackedFigure.p.viewRange()[1]
    for pol, bbc in (("LHC", 3), ("RHC", 4)):
        record = data.polarization_reviews[pol]
        assert record.bbc == bbc
        assert record.decisions == ("ADDED", "DISCARDED", "NOT_PROCEEDED")
        assert record.accepted_baselines[0].order == 2
        assert f"BBC {bbc}" in stacker.context_label.text()
        assert "Pending" in stacker.revision_details.text()
        np.testing.assert_array_equal(data.stack[0], record.residuals[0])
        np.testing.assert_array_equal(stacker.newStackedFigure.stackPlot.yData, record.mean)
        stacker.prevScan.trigger()
        assert "Rejected" in stacker.revision_details.text()
        if pol == "LHC":
            window.review_rhc.click()
    window.review_lhc.click()
    assert window.actualScanNumber == 1
    assert stacker.newStackedFigure.p.viewRange()[1] == review_range
    assert data.selection.polarization == "LHC"
    assert one.status is Lifecycle.COMPLETED
    window.show_advanced_informations_a.trigger()
    assert window.advanced_properties_view.isVisible()
    window.workspace_back.click()
    assert not window.advanced_properties_view.isVisible()
    select_row(window, 1)
    assert window.scanStacker is stacker
    assert not stacker.revision_details.isVisible()
    assert stacker.addToStack.isVisible() and stacker.addToStack.isEnabled()
    assert len(attempts) == 2
    assert data.selection.polarization == "LHC"
    assert data.saved_calibration["RHC"][0] == 3.


def test_observation_epoch_and_completed_calibration_warnings(workspace_gui, tmp_path):
    gui = workspace_gui
    window = gui.open(calibrate=True)
    first, second, _ = window.workspace.entries.values()

    def table(left, right):
        return caltab.from_text("Coverage", (5, 8), [
            {"text": samples, "name": name, "url": None, "sha256": digit * 64}
            for samples, name, digit in ((left, "left", "a"), (right, "right", "b"))
        ], "coverage-generation")

    select_row(window, 0)
    # LHC has coverage later than the observation. RHC has earlier coverage.
    window.data.replace_calibration_tables((table("10001 2\n10002 4", "9998 6\n9999 3"),))
    for pol, coefficient, endpoint in (("LHC", 2., 60001.), ("RHC", 3., 59999.)):
        accept_and_summarize(window)
        point = window.polEnd.calCoeffFig.usedCalCoeffPlot
        np.testing.assert_array_equal(point.xData, [60000.])
        np.testing.assert_array_equal(point.yData, [coefficient])
        assert window.data.applied_provenance[pol].epochs == (endpoint, endpoint)
        warning = window.calibration_warning_label
        assert warning.isVisible()
        assert pol in warning.text() and "outside calibration coverage" in warning.text()
        assert f"from MJD {endpoint:.6f}" in warning.text()
        window.polEnd.goToNextPol.click()
    assert first.status is Lifecycle.COMPLETED
    assert "LHC:" in window.calibration_warning_label.text()
    assert "RHC:" in window.calibration_warning_label.text()
    assert "BBC 3" in window.finishW.calibration.text()
    assert "coverage" in window.finishW.calibration.text()
    for internal in ("SHA-256", "coverage-generation", "a" * 64):
        assert internal not in window.finishW.calibration.text()
    assert not window.polEnd.calCoeffFig.pCalCoeffs.titleLabel.text
    with fits.open(first.fits_path) as product:
        assert product[1].header["CALSHA1"] == "a" * 64
        assert product[1].header["CALGEN1"] == "coverage-generation"
        assert product[1].header["CALOBS1"] == 60000.
        assert product[1].header["CALMJD1A"] == 60001.
        assert product[1].header["CALMJD2A"] == 59999.
        provenance_keys = ("CALSHA1", "CALSHA2", "CALGEN1", "CALGEN2", "CALMJD1A", "CALMJD2A", "CALCOEF1", "CALCOEF2")
        provenance = {key: product[1].header[key] for key in provenance_keys}

    window.finishW.show_rhc.click()
    window.scanStacker.finishPol.click()
    window.polEnd.setRemoveChansMode()
    axis = window.data.velTab[window.actualBBC - 1]
    window.polEnd.removeChannelsTab = [[axis[106], axis[110]]]
    window.polEnd.performRemoval.click()
    assert first.status is Lifecycle.IN_PROGRESS
    window.polEnd.goToNextPol.click()
    assert first.status is Lifecycle.COMPLETED
    with fits.open(first.fits_path) as product:
        assert {key: product[1].header[key] for key in provenance_keys} == provenance

    window.workspace_back.click()
    select_row(window, 1)
    window.changeBBCRHCActions[2].trigger()  # The same grid for both polarizations.
    window.data.replace_calibration_tables((table("9999 2\n10001 4", "9999 2\n10001 4"),))
    second.fits_destination = tmp_path / "in-range.fits"
    finish_observation(window)
    assert second.status is Lifecycle.COMPLETED
    assert not second.completion_warnings
    assert not window.calibration_warning_label.isVisible()
    window.workspace_back.click()
    view = window.startup_view
    assert view.table.cellWidget(0, 1).property("lifecycle") == "COMPLETED_WARNING"
    assert view.table.cellWidget(1, 1).property("lifecycle") == "COMPLETED"
    assert "outside calibration coverage" in view.table.item(0, 4).text()
    assert "LHC and RHC spectral grids differ" in view.table.item(0, 4).text()
    assert "Completed 1" in view.summary.text()
    assert "Completed with warning 1" in view.summary.text()
    view.table.setCurrentCell(0, 0)
    assert "Applied 2 Jy/K from MJD 60001.000000" in view.detail.text()


@pytest.mark.parametrize("automatic", [False, True])
def test_calibration_plot_uses_applied_bbc_snapshot_on_review(workspace_gui, monkeypatch, tmp_path, automatic):
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.review import ModelIdentity

    def tables(generation, lhs, rhs):
        bands = ((6.6015, 6.6025), (6.6005, 6.6015))
        return tuple(
            caltab.from_text(f"Band {index}", band, [
                dict(name="L", text=left, url=None, sha256="a" * 64),
                dict(name="R", text=right, url=None, sha256="b" * 64),
            ], generation)
            for index, (band, left, right) in enumerate(zip(bands, lhs, rhs, strict=True))
        )

    snapshot = tables("applied", ("9999 1\n10001 3", "9999 11\n10001 13"),
                      ("9998 21\n9999 23", "9998 5\n9999 7"))
    window = workspace_gui.open(calibrate=True)
    entry = next(iter(window.workspace.entries.values()))
    entry.default_bbcs = (3, 2)
    original_loader = window._load_session

    def load(archive, on_off, calibrate, bbcs):
        assert calibrate
        session = original_loader(archive, on_off, False, bbcs)
        session.replace_calibration_tables(snapshot)
        return session

    def check_summary(polarization, bbc, epochs, samples, factor):
        assert window.polEnd.isVisible()
        assert window.data.selection.polarization == polarization
        assert window.data.actualBBC == bbc
        figure = window.polEnd.calCoeffFig
        np.testing.assert_array_equal(figure.caltabPlot.xData, epochs)
        np.testing.assert_array_equal(figure.caltabPlot.yData, samples)
        np.testing.assert_array_equal(figure.usedCalCoeffPlot.xData, [60000.])
        np.testing.assert_array_equal(figure.usedCalCoeffPlot.yData, [factor])
        if polarization == "RHC":
            assert window.calibration_warning_label.isVisible()
            assert "Applied 7 Jy/K from MJD 59999.000000" in window.calibration_warning_label.text()
        else:
            assert not window.calibration_warning_label.isVisible()

    expected = (("LHC", 3, [59999., 60001.], [1., 3.], 2.),
                ("RHC", 2, [59998., 59999.], [5., 7.], 7.))
    monkeypatch.setattr(window, "_load_session", load)
    if automatic:
        def model(stage):
            return SimpleNamespace(
                identity=ModelIdentity(stage, stage, "a" * 64, "cpu", "test"),
                predict=lambda batch: np.broadcast_to([1., 0., 0., 0.], (*batch.shape, 4)),
            )

        provider = DecisionProvider(DecisionConfig(use_calibration_tables=True, use_nearest_calibration=True),
                                    scan_model=model("scan"), final_model=model("final"))
        assert window.reduce_observation(entry, provider=provider, destination=tmp_path / "auto.fits",
                                         allow_grid_mismatch=True)
    else:
        select_row(window, 0)
        for result in expected:
            accept_and_summarize(window)
            check_summary(*result)
            window.polEnd.goToNextPol.click()
        window.workspace_back.click()
    assert entry.status is Lifecycle.COMPLETED
    session = entry.session
    saved_product = entry.fits_path.read_bytes()
    saved_calibration = session.saved_calibration.copy()
    saved_spectra = (session.finalLHC.copy(), session.finalRHC.copy())

    def unexpected(*args, **kwargs):
        pytest.fail("Review must reuse the retained spectrum and applied calibration")

    for method in ("calculateSpectrumFromStack", "findCalCoefficients", "calibrate", "_calibration_service"):
        monkeypatch.setattr(session, method, unexpected)
    monkeypatch.setattr(window, "_load_session", unexpected)

    select_row(window, 0)
    window.finishW.show_lhc.click()
    window.scanStacker.finishPol.click()
    check_summary(*expected[0])

    # Review must still plot the applied generation when the available generation changes.
    replacement = ("10010 90\n10011 91",) * 2
    session.replace_calibration_tables(tables("replacement", replacement, replacement))
    window.review_rhc.click()
    window.scanStacker.finishPol.click()
    check_summary(*expected[1])
    window.workspace_back.click()
    select_row(window, 0)
    window.finishW.show_lhc.click()
    check_summary(*expected[0])
    assert entry.status is Lifecycle.COMPLETED
    assert session.saved_calibration == saved_calibration
    np.testing.assert_array_equal(session.finalLHC, saved_spectra[0])
    np.testing.assert_array_equal(session.finalRHC, saved_spectra[1])
    assert entry.fits_path.read_bytes() == saved_product


def test_same_source_output_collision_and_close_confirmation(workspace_gui, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QMessageBox

    gui = workspace_gui
    window = gui.open()
    first, second, _ = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window)
    assert first.fits_path.name == "Same source_600000000.fits"
    original = first.fits_path.read_bytes()
    window.workspace_back.click()
    select_row(window, 1)
    alternative = tmp_path / "second-result.fits"
    monkeypatch.setattr(window, "_choose_destination", lambda path, kind: alternative)
    collisions = []

    def choose_another(dialog):
        collisions.append(dialog.text())
        dialog.defaultButton().click()

    monkeypatch.setattr(QMessageBox, "exec", choose_another)
    finish_observation(window)
    assert "previous reduction" in collisions[-1]
    assert first.fits_path.read_bytes() == original
    assert second.fits_path == alternative
    window.finishW.show_lhc.click()
    window.scanStacker.addToStack.click()
    window.scanStacker.finishPol.click()
    second.fits_destination = first.fits_path
    window.polEnd.goToNextPol.click()
    assert len(collisions) == 2 and "previous reduction" in collisions[-1]
    assert second.status is Lifecycle.COMPLETED and second.fits_path == alternative
    assert first.fits_path.read_bytes() == original
    window.workspace_back.click()
    select_row(window, 2)
    window.workspace_back.click()
    monkeypatch.setattr(window, "_confirm", lambda *args: False)
    assert not window.close()
    assert window.isVisible()
    window.startup_view.table.setCurrentCell(0, 0)
    window.startup_view.remove.click()
    assert first.id in window.workspace.entries
    monkeypatch.setattr(window, "_confirm", lambda *args: True)
    window.startup_view.remove.click()
    assert first.id not in window.workspace.entries
    assert first.fits_path.read_bytes() == original
    assert second.fits_path == alternative


def test_manual_confirmed_replacement_displaces_previous_product(workspace_gui, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    window = workspace_gui.open()
    first, second, _ = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window)
    output = first.fits_path
    session = first.session
    window.workspace_back.click()
    select_row(window, 1)

    def replace_owned(dialog):
        assert "previous reduction" in dialog.text()
        next(button for button in dialog.buttons() if button.text() == "Replace existing file").click()

    monkeypatch.setattr(QMessageBox, "exec", replace_owned)
    finish_observation(window)
    assert second.fits_path == output
    assert first.fits_path is None and first.session is session
    assert first.status is Lifecycle.IN_PROGRESS
    assert window.workspace.product_owner(output) == second.id


def test_refresh_is_adopted_by_suspended_origin_only(workspace_gui):
    gui = workspace_gui
    window = gui.open(calibrate=True)
    one, two, _ = window.workspace.entries.values()
    select_row(window, 0)
    accept_and_summarize(window)
    started, release = Event(), Event()
    table = caltab.from_text("New table", (5, 8), [
        {"text": "9999 2\n10001 4", "name": "left", "url": None, "sha256": "a" * 64},
        {"text": "9999 3\n10001 5", "name": "right", "url": None, "sha256": "b" * 64},
    ], "new-generation")

    def refresh():
        started.set()
        assert release.wait(5)
        return (table,)

    one.session.calibration_cache = SimpleNamespace(refresh=refresh)
    try:
        window.download_caltabs()
        assert started.wait(3)
        window.workspace_back.click()
        select_row(window, 1)
        assert window.data is two.session
        release.set()
    finally:
        release.set()
        deadline = monotonic() + 5
        while window._calibration_worker is not None and monotonic() < deadline:
            gui.app.processEvents()
        assert window._calibration_worker is None

    assert not two.session.caltabs
    assert one.session.caltabs == (table,)
    assert one.session.available_calibration["LHC"][0] == 3.
    assert one.session.applied_coefficients["LHC"] is None
    window.workspace_back.click()
    select_row(window, 0)
    assert window.polEnd.useCalibrations.isEnabled()
    assert window.polEnd.calCoeffFig.caltabPlot.xData.size == 2


def test_single_archive_enters_reduction_and_exports_immediately(workspace_gui):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    gui = workspace_gui
    window = gui.open(gui.archives[:1])
    [entry] = window.workspace.entries.values()
    assert window.scanStacker.isVisible() and not window.startup_view.isVisible()
    window.activateWindow()
    gui.app.processEvents()
    QTest.keyClick(window, Qt.Key.Key_P)
    assert window.scanStacker.isVisible()

    finish_observation(window)
    assert entry.status is Lifecycle.COMPLETED
    assert entry.fits_path.exists()
    assert window.finishW.isVisible()

    window.finishW.endDataReduction.click()
    assert window.isVisible() and window.startup_view.isVisible()
    assert entry.status is Lifecycle.COMPLETED
    assert entry.fits_path.exists()
    select_row(window, 0)
    assert window.finishW.isVisible()
    QTest.keyClick(window, Qt.Key.Key_P)
    assert window.isVisible() and window.startup_view.isVisible()
    select_row(window, 0)
    window.finishW.show_lhc.click()
    assert window.scanStacker.isVisible() and window.scanStacker.revision_details.isVisible()
    QTest.keyClick(window, Qt.Key.Key_P)
    assert window.isVisible() and window.startup_view.isVisible()


@pytest.mark.parametrize("pol", ["LHC", "RHC"])
def test_edit_completed_polarization_and_retry_atomic_export(workspace_gui, monkeypatch, pol):
    gui = workspace_gui
    window = gui.open()
    entry, other, _ = window.workspace.entries.values()
    select_row(window, 1)
    accept_and_summarize(window)
    other_residual = other.session.stack[0].copy()
    window.workspace_back.click()
    select_row(window, 0)
    data = window.data
    original_finals = {}
    pending = [74.]
    for current in ("LHC", "RHC"):
        data.setFitOrder(2)
        data.set_scan_fit_bounds([[1, 18], [42, 64]])
        scan = window.scanStacker
        scan.removeChannels.click()
        scan.removeChannelsTab = [[20., 24.]]
        scan.performRemoval.click()
        scan.addToStack.click()
        scan.discardFromStack.click()
        scan._scanStackingWidget__makeAfterClickActionOnSpectrumPlot(pending[0])
        scan.finishPol.click()
        assert window.polEnd.isVisible()
        window.polEnd.setRemoveChansMode()
        velocities = data.velTab[data.actualBBC - 1]
        window.polEnd.removeChannelsTab = [[velocities[33], velocities[38]]]
        window.polEnd.performRemoval.click()
        window.polEnd.setManualCal.click()
        window.calCoeffChanger.setText(2. if current == "LHC" else 3.)
        window.calCoeffChanger.apply.click()
        original_finals[current] = data.finalFitRes.copy()
        window.polEnd.goToNextPol.click()
    assert entry.status is Lifecycle.COMPLETED
    product = entry.fits_path
    original_file = product.read_bytes()
    unaffected = "RHC" if pol == "LHC" else "LHC"
    other_record = data.polarization_reviews[unaffected]
    saved_calibration = data.saved_calibration.copy()

    (window.finishW.show_lhc if pol == "LHC" else window.finishW.show_rhc).click()
    record = data.polarization_reviews[pol]
    assert entry.status is Lifecycle.COMPLETED
    assert data.selection.polarization == pol and data.actualBBC == record.bbc
    assert data.scansInStack == [0]
    assert data.scans_proceed == ["ADDED", "DISCARDED", "NOT_PROCEEDED"]
    assert data.fitOrder == 2 and data.fitBoundsChannels == [[1, 18], [42, 64]]
    assert window.actualScanNumber == 2
    assert scan.tmpChans == pending
    np.testing.assert_array_equal(data.stack[0], record.residuals[0])
    np.testing.assert_array_equal(data.scan_samples(record.bbc, 0), record.edited_scans[0])
    scan.finishPol.click()
    np.testing.assert_array_equal(data.finalFitRes, original_finals[pol])
    assert entry.status is Lifecycle.COMPLETED
    window.polEnd.backToPol.click()

    scan.addToStack.click()
    assert data.scansInStack == [0, 2]
    assert entry.status is Lifecycle.IN_PROGRESS
    assert not data.has_editable_final
    assert product.read_bytes() == original_file
    scan.finishPol.click()
    assert data.has_editable_final
    factor, _ = saved_calibration[pol]
    np.testing.assert_array_equal(data.finalFitRes, data.stack_mean() * factor)
    assert not np.array_equal(data.finalFitRes, original_finals[pol])
    assert data.applied_coefficients[pol] == factor
    window.workspace_back.click()
    assert window.startup_view.table.cellWidget(0, 1).property("lifecycle") == "IN_PROGRESS"
    select_row(window, 1)
    np.testing.assert_array_equal(other.session.stack[0], other_residual)
    window.workspace_back.click()
    select_row(window, 0)
    assert window.data is data and window.polEnd.isVisible()
    publish = exports.os.replace

    def fail_replacement(source, target):
        if Path(target) == product:
            raise OSError("replacement blocked")
        return publish(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(exports.os, "replace", fail_replacement)
        window.polEnd.goToNextPol.click()
        assert entry.status is Lifecycle.IN_PROGRESS and "replacement blocked" in entry.export_error
        assert product.read_bytes() == original_file
        np.testing.assert_array_equal(getattr(data, f"final{pol}"), original_finals[pol])
    window.polEnd.goToNextPol.click()
    assert entry.status is Lifecycle.COMPLETED and entry.fits_path == product
    assert entry.grid_warning
    assert product.read_bytes() != original_file
    assert data.polarization_reviews[unaffected] is other_record
    assert data.polarization_reviews[pol].accepted == (0, 2)
    assert data.saved_calibration == saved_calibration
    np.testing.assert_array_equal(getattr(data, f"final{unaffected}"), original_finals[unaffected])
    assert gui.calls == [(gui.archives[1], False), (gui.archives[0], False)]


def test_revise_both_polarizations_before_export(workspace_gui):
    window = workspace_gui.open()
    select_row(window, 0)
    entry = window.active_entry
    finish_observation(window)
    destination = entry.fits_path
    original = destination.read_bytes()

    def set_coefficient(factor):
        window.scanStacker.finishPol.click()
        window.polEnd.setManualCal.click()
        window.calCoeffChanger.setText(factor)
        window.calCoeffChanger.apply.click()

    window.finishW.show_lhc.click()
    set_coefficient(2.)
    window.polEnd.goToNextPol.click()
    assert "same calibration units" in workspace_gui.messages[-1]
    assert entry.status is Lifecycle.IN_PROGRESS and destination.read_bytes() == original
    window.review_rhc.click()
    assert entry.stage is Stage.SCANS
    set_coefficient(3.)
    window.review_lhc.click()
    assert window.polEnd.isVisible()
    assert window.data.applied_coefficients["LHC"] == 2.
    window.polEnd.goToNextPol.click()
    assert window.polEnd.isVisible() and window.data.selection.polarization == "RHC"
    assert window.data.applied_coefficients["RHC"] == 3.
    assert destination.read_bytes() == original
    window.polEnd.goToNextPol.click()
    assert entry.status is Lifecycle.COMPLETED and entry.fits_path == destination
    with fits.open(destination) as product:
        assert product[1].header["TUNIT1"] == product[1].header["TUNIT2"] == "Jy"
        assert product[1].header["CALCOEF1"] == 2.
        assert product[1].header["CALCOEF2"] == 3.


@pytest.mark.parametrize(("disabled", "single"), [(False, False), (True, False), (True, True)])
def test_cli_seeds_workspace_calibration_default(workspace_gui, monkeypatch, disabled, single):
    import sys
    from importlib import import_module

    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.__main__ import main

    gui = workspace_gui
    windows = []
    paths = gui.archives[:1] if single else gui.archives

    def open_from_cli(*, target_filenames, calibrate, **kwargs):
        window = gui.open(target_filenames, calibrate=calibrate)
        windows.append(window)
        return window

    module = import_module("simpleSingleDishDataReductor.UI.mainWindowWidget")
    monkeypatch.setattr(module, "mainWindowWidget", open_from_cli)
    monkeypatch.setattr(QApplication, "exec", lambda *_: 0)
    monkeypatch.setattr(sys, "argv", ["ssddr", *(["--nocal"] if disabled else []), *paths])
    main()

    [window] = windows
    assert window.startup_view.disable_calibration.isChecked() == disabled
    assert all(entry.calibrate == (not disabled) for entry in window.workspace.entries.values())
    if single:
        assert window.scanStacker.isVisible()
        assert window.data is not None and not window.data.caltabs
        assert gui.calls == [(paths[0], False)]
    else:
        assert window.startup_view.isVisible()
        assert not gui.calls


def test_workspace_calibration_overrides_loading_and_isolation(workspace_gui, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QFileDialog

    gui = workspace_gui
    window = gui.open([], calibrate=True)
    view = window.startup_view
    column = view.CALIBRATION_COLUMN
    reads, prompts = [], []
    table = caltab.from_text("Calibration fixture", (5, 8), [
        {"text": "9998 2\n9999 3", "name": label, "url": None, "sha256": digit * 64}
        for label, digit in (("left", "a"), ("right", "b"))
    ], "fixture")

    def read_calibration(session):
        reads.append(session)
        session.replace_calibration_tables((table,))

    monkeypatch.setattr(
        "simpleSingleDishDataReductor.data.dataClass.dataContainter._dataContainter__load_caltabs_wrapper",
        read_calibration,
    )
    monkeypatch.setattr(window, "display_caltab_prompt", lambda text: prompts.append(text))
    view.disable_calibration.click()
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args: (gui.archives[:1], ""))
    window.load_file_menu_a.trigger()
    assert window.startup_view.isVisible()
    assert not gui.calls
    window.add_archives(gui.archives[1:])
    first, second, third = window.workspace.entries.values()
    assert [entry.calibrate for entry in (first, second, third)] == [False, False, False]

    view.table.setCurrentCell(1, column)
    view.table.setFocus()
    QTest.keyClick(view.table, Qt.Key.Key_Space)
    assert second.calibrate and second.calibration_override is True
    assert view.reset_calibration.isVisible()
    view.disable_calibration.click()
    assert all(entry.calibrate for entry in (first, second, third))
    view.disable_calibration.click()
    assert [entry.calibrate for entry in (first, second, third)] == [False, True, False]

    view.table.setCurrentCell(2, column)
    QTest.keyClick(view.table, Qt.Key.Key_Space)
    assert third.calibrate
    view.reset_calibration.click()
    assert third.calibration_override is None and not third.calibrate
    assert not gui.calls and not reads and not prompts

    select_row(window, 0)
    assert not window.calibrate
    assert window.download_caltabs_a.isEnabled() and window.load_caltabs_a.isEnabled()
    accept_and_summarize(window)
    assert window.data.applied_coefficients["LHC"] is None
    assert window.polEnd.setManualCal.isEnabled()
    window.polEnd.setManualCal.click()
    window.calCoeffChanger.setText(2.)
    window.calCoeffChanger.apply.click()
    assert window.data.applied_coefficients["LHC"] == 2.
    window.polEnd.cancelCalibrations.click()
    window.polEnd.goToNextPol.click()
    accept_and_summarize(window)
    window.polEnd.goToNextPol.click()
    assert first.status is Lifecycle.COMPLETED
    assert not reads and not prompts
    with fits.open(first.fits_path) as product:
        assert product[1].header["CALMETH1"] == product[1].header["CALMETH2"] == "NONE"
        assert product[1].header["TUNIT1"] == product[1].header["TUNIT2"] == "K"

    window.workspace_back.click()
    select_row(window, 1)
    assert reads == [second.session] and len(prompts) == 1
    accept_and_summarize(window)
    assert second.session.applied_coefficients["LHC"] == 3.
    window.workspace_back.click()
    view.disable_calibration.click()
    assert [entry.calibrate for entry in (first, second, third)] == [False, True, True]
    for row in (0, 1):
        assert not (view.table.item(row, column).flags() & Qt.ItemFlag.ItemIsUserCheckable)
    assert view.table.item(0, column).text() == "Off"
    assert view.table.item(1, column).text() == "On"
    assert gui.calls == [(gui.archives[0], False), (gui.archives[1], False)]
    assert third.session is None

    # The next workspace seeds its default again, even with the same preference file.
    view.disable_calibration.click()
    reopened = gui.open([], calibrate=True)
    assert not reopened.startup_view.disable_calibration.isChecked()


def choose_entry_menu_action(window, row, name, monkeypatch):
    from PyQt6.QtGui import QContextMenuEvent
    from PyQt6.QtWidgets import QApplication, QMenu

    table = window.startup_view.table
    position = table.visualRect(table.model().index(row, 0)).center()
    offered = {}

    def choose(menu, _position):
        actions = {action.text().replace("&", ""): action for action in menu.actions() if not action.isSeparator()}
        offered.update({label: action.isEnabled() for label, action in actions.items()})
        selected = actions.get(name)
        return selected if selected is not None and selected.isEnabled() else None

    with monkeypatch.context() as patch:
        patch.setattr(QMenu, "exec", choose)
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, position, table.viewport().mapToGlobal(position))
        QApplication.sendEvent(table.viewport(), event)
    assert offered
    return offered


def test_context_menu_reset_in_progress_and_cancel(workspace_gui, monkeypatch):
    from PyQt6.QtCore import Qt

    gui = workspace_gui
    window = gui.open()
    first, second, third = window.workspace.entries.values()
    view = window.startup_view
    assert choose_entry_menu_action(window, 0, "Start reduction", monkeypatch) == {
        "Start reduction": True, "Reset reduction": False, "Remove from workspace": True,
    }
    accept_and_summarize(window)
    first_session = window.data
    window.workspace_back.click()
    view.table.setCurrentCell(1, 0)
    view.mode.setCurrentIndex(1)
    assert choose_entry_menu_action(window, 1, "Start reduction", monkeypatch)["Start reduction"]
    accept_and_summarize(window)
    session = window.data
    saved_stack = session.stack[0].copy()
    window.save_scans_to_json_a.trigger()
    [json_path] = window.workspace.output_directory.glob("*.json")
    original_json = json_path.read_bytes()
    window.workspace_back.click()
    view.disable_calibration.click()
    confirmations = []

    def decline(title, message):
        confirmations.append((title, message))
        return False

    with monkeypatch.context() as patch:
        patch.setattr(window, "_confirm", decline)
        assert choose_entry_menu_action(window, 1, "Reset reduction", monkeypatch) == {
            "Resume reduction": True, "Reset reduction": True, "Remove from workspace": True,
        }
        assert len(confirmations) == 1
        assert "All retained reduction progress and drafts will be lost" in confirmations[0][1]
        assert second.session is session and second.stage is Stage.SUMMARY
        np.testing.assert_array_equal(second.session.stack[0], saved_stack)

    second.export_error = "Old error"
    second.calibration_warnings["LHC"] = "Old calibration warning"
    second.grid_warning = "Old grid warning"
    preference_path = Path(window.preferences.settings.fileName())
    preference_bytes = preference_path.read_bytes() if preference_path.exists() else None
    assert choose_entry_menu_action(window, 1, "Reset reduction", monkeypatch)["Reset reduction"]
    assert second.session is None and second.status is Lifecycle.NOT_STARTED
    assert not second.calibrate and second.calibration_override is False
    assert second.on_off
    assert not second.export_error and not second.calibration_warnings and not second.grid_warning
    assert second.id not in window._view_states
    assert view.mode.isEnabled()
    assert view.table.item(1, view.CALIBRATION_COLUMN).flags() & Qt.ItemFlag.ItemIsUserCheckable
    assert view.table.cellWidget(1, 1).property("lifecycle") == "NOT_STARTED"
    assert second.historical_exports == {json_path}
    assert f"Historical export: {json_path}" in view.detail.text()
    assert json_path.read_bytes() == original_json and window.workspace.product_owner(json_path) == second.id
    assert first.session is first_session and first.stage is Stage.SUMMARY
    assert len(gui.calls) == 2
    assert (preference_path.read_bytes() if preference_path.exists() else None) == preference_bytes

    assert not choose_entry_menu_action(window, 1, "Start reduction", monkeypatch)["Reset reduction"]
    assert window.data is not session and window.data.scansInStack == []
    assert window.data.scans_proceed == ["NOT_PROCEEDED"] * 3
    assert window.data.fitOrder == 10 and not window.data.polarization_reviews
    assert second.historical_exports == {json_path}
    assert len(gui.calls) == 3 and gui.calls[-1] == (str(second.archive), True)
    window.workspace_back.click()
    choose_entry_menu_action(window, 2, "Remove from workspace", monkeypatch)
    assert third.id not in window.workspace.entries


@pytest.mark.parametrize("with_revision", [False, True])
def test_reset_completed_reduction_preserves_fits(workspace_gui, monkeypatch, with_revision):
    from PyQt6.QtWidgets import QMessageBox

    gui = workspace_gui
    window = gui.open()
    first, second, _ = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window, manual=True)
    data = window.data
    original_fits = first.fits_path
    original_bytes = original_fits.read_bytes()
    if with_revision:
        window.finishW.show_lhc.click()
        window.scanStacker.addToStack.click()
        assert first.status is Lifecycle.IN_PROGRESS and data.revised_polarizations == {"LHC"}
    else:
        assert first.status is Lifecycle.COMPLETED
    window.workspace_back.click()
    open_label = "Resume reduction" if with_revision else "Review reduction"
    assert choose_entry_menu_action(window, 0, "Reset reduction", monkeypatch)[open_label]
    assert first.session is None and first.status is Lifecycle.NOT_STARTED
    assert first.fits_path is None and first.fits_destination is None
    assert first.historical_exports == {original_fits}
    assert original_fits.read_bytes() == original_bytes
    assert window.workspace.product_owner(original_fits) == first.id
    assert second.session is None and len(gui.calls) == 1

    def replace_owned(dialog):
        assert dialog.windowTitle() == "FITS destination exists"
        next(button for button in dialog.buttons() if button.text() == "Replace existing file").click()

    monkeypatch.setattr(QMessageBox, "exec", replace_owned)
    choose_entry_menu_action(window, 0, "Start reduction", monkeypatch)
    assert window.data is not data and not window.data.revised_polarizations and not window.data.polarization_reviews
    assert original_fits.read_bytes() == original_bytes
    finish_observation(window)
    assert first.status is Lifecycle.COMPLETED and first.fits_path == original_fits
    assert first.historical_exports == set()
    with fits.open(original_fits) as output:
        assert output[1].header["TUNIT1"] == "K"


@pytest.mark.parametrize("operation", ["reset", "remove", "reload"])
def test_discarded_session_detaches_pending_calibration_refresh(workspace_gui, monkeypatch, operation):
    from weakref import ref

    gui = workspace_gui
    window = gui.open(calibrate=True)
    first, *_ = window.workspace.entries.values()
    select_row(window, 0)
    discarded = window.data
    old_session = ref(discarded)
    old_raw = ref(discarded.obs.mergedScans[0].pols)
    started, release = Event(), Event()

    def refresh():
        started.set()
        assert release.wait(5)
        return (object(),)

    discarded.calibration_cache = SimpleNamespace(refresh=refresh)
    try:
        window.download_caltabs()
        assert started.wait(3)
        if operation == "reload":
            with monkeypatch.context() as patch:
                def unavailable(*_):
                    raise OSError("Temporary load failure")

                patch.setattr(window, "_load_session", unavailable)
                # The test log collector would keep the failure traceback and its frame locals.
                patch.setattr("simpleSingleDishDataReductor.UI.mainWindowWidget.logger.exception", lambda *_: None)
                window.reload_file_menu_a.trigger()
                assert first.session is window._calibration_session is discarded
            window.reload_file_menu_a.trigger()
            replacement = first.session
        else:
            window.workspace_back.click()
            if operation == "reset":
                choose_entry_menu_action(window, 0, "Reset reduction", monkeypatch)
                assert first.session is None
                choose_entry_menu_action(window, 0, "Start reduction", monkeypatch)
                replacement = first.session
            else:
                window._remove_entry(first)
                assert first.id not in window.workspace.entries
                replacement = None
                del first
        assert window._calibration_session is None and replacement is not discarded
        del discarded
        assert old_session() is None and old_raw() is None
        release.set()
    finally:
        release.set()
        deadline = monotonic() + 5
        while window._calibration_worker is not None and monotonic() < deadline:
            gui.app.processEvents()
        assert window._calibration_worker is None

    if replacement is not None:
        assert first.session is replacement and not replacement.caltabs


@pytest.mark.parametrize("flags, on_off, calibrate", [
    ([], None, True),
    (["--nocal", "--onoff"], True, False),
])
@pytest.mark.parametrize("use_legacy", [False, True], ids=["current-preferences", "damaged-legacy-preferences"])
def test_cli_gui_startup_reads_only_current_preferences(workspace_gui, monkeypatch, tmp_path,
                                                        flags, on_off, calibrate, use_legacy):
    import sys

    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor import __main__
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.directories import app_directories

    directory = tmp_path / "config/ssddr" if use_legacy else app_directories().user_config_path
    path = directory / "preferences.ini"
    path.parent.mkdir(parents=True)
    stale_flag = "false" if flags else "true"
    settings = (f"[General]\nonoff={stale_flag}\nnocal={stale_flag}\n"
                "[BBC]\nLHC=4\nRHC=1\n[Appearance]\ntheme=light\n").encode()
    if use_legacy:
        settings += b"[broken\n"
    path.write_bytes(settings)
    monkeypatch.setattr(sys, "argv", ["ssddr", *flags, *workspace_gui.archives])

    def inspect_window(app):
        window, = [widget for widget in app.topLevelWidgets() if isinstance(widget, mainWindowWidget)]
        try:
            assert window.theme == ("dark" if use_legacy else "light")
            assert len(window.workspace.entries) == len(workspace_gui.archives)
            for entry in window.workspace.entries.values():
                assert entry.on_off is on_off
                assert entry.calibrate is calibrate
                assert entry.bbcs == ((3, 4) if use_legacy else (4, 1))
        finally:
            window.close()
            sip.delete(window)

    monkeypatch.setattr(QApplication, "exec", inspect_window)
    __main__.main()
    if use_legacy:
        assert path.read_bytes() == settings
        assert list(directory.iterdir()) == [path]


@pytest.mark.parametrize("on_off", [False, True])
def test_programmatic_workspace_review_and_correction(workspace_gui, tmp_path, monkeypatch, on_off):
    from PyQt6.QtWidgets import QMessageBox

    from simpleSingleDishDataReductor.data.programmatic import PolarizationPlan
    from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal, ScanProposal

    window = workspace_gui.open()
    entry = next(iter(window.workspace.entries.values()))
    entry.on_off = on_off
    first = BaselineSettings(2, ((1, 18), (42, 64)))
    rejected = BaselineSettings(1, ((45, 46), (64, 64)))
    labels = (0,) * 20 + (2,) + (0,) * (4096 - 21)
    scans = (
        ScanProposal(True, first, rfi=((20, 20),)),
        ScanProposal(False, rejected, reason="Review line candidate", labels=labels),
        ScanProposal(False, reason="Excluded"),
    )
    final = FinalProposal(rfi=((33, 38),), coefficient=2.)
    plans = (PolarizationPlan(scans, final), PolarizationPlan(scans, FinalProposal(coefficient=3.)))
    output = tmp_path / "programmatic.fits"
    assert window.reduce_observation(entry, plans, destination=output, allow_grid_mismatch=True)
    assert entry.status is Lifecycle.COMPLETED
    product = output.read_bytes()
    session = entry.session
    saved_lhc = session.finalLHC.copy()
    saved_rhc = session.finalRHC.copy()
    rhc_review = session.polarization_reviews["RHC"]
    assert session.polarization_reviews["LHC"].scan_rfi == {0: (((20, 20),),)}

    select_row(window, 0)
    assert window.data is session and window.finishW.isVisible()
    window.finishW.show_lhc.click()
    scan = window.scanStacker
    scan.finishPol.click()
    assert window.polEnd.isVisible()
    np.testing.assert_array_equal(session.finalFitRes, saved_lhc)
    window.polEnd.backToPol.click()
    scan.nextScan.trigger()
    assert window.actualScanNumber == 1
    assert "Review line candidate" in scan.revision_details.text()
    assert "Original proposal: rejected" in scan.revision_details.text()
    assert window._scan_preview.baseline == rejected
    xs, _ = scan.newScanFigure.segmentation_points[2].getData()
    np.testing.assert_array_equal(xs, [21])
    assert entry.status is Lifecycle.COMPLETED
    assert workspace_gui.calls == [(workspace_gui.archives[0], on_off)]

    window._mainWindowWidget__set_fit_order(10)
    assert entry.status is Lifecycle.COMPLETED
    assert window._scan_preview.baseline == rejected
    assert "distinct finite" in window.statusBar().currentMessage()
    corrected = BaselineSettings(2, rejected.bounds)
    window._mainWindowWidget__set_fit_order(corrected.order)
    scan.removeChannels.click()
    scan.removeChannelsTab = [[21., 21.]]
    scan.performRemoval.click()
    assert window._scan_preview.baseline == corrected
    scan.addToStack.click()
    assert session.scansInStack == [0, 1]
    assert session.scan_review_baseline(1) == corrected
    assert not session.has_editable_final
    assert session.final_edit_steps == ()
    assert entry.status is Lifecycle.IN_PROGRESS
    assert output.read_bytes() == product
    scan.finishPol.click()
    np.testing.assert_array_equal(session.finalFitRes, 2. * session.stack_mean())
    np.testing.assert_array_equal(session.finalRHC, saved_rhc)

    prompts = []
    with monkeypatch.context() as patch:
        patch.setattr(QMessageBox, "exec", lambda dialog: prompts.append(dialog.text()) or 0)
        window.polEnd.goToNextPol.click()
    assert prompts == [f"{output} already exists."]
    assert entry.fits_path == output and output.read_bytes() == product
    assert entry.status is Lifecycle.IN_PROGRESS

    replacement = tmp_path / "revision.fits"
    entry.fits_destination = replacement
    window.polEnd.goToNextPol.click()
    assert window.finishW.isVisible()
    assert entry.status is Lifecycle.COMPLETED and entry.fits_path == replacement
    assert output.read_bytes() == product
    assert session.polarization_reviews["RHC"] is rhc_review
    review = session.polarization_reviews["LHC"]
    assert review.scan_overrides == {1}
    assert review.scan_rfi[1] == (((21, 21),),)
    assert review.accepted_baselines[1] == corrected
    assert review.scan_proposals[1].reason == "Review line candidate"
    assert 1 not in review.rejection_reasons
    assert review.final_proposal == final and review.final_edits == ()
    assert session.saved_calibration["LHC"][0] == 2.
    np.testing.assert_array_equal(session.finalRHC, saved_rhc)


def test_automated_review_and_table_calibration(workspace_gui, tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.review import ModelIdentity

    window = workspace_gui.open()
    entry, failed, _ = window.workspace.entries.values()
    original_loader = window._load_session
    members = [
        dict(name=name, text=f"9999 {factor - 1}\n10001 {factor + 1}", url=None, sha256=sha)
        for name, factor, sha in [("L", 2., "a" * 64), ("R", 3., "b" * 64)]
    ]
    table = caltab.from_text("fixture", [6., 7.], members, "test-generation")

    def load(archive, on_off, calibrate, bbcs):
        assert calibrate
        result = original_loader(archive, on_off, False, bbcs)
        result.replace_calibration_tables([table])
        return result

    def labels(batch):
        classes = np.zeros(batch.shape, dtype=int)
        classes[0, [0, -1]] = 2
        classes[0, 7] = 1
        if len(batch) == 2:
            classes[1] = 1  # Segmented, then rejected for lack of continuum.
        return np.eye(4)[classes]

    scan_id = ModelIdentity("scan", "synthetic-scan", "c" * 64, "cpu", "test")
    final_id = ModelIdentity("final", "synthetic-final", "d" * 64, "cpu", "test")
    final_inputs = []

    def final_labels(batch):
        classes = np.zeros(batch.shape, dtype=int)
        classes[0, [0, -1]] = 2
        classes[0, 7 + len(final_inputs)] = 1
        classes[0, 11] = 3
        final_inputs.append(batch[0].copy())
        return np.eye(4)[classes]

    provider = DecisionProvider(DecisionConfig(max_tsys_k=2., use_calibration_tables=True),
                                scan_model=SimpleNamespace(identity=scan_id, predict=labels),
                                final_model=SimpleNamespace(identity=final_id, predict=final_labels))
    monkeypatch.setattr(window, "_load_session", load)
    output = tmp_path / "table-calibrated.fits"
    assert window.reduce_observation(entry, provider=provider, destination=output, allow_grid_mismatch=True)
    session = entry.session
    saved_file = output.read_bytes()
    with fits.open(output) as hdus:
        header = hdus[1].header
        assert (header["CALCOEF1"], header["CALCOEF2"]) == (2., 3.)
        assert header["CALMETH1"] == header["CALMETH2"] == "INTERP"
        assert header["CALSHA1"] == members[0]["sha256"]
        assert header["CALGEN2"] == "test-generation"
        assert header["TUNIT1"] == "Jy"

    # Malformed output for a different row leaves the completed session and product intact.
    provider.scan_model = SimpleNamespace(predict=lambda batch: np.zeros(batch.shape), identity=scan_id)
    invalid = tmp_path / "malformed.fits"
    assert not window.reduce_observation(failed, provider=provider, destination=invalid, allow_grid_mismatch=True)
    assert failed.status is Lifecycle.NOT_STARTED and not invalid.exists()
    assert entry.session is session and output.read_bytes() == saved_file

    select_row(window, 0)
    window.finishW.show_lhc.click()
    scan = window.scanStacker
    assert session.scan_proposal(0).model == scan_id
    assert session.scan_rfi_edits(0) == (((1, 1), (4096, 4096)),)
    np.testing.assert_array_equal(scan.newScanFigure.segmentation_points[2].getData()[0], [8])
    channels, values = scan.newScanFigure.fullYScanPlots["continuum"].getData()
    np.testing.assert_array_equal(channels[np.isfinite(values)], np.arange(41, 4057))
    scan.nextScan.trigger()
    assert "continuum channels" in scan.revision_details.text()
    assert session.scan_proposal(1).model == scan_id
    scan.nextScan.trigger()
    assert "Raw-pair Tsys" in scan.revision_details.text()
    assert session.scan_proposal(2).labels is None
    scan.finishPol.click()
    assert session.final_proposal.model == final_id
    assert session.final_proposal.labels[7] == 2
    assert entry.status is Lifecycle.COMPLETED
    assert [spectrum.shape for spectrum in final_inputs] == [(2048,), (2048,)]
    figure = window.polEnd.newPolEndFig
    axis = session.velTab[session.actualBBC - 1]
    raw = final_inputs[0]
    np.testing.assert_array_equal(figure.original_plot.getData()[0], axis)
    np.testing.assert_array_equal(figure.original_plot.getData()[1], raw * 2.)
    np.testing.assert_array_equal(figure.segmentation_points[1].getData()[0], axis[[0, -1]])
    np.testing.assert_array_equal(figure.segmentation_points[2].getData()[0], axis[[7]])
    np.testing.assert_array_equal(figure.segmentation_points[3].getData()[0], axis[[11]])
    selected = np.ones(2048, dtype=bool)
    selected[[0, 7, 11, -1]] = False
    np.testing.assert_array_equal(figure.segmentation_points[0].getData()[0], axis[selected])
    trace = session.final_fit_trace
    selected[:20] = selected[-20:] = False
    np.testing.assert_array_equal(trace.mask, selected)
    np.testing.assert_array_equal(figure.fit_samples_plot.getData()[0], axis[selected])
    np.testing.assert_array_equal(figure.fit_samples_plot.getData()[1], trace.spectrum[selected] * 2.)
    np.testing.assert_array_equal(figure.polynomial_plot.getData()[1], trace.polynomial * 2.)
    np.testing.assert_array_equal(figure.spectrumPlot.getData()[1], (trace.spectrum - trace.polynomial) * 2.)
    np.testing.assert_array_equal(figure.rfi_samples_plot.getData()[0], axis[[0, -1]])
    assert_spectrum_in_range(figure)

    original_labels = session.final_proposal.labels
    session.setFitOrder(1)
    window.polEnd.fitBoundChannels = [[axis[100], axis[1100]]]
    figure.pSpec.setRange(xRange=(-1, 1), yRange=(-0.5, 0.5), padding=0)
    limits = figure.pSpec.viewRange()
    window.polEnd.performFit.click()
    workspace_gui.app.processEvents()
    assert figure.pSpec.viewRange() == limits
    np.testing.assert_array_equal(figure.fit_samples_plot.getData()[0], axis[100:1101])
    assert session.final_proposal.labels is original_labels
    np.testing.assert_array_equal(figure.segmentation_points[2].getData()[0], axis[[7]])
    entry.fits_destination = tmp_path / "revised.fits"
    window.polEnd.goToNextPol.click()
    assert entry.status is Lifecycle.COMPLETED
    window.workspace_back.click()
    select_row(window, 0)
    window.finishW.show_rhc.click()
    scan.finishPol.click()
    assert session.final_proposal.labels[8] == 2 and session.final_proposal.labels[7] == 0
    rhc_axis = session.velTab[session.actualBBC - 1]
    np.testing.assert_array_equal(figure.segmentation_points[2].getData()[0], rhc_axis[[8]])
    np.testing.assert_array_equal(figure.original_plot.getData()[1], final_inputs[1] * 3.)
    assert_spectrum_in_range(figure)
    window.review_lhc.click()
    scan.finishPol.click()
    assert session.final_proposal.labels is original_labels
    np.testing.assert_array_equal(figure.fit_samples_plot.getData()[0], axis[100:1101])
    assert len(final_inputs) == 2  # Review never runs inference again.


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_summary_layout_and_ranges_with_automation_metadata(workspace_gui, monkeypatch, theme):
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtTest import QTest

    from simpleSingleDishDataReductor.data.review import FinalFitTrace, FinalProposal

    window = workspace_gui.open()
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    select_row(window, 0)
    accept_and_summarize(window)
    app = workspace_gui.app
    app.processEvents()
    summary = window.polEnd
    figure = summary.newPolEndFig
    plot = figure.pSpec
    assert [sample.item for sample, _ in plot.legend.items if sample.item.isVisible()] == [figure.spectrumPlot]
    controls = (summary.leftWidget, figure, summary.goToNextPol, summary.performFit)
    geometry = [widget.geometry() for widget in controls]
    axis = window.data.velTab[window.actualBBC - 1]
    result = window.data.finalFitRes.copy()
    reason = "Excluded 6 short continuum-gap channels bracketed by predicted emission."
    labels = (0,) * result.size
    high_baseline = 10 * np.max(np.abs(result)) + 1
    trace = FinalFitTrace(result, np.ones(result.size, dtype=bool), np.full(result.size, high_baseline))
    monkeypatch.setattr(window.data, "_final_proposal", FinalProposal(reason=reason, labels=labels))
    monkeypatch.setattr(window.data, "_original_final_input", (window.actualBBC, result))
    monkeypatch.setattr(window.data, "_final_fit_trace", trace)

    plot.setRange(xRange=(-1, 1), yRange=(-0.5, 0.5), padding=0)
    limits = plot.viewRange()
    window._mainWindowWidget__show_final_spectrum(autorange=False)
    app.processEvents()
    assert [widget.geometry() for widget in controls] == geometry
    assert reason in summary.context_label.toolTip()
    assert figure.fit_samples_plot.getData()[0].size == result.size
    assert not figure.polynomial_plot.isVisible()
    summary.setDefaultRangeButton.click()
    assert_spectrum_in_range(figure)
    assert plot.viewRange()[1][1] < high_baseline
    plot.setRange(xRange=(-1, 1), yRange=(-0.5, 0.5), padding=0)
    _, polynomial_label = next(entry for entry in plot.legend.items if entry[0].item is figure.polynomial_plot)
    QTest.mouseClick(figure.viewport(), Qt.MouseButton.LeftButton,
                     pos=figure.mapFromScene(polynomial_label.sceneBoundingRect().center()))
    assert figure.polynomial_plot.isVisible()

    data_bounds = plot.vb.childrenBounds()
    for button, mouse_enabled in (
        (summary.zoomButton, True), (summary.removeChannels, False), (summary.fitPolynomial, False)
    ):
        button.click()
        assert tuple(plot.vb.mouseEnabled()) == (mouse_enabled, mouse_enabled)
        assert not any(plot.vb.autoRangeEnabled())
        figure.drawVline(1e6, "accepted")
        plot.scene().sigMouseMoved.emit(plot.vb.mapViewToScene(QPointF(1e6, 0)))
        assert figure.xCross.value() == pytest.approx(1e6)
        figure.set_final_review(axis, result, labels, trace, 1., result, trace.mask)
        app.processEvents()
        assert plot.viewRange() == limits
        assert plot.vb.childrenBounds() == data_bounds

    summary.setDefaultRangeButton.click()
    assert figure.polynomial_plot.isVisible()
    assert plot.viewRange() != limits
    assert plot.viewRange()[0][1] < 1e6
    assert plot.viewRange()[1][1] >= high_baseline


def test_advanced_edge_exclusion_updates_scan_fit_samples(workspace_gui, monkeypatch):
    from PyQt6.QtWidgets import QInputDialog

    window = workspace_gui.open()
    select_row(window, 0)
    data = window.data
    data.set_scan_fit_bounds([[1, 4096]])
    data.setFitOrder(1)
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *_: (2.5, True))
    window.edge_fraction_action.trigger()
    assert data.edge_fraction == .025
    plot = window.scanStacker.newScanFigure.fullYScanPlots["continuum"]
    channels, values = plot.getData()
    np.testing.assert_array_equal(channels[np.isfinite(values)], np.arange(103, 3995))
    window.scanStacker.addToStack.click()
    assert data._accepted_baselines[0].edge_fraction == .025


def wait_for_automation(window, app, *, limit=15):
    from PyQt6.QtTest import QTest

    deadline = monotonic() + limit
    while window._automation_worker is not None and monotonic() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert window._automation_worker is None


def configure_automation_dialog(monkeypatch, *, batch_size=2, force_overwrite=False):
    from simpleSingleDishDataReductor.UI.automation_dialog import AutomationDialog

    def accept(dialog):
        assert not dialog.force_overwrite.isChecked()
        dialog.force_overwrite.setChecked(force_overwrite)
        dialog.calibration.setCurrentIndex(1)
        dialog.batch.setValue(batch_size)
        dialog.tsys.setValue(2.)
        dialog.allow_mismatch.setChecked(True)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(AutomationDialog, "exec", accept)


def use_synthetic_decision_provider(monkeypatch):
    from simpleSingleDishDataReductor.data import batch
    from simpleSingleDishDataReductor.data.automation import DecisionProvider
    from simpleSingleDishDataReductor.data.review import ModelIdentity

    def labels(data):
        classes = np.zeros(data.shape, dtype=int)
        classes[:, 0] = 2
        classes[:, 7] = 1
        if data.shape[0] == 2:
            classes[1] = 1
        return np.eye(4)[classes]

    def provider(*args, **kwargs):
        models = {stage: SimpleNamespace(
            identity=ModelIdentity(stage, f"test-{stage}", "a" * 64, "cpu", "test"), predict=labels,
        ) for stage in ("scan", "final")}
        return DecisionProvider(*args, scan_model=models["scan"], final_model=models["final"], **kwargs)

    monkeypatch.setattr(batch, "DecisionProvider", provider)


def test_factory_failure_never_opens_an_unprepared_pair(workspace_gui, monkeypatch):
    from simpleSingleDishDataReductor.data.automation import DecisionProvider

    def missing_model(self):
        raise ValueError("Missing ONNX model")

    configure_automation_dialog(monkeypatch)
    monkeypatch.setattr(DecisionProvider, "prepare_models", missing_model)
    window = workspace_gui.open()
    view = window.startup_view
    view.automate_all.click()
    wait_for_automation(window, workspace_gui.app)
    view.needs_review.click()
    assert "Failed 3" in view.batch_summary.text()
    assert len(view.entries) == 3 and view.diagnostics.text() == "Review issue"
    assert all(e.session is None and not e.automation_issue and not e.automation_mode for e in view.entries)
    assert view.table.item(0, 2).text() == "Unresolved"
    assert view.table.item(0, 4).text() == "Missing ONNX model"
    assert not workspace_gui.calls


def test_async_automatic_selection_batch_failures_and_manual_review(workspace_gui, tmp_path, monkeypatch):
    from PyQt6.QtCore import QThread
    from simpleSingleDishDataReductor.UI.automation_dialog import AutomationProgress

    configure_automation_dialog(monkeypatch)
    use_synthetic_decision_provider(monkeypatch)
    window = workspace_gui.open()
    first, blocked, last = window.workspace.entries.values()
    blocked_file = tmp_path / "Same source_600010000.fits"
    blocked_file.write_bytes(b"prior product")
    loader = window._load_session
    gui_thread = QThread.currentThread()

    def load(*args):
        assert QThread.currentThread() is not gui_thread
        session = loader(*args)
        session.obs.mjd += (first.archive, blocked.archive, last.archive).index(args[0])
        return session

    monkeypatch.setattr(window, "_load_session", load)
    observed = []
    update = AutomationProgress.update_progress

    def record(dialog, event):
        assert QThread.currentThread() is gui_thread
        update(dialog, event)
        observed.append((event.entry.filename, event.outcome, dialog.observation.value(), dialog.overall.value()))

    monkeypatch.setattr(AutomationProgress, "update_progress", record)
    window.startup_view.table.selectAll()
    window.startup_view.automate.click()
    wait_for_automation(window, workspace_gui.app)

    assert first.status is last.status is Lifecycle.COMPLETED
    assert blocked.status is Lifecycle.NOT_STARTED
    assert "already exists" in blocked.automation_error
    view = window.startup_view
    assert "Failed 1" in view.batch_summary.text()
    view.needs_review.click()
    # Synthetic BBC grids differ. Published products with warnings also need review.
    assert first.grid_warning and last.grid_warning
    assert view.entries == [first, blocked, last]
    assert first.fits_path.is_file() and last.fits_path.is_file()
    view.all_observations.click()
    assert view.entries == [first, blocked, last]
    assert blocked_file.read_bytes() == b"prior product"
    assert window.workspace.product_owner(last.fits_path) == last.id
    assert "already exists" in window.startup_view.table.item(1, 4).text()
    assert window.startup_view.table.cellWidget(1, 1).text() == "Auto failed"
    assert [row[1] for row in observed if row[1]] == ["completed", "failed", "completed"]
    assert any(0 < row[2] < 95 for row in observed)
    assert [row[3] for row in observed] == sorted(row[3] for row in observed)
    assert observed[-1][3] == 100

    assert first.fits_path.name == "Same source_600000000.fits"
    original_path = first.fits_path
    original = original_path.read_bytes()
    select_row(window, 0)
    window.finishW.show_lhc.click()
    scan = window.scanStacker
    scan.nextScan.trigger()
    assert "continuum channels" in scan.revision_details.text()
    assert scan.newScanFigure.segmentation_points[2].getData()[0].size == 4096
    proposal = first.session.scan_proposal(1)
    assert not proposal.accepted
    scan.addToStack.click()
    assert first.session.scansInStack == [0, 1]
    assert not first.session.has_editable_final
    scan.finishPol.click()
    first.fits_destination = tmp_path / "reviewed.fits"
    window.polEnd.goToNextPol.click()
    assert first.status is Lifecycle.COMPLETED
    revised = first.session.polarization_reviews["LHC"]
    assert revised.scan_proposals[1] == proposal and revised.scan_overrides == {1}
    assert original_path.read_bytes() == original
    assert last.status is Lifecycle.COMPLETED

    window.workspace_back.click()
    window.startup_view.table.setCurrentCell(1, 0)
    configure_automation_dialog(monkeypatch, force_overwrite=True)
    window.startup_view.automate.click()
    wait_for_automation(window, workspace_gui.app)
    assert blocked.status is Lifecycle.COMPLETED and blocked.fits_path == blocked_file
    with fits.open(blocked_file) as hdus:
        assert hdus[1].header["NAXIS2"] == 2048


def test_automatic_overwrite_adopts_overlapping_results_on_gui_thread(workspace_gui, tmp_path, monkeypatch):
    configure_automation_dialog(monkeypatch, force_overwrite=True)
    use_synthetic_decision_provider(monkeypatch)
    window = workspace_gui.open()
    first, second, last = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window)
    retained = first.session
    destination = first.fits_path
    window.workspace_back.click()
    window.startup_view.table.selectAll()
    window.startup_view.automate.click()
    # Let the worker complete both publications before delivering the queued success events.
    assert window._automation_worker.wait(15000)
    wait_for_automation(window, workspace_gui.app)

    assert last.fits_path == destination and last.status is Lifecycle.COMPLETED
    assert window.workspace.product_owner(destination) == last.id
    assert first.session is retained and second.session is not None
    assert first.status is second.status is Lifecycle.IN_PROGRESS
    assert first.fits_path is second.fits_path is None
    select_row(window, 0)
    assert window.finishW.isVisible() and window.fits_destination_button.isVisible()
    alternative = tmp_path / "retained.fits"
    monkeypatch.setattr(window, "_choose_destination", lambda *_: alternative)
    window.fits_destination_button.click()
    assert first.status is Lifecycle.COMPLETED and first.fits_path == alternative
    assert window.workspace.product_owner(alternative) == first.id
    assert window.workspace.product_owner(destination) == last.id


def assert_spectrum_in_range(figure):
    x, y = figure.spectrumPlot.getData()
    assert len(x) == len(y) > 0
    for data, (low, high) in zip((x, y), figure.pSpec.viewRange(), strict=True):
        assert low <= np.min(data) <= np.max(data) <= high
    assert not any(figure.pSpec.vb.autoRangeEnabled())


def test_automated_summary_frames_data_on_first_entry_and_restores_zoom(workspace_gui, monkeypatch):
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtTest import QTest

    configure_automation_dialog(monkeypatch)
    use_synthetic_decision_provider(monkeypatch)
    window = workspace_gui.open()
    app = workspace_gui.app
    view = window.startup_view
    view.automate_all.click()
    wait_for_automation(window, app)

    select_row(window, 0)
    figure = window.polEnd.newPolEndFig
    plot = figure.pSpec
    for polarization, open_revision in (("LHC", window.finishW.show_lhc), ("RHC", window.finishW.show_rhc)):
        open_revision.click()
        # The shared editor still has the range of its previous content.
        plot.setRange(xRange=(1e6, 1e6 + 1), yRange=(1e6, 1e6 + 1), padding=0)
        window.scanStacker.finishPol.click()
        app.processEvents()
        assert window.polEnd.isVisible()
        assert window.data.selection.polarization == polarization
        assert_spectrum_in_range(figure)
        legend = plot.legend
        assert [sample.item for sample, _ in legend.items if sample.item.isVisible()] == [figure.spectrumPlot]
        x, y = figure.spectrumPlot.getData()
        limits = plot.viewRange()

        for sample, label in legend.items:
            was_visible = sample.item.isVisible()
            for target in (label, sample):
                position = figure.mapFromScene(target.sceneBoundingRect().center())
                QTest.mouseClick(figure.viewport(), Qt.MouseButton.LeftButton, pos=position)
                assert sample.item.isVisible() != was_visible
                assert plot.viewRange() == limits
                assert not window.polEnd.clickedOnce
                was_visible = not was_visible

        sample, label = next(entry for entry in legend.items if entry[0].item is figure.original_plot)
        QTest.mouseClick(figure.viewport(), Qt.MouseButton.LeftButton,
                         pos=figure.mapFromScene(label.sceneBoundingRect().center()))
        plot.scene().sigMouseMoved.emit(plot.vb.mapViewToScene(QPointF(1e6, 0)))
        trace = window.data.final_fit_trace
        _, original = window.data.original_final_input
        figure.set_final_review(x, original, window.data.final_proposal.labels, trace, 1.,
                                y, np.zeros(len(x), dtype=bool))
        app.processEvents()
        assert plot.viewRange() == limits
        assert sample.item.isVisible()
        theme = "light" if figure.theme == "dark" else "dark"
        next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
        assert sample.item.isVisible()
        assert plot.viewRange() == limits

        plot.setRange(xRange=(-1, 1), yRange=(-0.5, 0.5), padding=0)
        zoomed = plot.viewRange()
        window.polEnd.backToPol.click()
        window.scanStacker.finishPol.click()
        assert plot.viewRange() == zoomed
        window.workspace_back.click()
        select_row(window, 0)

    window.finishW.show_rhc.click()
    assert window.polEnd.isVisible()
    assert plot.viewRange() == zoomed


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.usefixtures("narrow_layout_font")
def test_workspace_actions_share_one_row_at_narrow_width(workspace_gui, theme):
    window = workspace_gui.open()
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    window.resize(740, 480)
    workspace_gui.app.processEvents()
    view = window.startup_view
    buttons = (view.automate_all, view.automate, view.remove, view.open)
    assert [button.text().replace("&", "") for button in buttons] == [
        "Auto reduce all", "Auto reduce selected", "Remove entry", "Start reduction"
    ]
    assert all(not button.icon().isNull() for button in buttons)
    assert [button.property("ssddrIcon") for button in buttons] == [
        "bolt-solid", "bolt-solid", "trash-can-solid", "play-solid"
    ]
    assert view.open.property("role") == "primary"
    assert len({button.iconSize().width() for button in buttons}) == 1

    def check_actions():
        row = buttons[-1].parentWidget()
        assert window.width() == 740
        assert len({button.y() for button in buttons}) == len({button.height() for button in buttons}) == 1
        assert all(right.x() - left.geometry().right() - 1 == 8 for left, right in zip(buttons, buttons[1:]))
        assert_buttons_fit(row, buttons)
        assert buttons[-1].geometry().right() == row.rect().right()

    check_actions()

    select_row(window, 0)
    window.show_workspace()
    restored, _, missing = window.workspace.entries.values()
    assert restored.status is Lifecycle.IN_PROGRESS
    view.table.setCurrentCell(0, 0)
    assert view.open.text().replace("&", "") == "Resume reduction"
    window.resize(740, 480)
    workspace_gui.app.processEvents()
    check_actions()

    missing.archive.unlink()
    view.table.setCurrentCell(2, 0)
    assert view.open.text() == "Locate archive…"
    workspace_gui.app.processEvents()
    check_actions()


def test_automatic_reduction_of_all_uses_one_batch(workspace_gui, tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.UI.automation_dialog import AutomationDialog

    configure_automation_dialog(monkeypatch)
    use_synthetic_decision_provider(monkeypatch)
    dialogs = []
    accept = AutomationDialog.exec

    def record_dialog(dialog):
        dialogs.append(dialog)
        dialog.mode.setCurrentText("ON/OFF")
        return accept(dialog)

    monkeypatch.setattr(AutomationDialog, "exec", record_dialog)
    window = workspace_gui.open()
    complete, partial, first = window.workspace.entries.values()
    select_row(window, 1)
    window.show_workspace()
    session = partial.session
    published = tmp_path / "existing.fits"
    published.write_bytes(b"existing product")
    complete.fits_path = published
    window.workspace.record_product(complete, published)
    more = [tmp_path / name for name in ("extra.tar.bz2", "missing.tar.bz2")]
    for path in more:
        path.touch()
    window.add_archives(more)
    more[1].unlink()
    second, missing = tuple(window.workspace.entries.values())[-2:]
    second.on_off, second.mode_override = None, True
    load = window._load_session

    def load_distinct_epoch(archive, *args):
        session = load(archive, *args)
        if archive == second.archive:
            session.obs.mjd += 1
        return session

    monkeypatch.setattr(window, "_load_session", load_distinct_epoch)
    view = window.startup_view
    view.table.clearSelection()
    assert not view.automate.isEnabled()
    assert view.automate_all.isEnabled()
    view.automate_all.click()
    assert window._automation_worker is not None
    assert not view.automate_all.isEnabled()
    wait_for_automation(window, workspace_gui.app)
    assert len(dialogs) == 1
    assert first.status is second.status is Lifecycle.COMPLETED
    assert first.fits_path.is_file() and second.fits_path.is_file()
    assert first.mode_info["requested"] == "on_off"
    assert second.mode_info["requested"] == "auto"
    assert partial.session is session and partial.status is Lifecycle.IN_PROGRESS
    assert complete.fits_path == published and published.read_bytes() == b"existing product"
    assert missing.status is Lifecycle.NOT_STARTED
    assert not view.automate_all.isEnabled()


def test_async_automatic_cancel_keeps_completed_and_skips_later(workspace_gui, tmp_path, monkeypatch):
    from PyQt6.QtTest import QTest

    configure_automation_dialog(monkeypatch)
    use_synthetic_decision_provider(monkeypatch)
    window = workspace_gui.open()
    first, second, third = window.workspace.entries.values()
    load = window._load_session
    reading = Event()
    release = Event()

    def slow_load(archive, *args):
        if archive == second.archive:
            reading.set()
            assert release.wait(5)
        return load(archive, *args)

    monkeypatch.setattr(window, "_load_session", slow_load)
    window.startup_view.table.selectAll()
    window.startup_view.automate.click()
    try:
        deadline = monotonic() + 5
        while not reading.is_set() and monotonic() < deadline:
            QTest.qWait(5)
        assert reading.is_set()
        workspace_gui.app.processEvents()
        assert first.status is Lifecycle.COMPLETED
        window._automation_progress.cancel.click()
        assert "Cancellation requested" in window._automation_progress.current.text()
    finally:
        release.set()
        wait_for_automation(window, workspace_gui.app)
    assert first.fits_path.is_file()
    assert second.session is third.session is None
    assert list(tmp_path.glob("*.fits")) == [first.fits_path]
    assert "Cancelled" in window.statusBar().currentMessage()
    assert second.automation_cancelled and third.automation_cancelled
    assert "Failed 0 · Cancelled 2" in window.startup_view.batch_summary.text()
    assert [path for path, _ in workspace_gui.calls] == workspace_gui.archives[:2]


@pytest.mark.parametrize("on_off", [False, True])
def test_final_review_shows_skipped_segmentation_or_fit(workspace_gui, tmp_path, on_off):
    from simpleSingleDishDataReductor.data.automation import DecisionProvider
    from simpleSingleDishDataReductor.data.review import ModelIdentity

    window = workspace_gui.open()
    entry = next(iter(window.workspace.entries.values()))
    entry.on_off = on_off

    def final_predict(batch):
        assert not on_off
        return np.broadcast_to(np.array([0., 1., 0., 0.]), (*batch.shape, 4))

    provider = DecisionProvider(
        scan_model=SimpleNamespace(identity=ModelIdentity("scan", "scan", "a" * 64, "cpu", "test"),
                                   predict=lambda batch: np.broadcast_to([1., 0., 0., 0.], (*batch.shape, 4))),
        final_model=SimpleNamespace(identity=ModelIdentity("final", "final", "b" * 64, "cpu", "test"),
                                    predict=final_predict),
    )
    assert window.reduce_observation(entry, provider=provider, destination=tmp_path / "skipped.fits",
                                     allow_grid_mismatch=True)
    select_row(window, 0)
    window.finishW.show_lhc.click()
    window.scanStacker.finishPol.click()

    editor = window.polEnd
    assert editor.calCoeffFig.caltabPlot.xData is None
    assert editor.calCoeffFig.usedCalCoeffPlot.xData is None
    reason = "disabled for on-off" if on_off else "Final edits skipped"
    assert reason in editor.context_label.toolTip()
    figure = editor.newPolEndFig
    assert figure.polynomial_plot.xData is None
    assert figure.fit_samples_plot.xData is None
    np.testing.assert_array_equal(figure.spectrumPlot.yData, figure.original_plot.yData)
    if on_off:
        assert all(item.xData is None for item in figure.segmentation_points)
    else:
        np.testing.assert_array_equal(figure.segmentation_points[2].xData, figure.spectrumPlot.xData)


def test_recent_workspace_startup_reconstructs_rows_without_loading(workspace_gui, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog

    from simpleSingleDishDataReductor.UI.recent_workspaces import RecentWorkspacesDialog
    from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory

    history = WorkspaceHistory(tmp_path / "workspaces.json")
    long_archive = tmp_path / ("directory-" * 15) / ("observation-" * 15 + ".tar.bz2")
    long_archive.parent.mkdir()
    long_archive.touch()
    original = workspace_gui.open([*workspace_gui.archives[:2], str(long_archive)], history=history)
    select_row(original, 0)
    original.show_workspace()
    first, second, third = original.workspace.entries.values()
    assert first.status is Lifecycle.IN_PROGRESS
    path = tmp_path / "published.fits"
    path.touch()
    second.fits_path = path
    original.workspace.record_product(second, path)
    original.close()
    third.archive.unlink()
    record, = history.load()
    reads = list(workspace_gui.calls)

    def resume(dialog):
        from PyQt6.QtCore import Qt

        assert dialog.width() == 702
        dialog.resize(850, 390)
        assert dialog.width() == 850
        assert dialog.table.textElideMode() == Qt.TextElideMode.ElideMiddle
        paths = dialog.table.item(0, 3)
        metrics = dialog.table.fontMetrics()
        assert metrics.horizontalAdvance(paths.text()) > dialog.table.columnWidth(3)
        assert paths.toolTip().splitlines() == [str(entry.archive) for entry in (first, second, third)]
        assert dialog.table.item(0, 1).text() == "3"
        assert dialog.table.item(0, 2).text() == "1"
        dialog.resume.click()
        return dialog.result()

    monkeypatch.setattr(RecentWorkspacesDialog, "exec", resume)
    restored = workspace_gui.open([], history=history)
    interrupted, complete, missing = restored.workspace.entries.values()
    assert workspace_gui.calls == reads
    assert interrupted.status is Lifecycle.NOT_STARTED
    assert complete.status is Lifecycle.COMPLETED and complete.session is None
    restored.startup_view.table.setCurrentCell(1, 0)
    assert not restored.startup_view.open.isEnabled()
    restored.startup_view.table.setCurrentCell(2, 0)
    assert "missing" in restored.startup_view.detail.text().lower()
    replacement = tmp_path / "replacement.tar.bz2"
    replacement.touch()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(replacement), ""))
    restored.startup_view.open.click()
    assert missing.archive == replacement
    resumed, = history.load()
    assert resumed.id == record.id
    assert resumed.settings["observations"][2]["archive"] == str(replacement)


def test_explicit_startup_archive_bypasses_recent_workspace_dialog(workspace_gui, tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.UI.recent_workspaces import RecentWorkspacesDialog
    from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory

    history = WorkspaceHistory(tmp_path / "workspaces.json")
    workspace_gui.open(history=history)

    def unexpected_dialog(_):
        pytest.fail("Explicit startup archives opened recent workspaces")

    monkeypatch.setattr(RecentWorkspacesDialog, "exec", unexpected_dialog)
    window = workspace_gui.open(workspace_gui.archives[:1], history=history)
    assert window.active_entry.session is not None
    assert workspace_gui.calls == [(workspace_gui.archives[0], False)]
    assert len(history.load()) == 2


def test_recent_workspace_history_removal_can_start_empty(workspace_gui, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QPushButton

    from simpleSingleDishDataReductor.UI.recent_workspaces import RecentWorkspacesDialog
    from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory

    history = WorkspaceHistory(tmp_path / "workspaces.json")
    original = workspace_gui.open(history=history)
    product = tmp_path / "saved.fits"
    product.touch()
    entry = next(iter(original.workspace.entries.values()))
    entry.fits_path = product
    original.workspace.record_product(entry, product)
    original.close()

    def remove_and_start_empty(dialog):
        dialog.remove.click()
        assert dialog.table.rowCount() == 0
        assert not dialog.resume.isEnabled()
        next(button for button in dialog.findChildren(QPushButton)
             if button.text() == "New empty workspace").click()
        return dialog.result()

    monkeypatch.setattr(RecentWorkspacesDialog, "exec", remove_and_start_empty)
    empty = workspace_gui.open([], history=history)
    assert not empty.workspace.entries and history.load() == []
    assert product.is_file() and all(Path(archive).is_file() for archive in workspace_gui.archives)


def wait_for_model_operation(dialog):
    from PyQt6.QtTest import QTest

    deadline = monotonic() + 5
    while dialog.busy and monotonic() < deadline:
        QTest.qWait(5)
    assert not dialog.busy


def test_advanced_model_bundle_controls(workspace_gui, monkeypatch, tmp_path):
    import json
    from importlib.resources import files

    from PyQt6.QtWidgets import QFileDialog

    open_window = workspace_gui.open
    window = open_window(paths=[])
    source = tmp_path / "bundle"
    source.mkdir()
    for entry in files("simpleSingleDishDataReductor.ml").joinpath("factory").iterdir():
        (source / entry.name).write_bytes(entry.read_bytes())
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["model_version"] = "2.0"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(source))
    action = next(item for item in window.advanced_menu.actions() if item.text() == "Model bundles…")
    action.trigger()
    dialog = window._model_dialog
    monkeypatch.setattr(dialog, "_confirm", lambda _: True)
    assert dialog.isVisible() and not dialog.isModal()
    assert "Factory model bundle" in dialog.summary.text()
    assert not dialog.rollback.isEnabled()
    dialog.install_dir.click()
    wait_for_model_operation(dialog)
    assert "User-installed model bundle" in dialog.summary.text()
    assert "Version 2.0" in dialog.summary.text()
    dialog.restore.click()
    wait_for_model_operation(dialog)
    assert "Factory model bundle" in dialog.summary.text()
    dialog.rollback.click()
    wait_for_model_operation(dialog)
    assert "Version 2.0" in dialog.summary.text()


def test_model_dialog_and_cli_open_same_installed_bundle(workspace_gui, publish_model, tmp_path, capsys):
    from simpleSingleDishDataReductor.headless import main
    from simpleSingleDishDataReductor.ml.bundles import BundleManager

    manager = BundleManager()
    archive = tmp_path / "models.zip"
    archive.write_bytes(publish_model().archive)
    identity = manager.install(archive)
    window = workspace_gui.open(paths=[])
    window._show_model_bundles()
    dialog = window._model_dialog
    assert f"Version {identity.version}" in dialog.summary.text()
    assert dialog.manager.status() == manager.status()
    assert main(["models", "status"]) == 0
    assert dialog.manager.status().active.describe() in capsys.readouterr().out


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_model_update_notification_and_confirmed_install(workspace_gui, monkeypatch,
                                                         publish_model, model_http, theme):
    import json

    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLabel

    from simpleSingleDishDataReductor.UI.application_updates import stable_tag
    from simpleSingleDishDataReductor.application import application_release
    from simpleSingleDishDataReductor.ml import repository

    published = publish_model()
    catalog_url = repository.ModelRepository()._catalog_url()
    archive_url = published.metadata["archive"]["url"]
    model_http.responses[catalog_url] = json.dumps(published.catalog).encode()
    monkeypatch.setattr(repository.requests, "get", model_http.get)

    window = workspace_gui.open()
    checks = []
    monkeypatch.setattr(window._application_update, "check", lambda *, manual=False: checks.append(manual))
    window.check_application_updates()
    action = next(a for a in window.help_menu.actions() if a.text() == "Check for application updates…")
    action.trigger()
    assert checks == [False, True]
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    select_row(window, 0)
    session = window.data
    bar = window.statusBar()
    indicator = QLabel("Existing status indicator")
    bar.addPermanentWidget(indicator)
    status = "Existing calibration status"
    bar.showMessage(status)

    def layout():
        workspace_gui.app.processEvents()
        return window.minimumSize(), window.minimumSizeHint(), bar.geometry(), indicator.geometry()

    updates = window._updates_menu
    with_update_slot = layout()
    policy = updates.sizePolicy()
    policy.setRetainSizeWhenHidden(False)
    updates.setSizePolicy(policy)
    without_update_slot = layout()
    assert with_update_slot[0].width() <= without_update_slot[0].width()
    assert with_update_slot[1].width() <= without_update_slot[1].width()
    policy.setRetainSizeWhenHidden(True)
    updates.setSizePolicy(policy)

    wide = window.width()
    window.resize(window.minimumSizeHint().width(), window.height())
    narrow_layout = layout()
    window.check_model_updates()
    dialog = window._model_dialog
    wait_for_model_operation(dialog)
    assert not dialog.isVisible()
    assert updates.isVisible() and updates.models.isVisible()
    assert updates.models.text() == "Segmentation model update · 0.1.0 → 0.11.0"
    assert "Installed version 0.1.0. Available version 0.11.0." in updates.models.toolTip()
    window._notify_application_update(stable_tag("v99.10"))
    assert updates.application.text() == f"Application update · {application_release()} → 99.10"
    assert layout() == narrow_layout
    branding = window.menuBar().cornerWidget().findChild(QLabel, "universityLogo")
    assert window.menuBar().rect().contains(updates.rect().translated(updates.mapTo(window.menuBar(), updates.rect().topLeft())))
    assert not updates.rect().translated(updates.pos()).intersects(
        branding.rect().translated(branding.mapTo(updates.parentWidget(), branding.rect().topLeft()))
    )

    window.resize(wide, window.height())
    wide_layout = layout()
    window._notify_model_update("", None)
    assert layout() == wide_layout
    window._notify_model_update("0.1.0", dialog.latest)
    assert layout() == wide_layout
    assert bar.currentMessage() == status
    assert all(not action.icon().isNull() for action in (updates.application, updates.models))
    assert window.data is session
    assert [url for url, _ in model_http.calls] == [catalog_url]

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    menu = updates.menu()
    menu.popup(updates.mapToGlobal(updates.rect().bottomLeft()))
    workspace_gui.app.processEvents()
    for action in (updates.application, updates.models):
        assert menu.rect().contains(menu.actionGeometry(action))
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(updates.application).center())
    assert opened == ["https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases/tag/v99.10"]
    menu.popup(updates.mapToGlobal(updates.rect().bottomLeft()))
    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(updates.models).center())
    assert dialog.isVisible() and not dialog.isModal()
    assert "0.11.0" in dialog.remote_summary.text()
    assert "2026-12-03" in dialog.remote_summary.text()
    assert published.metadata["description"] in dialog.remote_summary.text()
    assert dialog.download.isEnabled()
    monkeypatch.setattr(dialog, "_confirm", lambda _: False)
    dialog.download.click()
    assert len(model_http.calls) == 1
    assert dialog.manager.status().factory

    dialog.close()
    window.check_model_updates()
    wait_for_model_operation(dialog)
    assert updates.models.isVisible()
    window._show_model_bundles()

    downloading = Event()
    allow_download = Event()

    def download():
        downloading.set()
        if not allow_download.wait(5):
            raise TimeoutError("Test did not release the transfer")
        return model_http.response(published.archive)

    model_http.responses[archive_url] = download
    monkeypatch.setattr(dialog, "_confirm", lambda _: True)
    dialog.download.click()
    try:
        assert downloading.wait(5)
        workspace_gui.app.processEvents()
        assert dialog.progress.isVisible()
        assert "Downloading" in dialog.feedback.text()
        assert not any(button.isEnabled() for button in
                       (dialog.check, dialog.download, dialog.install_dir, dialog.install_zip,
                        dialog.rollback, dialog.restore))
        assert window.data is session
    finally:
        allow_download.set()
    wait_for_model_operation(dialog)
    assert "Remote model bundle" in dialog.summary.text()
    assert "Version 0.11.0" in dialog.summary.text()
    assert not dialog.download.isEnabled()
    assert updates.isVisible() and updates.application.isVisible() and not updates.models.isVisible()
    dialog.check.click()
    wait_for_model_operation(dialog)
    assert dialog.feedback.text() == "No model updates are available."
    dialog.rollback.click()
    wait_for_model_operation(dialog)
    assert "Factory model bundle" in dialog.summary.text()


def test_offline_startup_and_manual_update_result(workspace_gui, monkeypatch, model_http):
    import requests
    from PyQt6.QtTest import QTest

    from simpleSingleDishDataReductor.ml import repository

    started = Event()
    finish = Event()

    def unavailable():
        started.set()
        if not finish.wait(5):
            raise TimeoutError("Test did not release the transfer")
        raise requests.ConnectionError("Offline")

    catalog_url = repository.ModelRepository()._catalog_url()
    model_http.responses[catalog_url] = unavailable
    monkeypatch.setattr(repository.requests, "get", model_http.get)
    window = workspace_gui.open()
    window.check_model_updates()
    dialog = window._model_dialog
    try:
        assert started.wait(5)
        assert window.isVisible()
        selects = []
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, lambda: selects.append(select_row(window, 0)))
        QTest.qWait(10)
        assert selects and window.data is not None
        assert dialog.manager.load().identity.version == "0.1.0"
    finally:
        finish.set()
    wait_for_model_operation(dialog)
    assert dialog.feedback.text() == ""
    assert not window._updates_menu.isVisible()
    window._show_model_bundles()
    dialog.check.click()
    wait_for_model_operation(dialog)
    assert "Could not check for model updates" in dialog.feedback.text()
    assert "Check your connection" in dialog.feedback.text()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_manual_caltab_import_adopts_snapshot_without_changing_results(workspace_gui, tmp_path, monkeypatch, theme):
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QFileDialog

    from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache

    monkeypatch.setattr("requests.get", lambda *a, **kw: pytest.fail("Manual import must stay offline"))
    window = workspace_gui.open(calibrate=True)
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    first, second, third = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window, manual=True)
    assert first.status is Lifecycle.COMPLETED
    product = first.fits_path.read_bytes()
    saved = first.session.saved_calibration.copy()
    window.workspace_back.click()
    select_row(window, 1)
    accept_and_summarize(window)
    window.polEnd.setManualCal.click()
    window.calCoeffChanger.setText(2.)
    window.calCoeffChanger.apply.click()
    session = second.session
    applied = session.applied_provenance["LHC"]
    decisions = session.scans_proceed.copy()
    spectrum = window.polEnd.newPolEndFig.spectrumPlot.yData.copy()

    band = tmp_path / "import" / "CALTAB_M"
    band.mkdir(parents=True)
    (band / "CALTAB_L1").write_text("9999 4\n10001 6\n")
    (band / "CALTAB_R1").write_text("9998 6\n10002 8\n")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(band))
    cache = CalibrationCache()
    prompts = []

    def confirm(title, message):
        assert title == "Load caltabs manually"
        assert not cache.path.exists()
        assert "LHC CALTAB_L1   MJD 59999.000000–60001.000000" in message
        assert "RHC CALTAB_R1   MJD 59998.000000–60002.000000" in message
        prompts.append(message)
        return len(prompts) == 2

    monkeypatch.setattr(window, "_confirm", confirm)
    action = window.load_caltabs_a
    assert action in window.advanced_menu.actions()
    assert action.text() == "Load caltabs manually…" and action.isEnabled()
    action.trigger()
    assert window._calibration_worker is None and not cache.path.exists()
    action.trigger()
    deadline = monotonic() + 5
    while window._calibration_worker is not None and monotonic() < deadline:
        workspace_gui.app.processEvents()
        QTest.qWait(5)
    assert window._calibration_worker is None
    assert session.available_calibration["LHC"][0] == 5.
    assert session.applied_provenance["LHC"] == applied
    assert session.scans_proceed == decisions
    np.testing.assert_array_equal(window.polEnd.newPolEndFig.spectrumPlot.yData, spectrum)
    assert first.session.saved_calibration == saved
    assert first.fits_path.read_bytes() == product
    window.workspace_back.click()
    select_row(window, 2)
    assert third.session.caltabs[0].coefficient(60000, False) == 7.
    monkeypatch.setattr(window, "_confirm", lambda *args: True)


def wait_for_calibration_update(window, app):
    from PyQt6.QtTest import QTest

    deadline = monotonic() + 5
    while window._calibration_worker is not None and monotonic() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert window._calibration_worker is None


@pytest.mark.parametrize("empty", [True, False])
def test_download_caltabs_from_workspace(workspace_gui, monkeypatch, model_http, empty):
    from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache

    gui = workspace_gui
    window = gui.open([] if empty else gui.archives, calibrate=True)
    assert window.data is None and not gui.calls
    assert bool(window.workspace.entries) != empty
    cache = CalibrationCache()
    (label, _, urls), = cache._configured_bands()
    assert label == "CALTAB_M"
    for url in urls:
        model_http.responses[url] = b"9999 4\n10001 6\n"
    monkeypatch.setattr("requests.get", model_http.get)
    assert window.download_caltabs_a.isEnabled() and window.load_caltabs_a.isEnabled()
    window.download_caltabs_a.trigger()
    assert not window.download_caltabs_a.isEnabled() and not window.load_caltabs_a.isEnabled()
    wait_for_calibration_update(window, gui.app)

    assert window.download_caltabs_a.isEnabled() and window.load_caltabs_a.isEnabled()
    assert window.data is None and "future observations" in window.statusBar().currentMessage()
    assert tuple(url for url, _ in model_http.calls) == urls
    if empty:
        window.add_archives(gui.archives)
    select_row(window, 0)
    assert window.data.caltabs[0].coefficient(60000, True) == 5.
    assert tuple(url for url, _ in model_http.calls) == urls


def test_import_caltabs_from_empty_workspace(workspace_gui, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog

    gui = workspace_gui
    window = gui.open([], calibrate=True)
    band = tmp_path / "CALTAB_M"
    band.mkdir()
    for name in ("CALTAB_L1", "CALTAB_R1"):
        (band / name).write_text("9999 6\n10001 8\n")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(band))
    monkeypatch.setattr("requests.get", lambda *a, **k: pytest.fail("Manual imports must stay offline"))
    assert window.load_caltabs_a.isEnabled()
    window.load_caltabs_a.trigger()
    assert not window.download_caltabs_a.isEnabled() and not window.load_caltabs_a.isEnabled()
    wait_for_calibration_update(window, gui.app)

    assert window.data is None and "future observations" in window.statusBar().currentMessage()
    window.add_archives(gui.archives)
    select_row(window, 0)
    assert window.data.caltabs[0].coefficient(60000, False) == 7.


def test_completed_reduction_can_update_global_caltabs(workspace_gui, monkeypatch, model_http):
    from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache

    gui = workspace_gui
    window = gui.open(calibrate=False)
    select_row(window, 0)
    finish_observation(window, manual=True)
    entry = window.active_entry
    session = entry.session
    saved = session.saved_calibration.copy()
    product = entry.fits_path.read_bytes()
    cache = CalibrationCache()
    for _, _, urls in cache._configured_bands():
        for url in urls:
            model_http.responses[url] = b"9999 4\n10001 6\n"
    monkeypatch.setattr("requests.get", model_http.get)
    assert window.download_caltabs_a.isEnabled() and window.load_caltabs_a.isEnabled()
    window.download_caltabs_a.trigger()
    wait_for_calibration_update(window, gui.app)

    assert cache.load() and not session.caltabs
    assert entry.status is Lifecycle.COMPLETED
    assert session.saved_calibration == saved
    assert entry.fits_path.read_bytes() == product


def test_daily_caltab_updates_use_new_snapshots_only_for_new_sessions(workspace_gui, monkeypatch, model_http):
    from datetime import datetime, timedelta, timezone

    gui = workspace_gui
    window = gui.open([], calibrate=True)
    cache = window._calibration_cache
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    cache.clock = lambda: now
    urls = [url for _, _, pair in cache._configured_bands() for url in pair]
    started, release = Event(), Event()

    def first_download():
        started.set()
        if not release.wait(5):
            raise TimeoutError("Test did not release the transfer")
        return model_http.response(b"9999 4\n10001 6\n")

    model_http.responses.update(dict.fromkeys(urls, b"9999 4\n10001 6\n"))
    model_http.responses[urls[0]] = first_download
    monkeypatch.setattr("requests.get", model_http.get)
    window.statusBar().showMessage("Existing status")
    window.start_calibration_updates()
    try:
        gui.app.processEvents()
        assert started.wait(3)
        assert window._calibration_session is None
        assert not window.download_caltabs_a.isEnabled() and not window.load_caltabs_a.isEnabled()
        assert window.statusBar().currentMessage() == "Existing status"
    finally:
        release.set()
        wait_for_calibration_update(window, gui.app)

    assert window._calibration_timer.isActive()
    assert window._calibration_timer.interval() == 24 * 60 * 60 * 1000
    assert cache.freshness() == (now, now)
    window._show_calibration_freshness()
    assert "2026-12-04 00:00 UTC" in window._calibration_updated_a.text()
    window.add_archives(gui.archives)
    select_row(window, 0)
    accept_and_summarize(window)
    session = window.data
    snapshot = session.caltabs
    window.polEnd.useCalibrations.click()
    assert session.applied_coefficients["LHC"] == 5.

    now += timedelta(days=1)
    model_http.responses.update(dict.fromkeys(urls, b"9999 8\n10001 10\n"))
    window._calibration_timer.timeout.emit()
    wait_for_calibration_update(window, gui.app)
    assert session.caltabs is snapshot
    assert session.applied_coefficients["LHC"] == 5.
    assert cache.freshness() == (now, now)
    window.workspace_back.click()
    select_row(window, 1)
    assert window.data.caltabs[0].coefficient(60000, True) == 9.
    assert not gui.messages


def test_offline_daily_caltab_check_retries_and_respects_preference(workspace_gui, monkeypatch, model_http, caplog):
    from datetime import datetime, timedelta, timezone
    import requests

    gui = workspace_gui
    window = gui.open([], calibrate=False)
    cache = window._calibration_cache
    now = datetime(2026, 12, 4, tzinfo=timezone.utc)
    cache.clock = lambda: now
    urls = [url for _, _, pair in cache._configured_bands() for url in pair]
    model_http.responses.update(dict.fromkeys(urls, requests.ConnectionError("offline")))
    monkeypatch.setattr("requests.get", model_http.get)

    window.start_calibration_updates()
    gui.app.processEvents()
    wait_for_calibration_update(window, gui.app)
    assert cache.freshness() == (None, None)
    assert "offline" in caplog.text and not gui.messages
    assert not window.statusBar().currentMessage()
    assert window._calibration_timer.interval() == 60 * 60 * 1000

    now += timedelta(hours=1)
    model_http.responses.update(dict.fromkeys(urls, b"9999 4\n10001 6\n"))
    window._calibration_timer.timeout.emit()
    wait_for_calibration_update(window, gui.app)
    assert cache.freshness() == (now, now)
    assert not window.workspace.default_calibrate  # The update is independent of --nocal.

    window.auto_caltabs_a.trigger()
    assert not window._calibration_timer.isActive()
    assert not window.preferences.load_calibration_updates()
    window.start_calibration_updates()
    gui.app.processEvents()
    assert not window._calibration_timer.isActive()
    now += timedelta(minutes=5)
    window.download_caltabs_a.trigger()
    wait_for_calibration_update(window, gui.app)
    assert cache.freshness() == (now, now - timedelta(minutes=5))
    assert "cache updated" in window.statusBar().currentMessage()
    assert not window._calibration_timer.isActive()


@pytest.mark.parametrize("on_off", [False, True])
def test_default_and_manual_final_solver_support(workspace_gui, on_off, monkeypatch):
    from ncu_salsa_rt4 import reduction

    window = workspace_gui.open()
    next(iter(window.workspace.entries.values())).on_off = on_off
    select_row(window, 0)
    data = window.data
    scan = window._scan_preview.fit
    assert bool(scan.fit.mask[2048]) is not on_off
    data.addToStack(0)
    window.scanStacker.finishPol.setEnabled(True)
    window.scanStacker.finishPol.click()
    axis = data.velTab[data.actualBBC - 1]
    calls = []
    solve = np.polyfit

    def capture(x, *args, **kwargs):
        calls.append(x)
        return solve(x, *args, **kwargs)

    monkeypatch.setattr(np, "polyfit", capture)
    window.polEnd.performFit.click()
    mask = reduction.channel_mask(axis.size, reduction.default_final_ranges(axis.size), inclusive=False)
    mask = reduction.effective_fit_mask(data.meanStack, mask)
    np.testing.assert_array_equal(calls[-1], data._fit_velocity(data.actualBBC)[mask])
    np.testing.assert_array_equal(window.polEnd.newPolEndFig.fit_samples_plot.getData()[0], axis[mask])
    original = data.finalFitRes.copy()
    window.polEnd.fitBoundChannels = [[axis[800], axis[100]]]
    window._mainWindowWidget__set_fit_order(1)
    assert "Review extrapolation" in window.statusBar().currentMessage()
    assert data.finalFitBoundChannels == [(100, 801)]
    window.reset_baseline.trigger()
    assert data.final_origin == "Default"
    window._mainWindowWidget__set_fit_order(10)
    np.testing.assert_array_equal(data.finalFitRes, original)


def test_application_notice_menu_and_browser_refusal(workspace_gui, monkeypatch):
    from PyQt6 import QtCore, QtGui, QtTest, QtWidgets
    from simpleSingleDishDataReductor.UI.application_updates import stable_tag

    window = workspace_gui.open([])
    window.show()
    checker = window._application_update
    checker.installed = "1.44"
    checker.release_changed.emit(checker._available(stable_tag("v1.44.1")))
    workspace_gui.app.processEvents()
    button = window._updates_menu
    expected = "https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases/tag/v1.44.1"
    opened = []
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    click = QtCore.Qt.MouseButton.LeftButton
    QtTest.QTest.mouseClick(button, click, pos=button.rect().center())
    assert opened == [expected]
    checker.manual_release.emit()
    workspace_gui.app.processEvents()
    menu = button.menu()
    assert menu.isVisible()
    QtTest.QTest.mouseClick(menu, click, pos=menu.actionGeometry(button.application).center())
    assert opened == [expected, expected]
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda url: False)
    button.application.trigger()
    box = window.findChild(QtWidgets.QMessageBox)
    assert box.isVisible() and box.informativeText() == expected
    next(b for b in box.buttons() if b.text() == "Copy link").click()
    assert workspace_gui.app.clipboard().text() == expected
    assert window._model_dialog is None


@pytest.mark.parametrize("rest_mhz", [12178.595, 22235., 1665., 5900., 7000.])
def test_coverage_follows_selected_bbcs_across_sessions(workspace_gui, monkeypatch, rest_mhz):
    from simpleSingleDishDataReductor.data import dataClass

    gui = workspace_gui
    window = gui.open(calibrate=True)
    prompts = []
    monkeypatch.setattr(window, "display_caltab_prompt", prompts.append)
    original = dataClass.load_observation

    def read(filename, on_off):
        obs = original(filename, on_off)
        for scan in obs.scans:
            scan.rest[2:] = rest_mhz
        return obs

    monkeypatch.setattr(dataClass, "load_observation", read)
    unsupported, mixed, reverse = window.workspace.entries.values()
    unsupported.default_bbcs = (4, 3)
    mixed.default_bbcs = (4, 1)
    reverse.default_bbcs = (2, 3)
    window.enter_observation(unsupported)
    assert not prompts
    accept_and_summarize(window)
    assert window.data.applied_coefficients["LHC"] is None
    assert "calibration table" not in window.statusBar().currentMessage().lower()
    window.polEnd.setManualCal.click()
    window.calCoeffChanger.setText(2.)
    window.calCoeffChanger.apply.click()
    assert window.data.applied_coefficients["LHC"] == 2.
    window.enter_observation(mixed)
    assert len(prompts) == 1 and "RHC (BBC 1)" in prompts[0] and "LHC" not in prompts[0]
    window.enter_observation(unsupported)
    assert len(prompts) == 1 and window.data.applied_coefficients["LHC"] == 2.
    window.enter_observation(reverse)
    assert len(prompts) == 2 and "LHC (BBC 2)" in prompts[1] and "RHC" not in prompts[1]
    assert len(gui.calls) == 3


@pytest.mark.parametrize("snapshot", ["missing", "corrupt", "valid", "outside"])
def test_m_coverage_prompt(workspace_gui, monkeypatch, tmp_path, snapshot, caplog):
    window = workspace_gui.open(calibrate=True)
    cache = window._calibration_cache
    prompts = []
    monkeypatch.setattr(window, "display_caltab_prompt", prompts.append)
    if snapshot == "corrupt":
        cache.directory.mkdir(parents=True, exist_ok=True)
        cache.path.write_text("broken")
    elif snapshot != "missing":
        folder = tmp_path / "CALTAB_M"
        folder.mkdir()
        (folder / "CALTAB_L1").write_text("9999 2\n10001 4\n")
        (folder / "CALTAB_R1").write_text("9999 2\n" if snapshot == "outside" else "10000 4\n")
        cache.publish_import(cache.prepare_import(folder))
    select_row(window, 0)
    if snapshot == "valid":
        assert not prompts
        accept_and_summarize(window)
        assert window.data.applied_coefficients["LHC"] == 3.
    elif snapshot == "outside":
        assert len(prompts) == 1 and "RHC (BBC 4)" in prompts[0] and "LHC" not in prompts[0]
        assert "59999" in prompts[0] and "update" in prompts[0]
    else:
        assert len(prompts) == 1 and "download" in prompts[0]
        if snapshot == "corrupt":
            assert "Invalid or incomplete calibration cache" in caplog.text


def test_old_x_cache_and_other_bands_do_not_prompt(workspace_gui, monkeypatch, tmp_path):
    import json
    from simpleSingleDishDataReductor.data import dataClass

    window = workspace_gui.open(calibrate=True)
    prompts = []
    monkeypatch.setattr(window, "display_caltab_prompt", prompts.append)
    cache = window._calibration_cache
    folder = tmp_path / "CALTAB_M"
    folder.mkdir()
    for hand in ("L", "R"):
        (folder / f"CALTAB_{hand}1").write_text("9999 2\n10001 4\n")
    cache.publish_import(cache.prepare_import(folder))
    snapshot = json.loads(cache.path.read_bytes())
    snapshot["bands"].append(dict(snapshot["bands"][0], label="CALTAB_X", bounds_ghz=[8, 14]))
    cache.path.write_text(json.dumps(snapshot))
    before = cache.path.read_bytes()
    (tmp_path / "caltabPaths.ini").write_text(cache.sources.read_text() + "\n[CALTAB_X]\nminFreq=8\nmaxFreq=14\n")
    window.software_path = tmp_path
    original = dataClass.load_observation

    def read(filename, on_off):
        obs = original(filename, on_off)
        for scan in obs.scans:
            scan.rest[:] = [1665., 22235., 12178.595, 12178.595]
        return obs

    monkeypatch.setattr(dataClass, "load_observation", read)
    for entry, slots in zip(window.workspace.entries.values(), [(3, 4), (1, 2), (4, 1)], strict=True):
        entry.default_bbcs = slots
        window.enter_observation(entry)
        assert [table.label for table in window.data.caltabs] == ["CALTAB_M"]
        assert not prompts
    assert cache.path.read_bytes() == before


@pytest.mark.parametrize("suggestion", ["frequency_switch", "on_off", "indeterminate"])
def test_mode_switch_reuses_evidence_and_resets_only_geometry(workspace_gui, monkeypatch, suggestion, tmp_path):
    from ncu_salsa_rt4.observing_mode import ModeDetection, ModeSuggestion
    from simpleSingleDishDataReductor.data import mode, salsa_backend
    from simpleSingleDishDataReductor.data.workspace_history import WorkspaceRecord, workspace_settings

    detections = []
    def detect(prepared):
        detections.append(prepared)
        return ModeDetection(ModeSuggestion(suggestion), "test evidence", 3, (), False)

    monkeypatch.setattr(mode, "detect_observing_mode", detect)
    window = workspace_gui.open()
    select_row(window, 0)
    entry = window.active_entry
    initial = entry.session
    effective = suggestion == "on_off"
    assert initial.isOnOff == effective
    assert ("fallback" in window.context_label.text()) == (suggestion == "indeterminate")
    window.scanStacker.clickedOnce = True
    with monkeypatch.context() as patch:
        patch.setattr(window, "_confirm", lambda *_: False)
        window.mode_actions[not effective].trigger()
        assert window.data is initial and window.scanStacker.clickedOnce
    window.scanStacker.clickedOnce = False
    initial.addToStack(0)
    window.mode_actions[effective].trigger()
    assert window.data is initial and initial.scansInStack == [0]
    assert initial.mode_choice.origin == "manual" and not initial.mode_choice.conflict
    record = WorkspaceRecord.new()
    record.settings.update(workspace_settings(window.workspace, None, None))
    restored, _, _ = record.restore(tmp_path)
    saved = next(iter(restored.entries.values()))
    assert saved.on_off is effective and saved.mode_info == entry.mode_info
    with monkeypatch.context() as patch:
        patch.setattr(window, "_confirm", lambda *_: False)
        window.mode_actions[not effective].trigger()
        assert window.data is initial and initial.scansInStack == [0]
    with monkeypatch.context() as patch:
        def fail(*_):
            raise ValueError("invalid mode grid")
        patch.setattr(salsa_backend, "prepare_raw_observation", fail)
        window.mode_actions[not effective].trigger()
        assert "invalid mode grid" in workspace_gui.messages[-1]
        assert window.data is initial and initial.scansInStack == [0]
    window.mode_actions[not effective].trigger()
    assert window.data is not initial and not window.data.scansInStack
    assert window.data.mode_choice.conflict == (suggestion != "indeterminate")
    assert window.data.velTab.shape[1] == (2048 if effective else 4096)
    window.mode_actions[None].trigger()
    np.testing.assert_array_equal(window.data.velTab, initial.velTab)
    assert window.data.fitBoundsChannels == initial.fitBoundsChannels
    assert len(detections) == len(workspace_gui.calls) == 1


def test_detector_failure_does_not_open_fallback(workspace_gui, monkeypatch):
    from simpleSingleDishDataReductor.data import mode

    def fail(_):
        raise RuntimeError("detector error")

    monkeypatch.setattr(mode, "detect_observing_mode", fail)
    window = workspace_gui.open()
    select_row(window, 0)
    assert window.data is None and "detector error" in workspace_gui.messages[-1]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_compact_interval_editor(workspace_gui, theme):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest

    app = workspace_gui.app
    window = workspace_gui.open()
    next(action for action in window.theme_actions.actions() if action.text().lower() == theme).trigger()
    window.show()
    select_row(window, 0)
    scan = window.scanStacker
    editor = scan.intervals
    figure = scan.newScanFigure

    def settle():
        for _ in range(5):
            app.processEvents()

    def visible(widget, point):
        child = window.childAt(widget.mapTo(window, point))
        return child is widget or widget.isAncestorOf(child)

    window.resize(911, 512)
    settle()
    centre = figure.mapFromScene(figure.pZoom.vb.sceneBoundingRect().center())
    QTest.mousePress(figure.viewport(), Qt.MouseButton.LeftButton, pos=centre)
    end = centre + QPoint(50, 0)
    QTest.mouseMove(figure.viewport(), end, delay=20)
    QTest.mouseRelease(figure.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert not scan.clickedOnce
    for portion in (0.25, 0.4, 0.6, 0.8):
        rect = figure.pZoom.vb.sceneBoundingRect()
        point = figure.mapFromScene(rect.left() + portion * rect.width(), rect.center().y())
        QTest.mouseClick(figure.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert len(scan.fitBoundsChannels) == 2
    original = figure.selection_lines()
    editor.toggle.click()
    settle()
    assert len(editor.rows) == 2
    assert [field.number() for row in editor.rows for field in row[:2]] == [x for x, _ in original]
    editor.rows[0][2].click()
    editor.add.click()
    settle()
    first, last, _ = editor.rows[-1]
    QTest.keyClicks(first, "1")
    QTest.keyClick(first, Qt.Key.Key_Tab)
    settle()
    assert last.hasFocus() and visible(last, last.rect().center())
    QTest.keyClicks(last, "4096")
    assert scan.fitBoundsChannels[-1] == [1, 4096]
    assert figure.selection_lines()[-2:] == ((1, "accepted"), (4096, "accepted"))
    last.selectAll()
    for width, height in ((1920, 1080), (1366, 768), (1093, 614), (911, 512), (960, 500)):
        window.resize(width, height)
        settle()
        assert (window.width(), window.height()) == (width, height)
        point = figure.mapFromScene(figure.pZoom.vb.sceneBoundingRect().center())
        assert visible(figure, point)
        assert all(visible(button, button.rect().center()) for button in
                   (scan.addToStack, scan.discardFromStack, scan.removeFromStack))
        assert visible(last, last.rect().center())
        assert last.hasFocus() and last.selectedText() == "4096"
        assert window.actualScanNumber == 0
    window.resize(640, 333)
    settle()
    assert visible(last, last.rect().center()) and last.hasFocus()
    assert last.selectedText() == "4096"
    window.resize(911, 512)
    settle()
    QTest.keyClick(last, Qt.Key.Key_Escape)
    assert editor.isHidden()
    assert figure.selection_lines() == original
    scan.removeChannels.click()
    editor.toggle.click()
    editor.add.click()
    first, last, _ = editor.rows[0]
    first.setText("321")
    scan.performRemoval.click()
    assert not editor.isHidden()
    last.setText("330")
    QTest.keyClick(last, Qt.Key.Key_Return)
    assert editor.isHidden() and scan.removeDone
    scan.cancelRemoval.click()
    scan.fitPolynomial.click()
    scan.setFitDone()
    editor.toggle.click()
    for bounds in ((120, 670), (2850, 3720)):
        editor.add.click()
        for field, value in zip(editor.rows[-1], bounds):
            field.setText(str(value))
    scan.performPolyFit.click()
    assert "1422/4096" in window.statusBar().currentMessage()
    assert "Review extrapolation" in window.statusBar().currentMessage()
    accept_and_summarize(window)
    summary = window.polEnd
    summary.fitPolynomial.click()
    axis = window.data.velTab[window.actualBBC - 1]
    summary.intervals.toggle.click()
    summary.intervals.add.click()
    first, last, _ = summary.intervals.rows[0]
    first.setText(str(float(axis[100])))
    last.setText(str(float(axis[1100])))
    settle()
    assert summary.fitBoundChannels == [[axis[100], axis[1100]]]
    assert window.data.convertVelsToChannels(window.actualBBC - 1, summary.fitBoundChannels) == [[100, 1100]]
    summary.performFit.click()
    assert summary.fitDone and summary.intervals.isHidden()
    summary.removeChannels.click()
    summary.intervals.toggle.click()
    summary.intervals.add.click()
    first, last, _ = summary.intervals.rows[0]
    first.setText(str(float(axis[800])))
    last.setText(str(float(axis[790])))
    summary.performRemoval.click()
    assert summary.removeDone and summary.intervals.isHidden()
