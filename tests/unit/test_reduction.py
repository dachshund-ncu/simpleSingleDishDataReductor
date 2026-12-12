from types import SimpleNamespace

import numpy as np
import pytest

from legacy_numerics import BaselineSupportError as HistoricalBaselineSupportError
from legacy_numerics import fit_scan_residual, install_legacy_grids
from ncu_salsa_rt4.reduction import BaselineSupportError, channel_mask

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.caltabClass import caltab


def reduction():
    data = dataContainter(None, load_calibration=False, bbcs=(1, 2))
    data.velTab = np.array([np.arange(7.), np.arange(10., 17.)])
    data.fitOrder = 1
    data.actualBBC = 2
    data.finalFitBoundChannels = [[0, 3], [4, 7]]
    data.calCoeffLHC, data.calCoeffRHC = 2., 3.
    data.applied_coefficients = dict(LHC=None, RHC=None)
    data._working_pol = None
    data.obs = SimpleNamespace(mergedScans=[None, None])
    data.clearStackedData()
    data.meanStack = np.zeros(7)
    data.finalFitRes = np.zeros(7)
    return data


@pytest.mark.parametrize("descending", [False, True])
@pytest.mark.parametrize("order", [0, 1, 2])
def test_baseline_selected_grid_and_protected_line(descending, order):
    data = reduction()
    if descending:
        data.velTab[1] = data.velTab[1, ::-1]
    x = data.velTab[1]
    line = np.zeros(7)
    line[3] = 4.
    data.finalFitRes = 3 + (x - 10) ** order + line
    data.fitOrder = order
    data.fitChebyToFinalSpec(2)
    np.testing.assert_allclose(data.finalFitRes, line, atol=1e-10, rtol=1e-12)


def test_insufficient_baseline_samples_preserves_spectrum():
    data = reduction()
    data.finalFitBoundChannels = [[0, 1], [0, 1]]
    data.finalFitRes = np.arange(7.)
    with pytest.raises(ValueError, match="distinct"):
        data.fitChebyToFinalSpec(2)
    np.testing.assert_array_equal(data.finalFitRes, np.arange(7.))


def test_repeated_calibration_and_undo():
    data = reduction()
    base = np.linspace(0.1, 0.7, 7)
    data.finalFitRes = base.copy()
    for _ in range(3):
        data.calCoeffLHC = 2.
        data.calibrate()
        np.testing.assert_allclose(data.calibrate(), 2 * base, atol=1e-14, rtol=1e-12)
        data.calCoeffLHC = 4.
        np.testing.assert_allclose(data.calibrate(), 4 * base, atol=1e-14, rtol=1e-12)
        np.testing.assert_array_equal(data.uncalibrate(), base)


def test_calibration_bounds(tmp_path):
    lhc, rhc = tmp_path / "L", tmp_path / "R"
    lhc.write_text("0.25 2\n1.25 4\n")
    rhc.write_text("0.75 5\n2.25 8\n")
    table = caltab("local", [str(lhc), str(rhc)], [5., 8.])
    with pytest.raises(ValueError, match="coverage"):
        table.findCoeffs(50000.25)
    np.testing.assert_allclose(table.findCoeffs(50000.75), (3, 5), atol=1e-14, rtol=1e-12)


def test_stack_discards_actual_contribution():
    data = reduction()
    data.fitChebyForScan = lambda bbc, order, scan: (None, None, np.full(7, 2. + scan))
    data.addToStack(0)
    data.addToStack(1)
    data.discardFromStack(0)
    assert data.scansInStack == [1]
    np.testing.assert_array_equal(data.calculateSpectrumFromStack(), np.full(7, 3.))


@pytest.mark.parametrize("descending", [False, True])
def test_velocity_interval_exact_bounds(descending):
    data = reduction()
    if descending:
        data.velTab[1] = data.velTab[1, ::-1]
    assert data.convertVelsToChannels(1, [[16., 10.]]) == [[0, 6]]


@pytest.mark.parametrize("onoff", [True, False])
def test_export_uses_selected_band_and_row_order(tmp_path, monkeypatch, onoff):
    from astropy.io import fits

    monkeypatch.chdir(tmp_path)
    data = reduction()
    data.isOnOff = onoff
    scan = SimpleNamespace(
        rest=np.array([100., 200.]), vlsr=np.zeros(2), bw=np.array([4., 8.]),
        sourcename="synthetic", isotime="2020-01-01T00:00:00", NNch=7 if onoff else 14,
        rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, AZ=1., EL=2.,
        tsys=[1000., 2000.],
    )
    data.obs.scans = [scan]
    data.obs.mjd = 50000.
    data.bbcs_used = [2, 2]
    install_legacy_grids(data)
    data.finalLHC = np.arange(7.)
    data.finalRHC = np.arange(7.) + 2
    data.saveReducedDataToFits()
    with fits.open(next(tmp_path.glob("*.fits"))) as hdus:
        header = hdus[1].header
        assert header["GRIDMATCH"] is True
        assert header["RESTFRQ"] == 200e6
        half_band = 4. if onoff else 2.
        assert header["FRQ_BEG"] == 200. - half_band
        assert header["FRQ_END"] == 200. + half_band
        assert header["FRQ_RANG"] == 2 * half_band
        assert header["TUNIT1"] == header["TUNIT2"] == "K"
        speed = 299792.458
        np.testing.assert_allclose(
            [header["VEL_BEG"], header["VEL_END"]],
            [speed * half_band / 200., -speed * half_band / 200.],
            atol=1e-9, rtol=0,
        )
        np.testing.assert_array_equal(hdus[1].data["Pol 1"], np.arange(7.)[::-1])

        np.testing.assert_array_equal(hdus[1].data["Pol 2"], (np.arange(7.) + 2)[::-1])


@pytest.mark.parametrize("onoff", [False, True])
def test_export_with_different_bbc_grids(tmp_path, monkeypatch, onoff):
    from astropy.io import fits

    monkeypatch.chdir(tmp_path)
    data = reduction()
    data.isOnOff = onoff
    half_span = 2 if onoff else 1
    data.obs.scans = [SimpleNamespace(
        rest=[100., 200.], vlsr=[0., 0.], bw=[4., 4.], NNch=7 if onoff else 14, bbcnr=[91, 17],
        sourcename="synthetic", isotime="2020-01-01T00:00:00",
        rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, AZ=1., EL=2.,
        tsys=[1000., 2000.],
    )]
    data.obs.mjd = 50000.
    data.bbcs_used = [2, 1]
    install_legacy_grids(data)
    data.finalLHC = np.arange(7.)
    data.finalRHC = np.arange(7.) ** 2
    data.actualBBC = 1  # Current selection is independent of the saved LHC slot.
    data.saveReducedDataToFits()
    with fits.open(next(tmp_path.glob("*.fits"))) as hdus:
        table = hdus[1]
        assert table.header["GRIDMATCH"] is False
        history = str(table.header["HISTORY"])
        assert "LHC reference grid" in history
        assert "No spectral alignment or resampling" in history
        assert "Stokes I and V use index-wise pairing" in history
        assert table.header["RESTFRQ"] == 200e6
        assert table.header["FRQ_BEG"] == 200. - half_span
        assert table.header["FRQ_END"] == 200. + half_span
        assert table.header["VEL_BEG"] == table.header["VEL_MAX1"]
        assert table.header["VEL_END"] == table.header["VEL_MIN1"]
        for column, bbc, rest, spectrum in ((1, 2, 200., data.finalLHC), (2, 1, 100., data.finalRHC)):
            assert table.header[f"BBC{column}"] == bbc
            assert table.header[f"BBCID{column}"] == (17 if bbc == 2 else 91)
            assert "slot" in table.header.comments[f"BBC{column}"]
            assert table.header[f"FREQ{column}"] == rest * 1e6
            assert table.header[f"FRQ_MIN{column}"] == rest - half_span
            assert table.header[f"FRQ_MAX{column}"] == rest + half_span
            np.testing.assert_allclose(
                [table.header[f"VEL_MIN{column}"], table.header[f"VEL_MAX{column}"]],
                np.array([-1., 1.]) * 299792.458 * half_span / rest, rtol=0, atol=1e-9,
            )
            np.testing.assert_array_equal(table.data[f"Pol {column}"], spectrum[::-1])


def test_identical_grids_preserve_legacy_baseline():
    data = reduction()
    x = data.velTab[1]
    data.velTab[0] = x
    line = np.zeros(7)
    line[3] = 4.
    data.finalFitRes = 3 + 2 * x + line
    fit_indices = [0, 1, 2, 4, 5, 6]
    legacy = data.finalFitRes - np.polyval(
        np.polyfit(x[fit_indices], data.finalFitRes[fit_indices], 1),
        np.linspace(data.velTab.min(), data.velTab.max(), 7),
    )
    data.fitChebyToFinalSpec(2)
    np.testing.assert_allclose(data.finalFitRes, legacy, atol=1e-10, rtol=1e-12)


def test_fit_ignores_nonfinite_samples_and_unions_overlaps():
    data = reduction()
    data.finalFitBoundChannels = [[0, 3], [3, 1], [4, 7]]
    spectrum = 1 + 2 * data.velTab[1]
    spectrum[0] = np.nan
    spectrum[3] += 5
    data.finalFitRes = spectrum
    data.fitChebyToFinalSpec(2)
    np.testing.assert_allclose(data.finalFitRes, [np.nan, 0, 0, 5, 0, 0, 0],
                               atol=1e-10, rtol=1e-12, equal_nan=True)


@pytest.mark.parametrize("coefficient", [0., -1., np.nan, np.inf, -np.inf])
def test_invalid_calibration_preserves_previous_application(coefficient):
    data = reduction()
    data.finalFitRes = np.arange(7.)
    data.calibrate(coefficient=2.)
    with pytest.raises(ValueError, match="finite and positive"):
        data.calibrate(coefficient=coefficient)
    assert data.applied_coefficients == {"LHC": 2., "RHC": None}
    np.testing.assert_array_equal(data.finalFitRes, 2 * np.arange(7.))


def compatible_pair():
    data = reduction()
    data.velTab[0] = data.velTab[1]
    data.freqTab = np.tile(np.linspace(200, 201, 7), (2, 1))
    data.obs.mjd = 60000.
    data.obs.scans = [SimpleNamespace(
        rest=[200., 200.], vlsr=[0., 0.], tsys=[None, None],
        sourcename="synthetic", isotime="2023-02-25T00:00:00",
        rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, AZ=1., EL=2.,
    )]
    data.bbcs_used = [None, None]
    return data


def test_independent_calibration_and_mixed_units():
    data = compatible_pair()
    x = np.arange(7.)
    data.finalFitRes = x
    data.calibrate(coefficient=1.)
    data.clearStack("LHC")
    data.setActualBBC(1)
    data.finalFitRes = x + 1
    with pytest.raises(ValueError, match="same calibration units"):
        data.clearStack("RHC")
    np.testing.assert_array_equal(data.finalFitRes, x + 1)
    assert data.bbcs_used == [2, None]
    data.calibrate(lhc=False)
    data.clearStack("RHC")
    assert data.applied_coefficients == {"LHC": 1., "RHC": 3.}
    i, v, lhc, rhc = data.getFinalPols()
    np.testing.assert_array_equal(lhc, x)
    np.testing.assert_array_equal(rhc, 3 * x + 3)
    np.testing.assert_array_equal(i, 2 * x + 1.5)
    np.testing.assert_array_equal(v, x + 1.5)


@pytest.mark.parametrize("coordinate,delta,matches", [
    ("velocity", 0., True),
    ("velocity", 1e-10, True),
    ("frequency", 1e-10, True),
    ("velocity", 1e-8, False),
    ("velocity", 30., False),
    ("frequency", 0.001, False),
    ("rest", 1., False),
])
def test_combine_on_distinct_grids_without_resampling(coordinate, delta, matches):
    data = compatible_pair()
    data.bbcs_used = [2, 1]
    lhc = np.arange(7.)
    rhc = np.arange(7.)[::-1].copy()
    data.finalLHC = lhc.copy()
    data.finalRHC = rhc.copy()
    if coordinate == "rest":
        data.obs.scans[0].rest[0] += delta
    elif coordinate == "frequency":
        data.freqTab[0] += delta
    else:
        data.velTab[0] += delta
    assert (data.final_grid_differences() is None) is matches
    i, v, actual_lhc, actual_rhc = data.getFinalPols()
    np.testing.assert_array_equal(i, (lhc + rhc) / 2)
    np.testing.assert_array_equal(v, (rhc - lhc) / 2)
    np.testing.assert_array_equal(actual_lhc, lhc)
    np.testing.assert_array_equal(actual_rhc, rhc)


def test_incompatible_dimensions_preserve_spectra_and_block_export(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = compatible_pair()
    data.actualBBC = 1
    data.bbcs_used = [2, None]
    data.finalLHC = np.arange(7.)
    data.velTab = [data.velTab[0, :-1], data.velTab[1]]
    data.freqTab = [data.freqTab[0, :-1], data.freqTab[1]]
    data.finalFitRes = np.arange(6.)
    with pytest.raises(ValueError, match="dimensions differ.*FITS"):
        data.clearStack("RHC")
    np.testing.assert_array_equal(data.finalLHC, np.arange(7.))
    np.testing.assert_array_equal(data.finalFitRes, np.arange(6.))
    data.finalRHC = data.finalFitRes.copy()
    data.bbcs_used = [2, 1]
    data.obs.scans[0].sourcename = "synthetic"
    data.obs.mjd = 50000.
    with pytest.raises(ValueError, match="dimensions differ"):
        data.saveReducedDataToFits()
    assert not list(tmp_path.glob("*.fits"))


def test_calibration_selects_bbc_band_and_polarization(tmp_path):
    lhc, rhc = tmp_path / "L", tmp_path / "R"
    lhc.write_text("0.25 2\n1.25 4\n")
    rhc.write_text("0.75 5\n2.25 8\n")
    data = reduction()
    data.obs.scans = [SimpleNamespace(rest=[6000., 22000.])]
    data.obs.mjd = 50000.5
    low = caltab("low", [lhc, rhc], [5., 8.])
    high = caltab("high", [rhc, lhc], [20., 25.])
    data.caltabs = [low, high]
    assert data.findCalCoefficients(lhc=False) == (high, 2.5)
    with pytest.raises(ValueError, match="LHC.*coverage"):
        data.findCalCoefficients(lhc=True)
    data.setActualBBC(1)
    assert data.findCalCoefficients(lhc=True) == (low, 2.5)
    assert data.prepare_table_calibration(lhc=True)[0] is low
    assert data.prepare_table_calibration(lhc=False)[0] is high
    assert low.coefficient(50000.25, True) == 2.
    assert low.coefficient(50001.25, True) == 4.
    for date in (50000.249, 50001.251, np.nan, np.inf):
        with pytest.raises(ValueError, match="coverage|finite"):
            low.coefficient(date, True)
    assert low.coefficient(50000.1, True, use_nearest=True) == 2.
    assert low.coefficient(50003., False, use_nearest=True) == 8.
    assert low.coefficient(50000.75, True, use_nearest=True) == 3.
    with pytest.raises(ValueError, match="finite"):
        low.coefficient(np.nan, True, use_nearest=True)
    data.caltabs.append(caltab("overlap", [lhc, rhc], [5.5, 7.]))
    with pytest.raises(ValueError, match="Multiple calibration tables"):
        data.findCalCoefficients()


@pytest.mark.parametrize("rows, error", [
    ("# empty", "Empty"),
    ("nan 1", "finite"),
    ("inf 1", "finite"),
    ("1 nan", "finite and positive"),
    ("1 inf", "finite and positive"),
    ("1 0", "finite and positive"),
    ("1 -1", "finite and positive"),
])
def test_invalid_calibration_tables(tmp_path, rows, error):
    path = tmp_path / "table"
    path.write_text(rows)
    with pytest.raises(ValueError, match=error):
        caltab("bad", [path, path], [5., 8.])


def test_one_epoch_table_only_covers_its_exact_date(tmp_path):
    path = tmp_path / "table"
    path.write_text("2.125 1")
    table = caltab("single", [path, path], [5., 8.])
    assert table.getMinEpoch() == table.getMaxEpoch() == 50002.125
    assert table.findCoeffs(50002.125) == (1., 1.)
    with pytest.raises(ValueError, match="coverage"):
        table.findCoeffs(50002.126)


def test_stack_mean_duplicates_and_rollback():
    data = reduction()
    data.fitChebyForScan = lambda bbc, order, scan: (None, None, np.full(7, 2. + 2 * scan))
    data.addToStack(0)
    data.addToStack(1)
    data.addToStack(0)
    assert data.scansInStack == [0, 1]
    np.testing.assert_array_equal(data.calculateSpectrumFromStack(), np.full(7, 3.))
    data.finalFitRes = np.arange(7.)
    data.calculateSNR()
    np.testing.assert_array_equal(data.finalFitRes, np.arange(7.))

    def fail(*args):
        raise ValueError("failed fit")

    data.fitChebyForScan = fail
    with pytest.raises(ValueError, match="failed fit"):
        data.addToStack(0)
    assert data.scans_proceed == ["ADDED", "ADDED"]
    np.testing.assert_array_equal(data.stack_mean(), np.full(7, 3.))
    data.deleteFromStack(1)
    with pytest.raises(ValueError, match="failed fit"):
        data.addToStack(1)
    assert data.scans_proceed == ["ADDED", "DISCARDED"]
    assert data.scansInStack == [0]
    data.clearStackedData()
    assert data.scans_proceed == ["NOT_PROCEEDED"] * 2
    with pytest.raises(ValueError, match="nonempty"):
        data.calculateSpectrumFromStack()
    assert not data.finalFitRes.size


def test_repeated_auto_selection_replaces_all_decisions():
    data = reduction()
    data.totalFluxTab = np.array([[0., 0.], [1., 3.]])
    data.fitChebyForScan = lambda bbc, order, scan: (None, None, np.full(7, 2. + 2 * scan))
    assert data.auto_select(4.)
    assert data.scansInStack == [0, 1]
    assert data.auto_select(3.)
    assert data.scansInStack == [0]
    assert data.scans_proceed == ["ADDED", "DISCARDED"]
    np.testing.assert_array_equal(data.calculateSpectrumFromStack(), np.full(7, 2.))
    assert not data.auto_select(1.)
    assert data.scansInStack == []
    assert data.scans_proceed == ["DISCARDED", "DISCARDED"]
    with pytest.raises(ValueError, match="nonempty"):
        data.calculateSpectrumFromStack()
    assert not data.finalFitRes.size


def test_scan_edit_requires_reacceptance_and_undo_invalidates():
    data = reduction()
    data.isOnOff = True
    data.fitOrder = 0
    data.fitBoundsChannels = [[7, 1]]
    scan = SimpleNamespace(pols=np.array([[0.] * 7, [0., 0., 7., 0., 0., 0., 0.]]))
    scan.backupPols = scan.pols.copy()
    scan.cancel_remove = lambda bbc: np.copyto(scan.pols[bbc - 1], scan.backupPols[bbc - 1])
    data.obs.mergedScans[0] = scan
    data.addToStack(0)
    expected_residual = np.array([0., 0., 7., 0., 0., 0., 0.]) - 7 / 5
    np.testing.assert_allclose(data.stack_mean(), expected_residual, atol=1e-14, rtol=1e-12)
    with pytest.raises(ValueError, match="outside"):
        data.remove_channels(2, 0, [[3, 3], [0, 1]])
    assert data.scansInStack == [0]
    np.testing.assert_array_equal(scan.pols, scan.backupPols)
    data.remove_channels(2, 0, [[3, 3]])
    assert data.scansInStack == []
    assert data.scans_proceed[0] == "NOT_PROCEEDED"
    data.addToStack(0)
    np.testing.assert_array_equal(data.stack_mean(), np.zeros(7))
    data.cancel_removal(2, 0)
    assert data.scansInStack == []
    data.addToStack(0)
    np.testing.assert_allclose(data.stack_mean(), expected_residual, atol=1e-14, rtol=1e-12)


@pytest.mark.parametrize("bounds", [[np.nan, 12.], [12., np.inf]])
def test_invalid_velocity_bounds(bounds):
    data = reduction()
    with pytest.raises(ValueError, match="finite pairs"):
        data.convertVelsToChannels(1, [bounds])


def test_interpolation_overlaps_and_edge_channels():
    data = reduction()
    data.finalFitRes = [90., 2., -10., -11., -12., 10., 99.]
    data.removeChansOnFinalSpectrum([[3, 2], [3, 4], [6, 6], [0, 0]])
    np.testing.assert_array_equal(data.finalFitRes, [2., 2., 4., 6., 8., 10., 10.])
    with pytest.raises(ValueError, match="outside"):
        data.removeChansOnFinalSpectrum([[2, 3], [-1, 1]])
    np.testing.assert_array_equal(data.finalFitRes, [2., 2., 4., 6., 8., 10., 10.])
    with pytest.raises(ValueError, match="outside the selection"):
        data.removeChansOnFinalSpectrum([[0, 6]])


@pytest.mark.parametrize("descending", [False, True])
def test_velocity_intervals_include_only_in_range_channel_centers(descending):
    data = reduction()
    if descending:
        data.velTab[1] = data.velTab[1, ::-1]
    expected = [[3, 5], [6, 6]] if descending else [[1, 3], [0, 0]]
    assert data.convertVelsToChannels(1, [[13.4, 10.1], [10., 10.]]) == expected
    assert data.convertVelsToChannels(1, [[10.1, 10.9], [0., 9.]]) == []
    expected = [[5, 6], [0, 1]] if descending else [[0, 1], [5, 6]]
    assert data.convertVelsToChannels(1, [[11., 0.], [15., 20.]]) == expected


def test_frequency_switch_keeps_legacy_fold_sign_and_scale():
    data = reduction()
    data.isOnOff = False
    data.fitBoundsChannels = [[1, 2], [13, 14]]
    channels = np.arange(1., 15.)
    baseline = 3. + .5 * channels
    spectrum = baseline.copy()
    spectrum[3] += 8.
    spectrum[10] += 2.
    data.obs.mergedScans[0] = SimpleNamespace(pols=np.array([baseline, spectrum]))
    x, fitted, folded = data.fitChebyForScan(2, 1, 0)
    expected = np.zeros(7)
    expected[3] = 3.
    np.testing.assert_array_equal(x, channels)
    np.testing.assert_allclose(fitted, baseline, atol=1e-12, rtol=1e-12)
    np.testing.assert_allclose(folded, expected, atol=1e-12, rtol=1e-12)


def test_failed_auto_selection_leaves_previous_membership():
    data = reduction()
    data.totalFluxTab = np.array([[0., 0.], [1., 3.]])

    def fit(bbc, order, scan):
        if scan == 1:
            raise ValueError("failed fit")
        return None, None, np.ones(7)

    data.fitChebyForScan = fit
    assert data.auto_select(2.)
    with pytest.raises(ValueError, match="failed fit"):
        data.auto_select(4.)
    assert data.scansInStack == [0]
    assert data.scans_proceed == ["ADDED", "DISCARDED"]
    np.testing.assert_array_equal(data.stack_mean(), np.ones(7))


def test_calibration_sorts_epoch_coefficient_pairs(tmp_path):
    lhc, rhc = tmp_path / "L", tmp_path / "R"
    lhc.write_text("3.25 9\n1.25 3\n2.25 7\n")
    rhc.write_text("4.5 8\n2.5 2\n")
    table = caltab("unordered", [lhc, rhc], [5., 8.])
    np.testing.assert_array_equal(table.lhcMJDTab, [50001.25, 50002.25, 50003.25])
    np.testing.assert_array_equal(table.lhcCoeffsTab, [3., 7., 9.])
    assert table.coefficient(50001.75, True) == 5.
    assert table.coefficient(50003.5, False) == 5.
    assert table.coefficient(50000., False, use_nearest=True) == 2.


def test_calibration_keeps_last_row_for_each_duplicate_epoch(tmp_path):
    lhc, rhc = tmp_path / "L", tmp_path / "R"
    lhc.write_text("3 8\n1 2\n3 10\n1 4\n")
    rhc.write_text("1 5\n3 7\n1 6\n")
    table = caltab("duplicates", [lhc, rhc], [5., 8.])
    np.testing.assert_array_equal(table.lhcMJDTab, [50001., 50003.])
    np.testing.assert_array_equal(table.rhcMJDTab, [50001., 50003.])
    assert table.findCoeffs(50001.) == (4., 6.)
    assert table.findCoeffs(50002.) == (7., 6.5)
    assert table.findCoeffs(50003.) == (10., 7.)


def test_session_selects_one_converter_per_polarization():
    data = reduction()
    data.fitChebyForScan = lambda *_: (None, None, np.ones(7))
    data.addToStack(0)

    data.select_bbc("RHC", 1)
    assert data.actualBBC == 2
    assert data.scansInStack == [0]
    with pytest.raises(ValueError, match="outside the observation"):
        data.select_bbc("LHC", 3)
    assert data.scansInStack == [0]
    assert data.selection.bbcs == (2, 1)

    data.select_polarization("RHC")
    assert data.actualBBC == 1
    assert data.scansInStack == []
    data.select_polarization("LHC")
    assert data.actualBBC == 2


def test_failed_fits_export_retains_editable_rhc(monkeypatch):
    data = compatible_pair()
    data.finalLHC = np.ones(7)
    data.finalRHC = []
    data.bbcs_used = [1, None]
    data.scansInStack = [0]
    data._working_pol = "RHC"
    edited = np.arange(7.)
    data.finalFitRes = edited

    from ncu_salsa_rt4 import reduced_fits

    def fail(*args, **kwargs):
        assert kwargs["profile"] is reduced_fits.FitsSerializationProfile.SSDDR_SUPPLIED
        raise OSError("disk full")

    monkeypatch.setattr(reduced_fits, "write_reduced_fits", fail)
    with pytest.raises(OSError, match="disk full"):
        data.clearStack("RHC", export=True)
    np.testing.assert_array_equal(data.finalFitRes, edited)
    assert data.scansInStack == [0]
    assert data.bbcs_used == [1, None]
    assert data.finalRHC == []


def test_failed_json_write_preserves_existing_file(tmp_path):
    from simpleSingleDishDataReductor.data.exports import write_json

    destination = tmp_path / "existing.json"
    destination.write_text("[1]\n")
    with pytest.raises(TypeError, match="not JSON serializable"):
        write_json(str(destination), [2, object()])
    assert destination.read_text() == "[1]\n"
    assert list(tmp_path.iterdir()) == [destination]


def test_numerical_core_and_cli_help_import_without_qt():
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    result = subprocess.run(
        [sys.executable, "-c", """
import sys
import socket
sys.modules['PyQt6'] = None
sys.modules['pyqtgraph'] = None
sys.modules['ncu_salsa_rt4'] = None

def offline(*args, **kwargs):
    raise AssertionError('Network access attempted')
socket.getaddrinfo = offline
socket.socket.connect = offline

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.__main__ import main
main()
""", "--help"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert "--nocal" in result.stdout
    assert "--onoff" in result.stdout


def test_observation_adapter_rejects_bad_pair_shape():
    from simpleSingleDishDataReductor.data.observation import validate_observation

    scan = SimpleNamespace(NNch=8, rest=[6668.] * 4, bw=[8.] * 4, vlsr=[0.] * 4)
    pair = SimpleNamespace(pols=np.zeros((4, 8)))
    observation = SimpleNamespace(scans=[scan, scan], mergedScans=[pair])
    validate_observation(observation, 4, on_off=False)
    pair.pols = np.zeros((4, 7))
    with pytest.raises(ValueError, match="Merged scan 1"):
        validate_observation(observation, 4, on_off=False)


@pytest.mark.parametrize(("mjd", "method", "epochs", "factor"), [
    (50001.25, "EXACT", (50001.25, 50001.25), 2.),
    (50002.25, "INTERP", (50001.25, 50003.25), 3.),
    (50000., "ENDPOINT", (50001.25, 50001.25), 2.),
    (50004., "ENDPOINT", (50003.25, 50003.25), 4.),
])
def test_applied_calibration_fits_round_trip(tmp_path, monkeypatch, mjd, method, epochs, factor):
    from astropy.io import fits

    monkeypatch.chdir(tmp_path)
    data = reduction()
    data.isOnOff = True
    data.obs.scans = [SimpleNamespace(
        rest=[6100., 6200.], vlsr=[0., 0.], bw=[4., 4.], NNch=7,
        sourcename="synthetic", isotime="2020-01-01T00:00:00",
        rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, AZ=1., EL=2.,
        tsys=[1000., 2000.],
    )]
    data.obs.mjd = mjd
    install_legacy_grids(data)
    base = np.arange(7.)
    data.finalFitRes = base
    first = caltab.from_text("first", (5, 8), [
        {"text": "1.25 2\n3.25 4", "name": "left", "url": None, "sha256": "a" * 64},
        {"text": "1 8", "name": "right", "url": None, "sha256": "b" * 64},
    ], "first-generation")
    second = caltab.from_text("second", (5, 8), [
        {"text": "1 10", "name": "left", "url": None, "sha256": "c" * 64},
        {"text": "1 12", "name": "right", "url": None, "sha256": "d" * 64},
    ], "second-generation")
    data.replace_calibration_tables((first,))
    data.prepare_table_calibration(use_nearest=True)
    data.calibrate()
    data.clearStack("LHC")
    data.replace_calibration_tables((second,))
    assert data.applied_coefficients["LHC"] == factor
    data.select_polarization("RHC")
    data.select_bbc("RHC", 1)
    data.finalFitRes = base
    data.calibrate(False, 1.)
    assert data.applied_provenance["RHC"].method == "MANUAL"
    data.uncalibrate(False)
    assert data.applied_provenance["RHC"] is None
    data.prepare_table_calibration(False, use_nearest=True)
    data.calibrate(False)
    data.clearStack("RHC", export=True)

    def verify(expected_rhc, generation):
        with fits.open(next(tmp_path.glob("*.fits"))) as hdus:
            hdus.verify("exception")
            header = hdus[1].header
            assert header["CALMETH1"] == method
            assert header["CALMJD1A"] == epochs[0]
            assert header["CALMJD1B"] == epochs[1]
            assert header["CALOBS1"] == mjd
            assert header["CALTAB1"] == "first/left"
            assert header["CALSHA1"] == "a" * 64
            assert header["CALGEN1"] == "first-generation"
            assert header["CALGEN2"] == generation
            assert header["CALCOEF1"] == factor
            assert header["CALCOEF2"] == expected_rhc
            assert header["CALSHA2"] == "d" * 64
            assert header["GRIDMATCH"] is False
            assert (header["BBC1"], header["BBC2"]) == (2, 1)
            assert header["TUNIT1"] == header["TUNIT2"] == "Jy"
            np.testing.assert_array_equal(hdus[1].data["Pol 1"], (base * factor)[::-1])
            np.testing.assert_array_equal(hdus[1].data["Pol 2"], (base * expected_rhc)[::-1])

    verify(12., "second-generation")
    # Working on a replacement spectrum cannot change the completed output's provenance.
    data.finalFitRes = base
    data.calibrate(False, 9.)
    data.saveReducedDataToFits()
    verify(12., "second-generation")


@pytest.mark.parametrize("ranges, offset, inclusive", [
    ([(1, 1), (3, 4), (7, 7)], 1, True),
    ([(0, 0), (2, 3), (6, 6)], 0, True),
    ([(0, 1), (2, 4), (6, 7)], 0, False),
])
def test_exact_channel_selection(ranges, offset, inclusive):
    mask = channel_mask(7, ranges, offset=offset, inclusive=inclusive)
    np.testing.assert_array_equal(np.flatnonzero(mask), [0, 2, 3, 6])


def test_scan_baseline_and_rfi_singletons_on_selected_slot():
    data = reduction()
    data.isOnOff = True
    baseline = 3. + .5 * np.arange(1., 8.)
    spectrum = baseline + [0., 0., 9., 7., 0., 0., 0.]
    pair = SimpleNamespace(pols=np.array([np.zeros(7), spectrum]))
    data.obs.mergedScans[0] = pair
    with pytest.raises(ValueError, match="outside the selection"):
        data.remove_channels(2, 0, [(1, 7)])
    np.testing.assert_array_equal(pair.pols[1], spectrum)
    # The flagged run touches the first edge, and another touches the last.
    data.remove_channels(2, 0, [(1, 1), (3, 3), (7, 7)])
    np.testing.assert_array_equal(pair.pols[0], np.zeros(7))
    expected = baseline + [.5, 0., 3.5, 7., 0., 0., -.5]
    np.testing.assert_array_equal(data.scan_samples(2, 0), expected)
    np.testing.assert_array_equal(pair.pols[1], spectrum)
    with pytest.raises(HistoricalBaselineSupportError, match="after edge exclusion"):
        fit_scan_residual(spectrum, [(1, 1), (7, 7)], 1, on_off=True)
    with pytest.raises(BaselineSupportError, match="after edge exclusion"):
        data.fitChebyForScan(2, 1, 0, [(1, 1), (7, 7)])
    _, fitted, residual = fit_scan_residual(spectrum, [(2, 2), (6, 6)], 1, on_off=True)
    np.testing.assert_allclose(fitted, baseline, atol=1e-12, rtol=0)
    np.testing.assert_allclose(residual, [0., 0., 9., 7., 0., 0., 0.], atol=1e-12, rtol=0)
    data.cancel_removal(2, 0)
    _, actual_baseline, actual_residual = data.fitChebyForScan(2, 1, 0, [(2, 2), (6, 6)])
    np.testing.assert_array_equal(actual_baseline, fitted)
    np.testing.assert_array_equal(actual_residual, residual)


@pytest.mark.parametrize("fraction", [-.01, .5, np.nan, np.inf])
def test_invalid_edge_fraction_preserves_session_setting(fraction):
    data = reduction()
    with pytest.raises(ValueError, match="baseline edge fraction"):
        data.set_edge_fraction(fraction)
    assert data.edge_fraction == .01


@pytest.mark.parametrize("size,fraction,edge,folded_edge", [(16, 0., 1, 1), (250, .01, 2, 1), (512, .025, 12, 6), (100, .29, 29, 14)])
@pytest.mark.parametrize("on_off", [True, False])
@pytest.mark.parametrize("automatic", [True, False])
def test_edge_artifacts_do_not_influence_scan_or_final_baseline(size, fraction, edge, folded_edge, on_off, automatic):
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal

    data = reduction()
    data.isOnOff = on_off
    data.set_edge_fraction(fraction)
    data.fitBoundsChannels = [[1, size]]
    scan_axis = np.arange(size, dtype=float)
    scan_baseline = 4 + scan_axis / size
    artifacts = np.zeros(size)
    artifacts[:edge] = 100_000.
    artifacts[-edge:] = -80_000.
    raw = scan_baseline + artifacts
    data.obs.mergedScans = [SimpleNamespace(pols=[raw.copy(), raw.copy()])]
    data.tsysTab = np.full((2, 2), 20.)
    data.clearStackedData()
    length = size if on_off else size // 2
    axis = np.linspace(-7, 7, length)
    data.velTab = np.stack((axis, axis))

    def model(expected_length):
        def predict(batch):
            assert batch.shape == (1, expected_length)
            return np.broadcast_to([1., 0., 0., 0.], (*batch.shape, 4))
        return SimpleNamespace(identity="synthetic", predict=predict)

    provider = DecisionProvider(DecisionConfig(scan_order=1, final_order=1, edge_fraction=fraction),
                                scan_model=model(size), final_model=model(length))
    if automatic:
        proposal, = provider.propose_scans(data)
        assert proposal.labels == (0,) * size
        data.apply_scan_proposal(0, proposal)
    else:
        data.addToStack(0)
    expected = artifacts if on_off else (artifacts[:length] - artifacts[length:]) / 2
    np.testing.assert_allclose(data.stack_mean(), expected, rtol=0, atol=1e-10)

    final_edge = edge if on_off else folded_edge
    final_artifacts = np.zeros(length)
    final_artifacts[:final_edge] = 30_000.
    final_artifacts[-final_edge:] = -50_000.
    data.stack = [5 - 2 * axis + final_artifacts]
    bounds = ((0, length),)
    if automatic:
        proposal = (FinalProposal(BaselineSettings(1, bounds, fraction), labels=(0,) * length)
                    if on_off else provider.propose_final(data))
        data.apply_final_proposal(proposal)
        assert data.final_proposal.labels == (0,) * length
    else:
        data.calculateSpectrumFromStack()
        data.fitChebyToFinalSpec(2, bounds)
    trace = data.final_fit_trace
    np.testing.assert_array_equal(np.flatnonzero(trace.mask), np.arange(final_edge, length - final_edge))
    np.testing.assert_allclose(trace.polynomial, 5 - 2 * axis, rtol=0, atol=1e-10)
    np.testing.assert_allclose(data.finalFitRes, final_artifacts, rtol=0, atol=1e-10)


def test_offset_grids_can_give_nonzero_stokes_v_for_one_physical_line():
    data = compatible_pair()
    data.bbcs_used = [1, 2]
    data.velTab[1] += 1
    data.finalLHC = np.zeros(7)
    data.finalRHC = np.zeros(7)
    data.finalLHC[3] = data.finalRHC[2] = 4.
    assert data.velTab[0, 3] == data.velTab[1, 2]
    assert data.final_grid_differences()[0] == 1
    intensity, circular, _, _ = data.getFinalPols()
    np.testing.assert_array_equal(intensity, [0, 0, 2, 2, 0, 0, 0])
    np.testing.assert_array_equal(circular, [0, 0, 2, -2, 0, 0, 0])


@pytest.mark.parametrize("rest, label", [
    (6030.747, "exOH 6031"),
    (6035.092, "exOH 6035"),
    (6668.518, "CH3OH 6668"),
    (22235.080, "H2O 22235"),
    (6034., "UNKNOWN"),
    (6100., "UNKNOWN"),
    (7000., "UNKNOWN"),
    (42., "UNKNOWN"),
])
def test_fits_observation_metadata(rest, label, tmp_path):
    from astropy.io import fits

    first = SimpleNamespace(
        rest=[rest, 100.], vlsr=[0., 0.], bbcnr=[17, 81],
        sourcename="synthetic", isotime="2020-01-01T00:00:00",
        rah=1, ram=2, ras=3, decd=4, decm=5, decs=6, AZ=1., EL=2.,
        tsys=[12000., np.nan], baryvel=np.inf,
    )
    data = compatible_pair()
    data.obs.scans = [first, SimpleNamespace(tsys=[19000., 20000.])]
    data.bbcs_used = [1, 2]
    data.finalLHC = data.finalRHC = np.ones(7)
    output = data.saveReducedDataToFits(destination=tmp_path / "metadata.fits")
    with fits.open(output) as hdus:
        assert hdus[0].header["SOFTWARE"] == "simpleSingleDishDataReductor"
        header = hdus[1].header
    assert header["MOLECULE"] == label
    assert header["TSYS1"] == 12.
    assert "TSYS2" not in header
    assert "first raw scan" in header.comments["TSYS1"]
    assert header["INSTRUME"] == "MYLOVE"
    assert header["OBSERVER"] is None
    for key in ("DOPP_VSU", "DOPP_VOB"):
        assert header[key] is None
    assert type(header["DOPP_VTO"]) is float
    assert header["DOPP_VTO"] == 0.


def test_supplied_metadata_and_callback_failures_leave_destination_for_retry(tmp_path):
    from astropy.io import fits
    from ncu_salsa_rt4 import reduced_fits
    from unittest.mock import patch

    data = compatible_pair()
    data.bbcs_used = [2, 1]
    data.finalLHC = np.array([-0., 1., 2., 3., 4., 5., 6.])
    data.finalRHC = np.arange(7.)
    destination = tmp_path / "existing.fits"
    destination.write_bytes(b"previous")
    first = data.obs.scans[0]
    first.AZ = np.nan
    with patch.object(reduced_fits, "write_reduced_fits", wraps=reduced_fits.write_reduced_fits) as writer:
        with pytest.raises(ValueError, match="azimuth"):
            data.saveReducedDataToFits(destination=destination)
        writer.assert_not_called()
    first.AZ = 1.

    def fail():
        raise RuntimeError("before replacement")

    with pytest.raises(RuntimeError, match="before replacement"):
        data.saveReducedDataToFits(destination=destination, before_publish=fail)
    with pytest.raises(FileExistsError):
        data.saveReducedDataToFits(destination=destination, overwrite=False)
    assert destination.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [destination]

    data.saveReducedDataToFits(destination=destination, overwrite=True)
    with fits.open(destination) as hdus:
        assert hdus[1].header["NAXIS2"] == 7
        assert np.signbit(hdus[1].data["Pol 1"][-1])


def test_float32_fits_overflow_preserves_product_and_working_spectrum(tmp_path):
    data = compatible_pair()
    data.finalLHC = np.zeros(7)
    data.finalRHC = np.zeros(7)
    data.bbcs_used = [2, 1]
    data.finalFitRes = np.full(7, 1e40)
    path = tmp_path / "existing.fits"
    path.write_bytes(b"previous FITS product")
    with pytest.raises(ValueError, match="FITS column range"):
        data.clearStack("RHC", export=True, destination=path)
    assert path.read_bytes() == b"previous FITS product"
    np.testing.assert_array_equal(data.finalFitRes, np.full(7, 1e40))
    np.testing.assert_array_equal(data.finalRHC, np.zeros(7))


def test_rank_deficient_final_fit_preserves_calibrated_draft():
    data = reduction()
    data.velTab[1] = 100. + np.arange(7.) * 1e-8
    data.fitOrder = 2
    raw = np.arange(7.)
    data.finalFitRes = raw
    data.calibrate(coefficient=2.)
    with pytest.raises(ValueError, match="rank deficient"):
        data.fitChebyToFinalSpec(2, [(0, 7)])
    np.testing.assert_array_equal(data.finalFitRes, 2 * raw)
    assert data.applied_coefficients == dict(LHC=2., RHC=None)
    np.testing.assert_array_equal(data.uncalibrate(), raw)


def test_missing_factor_then_unity_and_undo_preserve_saved_other_polarization():
    data = compatible_pair()
    raw = np.arange(7.)
    data.finalFitRes = raw
    data.calibrate(coefficient=2.)
    data.clearStack("LHC")
    data.select_polarization("RHC")
    data.finalFitRes = raw + 5.
    data.calCoeffRHC = None
    with pytest.raises(ValueError, match="finite and positive"):
        data.calibrate(lhc=False)
    assert data.applied_coefficients == dict(LHC=2., RHC=None)
    with pytest.raises(ValueError, match="nonempty stack"):
        data.calculateSpectrumFromStack("RHC")
    np.testing.assert_array_equal(data.finalFitRes, raw + 5.)
    for _ in range(2):
        np.testing.assert_array_equal(data.calibrate(lhc=False, coefficient=1.), raw + 5.)
        assert data.applied_coefficients["RHC"] == 1.
    np.testing.assert_array_equal(data.uncalibrate(lhc=False), raw + 5.)
    assert data.applied_coefficients == dict(LHC=2., RHC=None)
    assert data.saved_calibration["LHC"][0] == 2.
    np.testing.assert_array_equal(data.finalLHC, 2 * raw)
