from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from contextlib import nullcontext
from hashlib import sha256
import os
from pathlib import Path
import re
from tarfile import ReadError
from threading import Barrier, Event, Lock, local
from types import SimpleNamespace

import numpy as np
import pytest
from astropy.config import set_temp_cache
from astropy.io import fits
from astropy.utils import data, iers

from legacy_numerics import install_legacy_grids

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.exports import fits_filename


ROOT = Path(__file__).resolve().parents[2]
SOFTWARE = ROOT / "src/simpleSingleDishDataReductor"
CASES = [
    ("sample_data/g30p398_20160517.tar.bz2", False, 15, 2048),
    # PI-confirmed FS acquisition. This second geometry forces ON/OFF for stress testing only.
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
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
        yield tmp_path


@pytest.mark.parametrize("archive,onoff,pairs,channels", [
    CASES[0], ("sample_data_k/g111p25_20170318.tar.bz2", False, 20, 2048), CASES[1],
], ids=["G30-FS", "G111-FS", "G111-forced-ON-OFF-stress"])
def test_reference_and_stress_reduction(archive, onoff, pairs, channels, local_observation_environment):
    from unittest.mock import patch

    from ncu_salsa_rt4 import reduced_fits
    from ncu_salsa_rt4.reduced_product import ReducedProduct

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
        with patch.object(np, "polyfit", wraps=np.polyfit) as solver:
            reducer.fitChebyToFinalSpec(bbc)
        axis = reducer._fit_velocity(bbc)
        expected = np.r_[40:1800, 2200:4056] if onoff else np.r_[20:900, 1100:2028]
        np.testing.assert_array_equal(solver.call_args.args[0], axis[expected])
        np.testing.assert_array_equal(np.flatnonzero(reducer.final_fit_trace.mask), expected)
        assert np.isfinite(reducer.finalFitRes).all()
        reducer.clearStack(pol)
        assert not reducer.scansInStack

    assert reducer.bbcs_used == [3, 2]
    assert reducer.applied_coefficients == {"LHC": None, "RHC": None}
    with patch.object(reduced_fits, "write_reduced_fits", wraps=reduced_fits.write_reduced_fits) as writer:
        reducer.saveReducedDataToFits()
    writer.assert_called_once()
    assert isinstance(writer.call_args.args[0], ReducedProduct)
    assert "profile" not in writer.call_args.kwargs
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


def test_salsa_adapter_replays_frozen_forced_onoff_stress_plan(local_observation_environment):
    from ncu_salsa_rt4 import programmatic as science
    from ncu_salsa_rt4.scan_set import ScanSet

    from simpleSingleDishDataReductor.data import salsa_backend as adapter
    from simpleSingleDishDataReductor.data.programmatic import PolarizationPlan, prepare_reduction
    from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal, ScanProposal

    # Effective decisions from the independent S.6A onoff-manual case.
    archive = ROOT / "tests" / "sample_data_k/g111p25_20170318.tar.bz2"
    session = dataContainter(None, str(archive), True, load_calibration=False, bbcs=(3, 2))
    assert isinstance(session.obs, ScanSet)
    prepared = session.prepared_observation
    assert prepared.on_off
    assert prepared.raw_provenance is session.obs.reduction_provenance
    assert len(prepared.pairs) == 20
    assert np.shares_memory(prepared.pair(2).row(3), session.obs.mergedScans[2].pols[2])

    membership = ((1, 2, 4, 5, 7, 8, 10, 11, 13, 14, 16, 17, 19),
                  (0, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14, 15, 16, 18, 19))
    plans = []
    for accepted, order, final_order, factor in zip(membership, (4, 2), (1, 3), (1.15, 1.35), strict=True):
        scans = []
        for i in range(len(prepared.pairs)):
            baseline = BaselineSettings(order + (i == 2), ((2, 819), (1365, 2048), (3072, 4094)), 0.02)
            rfi = ((13, 15), (2048, 2048)) if i in (2, 6, 10, 14, 18) else ()
            scans.append(ScanProposal(i in accepted, baseline if i in accepted else None, rfi))
        final = FinalProposal(BaselineSettings(final_order, ((2, 1024), (3072, 4094)), 0.02), ((6, 8),), factor)
        plans.append(PolarizationPlan(tuple(scans), final))
    mapped = [adapter.polarization_plan(prepared, bbc, plan)
              for bbc, plan in zip(session.selection.bbcs, plans, strict=True)]
    assert tuple(plan.accepted for plan in mapped) == membership
    compact = science.reduce_observation(prepared, science.ReductionPlan(*mapped))
    assert compact.traces is None
    product = compact.product
    prepare_reduction(session, plans)
    session.clearStack("RHC")
    actual_i, actual_v, actual_lhc, actual_rhc = session.getFinalPols()
    np.testing.assert_array_equal(product.lhc.spectrum.samples, actual_lhc)
    np.testing.assert_array_equal(product.rhc.spectrum.samples, actual_rhc)
    np.testing.assert_array_equal(product.stokes.i, actual_i)
    np.testing.assert_array_equal(product.stokes.v, actual_v)
    assert np.shares_memory(prepared.pair(2).row(3), session.obs.mergedScans[2].pols)


@pytest.mark.parametrize("case,digest,rest,endpoints,tsys,label", [
    (
        CASES[0], "c7a0ba7970d143d41739f40d0ce1ab8c0ceffa555d030f53c0fb01a80fb19eb3",
        6668.518, (6665.334018268011, 6667.334018268011), (23.7, 24.7),
        "CH3OH 6668",
    ),
    (
        CASES[1], "975401fef652c1ed7f0295c0dd20915de87c26e1c0e39553d1d166f57f050100",
        22235.080, (22233.935660748473, 22241.935660748473), (109., 115.3),
        "H2O 22235",
    ),
])
@pytest.mark.parametrize("factors", [(None, None), (1., 1.25)], ids=["kelvin", "jansky"])
def test_archive_reference_products(case, digest, rest, endpoints, tsys, label, factors,
                                    local_observation_environment):
    from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal, ScanProposal
    from simpleSingleDishDataReductor.data.workspace import Workspace

    archive, onoff, pairs, channels = case
    archive = ROOT / "tests" / archive
    with archive.open("rb") as stream:
        assert sha256(stream.read()).hexdigest() == digest
    reducer = dataContainter(None, str(archive), onoff, load_calibration=False, bbcs=(3, 2))
    output = local_observation_environment / "manual.fits"
    accepted = [index for index in range(pairs) if index % 3]
    baseline = BaselineSettings(reducer.fitOrder, tuple(map(tuple, reducer.fitBoundsChannels)))
    for column, pol in enumerate(("LHC", "RHC")):
        reducer.select_polarization(pol)
        for index in range(pairs):
            # The first raw scan belongs to a discarded pair in both cohorts.
            if index % 3:
                reducer.addToStack(index)
            else:
                reducer.discardFromStack(index)
        assert reducer.scansInStack == accepted
        stack = reducer.calculateSpectrumFromStack(pol)
        raw_scans = [reducer.obs.mergedScans[index].pols[(3, 2)[column] - 1] for index in accepted]
        axis = np.arange(1, raw_scans[0].size + 1)
        edge = max(1, axis.size // 100)
        selected = np.concatenate([
            np.arange(max(first - 1, edge), min(last, axis.size - edge))
            for first, last in reducer.fitBoundsChannels
        ])
        residuals = np.array([
            raw - np.polyval(np.polyfit(axis[selected], raw[selected], reducer.fitOrder), axis)
            for raw in raw_scans
        ])
        if not onoff:
            residuals = (residuals[:, :channels] - residuals[:, channels:]) / 2
        np.testing.assert_allclose(stack, residuals.mean(axis=0), atol=1e-9, rtol=0)
        if factors[column] is not None:
            reducer.calibrate(lhc=column == 0, coefficient=factors[column])
        reducer.clearStack(pol, export=pol == "RHC", destination=output)

    # Give the automatic publication path the same explicit decisions.
    workspace = Workspace(local_observation_environment, calibrate=False)
    (entry,), _ = workspace.add([archive], on_off=onoff, bbcs=(3, 2))
    proposals = tuple(ScanProposal(True, baseline) if i in accepted else ScanProposal(False)
                      for i in range(pairs))
    provider = SimpleNamespace(
        use_calibration_tables=False,
        propose_scans=lambda _: proposals,
        propose_final=lambda session: FinalProposal(coefficient=factors[session.selection.index]),
    )
    automatic = workspace.reduce(entry, provider=provider)
    with fits.open(output) as hdus, fits.open(automatic) as automatic_hdus:
        hdus.verify("exception")
        # Keep the exact legacy expectation on the released SALSA pin.
        if hasattr(reducer.obs.reduction_provenance, "mixer_settings"):
            assert len(hdus) == len(automatic_hdus) == 3
            tuning = hdus["RT4TUNE"].data
            assert len(tuning) == len(accepted) * 4
            assert tuning.tobytes() == automatic_hdus["RT4TUNE"].data.tobytes()
            for hand, slot in enumerate((3, 2), 1):
                assert hdus[1].header[f"TUNREF{hand}"] == 2 * accepted[0] + 1
                assert hdus[1].header[f"SIDE{hand}"] == "USB"
                rows = tuning[tuning["HAND"] == hand]
                assert rows["PAIR"].tolist() == [i + 1 for i in accepted for _ in range(2)]
                for row in rows:
                    scan = reducer.obs.scans[row["SCAN"] - 1]
                    assert row["SLOT"] == slot
                    assert row["LO1RAW"] == scan.declared_lo_mhz[0] * 1e6
                    assert row["LO1EFF"] == scan.lo[0] * 1e6
                    assert row["FVIDEO"] == scan.fvideo[slot - 1] * 1e6
        else:
            assert len(hdus) == len(automatic_hdus) == 2
        assert hdus[0].data is None and hdus[0].header["SIMPLE"] is True
        assert hdus[0].header == automatic_hdus[0].header
        table = hdus[1]
        assert isinstance(table, fits.BinTableHDU)
        assert table.header == automatic_hdus[1].header
        assert len(table.data) == channels
        assert table.columns.names == ["Pol 1", "Pol 2"]
        assert table.columns.formats == ["E", "E"]
        assert table.data.dtype.descr == [("Pol 1", ">f4"), ("Pol 2", ">f4")]
        first = reducer.obs.scans[0]
        for key in ("VSYS", "FREQ", "FRQ_RANG", "AZ", "Z", "TSYS1", "TSYS2",
                    "DOPP_VTO", "DOPP_VSU", "DOPP_VOB", "EQUINOX", "FRQ_BEG", "FRQ_END"):
            assert type(table.header[key]) is float and np.isfinite(table.header[key]), key
        for key in ("OBJECT", "DATE-OBS", "SRC_RA", "SRC_DEC", "MOLECULE"):
            assert type(table.header[key]) is str and table.header[key], key
        assert table.header["DATE-OBS"] == table.header["TIME"] == first.isotime
        assert table.header["DOPP_VTO"] == 0.
        assert table.header["DOPP_VSU"] == pytest.approx(first.lsrvel)
        assert table.header["DOPP_VOB"] == pytest.approx(first.baryvel)
        assert "[km/s]" in table.header.comments["DOPP_VTO"]
        assert table.header["GRIDMATCH"] is True
        assert table.header["RESTFRQ"] == rest * 1e6
        assert table.header["MOLECULE"] == label
        bandwidth = endpoints[1] - endpoints[0]
        step = bandwidth / channels
        assert table.header["RT4AXIS"] == "rt4-full-band-v2"
        assert table.header["RT4REF"] == channels - channels // 2
        np.testing.assert_allclose(
            [table.header["FRQ_BEG"], table.header["FRQ_MID"], table.header["FRQ_END"], table.header["FRQ_RANG"]],
            [endpoints[0] + step, sum(endpoints) / 2, endpoints[1], bandwidth], rtol=0, atol=1e-9,
        )
        for column, (bbc, factor, temperature, spectrum) in enumerate(
            zip((3, 2), factors, tsys, (reducer.finalLHC, reducer.finalRHC), strict=True), start=1
        ):
            assert table.header[f"BBC{column}"] == table.header[f"BBCID{column}"] == bbc
            assert table.header[f"CALCOEF{column}"] == factor
            assert type(table.header[f"CALCOEF{column}"]) is type(factor)
            assert table.header[f"CALMETH{column}"] == ("NONE" if factor is None else "MANUAL")
            assert table.header[f"TUNIT{column}"] == ("K" if factor is None else "Jy")
            assert first.original_tsys_k[bbc - 1] == temperature
            expected_tsys = np.mean([reducer.obs.scans[2 * i + phase].original_tsys_k[bbc - 1]
                                     for i in accepted for phase in (0, 1)], dtype=np.float64)
            assert table.header[f"TSYS{column}"] == expected_tsys
            assert "accepted RAW scans" in table.header.comments[f"TSYS{column}"]
            np.testing.assert_array_equal(table.data[f"Pol {column}"], spectrum[::-1].astype(np.float32))
            np.testing.assert_array_equal(automatic_hdus[1].data[f"Pol {column}"], table.data[f"Pol {column}"])
    # Inspect the on-disk card for an unquoted floating-point value.
    raw = output.read_bytes()
    assert re.search(rb"DOPP_VTO= +0\.0 +/", raw)
    if factors[0] is None:
        assert re.search(rb"CALCOEF1= +/", raw)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_offscreen_polarization_workflow(local_observation_environment, monkeypatch, theme):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6 import sip
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.plot_style import plot_color
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
    from simpleSingleDishDataReductor.data.caltabClass import caltab

    actual_prompt = mainWindowWidget.display_caltab_prompt
    app = QApplication.instance() or QApplication([])
    messages = []
    monkeypatch.setattr(mainWindowWidget, "display_message", lambda self, text: messages.append(text))
    monkeypatch.setattr(mainWindowWidget, "display_caltab_prompt", lambda self, text: pytest.fail(text))
    archive = ROOT / "tests" / CASES[0][0]
    preferences = BbcPreferences(local_observation_environment / "prefs.ini")
    assert preferences.save_theme(theme)
    window = mainWindowWidget(str(SOFTWARE), str(archive), calibrate=False, preferences=preferences)
    monkeypatch.setattr(window, "_confirm", lambda *args: True)

    def switch_theme():
        app.processEvents()
        reducer = window.data
        next_theme = "light" if window.theme == "dark" else "dark"
        attributes = (
            "selection", "fitOrder", "fitBoundsChannels", "finalFitBoundChannels",
            "scans_proceed", "scansInStack", "bbcs_used", "available_calibration",
            "applied_coefficients", "applied_provenance", "saved_calibration",
        )

        def spectra():
            return [*reducer.velTab, *reducer.stack, reducer.finalLHC, reducer.finalRHC,
                    reducer._final_unscaled]

        metadata = deepcopy({name: getattr(reducer, name) for name in attributes})
        snapshots = [np.array(array, copy=True) for array in spectra()]
        active_view = next(view for view in (window.scanStacker, window.polEnd, window.finishW) if view.isVisible())
        plot = {
            window.scanStacker: window.scanStacker.newScanFigure.pZoom,
            window.polEnd: window.polEnd.newPolEndFig.pSpec,
            window.finishW: window.finishW.fig.p,
        }[active_view]
        # Exercise a manually zoomed range, independent of automatic padding.
        plot.setRange(xRange=plot.viewRange()[0], yRange=plot.viewRange()[1], padding=0)
        ranges = plot.viewRange()
        dialogs = (window.advanced_properties_view, window.about_view, window.help_view)
        # Styling must leave the session and its calculations alone.
        with monkeypatch.context() as patch:
            for method in ("scan_fit", "calculateSNR", "calibrate", "clearStack"):
                patch.setattr(reducer, method, lambda *args: pytest.fail("Theme recalculated reduction data"))
            for dialog in dialogs:
                dialog.show()
            action = next(a for a in window.theme_actions.actions() if a.text().lower() == next_theme)
            action.trigger()
            app.processEvents()
        assert all(dialog.isVisible() for dialog in dialogs)
        for dialog in dialogs:
            dialog.close()
        window.activateWindow()
        app.processEvents()
        assert active_view.isVisible()
        assert window.theme == preferences.load_theme() == next_theme
        assert window.data is reducer
        assert metadata == {name: getattr(reducer, name) for name in attributes}
        for array, expected in zip(spectra(), snapshots, strict=True):
            np.testing.assert_array_equal(array, expected)
        assert plot.viewRange() == ranges
        assert plot.getAxis("left").textPen().color() == QColor(plot_color(next_theme, "axis"))

    try:
        # Exercise the real prompt with a local table newer than the observation.
        lhc = local_observation_environment / "lhc"
        rhc = local_observation_environment / "rhc"
        lhc.write_text("10000 2\n10001 4\n")
        rhc.write_text("10000 3\n10001 8\n")
        rest = window.data.obs.scans[0].rest[window.actualBBC - 1] / 1000
        tables = [caltab("test table", [lhc, rhc], [rest - 1, rest + 1])]
        warnings = []

        def skip_download(dialog):
            warnings.append(dialog.text())
            skip = dialog.escapeButton()
            assert skip.text() == "Skip calibration download"
            skip.click()

        with monkeypatch.context() as patch:
            patch.setattr(window, "calibrate", True)
            patch.setattr(window, "download_caltabs", lambda: pytest.fail("Skipped calibration download started"))
            patch.setattr(window, "display_caltab_prompt", actual_prompt.__get__(window))
            patch.setattr(QMessageBox, "exec", skip_download)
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
            patch.setattr("simpleSingleDishDataReductor.data.salsa_backend.prepare_raw_observation", failed_reader)
            window.mode_actions[True].trigger()
            assert window.data is active
            assert not window.mode_actions[True].isChecked()
            assert not window.is_on_off
            assert "the observation is unreadable" in messages.pop()

        with monkeypatch.context() as patch:
            def failed_json(**kwargs):
                raise OSError("read-only destination")

            patch.setattr(active, "export_scans", failed_json)
            window.save_scans_to_json_a.trigger()
            assert messages.pop() == "Could not export JSON: read-only destination"

        # The order shortcut applies the pending range immediately, clipped to the data.
        window.scanStacker.fitBoundsChannels = [[-20., 200.], [5000., 6000.]]
        window.activateWindow()
        app.processEvents()
        QTest.keyClick(window, Qt.Key.Key_1)
        assert window.data.fitOrder == 1
        assert window.data.fitBoundsChannels == [[1, 200]]
        assert window.scanStacker.fitDone

        limit = window.scanStacker.tsysLimit
        assert limit.value() == 0 and "automatic" in window.scanStacker.tsysStatus.text()
        limit.setValue(1)
        assert window.data.max_tsys_k == 1
        assert "exceeds limit" in window.scanStacker.tsysStatus.text()
        limit.setValue(0)
        assert window.data.max_tsys_k is None

        # A rejected automatic pass leaves the scan view active.
        window.scanStacker.autoThreshold = 0.
        assert not window.doAutoReduction()
        assert window.scanStacker.isVisible()
        assert messages.pop() == "No scan passed the automatic selection threshold."
        window.scanStacker.autoThreshold = 1e99
        assert window.doAutoReduction()
        from legacy_numerics import edge_rms

        preview = window._scan_preview
        historical_noise = edge_rms(preview.stack)
        assert preview.snr == preview.stack.max() / historical_noise
        assert window.scanStacker.props_labels[9].text() == str(round(preview.snr, 3))
        window.scanStacker._scanStackingWidget__makeAfterClickActionOnSpectrumPlot(300)
        marker = window.scanStacker.newScanFigure.vlineTabTop[0]
        switch_theme()
        assert window.scanStacker.tmpChans == [300]
        assert window.scanStacker.newScanFigure.vlineTabTop[0] is marker
        assert marker.pen.color() == QColor(plot_color(window.theme, "accepted"))
        window.scanStacker.finishPol.click()
        assert window.polEnd.isVisible()

        def assert_final_noise(unit):
            row = window.data.finalFitRes
            windows = (row[20:400], row[-400:-20])
            pooled = np.sqrt(sum(np.var(region, ddof=1, dtype=np.longdouble) * (len(region) - 1)
                                 for region in windows) / (sum(map(len, windows)) - 2))
            assert window.polEnd.noise_label.text() == f"Pooled noise σ · {pooled:.4g} {unit}"

        assert_final_noise("K")
        axis = window.data.velTab[window.actualBBC - 1]
        window.polEnd.fitBoundChannels = [[axis[0] - 10., axis[30]]]
        QTest.keyClick(window, Qt.Key.Key_1)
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
        switch_theme()
        window.polEnd.cancelCalibrations.click()

        # Manual scaling is available with automatic calibration disabled.
        window._mainWindowWidget__showManualCalCoeffWidget()
        window.calCoeffChanger.setText(1.)
        window.calCoeffChanger.apply.click()
        assert window.data.applied_coefficients == {"LHC": 1., "RHC": None}
        assert_final_noise("Jy")
        assert "Jy" in window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText
        window.polEnd.cancelCalibrations.click()
        assert window.data.applied_coefficients == {"LHC": None, "RHC": None}
        assert window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText == "Antenna Temperature (K)"
        window._mainWindowWidget__showManualCalCoeffWidget()
        window.calCoeffChanger.setText(2.)
        window.calCoeffChanger.apply.click()
        assert window.data.applied_coefficients == {"LHC": 2., "RHC": None}
        assert "Jy" in window.polEnd.newPolEndFig.pSpec.getAxis("left").labelText
        window.polEnd.removeChannels.click()
        window.polEnd.removeChannelsTab = [[axis[60], axis[65]]]
        original = window.data.finalFitRes.copy()
        window.polEnd.performRemoval.click()
        assert not np.array_equal(window.data.finalFitRes, original)
        switch_theme()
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
            def failed_fits(*args, **kwargs):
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
        install_legacy_grids(window.data)
        window.polEnd.goToNextPol.click()
        assert window.finishW.isVisible()
        assert window.finishW.gridWarning.isVisible()
        warning = window.finishW.gridWarning.text()
        switch_theme()
        assert window.finishW.gridWarning.isVisible()
        assert window.finishW.gridWarning.text() == warning
        assert "LHC BBC 3 and RHC BBC 4" in warning
        assert "Combined products may be affected" in warning
        assert "channel spacings" in warning
        fig = window.finishW.fig
        for plot in (fig.plotLHC, fig.plotI, fig.plotV):
            np.testing.assert_array_equal(plot.xData, window.data.velTab[2])
        np.testing.assert_array_equal(fig.plotRHC.xData, window.data.velTab[3])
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
    # Match the current fit support before comparing legacy folding and axis conventions.
    raw_channels = old.obs.mergedScans[0].pols[0].size
    edge = max(1, raw_channels // 100)
    old.fitBoundsChannels = [
        [max(first, edge + 1), min(last, raw_channels - edge)]
        for first, last in new.fitBoundsChannels
        if max(first, edge + 1) <= min(last, raw_channels - edge)
    ]
    original_final_bounds = old.finalFitBoundChannels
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
        np.testing.assert_allclose(new._fit_velocity(bbc), axis, rtol=0, atol=1e-9)
        expected = (axis[0] + axis[-1])/2 + (np.arange(channels)-channels//2)*(axis[-1]-axis[0])/channels
        np.testing.assert_allclose(new.velTab[bbc - 1], expected, rtol=0, atol=2e-10)
        assert original_final_bounds == [[10, 900], [1100, 2038]]
        assert new.finalFitBoundChannels == ([[10, 1800], [2200, 4086]] if onoff else original_final_bounds)
        edge = max(1, channels // 100)
        old.finalFitBoundChannels = [
            [max(first, edge), min(last, channels - edge)]
            for first, last in new.finalFitBoundChannels
            if max(first, edge) < min(last, channels - edge)
        ]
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
            np.testing.assert_allclose(new_span, new_header["FRQ_RANG"] * (channels-1)/channels, rtol=0, atol=1e-9)
            np.testing.assert_allclose(old_span * (2 if onoff else 1), new_header["FRQ_RANG"], rtol=0, atol=1e-9)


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
    monkeypatch.setattr(window, "_confirm", lambda *args: True)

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

        from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache

        class Service(CalibrationCache):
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
        assert not window.calibrate
        assert window.download_caltabs_a.isEnabled()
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
        filename = fits_filename(reducer.obs)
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
            filename = fits_filename(actual.obs)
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
    assert not np.array_equal(first.scan_samples(3, 0), left.pols[2])
    np.testing.assert_array_equal(second.scan_samples(3, 0), preserved[2])
    np.testing.assert_array_equal(right.pols, preserved)
    first.cancel_removal(3, 0)
    np.testing.assert_array_equal(first.scan_samples(3, 0), left.pols[2])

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


def test_reopen_polarization_and_change_bbc(local_observation_environment, monkeypatch):
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget

    app = QApplication.instance() or QApplication([])
    archive = ROOT / "tests" / CASES[0][0]
    window = mainWindowWidget(str(SOFTWARE), str(archive), calibrate=False)

    def open_summary():
        window.scanStacker.autoThreshold = 1e99
        assert window.doAutoReduction()
        window.scanStacker.finishPol.click()
        assert window.polEnd.isVisible()

    try:
        open_summary()
        window.polEnd.backToPol.click()
        for decision in (window.scanStacker.addToStack, window.scanStacker.discardFromStack):
            decision.click()
            assert window.scanStacker.isVisible()
            assert not window.polEnd.isVisible()

        window.scanStacker.finishPol.click()
        window.polEnd.goToNextPol.click()
        assert window.data.selection.polarization == "RHC"
        original_lhc = window.data.finalLHC.copy()
        assert window.data.bbcs_used == [3, None]
        assert window.scanStacker.backToLhc.isVisible()

        open_summary()
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
        window.polEnd.backToLhc.click()
        assert window.polEnd.isVisible()
        assert window.data.selection.polarization == "RHC"
        assert window.data.scansInStack

        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
        window.polEnd.backToLhc.click()
        assert window.scanStacker.isVisible()
        assert window.data.selection.polarization == "LHC"
        assert window.changeBbcLhc.isEnabled()
        assert not window.data.scansInStack
        assert not window.data.finalFitRes.size

        window.changeBBCLHCActions[3].trigger()
        assert window.actualBBC == 4
        assert window.data.bbcs_used == [3, None]
        np.testing.assert_array_equal(window.data.finalLHC, original_lhc)
        open_summary()
        window.polEnd.goToNextPol.click()
        assert window.data.bbcs_used == [4, None]
        assert window.data.selection.polarization == "RHC"
        assert not window.data.scansInStack

        open_summary()
        window.polEnd.goToNextPol.click()
        assert window.finishW.isVisible()
        assert window.data.bbcs_used == [4, 4]
        with fits.open(next(local_observation_environment.glob("*.fits"))) as hdus:
            assert hdus[1].header["BBC1"] == 4
            assert hdus[1].header["BBC2"] == 4
    finally:
        window.close()
        app.processEvents()
        sip.delete(window)


def test_mixed_mode_workspace_matches_independent_reductions(local_observation_environment):
    from PyQt6 import sip
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
    from simpleSingleDishDataReductor.data.workspace import Lifecycle, Stage

    directory = local_observation_environment
    app = QApplication.instance() or QApplication([])
    paths = [ROOT / "tests" / case[0] for case in CASES]
    preferences = BbcPreferences(directory / "workspace.ini")
    assert preferences.save("LHC", 3)
    assert preferences.save("RHC", 2)
    window = mainWindowWidget(target_filenames=paths, calibrate=False, preferences=preferences,
                              output_directory=directory)
    control_dir = directory / "single"
    control_dir.mkdir()
    entries = list(window.workspace.entries.values())
    entries[1].on_off = True

    def accept(widget):
        widget.scanStacker.addToStack.click()
        widget.scanStacker.discardFromStack.click()
        widget.scanStacker.addToStack.click()
        widget.scanStacker.finishPol.click()
        widget.polEnd.performFit.click()

    try:
        assert window.startup_view.isVisible()
        assert all(entry.session is None for entry in entries)
        for entry in entries:
            window.enter_observation(entry)
            assert window.BBCs == [3, 2]
            accept(window)
            assert entry.stage is Stage.SUMMARY
            window.workspace_back.click()
        for entry in reversed(entries):
            window.enter_observation(entry)
            assert window.polEnd.isVisible() and entry.session.selection.polarization == "LHC"
            window.polEnd.goToNextPol.click()
            accept(window)
            window.polEnd.goToNextPol.click()
            assert entry.status is Lifecycle.COMPLETED
            assert entry.fits_path.is_file()
            window.workspace_back.click()

        for entry, (archive_name, on_off, pair_count, channels) in zip(entries, CASES, strict=True):
            independent = dataContainter(
                None, str(ROOT / "tests" / archive_name), on_off, load_calibration=False, bbcs=(3, 2),
            )
            for pol in ("LHC", "RHC"):
                independent.select_polarization(pol)
                independent.addToStack(0)
                independent.discardFromStack(1)
                independent.addToStack(2)
                independent.calculateSpectrumFromStack(pol)
                independent.fitChebyToFinalSpec(independent.actualBBC)
                independent.clearStack(pol)
                actual = entry.session.polarization_reviews[pol]
                expected = independent.polarization_reviews[pol]
                assert actual.accepted == expected.accepted == (0, 2)
                assert actual.decisions == expected.decisions == (
                    "ADDED", "DISCARDED", "ADDED", *("NOT_PROCEEDED",) * (pair_count - 3),
                )
                assert actual.bbc == expected.bbc
                np.testing.assert_allclose(actual.residuals, expected.residuals, atol=1e-12, rtol=1e-10)
                np.testing.assert_allclose(actual.mean, expected.mean, atol=1e-12, rtol=1e-10)
            candidate = entry.session
            assert candidate.velTab.shape == (4, channels)
            assert candidate.bbcs_used == independent.bbcs_used == [3, 2]
            assert candidate.saved_calibration == independent.saved_calibration == {
                "LHC": (None, None), "RHC": (None, None),
            }
            np.testing.assert_allclose(candidate.velTab, independent.velTab, atol=1e-9, rtol=0)
            np.testing.assert_allclose(candidate.freqTab, independent.freqTab, atol=1e-9, rtol=0)
            np.testing.assert_allclose(candidate.getFinalPols(), independent.getFinalPols(), atol=1e-12, rtol=1e-10)
            control_path = independent.saveReducedDataToFits(destination=control_dir / entry.fits_path.name)
            with fits.open(entry.fits_path) as product, fits.open(control_path) as control:
                product.verify("exception")
                assert product[1].header == control[1].header
                assert product[1].header["TUNIT1"] == product[1].header["TUNIT2"] == "K"
                for name in product[1].columns.names:
                    np.testing.assert_allclose(product[1].data[name], control[1].data[name], atol=1e-12, rtol=6e-8)
    finally:
        window.close()
        app.processEvents()
        sip.delete(window)


@pytest.mark.parametrize("archive,onoff,pairs,channels", CASES)
def test_headless_actual_archive(archive, onoff, pairs, channels, local_observation_environment, caplog, monkeypatch):
    from ncu_salsa_rt4 import programmatic, reduced_fits
    from ncu_salsa_rt4.reduced_product import ReducedProduct

    from simpleSingleDishDataReductor.headless import main

    prepared_inputs = []
    reduce_scan = programmatic.reduce_scan
    write = reduced_fits.write_reduced_fits
    products = []

    def observe_scan(prepared, *args, **kwargs):
        prepared_inputs.append(prepared)
        return reduce_scan(prepared, *args, **kwargs)

    def observe_write(product, path, **kwargs):
        assert isinstance(product, ReducedProduct) and "profile" not in kwargs
        products.append(product)
        return write(product, path, **kwargs)

    monkeypatch.setattr(programmatic, "reduce_scan", observe_scan)
    monkeypatch.setattr(reduced_fits, "write_reduced_fits", observe_write)
    output = local_observation_environment / "headless.fits"
    args = [str(ROOT / "tests" / archive), str(output), "--accept", "1", str(pairs),
            "--baseline", "10", "824", "--baseline", "1224", "2872", "--allow-grid-mismatch"]
    if onoff:
        args.append("--onoff")
    with caplog.at_level("INFO"):
        assert main(args) == 0
    assert len(prepared_inputs) == 2 * pairs
    assert all(prepared is prepared_inputs[0] for prepared in prepared_inputs)
    [product] = products
    assert product.stokes.convention == "ssddr_working_stokes_v2"
    np.testing.assert_array_equal(product.stokes.v, (product.rhc.spectrum.samples - product.lhc.spectrum.samples) / 2)
    assert f"Accepted 2 of {pairs}" in caplog.text
    with fits.open(output) as hdus:
        assert hdus[1].header["NAXIS2"] == channels
        assert hdus[1].header["RT4SMTH"] == "HANN1FULL"
        from ncu_salsa_rt4 import NativeSpectrum, Taper
        assert NativeSpectrum.from_fits(output).metadata.taper_provenance == Taper.HANNING
        assert hdus[1].header["BBC1"] == 3 and hdus[1].header["BBC2"] == 4
        for hand, slot in enumerate((3, 4), 1):
            expected = np.mean([prepared_inputs[0].scans[i].original_tsys_k[slot - 1]
                                for i in (0, 1, 2 * pairs - 2, 2 * pairs - 1)])
            assert hdus[1].header[f"TSYS{hand}"] == expected
        assert hdus[1].header["TUNIT1"] == "K"
    product = output.read_bytes()
    assert main(args) == 1
    assert output.read_bytes() == product


@pytest.mark.parametrize("archive,onoff,pairs,channels", CASES)
def test_model_driven_reference_reduction(archive, onoff, pairs, channels, local_observation_environment):
    from simpleSingleDishDataReductor.data.automation import DecisionProvider
    from simpleSingleDishDataReductor.data.workspace import Lifecycle, Workspace

    directory = local_observation_environment
    provider = DecisionProvider(batch_size=4)
    first = None
    for run in range(2):
        workspace = Workspace(directory)
        (entry,), _ = workspace.add([ROOT / "tests" / archive], on_off=onoff, bbcs=(3, 2))
        path = workspace.reduce(entry, provider=provider, destination=directory / f"model-{run}.fits")
        assert entry.status is Lifecycle.COMPLETED
        session = entry.session
        with fits.open(path) as hdus:
            assert hdus[1].header["NAXIS2"] == channels
            assert hdus[1].header["TUNIT1"] == "K"
            np.testing.assert_array_equal(hdus[1].data["Pol 1"], session.finalLHC[::-1].astype(np.float32))
        for pol, review in session.polarization_reviews.items():
            assert review.accepted
            assert len(review.scan_proposals) == pairs
            assert all(scan.reason for scan in review.scan_proposals.values() if not scan.accepted)
            assert all(len(scan.labels) == (channels if onoff else channels * 2)
                       for scan in review.scan_proposals.values() if scan.labels is not None)
            scan_identity = review.scan_proposals[review.accepted[0]].model
            assert scan_identity.device == "cpu"
            assert scan_identity.bundle_version == "0.1.0"
            assert len(scan_identity.sha256) == 64
            if onoff:
                assert review.final_proposal.model is None and not review.final_edits
            else:
                assert review.final_proposal.model.stage == "final"
                assert review.final_proposal.model.bundle_sha256 == scan_identity.bundle_sha256
                assert len(review.final_proposal.labels) == channels
            if first is not None:
                saved = first.polarization_reviews[pol]
                assert saved.scan_proposals == review.scan_proposals
                assert saved.final_proposal == review.final_proposal
                np.testing.assert_array_equal(review.final_unscaled, saved.final_unscaled)
        first = session


@pytest.mark.parametrize("archive,onoff,pairs,channels", CASES)
def test_automatic_gui_and_cli_exact_equivalence(
    archive, onoff, pairs, channels, local_observation_environment, monkeypatch, caplog,
):
    from time import monotonic

    from ncu_salsa_rt4 import programmatic, reduced_fits
    from ncu_salsa_rt4.reduced_product import ReducedProduct
    from PyQt6 import sip
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.UI.automation_dialog import AutomationDialog
    from simpleSingleDishDataReductor.UI.mainWindowWidget import mainWindowWidget
    from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
    from simpleSingleDishDataReductor.headless import main

    calls = []

    def watch(module, name):
        original = getattr(module, name)

        def observe(*args, **kwargs):
            if name == "write_reduced_fits":
                assert isinstance(args[0], ReducedProduct) and "profile" not in kwargs
            calls.append(name)
            return original(*args, **kwargs)

        monkeypatch.setattr(module, name, observe)

    for name in ("stack_scans", "finish_stack", "calibrate_final"):
        watch(programmatic, name)
    watch(reduced_fits, "write_reduced_fits")
    directory = local_observation_environment
    gui_dir = directory / "gui"
    gui_dir.mkdir()
    app = QApplication.instance() or QApplication([])
    archive_path = ROOT / "tests" / archive
    window = mainWindowWidget(
        preferences=BbcPreferences(directory / "preferences.ini"), output_directory=gui_dir,
        is_on_off=onoff, calibrate=False,
    )

    def accept(dialog):
        dialog.lhc.setValue(3)
        dialog.rhc.setValue(2)
        dialog.calibration.setCurrentIndex(1)
        dialog.batch.setValue(4)
        dialog.edge_percent.setValue(2.5)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(AutomationDialog, "exec", accept)
    try:
        window.add_archives([archive_path])
        window.startup_view.automate.click()
        deadline = monotonic() + 15
        while window._automation_worker is not None and monotonic() < deadline:
            app.processEvents()
            QTest.qWait(5)
        assert window._automation_worker is None
        entry, = window.workspace.entries.values()
        assert entry.fits_path == gui_dir / fits_filename(entry.session.obs)
        review = entry.session.polarization_reviews["LHC"]
        assert len(review.decisions) == pairs
        assert {baseline.edge_fraction for baseline in review.accepted_baselines.values()} == {.025}
        if review.final_fit_trace is not None:
            edge = channels // 40
            assert not review.final_fit_trace.mask[:edge].any()
            assert not review.final_fit_trace.mask[-edge:].any()
        window.startup_view.open.click()
        assert window.finishW.isVisible() and window.data is entry.session
        gui_product = entry.fits_path
    finally:
        if window._automation_worker is not None:
            window._automation_worker.cancelled.set()
            window._automation_worker.wait(15000)
            app.processEvents()
        window.close()
        sip.delete(window)

    cli_dir = directory / "cli"
    failed_input = directory / "missing.tar.bz2"
    args = ["auto", str(failed_input), str(archive_path), "--output-dir", str(cli_dir),
            "--bbcs", "3", "2", "--batch-size", "4", "--calibration", "none",
            "--edge-fraction", ".025"]
    if onoff:
        args.append("--onoff")
    with caplog.at_level("INFO"):
        assert main(args) == 3
    one_polarization = ["stack_scans", "finish_stack", "calibrate_final"]
    assert calls == (one_polarization * 2 + ["write_reduced_fits"]) * 2
    assert "Completed 1, failed 1" in caplog.text
    assert "Publishing FITS" in caplog.text
    assert failed_input.name in caplog.text
    cli_product = cli_dir / gui_product.name
    with fits.open(cli_product) as cli_hdus, fits.open(gui_product) as gui_hdus:
        assert cli_hdus[1].header == gui_hdus[1].header
        assert cli_hdus[1].header["NAXIS2"] == channels
        for column in ("Pol 1", "Pol 2"):
            np.testing.assert_array_equal(cli_hdus[1].data[column], gui_hdus[1].data[column])
    published = cli_product.read_bytes()
    assert main(args) == 1
    assert cli_product.read_bytes() == published
    if not onoff:
        inode = cli_product.stat().st_ino
        assert main([*args, "--force-overwrite"]) == 3  # The missing input still fails.
        assert cli_product.stat().st_ino != inode
        assert cli_product.read_bytes() == published


def test_batch_pins_bundle_and_completed_review_survives_remote_install(
        local_observation_environment, publish_model, model_http):
    import json

    from simpleSingleDishDataReductor.data.batch import AutomationOptions, run_batch
    from simpleSingleDishDataReductor.data.workspace import Workspace
    from simpleSingleDishDataReductor.ml.bundles import BundleManager
    from simpleSingleDishDataReductor.ml.repository import ModelRepository, parse_catalog

    manager = BundleManager()
    factory = manager.load()
    directory = local_observation_environment
    published = publish_model()
    (release,) = parse_catalog(json.dumps(published.catalog))
    model_http.responses[release.archive_url] = published.archive
    repository = ModelRepository(get=model_http.get)
    workspace = Workspace(directory)
    (first, second), _ = workspace.add(
        [ROOT / "tests" / CASES[0][0], ROOT / "tests/sample_data/cepa_20220208.tar.bz2"],
        on_off=False, bbcs=(3, 2),
    )

    def report(update):
        if update.entry is first and update.outcome == "completed":
            repository.install(release, manager)

    result = run_batch(workspace, AutomationOptions(allow_grid_mismatch=True), cancelled=Event(), report=report)
    assert (result.completed, result.failed) == (2, 0)
    assert manager.load().identity.version == "0.11.0"
    for entry in (first, second):
        for review in entry.session.polarization_reviews.values():
            assert review.final_proposal.model == factory.final.identity
            assert all(p.model in (None, factory.scan.identity) for p in review.scan_proposals.values())
            assert review.final_fit_trace is not None
            raw_labels = np.asarray(review.final_proposal.labels)
            assert not np.any(review.final_fit_trace.mask & (raw_labels != 0))
            np.testing.assert_array_equal(review.final_unscaled,
                                          review.final_fit_trace.spectrum - review.final_fit_trace.polynomial)
    manager.restore_factory()
    manager.rollback()
    assert manager.load().identity.version == "0.11.0"
    assert first.session.polarization_reviews["LHC"].final_proposal.model == factory.final.identity


def test_tsys_real_batch_manual_and_session_isolation(local_observation_environment):
    from threading import Event

    from ncu_salsa_rt4 import FitsSpectrum
    from simpleSingleDishDataReductor.data.batch import AutomationOptions, run_batch
    from simpleSingleDishDataReductor.data.programmatic import load_session
    from simpleSingleDishDataReductor.data.workspace import Workspace

    root = local_observation_environment
    archive = ROOT / "tests/sample_data/g23p207_20180120.tar.bz2"
    workspace = Workspace(root, calibrate=False)
    (entry,), _ = workspace.add([archive], on_off=False, bbcs=(3, 4))
    updates = []
    result = run_batch(workspace, AutomationOptions(bbcs=(3, 4), allow_grid_mismatch=True),
                       cancelled=Event(), report=updates.append)
    assert result.failed == 1 and not result.completed
    assert "No scans accepted" in updates[-1].message and "limit 70 K" in updates[-1].message
    assert entry.session is None and not list(root.glob("*.fits"))

    session = load_session(archive, False, False, (3, 4))
    assert not session.auto_select(1e99)
    with pytest.raises(ValueError, match="BBC slot 3"):
        session.addToStack(0)
    assert session.tsysTab[2, 0] == 1e9
    session.setActualBBC(1)
    session.addToStack(0)
    assert session.stack_mean().size
    session.set_tsys_limit(1)
    assert not session.scansInStack and not session.stack_mean().size
    assert "manual" in session.scan_rejection_reason(0)
    with pytest.raises(ValueError, match="limit 1 K"):
        session.addToStack(0)
    session.setActualBBC(2)
    assert session.max_tsys_k is None
    session.setActualBBC(1)
    assert session.max_tsys_k == 1
    independent = load_session(archive, False, False, (1, 4))
    independent.addToStack(0)
    assert independent.max_tsys_k is None and independent.scansInStack == [0]
    session.select_polarization("RHC")
    assert session.max_tsys_k is None
    session.select_polarization("LHC")
    assert session.max_tsys_k == 1
    session.set_tsys_limit(None)
    assert not session.scansInStack
    session.addToStack(0)

    valid = Workspace(root, calibrate=False)
    valid.add([archive], on_off=False, bbcs=(1, 4))
    result = run_batch(valid, AutomationOptions(bbcs=(1, 4), allow_grid_mismatch=True),
                       cancelled=Event(), report=updates.append)
    assert result.completed == 1 and not result.failed
    output, = root.glob("*.fits")
    assert np.isfinite(FitsSpectrum(str(output)).i_tab).all()
    header = fits.getheader(output, 1)
    for hand, slot in enumerate((1, 4), 1):
        assert header[f"TSYS{hand}"] == np.mean([s.original_tsys_k[slot - 1] for s in session.obs.scans])


def test_hard_tsys_rejection_survives_high_override(local_observation_environment, monkeypatch):
    from ncu_salsa_rt4.scan import Scan
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.programmatic import PolarizationPlan, load_session, prepare_reduction
    from simpleSingleDishDataReductor.data.review import BaselineSettings, ScanProposal

    # Inject one bad member per pair in memory, before the real mK conversion.
    invalid = (-7., np.nan, 0., np.inf, -np.inf)
    faults = {4 * i + member * 3: value for i, value in enumerate(invalid) for member in (0, 1)}
    scale = Scan.scale_tsys_to_mK

    def inject(scan):
        if scan.scan_index in faults:
            scan.tsys[0] = faults[scan.scan_index]
        if scan.scan_index in (20, 21):
            scan.tsys[0] = 1000.  # Genuine positive control, identical processed value to a fallback.
        scale(scan)

    monkeypatch.setattr(Scan, "scale_tsys_to_mK", inject)
    session = load_session(ROOT / "tests/sample_data/g23p207_20180120.tar.bz2", False, False, (1, 4))
    fit = BaselineSettings(1, ((1, 4096),), .01)
    plan = PolarizationPlan(tuple(ScanProposal(True, fit) for _ in range(15)), max_tsys_k=2000)
    with pytest.raises(ValueError, match="hard rejection.*nonpositive, substituted"):
        prepare_reduction(session, (plan, plan), allow_grid_mismatch=True)
    assert session.max_tsys_k == 2000 and not session.scansInStack

    provider = DecisionProvider(DecisionConfig(max_tsys_k=2000))
    predict = provider._predict
    batches = []

    def observe(stage, spectra):
        batches.append(spectra.copy())
        return predict(stage, spectra)

    monkeypatch.setattr(provider, "_predict", observe)
    proposals = provider.propose_scans(session)
    np.testing.assert_array_equal(batches[0], [session.scan_samples(1, i) for i in range(10, 15)])
    for index, (member, value) in enumerate(faults.items()):
        check = session.tsys_checks(index)[member % 2]
        assert check.hard_reason and check.reading.scan_index == member
        assert check.reading.substituted == (value < 0)
        np.testing.assert_equal(check.reading.measured_k, value)
        assert check.summary in proposals[index].reason and proposals[index].labels is None
        with pytest.raises(ValueError, match="hard rejection"):
            session.addToStack(index)
        with pytest.raises(ValueError, match="hard rejection"):
            session.apply_scan_proposal(index, plan.scans[index])
    assert session.auto_select(1e99) and session.scansInStack == list(range(10, 15))
    session.set_tsys_limit(None)
    assert session.scansInStack == list(range(11, 15))
    session.setActualBBC(2)
    assert session.auto_select(1e99) and session.scansInStack == list(range(15))
    provider.propose_scans(session)
    np.testing.assert_array_equal(batches[1], [session.scan_samples(2, i) for i in range(15)])

    session.setActualBBC(1)
    session.set_tsys_limit(2000)
    session.addToStack(10)
    session.addToStack(12)
    session.discardFromStack(10)
    session.addToStack(10)
    assert session.scansInStack == [12, 10]
    session.calculateSpectrumFromStack("LHC")
    session.clearStack("LHC")
    session.select_polarization("RHC")
    session.addToStack(0)
    session.addToStack(1)
    session.discardFromStack(1)
    session.calculateSpectrumFromStack("RHC")
    output = local_observation_environment / "restored.fits"
    session.clearStack("RHC", export=True, destination=output)
    scans = session.obs.scans
    expected = np.mean([scans[i].original_tsys_k[0] for i in (24, 25)] + [1000., 1000.])
    right = np.mean([scans[i].original_tsys_k[3] for i in (0, 1)])
    with fits.open(output) as hdus:
        assert hdus["RT4TUNE"].data["SCAN"].tolist() == [25, 26, 21, 22, 1, 2]
        assert (hdus[1].header["TSYS1"], hdus[1].header["TSYS2"]) == (expected, right)

    # Replacing a confirmed row with an unbound external array loses membership.
    session.finalLHC = session.finalLHC.copy()
    supplied = session.saveReducedDataToFits(destination=local_observation_environment / "supplied.fits")
    header = fits.getheader(supplied, 1)
    assert "TSYS1" not in header and "TSYS2" not in header
    assert "lacks accepted RAW membership" in str(header["HISTORY"])
