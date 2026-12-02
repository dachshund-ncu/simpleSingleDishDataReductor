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


@pytest.fixture
def workspace_gui(tmp_path, monkeypatch):
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences

    app = QApplication.instance() or QApplication([])
    windows, calls, messages = [], [], []
    archives = [str(tmp_path / filename) for filename in ("alpha.tar.bz2", "beta.tar.bz2", "gamma.tar.bz2")]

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
        return SimpleNamespace(scans=scans, mergedScans=pairs, mjd=mjd)

    monkeypatch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", read)
    monkeypatch.setattr(mainWindowWidget, "display_message", lambda _, message: messages.append(message))
    monkeypatch.setattr(mainWindowWidget, "display_caltab_prompt", lambda *_: None)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def open_window(paths=None, *, calibrate=False):
        window = mainWindowWidget(
            target_filenames=archives if paths is None else paths, calibrate=calibrate,
            output_directory=tmp_path, preferences=BbcPreferences(tmp_path / "preferences.ini"),
        )
        monkeypatch.setattr(window, "_confirm", lambda *_: True)
        windows.append(window)
        app.processEvents()
        return window

    yield SimpleNamespace(open=open_window, app=app, archives=archives, calls=calls, messages=messages)
    for window in windows:
        window.close()
        app.processEvents()
        sip.delete(window)


def select_row(window, index):
    view = window.startup_view
    view.table.setCurrentCell(index, 0)
    view.open.click()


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


@pytest.mark.parametrize("theme", ["light", "dark"])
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
        panels = {content.parentWidget() for content in contents}
        assert len(panels) == len(contents)
        for width in (1600, 800):
            window.resize(width, 900)
            workspace_gui.app.processEvents()
            assert window.width() == width
            for panel in panels:
                assert stage.rect().contains(panel.geometry())
                assert all(not panel.geometry().intersects(other.geometry()) for other in panels - {panel})
        for panel in panels:
            assert panel.isVisible() and panel.parentWidget() is stage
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

            patch.setattr(session, "fitChebyForScan", unexpected)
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
        assert session.selection.bbcs == (3, 2)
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
    np.testing.assert_array_equal(window.finishW.fig.plotV.yData, right - left)
    stacker = window.scanStacker
    window.finishW.show_lhc.click()
    assert stacker.isVisible() and stacker.addToStack.isEnabled()
    assert window.firstOrderFit.isEnabled()
    stacker.newStackedFigure.p.setYRange(-3, 5, padding=0)
    review_range = stacker.newStackedFigure.p.viewRange()[1]
    for pol, bbc in (("LHC", 3), ("RHC", 2)):
        record = data.polarization_reviews[pol]
        assert record.bbc == bbc
        assert record.decisions == ("ADDED", "DISCARDED", "NOT_PROCEEDED")
        assert record.accepted_baselines[0].order == 2
        assert f"BBC {bbc}" in stacker.context_label.text()
        assert "Unclassified" in stacker.revision_details.text()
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


def test_observation_epoch_and_completed_calibration_warnings(workspace_gui, monkeypatch, tmp_path):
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
    monkeypatch.setattr(window, "_choose_destination", lambda path, kind: tmp_path / "in-range.fits")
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


def test_same_source_output_collision_and_close_confirmation(workspace_gui, monkeypatch, tmp_path):
    gui = workspace_gui
    window = gui.open()
    first, second, _ = window.workspace.entries.values()
    select_row(window, 0)
    finish_observation(window)
    original = first.fits_path.read_bytes()
    window.workspace_back.click()
    select_row(window, 1)
    alternative = tmp_path / "second-result.fits"
    monkeypatch.setattr(window, "_choose_destination", lambda path, kind: alternative)
    finish_observation(window)
    assert "another workspace product" in gui.messages[-1]
    assert first.fits_path.read_bytes() == original
    assert second.fits_path == alternative
    window.finishW.show_lhc.click()
    window.scanStacker.addToStack.click()
    window.scanStacker.finishPol.click()
    second.fits_destination = first.fits_path
    window.polEnd.goToNextPol.click()
    assert "another workspace product" in gui.messages[-1]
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
    np.testing.assert_array_equal(data.obs.mergedScans[0].pols[record.bbc - 1], record.edited_scans[0])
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
    assert not window.calibrate and not window.download_caltabs_a.isEnabled()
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


def test_reset_detaches_pending_calibration_refresh(workspace_gui, monkeypatch):
    gui = workspace_gui
    window = gui.open(calibrate=True)
    first, *_ = window.workspace.entries.values()
    select_row(window, 0)
    discarded = window.data
    started, release = Event(), Event()

    def refresh():
        started.set()
        assert release.wait(5)
        return (object(),)

    discarded.calibration_cache = SimpleNamespace(refresh=refresh)
    try:
        window.download_caltabs()
        assert started.wait(3)
        window.workspace_back.click()
        choose_entry_menu_action(window, 0, "Reset reduction", monkeypatch)
        assert first.session is None and window._calibration_session is None
        choose_entry_menu_action(window, 0, "Start reduction", monkeypatch)
        replacement = first.session
        assert replacement is not discarded
        release.set()
    finally:
        release.set()
        deadline = monotonic() + 5
        while window._calibration_worker is not None and monotonic() < deadline:
            gui.app.processEvents()
        assert window._calibration_worker is None

    assert first.session is replacement and not replacement.caltabs and not discarded.caltabs


@pytest.mark.parametrize("flags, on_off, calibrate", [
    ([], False, True),
    (["--nocal", "--onoff"], True, False),
])
def test_cli_reduction_options_take_precedence_over_legacy_ini(workspace_gui, monkeypatch, tmp_path,
                                                             flags, on_off, calibrate):
    import sys

    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor import __main__
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget

    path = tmp_path / "config" / "ssddr" / "preferences.ini"
    path.parent.mkdir(parents=True)
    stale_flag = "false" if flags else "true"
    path.write_text(f"[General]\nonoff={stale_flag}\nnocal={stale_flag}\n"
                    "[BBC]\nLHC=4\nRHC=1\n[Appearance]\ntheme=light\n")
    monkeypatch.setattr(sys, "argv", ["ssddr", *flags, *workspace_gui.archives])

    def inspect_window(app):
        window, = [widget for widget in app.topLevelWidgets() if isinstance(widget, mainWindowWidget)]
        try:
            assert window.theme == "light"
            assert len(window.workspace.entries) == len(workspace_gui.archives)
            for entry in window.workspace.entries.values():
                assert entry.on_off is on_off
                assert entry.calibrate is calibrate
                assert entry.bbcs == (4, 1)
        finally:
            window.close()
            sip.delete(window)

    monkeypatch.setattr(QApplication, "exec", inspect_window)
    __main__.main()
