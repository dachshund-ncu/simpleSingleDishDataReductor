from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import os
from pathlib import Path
from tarfile import ReadError
from threading import Barrier, Event, Lock, local

import numpy as np
import pytest
from astropy.config import set_temp_cache
from astropy.io import fits
from astropy.utils import data, iers

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.exports import observation_stem


ROOT = Path(__file__).resolve().parents[2]
SOFTWARE = ROOT / "src/simpleSingleDishDataReductor"
CASES = [
    ("sample_data/g30p398_20160517.tar.bz2", False, 15, 2048),
    ("sample_data_k/g111p25_20170318.tar.bz2", True, 20, 4096),
]


@pytest.fixture
def local_observation_environment(tmp_path, monkeypatch):
    urls = [
        iers.IERS_B_URL,
        "https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/de430.bsp",
    ]
    cache = os.getenv("SSDDR_ASTROPY_CACHE")
    with set_temp_cache(cache) if cache else nullcontext():
        missing = [url for url in urls if not data.is_url_in_cache(url)]
        if missing:
            pytest.skip("Offline observation requires these cached Astropy URLs: " + ", ".join(missing))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
        yield tmp_path


@pytest.mark.parametrize("archive,onoff,pairs,channels", CASES)
def test_observational_reduction(archive, onoff, pairs, channels, local_observation_environment):
    output = local_observation_environment
    reducer = dataContainter(str(SOFTWARE), str(ROOT / "tests" / archive), onoff,
                             load_calibration=False)
    assert len(reducer.obs.mergedScans) == pairs
    assert len(reducer.obs.scans) == pairs * 2
    assert reducer.velTab.shape == (4, channels)
    assert not reducer.caltabs
    assert not (output / "config").exists()
    for bbc, pol in ((3, "LHC"), (2, "RHC")):
        reducer.setActualBBC(bbc)
        for scan in range(pairs):
            reducer.addToStack(scan)
        assert reducer.scansInStack == list(range(pairs))
        assert reducer.scans_proceed == ["ADDED"] * pairs
        spectrum = reducer.calculateSpectrumFromStack(pol)
        assert spectrum.shape == (channels,)
        assert np.isfinite(spectrum).all()
        reducer.fitChebyToFinalSpec(bbc)
        assert np.isfinite(reducer.finalFitRes).all()
        reducer.clearStack(pol)
        assert not reducer.scansInStack

    assert reducer.bbcs_used == [3, 2]
    assert reducer.applied_coefficients == {"LHC": None, "RHC": None}
    reducer.saveReducedDataToFits()
    with fits.open(next(output.glob("*.fits"))) as hdus:
        hdus.verify("exception")
        table = hdus[1]
        assert table.columns.names == ["Pol 1", "Pol 2"]
        assert table.header["NAXIS2"] == channels
        assert table.header["TUNIT1"] == table.header["TUNIT2"] == "K"
        for column, bbc in enumerate((3, 2), 1):
            assert table.header[f"BBC{column}"] == bbc
            assert table.header[f"FREQ{column}"] == reducer.obs.scans[0].rest[bbc - 1] * 1e6
            assert table.header[f"CALCOEF{column}"] is None
            assert table.header[f"CALMETH{column}"] == "NONE"
            expected = [
                reducer.freqTab[bbc - 1].min(), reducer.freqTab[bbc - 1].max(),
                reducer.velTab[bbc - 1].min(), reducer.velTab[bbc - 1].max(),
            ]
            actual = [table.header[f"{key}{column}"] for key in ("FRQ_MIN", "FRQ_MAX", "VEL_MIN", "VEL_MAX")]
            np.testing.assert_allclose(actual, expected, atol=1e-9, rtol=0)
        for name, spectrum in (("Pol 1", reducer.finalLHC), ("Pol 2", reducer.finalRHC)):
            np.testing.assert_allclose(table.data[name], spectrum[::-1], atol=1e-12, rtol=6e-8)
        rest = reducer.obs.scans[0].rest[2]
        bandwidth = reducer.obs.scans[0].bw[2] / (1 if onoff else 2)
        assert table.header["RESTFRQ"] == rest * 1e6
        np.testing.assert_allclose(table.header["FRQ_RANG"], bandwidth, atol=1e-9, rtol=0)
        frequencies = np.linspace(table.header["FRQ_BEG"], table.header["FRQ_END"], channels)
        assert np.all(np.diff(frequencies) > 0)
        velocities = 299792.458 * (1 - frequencies / rest)
        np.testing.assert_allclose(velocities, reducer.velTab[2, ::-1], atol=1e-9, rtol=0)
        np.testing.assert_allclose(
            [table.header["VEL_BEG"], table.header["VEL_END"]], velocities[[0, -1]], atol=1e-9, rtol=0
        )


def test_offscreen_polarization_workflow(local_observation_environment, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
    from simpleSingleDishDataReductor.data.caltabClass import caltab

    actual_prompt = mainWindowWidget.display_caltab_prompt
    app = QApplication.instance() or QApplication([])
    messages = []
    monkeypatch.setattr(mainWindowWidget, "display_message", lambda self, text: messages.append(text))
    monkeypatch.setattr(mainWindowWidget, "display_caltab_prompt", lambda self, text: pytest.fail(text))
    archive = ROOT / "tests" / CASES[0][0]
    preferences = BbcPreferences(local_observation_environment / "prefs.ini")
    window = mainWindowWidget(str(SOFTWARE), str(archive), calibrate=False, preferences=preferences)
    try:
        # Exercise the real prompt with a local table newer than the observation.
        lhc = local_observation_environment / "lhc"
        rhc = local_observation_environment / "rhc"
        lhc.write_text("10000 2\n10001 4\n")
        rhc.write_text("10000 3\n10001 8\n")
        rest = window.data.obs.scans[0].rest[window.actualBBC - 1] / 1000
        tables = [caltab("test table", [lhc, rhc], [rest - 1, rest + 1])]
        warnings = []
        with monkeypatch.context() as patch:
            patch.setattr(window, "calibrate", True)
            patch.setattr(window, "display_caltab_prompt", actual_prompt.__get__(window))
            patch.setattr(QMessageBox, "exec", lambda dialog: warnings.append(dialog.text()))
            patch.setattr(dataContainter, "_dataContainter__load_caltabs_wrapper",
                          lambda reducer: setattr(reducer, "caltabs", tables))
            window._mainWindowWidget__reload_data()
        assert window.data.applied_coefficients == {"LHC": None, "RHC": None}
        assert len(warnings) == 1
        assert "Will use the nearest coefficient (2) from MJD 60000." in warnings[0]
        assert "Will use the nearest coefficient (3) from MJD 60000." in warnings[0]

        # A failed reload or mode change leaves the active reduction and menu intact.
        active = window.data
        with monkeypatch.context() as patch:
            def failed_reader(*args, **kwargs):
                raise OSError("the observation is unreadable")

            patch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", failed_reader)
            window.reload_file_menu_a.trigger()
            assert window.data is active
            assert window.target_filename == str(archive)
            assert "the observation is unreadable" in messages.pop()
            window.is_on_off_action.trigger()
            assert window.data is active
            assert not window.is_on_off_action.isChecked()
            assert not window.is_on_off
            assert "the observation is unreadable" in messages.pop()

        with monkeypatch.context() as patch:
            def failed_json():
                raise OSError("read-only destination")

            patch.setattr(active, "export_scans", failed_json)
            window.save_scans_to_json_a.trigger()
            assert messages.pop() == "Could not export JSON: read-only destination"

        # The order shortcut applies the pending range immediately, clipped to the data.
        window.scanStacker.fitBoundsChannels = [[-20., 200.], [5000., 6000.]]
        window.firstOrderFit.activated.emit()
        assert window.data.fitOrder == 1
        assert window.data.fitBoundsChannels == [[1, 200]]
        assert window.scanStacker.fitDone

        # A rejected automatic pass leaves the scan view active.
        window.scanStacker.autoThreshold = 0.
        assert not window.doAutoReduction()
        assert window.scanStacker.isVisible()
        assert messages.pop() == "No scan passed the automatic selection threshold."
        window.scanStacker.autoThreshold = 1e99
        assert window.doAutoReduction()
        window.scanStacker.finishPol.click()
        assert window.polEnd.isVisible()
        axis = window.data.velTab[window.actualBBC - 1]
        window.polEnd.fitBoundChannels = [[axis[0] - 10., axis[30]]]
        window.firstOrderFit.activated.emit()
        assert window.data.finalFitBoundChannels == [(0, 31)]
        assert window.polEnd.fitDone
        accepted = window.data.scansInStack.copy()
        window.shrtDiscardToStack.activated.emit()
        assert window.data.scansInStack == accepted
        assert window.data.applied_coefficients == {"LHC": None, "RHC": None}
        assert window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText == "Antenna Temperature (K)"

        with monkeypatch.context() as patch:
            patch.setattr(window, "calibrate", True)
            window._mainWindowWidget__apply_table_calibration()
        assert window.data.applied_coefficients == {"LHC": 2., "RHC": None}
        assert len(warnings) == 1
        window.polEnd.cancelCalibrations.click()

        # Manual scaling is available with automatic calibration disabled.
        window._mainWindowWidget__showManualCalCoeffWidget()
        window.calCoeffChanger.setText(1.)
        window.calCoeffChanger.apply.click()
        assert window.data.applied_coefficients == {"LHC": 1., "RHC": None}
        assert "Jy" in window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText
        window.polEnd.cancelCalibrations.click()
        assert window.data.applied_coefficients == {"LHC": None, "RHC": None}
        assert window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText == "Antenna Temperature (K)"
        window._mainWindowWidget__showManualCalCoeffWidget()
        window.calCoeffChanger.setText(2.)
        window.calCoeffChanger.apply.click()
        assert window.data.applied_coefficients == {"LHC": 2., "RHC": None}
        assert "Jy" in window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText
        window.polEnd.goToNextPol.click()

        window.scanStacker.autoThreshold = 1e99
        assert window.doAutoReduction()
        window.scanStacker.finishPol.click()
        window.polEnd.goToNextPol.click()
        assert window.polEnd.isVisible()
        assert "same calibration units" in messages.pop()
        assert not list(local_observation_environment.glob("*.fits"))
        window._mainWindowWidget__showManualCalCoeffWidget()
        assert window.calCoeffChanger.getValue() == 1.
        window.calCoeffChanger.setText(3.)
        window.calCoeffChanger.apply.click()
        with monkeypatch.context() as patch:
            def failed_fits(*args):
                raise OSError("disk full")

            patch.setattr(window.data, "_export_fits", failed_fits)
            edited = window.data.finalFitRes.copy()
            window.polEnd.goToNextPol.click()
            assert window.polEnd.isVisible()
            assert window.data.bbcs_used == [3, None]
            np.testing.assert_array_equal(window.data.finalFitRes, edited)
            assert messages.pop() == "Could not export FITS: disk full"

        # Simulate a different systemic velocity for the selected RHC BBC.
        rhc_index = window.actualBBC - 1
        window.data.obs.scans[0].vlsr[rhc_index] += 1.
        window.data.velTab = window.data._dataContainter__generateVelTab()
        window.polEnd.goToNextPol.click()
        assert window.finishW.isVisible()
        assert window.finishW.gridWarning.isVisible()
        warning = window.finishW.gridWarning.text()
        assert "LHC BBC 3 and RHC BBC 2" in warning
        assert "Combined products may be affected" in warning
        assert "channel spacings" in warning
        fig = window.finishW.fig
        for plot in (fig.plotLHC, fig.plotI, fig.plotV):
            np.testing.assert_array_equal(plot.xData, window.data.velTab[2])
        np.testing.assert_array_equal(fig.plotRHC.xData, window.data.velTab[1])
        assert window.data.applied_coefficients == {"LHC": 2., "RHC": 3.}
        with fits.open(next(local_observation_environment.glob("*.fits"))) as hdus:
            assert hdus[1].header["TUNIT1"] == hdus[1].header["TUNIT2"] == "Jy"
            assert hdus[1].header["GRIDMATCH"] is False
            assert hdus[1].header["CALCOEF1"] == 2.
            assert hdus[1].header["CALMETH1"] == hdus[1].header["CALMETH2"] == "MANUAL"
            assert "CALTAB1" not in hdus[1].header
            assert hdus[1].header["CALCOEF2"] == 3.
        assert not messages
    finally:
        window.close()
        app.processEvents()
        sip.delete(window)


@pytest.fixture
def legacy_reducer(local_observation_environment, monkeypatch):
    """Load both original numerical modules under a separate package name."""
    import importlib.util
    import shutil
    import subprocess
    import sys
    from types import ModuleType

    if shutil.which("git") is None:
        pytest.skip("Numerical comparison requires git and revision 2185bc6.")
    package = ModuleType("ssddr_reference")
    package.__path__ = [str(local_observation_environment)]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    for name in ("caltabClass", "dataClass"):
        resource = f"2185bc6:src/simpleSingleDishDataReductor/data/{name}.py"
        original = subprocess.run(
            ["git", "-C", str(ROOT), "show", resource], capture_output=True, check=False,
        )
        if original.returncode != 0:
            pytest.skip(f"Original numerical source unavailable: {resource}")
        path = local_observation_environment / f"{name}.py"
        path.write_bytes(original.stdout)
        spec = importlib.util.spec_from_file_location(f"{package.__name__}.{name}", path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
    return module.dataContainter


@pytest.mark.parametrize("archive,onoff,pairs,channels", CASES)
def test_numerical_comparison_with_2185bc6(
    archive, onoff, pairs, channels, legacy_reducer, local_observation_environment, monkeypatch,
):
    path = str(ROOT / "tests" / archive)
    old = legacy_reducer(str(SOFTWARE), path, onoff)
    new = dataContainter(str(SOFTWARE), path, onoff, load_calibration=False)
    assert not old.caltabs and not new.caltabs
    assert len(old.obs.mergedScans) == len(new.obs.mergedScans) == pairs
    for bbc, pol in ((3, "LHC"), (2, "RHC")):
        old.setActualBBC(bbc)
        new.setActualBBC(bbc)
        for scan in range(pairs):
            old.addToStack(scan)
            new.addToStack(scan)
        assert old.scansInStack == new.scansInStack == list(range(pairs))
        assert old.scans_proceed == new.scans_proceed
        np.testing.assert_allclose(new.stack, old.stack, rtol=1e-10, atol=1e-12)

        legacy_mean = old.calculateSpectrumFromStack().copy()
        current_mean = new.calculateSpectrumFromStack(pol).copy()
        assert legacy_mean.shape == current_mean.shape == (channels,)
        np.testing.assert_allclose(current_mean, legacy_mean, rtol=1e-10, atol=1e-12)
        axis = old.velTab[bbc - 1]
        np.testing.assert_allclose(new.velTab[bbc - 1], axis, rtol=0, atol=1e-9)
        assert new.finalFitBoundChannels == old.finalFitBoundChannels
        fit_indices = np.concatenate([np.arange(a, b) for a, b in old.finalFitBoundChannels])
        polynomial = np.polyfit(axis[fit_indices], legacy_mean[fit_indices], old.fitOrder)
        legacy_axis = np.linspace(old.velTab.min(), old.velTab.max(), channels)
        expected_delta = np.polyval(polynomial, legacy_axis) - np.polyval(polynomial, axis)
        old.fitChebyToFinalSpec(bbc)
        new.fitChebyToFinalSpec(bbc)
        np.testing.assert_allclose(
            new.finalFitRes - old.finalFitRes, expected_delta, rtol=1e-8, atol=1e-10
        )
        # Export the common pre-final-fit stage to isolate row order from the axis fix.
        old.cancelChangesFinal()
        new.cancelChangesFinal()
        lhc = pol == "LHC"
        factor = 1.75 if lhc else 2.25
        setattr(old, f"calCoeff{pol}", factor)
        np.testing.assert_allclose(
            new.calibrate(lhc, factor), old.calibrate(lhc), rtol=1e-10, atol=1e-12
        )
        np.testing.assert_allclose(
            new.uncalibrate(lhc), old.uncalibrate(lhc), rtol=1e-10, atol=1e-12
        )
        old.clearStack(pol)
        new.clearStack(pol)

    old.bbcs_used = [3, 2]
    for folder, reducer in (("legacy", old), ("current", new)):
        destination = local_observation_environment / folder
        destination.mkdir()
        with monkeypatch.context() as patch:
            patch.chdir(destination)
            reducer.saveReducedDataToFits()
    with fits.open(next((local_observation_environment / "legacy").glob("*.fits"))) as previous:
        with fits.open(next((local_observation_environment / "current").glob("*.fits"))) as current:
            for column in ("Pol 1", "Pol 2"):
                np.testing.assert_allclose(
                    current[1].data[column], previous[1].data[column], rtol=6e-8, atol=1e-12
                )
            old_header, new_header = previous[1].header, current[1].header
            old_span = old_header["FRQ_END"] - old_header["FRQ_BEG"]
            new_span = new_header["FRQ_END"] - new_header["FRQ_BEG"]
            np.testing.assert_allclose(new_span, new_header["FRQ_RANG"], rtol=0, atol=1e-9)
            np.testing.assert_allclose(old_span * (2 if onoff else 1), new_span, rtol=0, atol=1e-9)


def test_async_calibration_refresh_and_preferences(local_observation_environment, monkeypatch):
    from threading import Event
    from time import monotonic

    from PyQt6 import sip
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
    from simpleSingleDishDataReductor.data.caltabClass import caltab

    app = QApplication.instance() or QApplication([])
    path = local_observation_environment / "prefs.ini"
    preferences = BbcPreferences(path)
    assert preferences.save("LHC", 4)
    assert preferences.save("RHC", 1)
    archive = ROOT / "tests" / CASES[0][0]
    window = mainWindowWidget(str(SOFTWARE), str(archive), calibrate=False, preferences=preferences)

    def await_finished():
        deadline = monotonic() + 5
        while window._calibration_worker is not None and monotonic() < deadline:
            app.processEvents()
            QTest.qWait(5)
        assert window._calibration_worker is None

    def table(label, factor):
        return caltab.from_text(label, (1, 25), [
            {"text": f"{window.data.obs.mjd - 50000} {factor}", "name": name,
             "url": None, "sha256": digit * 64}
            for name, digit in (("left", "a"), ("right", "b"))
        ], label)

    started = Event()
    release = Event()
    try:
        assert window.BBCs == [4, 1]
        window.changeBBCLHCActions[2].trigger()
        assert window.BBCs == [3, 1]
        assert BbcPreferences(path).load() == (3, 1)
        data = window.data
        original, candidate = table("original", 2), table("candidate", 4)

        class Service:
            error = False

            def refresh(self):
                started.set()
                if not release.wait(5):
                    raise OSError("test did not release worker")
                if self.error:
                    raise OSError("offline")
                return (candidate,)

        service = Service()
        data.calibration_cache = service
        data.replace_calibration_tables((original,))
        window.download_caltabs()
        assert window._calibration_worker is None  # --nocal
        window.calibrate = True
        data.addToStack(0)
        data.calculateSpectrumFromStack("LHC")
        data.removeChansOnFinalSpectrum([[40, 43]])
        window.polEnd.show()
        window._mainWindowWidget__apply_table_calibration()
        before = data.finalFitRes.copy()
        source = data.applied_provenance["LHC"]

        window.download_caltabs()
        assert started.wait(3)
        worker = window._calibration_worker
        assert worker is not None
        assert "Updating" in window.statusBar().currentMessage()
        window.download_caltabs()
        assert worker is window._calibration_worker
        release.set()
        await_finished()
        assert "updated" in window.statusBar().currentMessage()
        assert data.scansInStack == [0]
        assert data.scans_proceed[0] == "ADDED"
        np.testing.assert_array_equal(data.finalFitRes, before)
        assert data.applied_provenance["LHC"] == source
        assert data.calCoeffLHC == 4.
        assert data.applied_coefficients["LHC"] == 2.
        assert window.polEnd.useCalibrations.isEnabled()

        service.error = True
        window.download_caltabs()
        await_finished()
        assert "offline" in window.statusBar().currentMessage()
        assert data.findCalCoefficients(use_nearest=True)[1] == 4.
        np.testing.assert_array_equal(data.finalFitRes, before)
        window.polEnd.useCalibrations.click()
        np.testing.assert_array_equal(data.finalFitRes, 2 * before)
        assert data.applied_provenance["LHC"].generation == "candidate"

        service.error = False
        started.clear()
        release.clear()
        window.download_caltabs()
        assert started.wait(3)
        monkeypatch.setattr(dataContainter, "_dataContainter__load_caltabs_wrapper",
                            lambda session: session.replace_calibration_tables((original,)))
        window._mainWindowWidget__reload_data()
        assert window.data is not data
        assert window.data.selection.bbcs == (3, 1)
        assert window.data.scansInStack == []
        assert window.data.applied_coefficients == {"LHC": None, "RHC": None}
        release.set()
        await_finished()
        assert window.data.caltabs == (original,)
        assert "future observations" in window.statusBar().currentMessage()

        started.clear()
        release.clear()
        window.data.calibration_cache = service
        window.download_caltabs()
        assert started.wait(3)
        assert not window.close()
        assert window.isVisible()
        release.set()
        await_finished()
        assert not window.isVisible()
    finally:
        release.set()
        await_finished()
        window.close()
        sip.delete(window)


def _concurrent_observation_result(case, checkpoint=lambda: None, *, loaded=lambda: None, export=True):
    archive, onoff, pairs, channels = case
    reducer = dataContainter(None, str(ROOT / "tests" / archive), onoff,
                             load_calibration=False, bbcs=(3, 2))
    loaded()
    assert len(reducer.obs.mergedScans) == pairs
    assert reducer.velTab.shape == (4, channels)
    result = []
    for pol, bbc in zip(("LHC", "RHC"), (3, 2)):
        checkpoint()
        reducer.select_polarization(pol)
        for scan in range(pairs - 1):
            reducer.addToStack(scan)
        reducer.discardFromStack(pairs - 1)
        assert reducer.scansInStack == list(range(pairs - 1))
        assert reducer.scans_proceed == ["ADDED"] * (pairs - 1) + ["DISCARDED"]
        reducer.calculateSpectrumFromStack(pol)
        reducer.fitChebyToFinalSpec(bbc)
        result.append((np.array(reducer.stack), reducer.meanStack.copy(), reducer.finalFitRes))
        reducer.clearStack(pol)
    checkpoint()
    filename = None
    if export:
        reducer.saveReducedDataToFits()
        filename = observation_stem(reducer.obs) + ".fits"
    return reducer, result, filename


@pytest.mark.parametrize("same_archive", [False, True])
def test_concurrent_observations(same_archive, local_observation_environment, monkeypatch):
    from ncu_salsa_rt4 import ScanSet

    root = local_observation_environment
    cases = (CASES[0], CASES[0] if same_archive else CASES[1])
    oracle = root / "sequential"
    oracle.mkdir()
    with monkeypatch.context() as patch:
        patch.chdir(oracle)
        sequential = [_concurrent_observation_result(case) for case in cases]

    rendezvous = Barrier(2, timeout=30)
    lock = Lock()
    paths = {}
    worker = local()
    first_loaded = Event()
    unpack = ScanSet._ScanSet__unpack_archive

    def observe_extraction(reader, archive, directory):
        files = unpack(reader, archive, directory)
        assert Path.cwd() == root
        with lock:
            paths[worker.index] = Path(directory)
        rendezvous.wait()
        assert len(set(paths.values())) == 2
        assert all(path.is_dir() for path in paths.values())
        assert all(Path(file).is_file() for file in files)
        rendezvous.wait()
        return files

    process = ScanSet._process_single_scan

    def observe_processing(reader, scan, *args):
        index = args[-1]
        if index == 0:
            rendezvous.wait()
        if scan is reader.scans[-1] and worker.index == 1:
            assert first_loaded.wait(30)
            assert not paths[0].exists()
            assert paths[1].is_dir()
            assert Path(scan.fname).is_file()
        return process(reader, scan, *args)

    def reduce_worker(index, case):
        worker.index = index

        def loaded():
            if index == 0:
                assert not paths[0].exists()
                first_loaded.set()

        return _concurrent_observation_result(case, rendezvous.wait, loaded=loaded,
                                              export=not same_archive or index == 0)

    with monkeypatch.context() as patch:
        patch.setattr(ScanSet, "_ScanSet__unpack_archive", observe_extraction)
        patch.setattr(ScanSet, "_process_single_scan", observe_processing)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reduce_worker, index, case) for index, case in enumerate(cases)]
            concurrent = [future.result(timeout=90) for future in futures]

    assert Path.cwd() == root
    assert all(not path.exists() for path in paths.values())
    for (expected, stages, reference), (actual, results, filename) in zip(sequential, concurrent):
        product_directory = root
        if filename is None:
            # Give the second same-archive product its own directory after workers join.
            product_directory = root / "second-product"
            product_directory.mkdir()
            with monkeypatch.context() as patch:
                patch.chdir(product_directory)
                actual.saveReducedDataToFits()
            filename = observation_stem(actual.obs) + ".fits"
        assert actual.bbcs_used == expected.bbcs_used == [3, 2]
        assert actual.saved_calibration == expected.saved_calibration
        assert actual.obs.mjd == expected.obs.mjd
        for attribute in ("velTab", "freqTab"):
            np.testing.assert_allclose(getattr(actual, attribute), getattr(expected, attribute),
                                       atol=1e-9, rtol=0)
        for expected_stage, actual_stage in zip(stages, results):
            for expected_array, actual_array in zip(expected_stage, actual_stage):
                np.testing.assert_allclose(actual_array, expected_array, atol=1e-12, rtol=1e-10)
        np.testing.assert_allclose(actual.getFinalPols(), expected.getFinalPols(), atol=1e-12, rtol=1e-10)
        assert filename == reference
        with fits.open(product_directory / filename) as hdus, fits.open(oracle / reference) as baseline:
            hdus.verify("exception")
            assert hdus[1].header == baseline[1].header
            for name in hdus[1].columns.names:
                np.testing.assert_allclose(hdus[1].data[name], baseline[1].data[name],
                                           atol=1e-12, rtol=6e-8)

    first, second = (item[0] for item in concurrent)
    left, right = first.obs.mergedScans[0], second.obs.mergedScans[0]
    for attr in ("pols", "backupPols"):
        assert not np.shares_memory(getattr(left, attr), getattr(right, attr))
    preserved = right.pols.copy()
    first.remove_channels(3, 0, [(80, 90)])
    assert not np.array_equal(left.pols, left.backupPols)
    np.testing.assert_array_equal(right.pols, preserved)
    first.cancel_removal(3, 0)
    np.testing.assert_array_equal(left.pols, left.backupPols)

    invalid = root / "invalid.tar.bz2"
    invalid.write_bytes(b"invalid archive")
    failed_paths = []

    def observe_failed_extraction(reader, archive, directory):
        failed_paths.append(Path(directory))
        return unpack(reader, archive, directory)

    with monkeypatch.context() as patch:
        patch.setattr(ScanSet, "_ScanSet__unpack_archive", observe_failed_extraction)
        with pytest.raises(ReadError):
            dataContainter(None, str(invalid), load_calibration=False)
    assert len(failed_paths) == 1
    assert not failed_paths[0].exists()
    assert Path.cwd() == root
    np.testing.assert_array_equal(right.pols, preserved)
    assert np.isfinite(second.fitChebyForScan(2, second.fitOrder, 0)[2]).all()
