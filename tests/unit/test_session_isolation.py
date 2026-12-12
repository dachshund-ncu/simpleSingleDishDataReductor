import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import combinations
import json
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
import weakref

import numpy as np
import pytest
from astropy.io import fits

from simpleSingleDishDataReductor.data import exports
from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache
from simpleSingleDishDataReductor.data.dataClass import dataContainter


class SyntheticPair:
    def __init__(self, pols, mjd):
        self.pols = pols
        self.backupPols = pols.copy()
        self.mjd = mjd

    def cancel_remove(self, bbc):
        self.pols[bbc - 1] = self.backupPols[bbc - 1]


@pytest.fixture
def synthetic_sessions(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def load(filename, onoff):
        channels = np.arange(32.)
        mjd = 50002. if filename == "alpha" else 50003.
        pairs = [
            SyntheticPair(np.array([
                channels / 8 + (pair + bbc + 1) * np.sin(channels / (3 + bbc) + mjd)
                for bbc in range(4)
            ]), mjd)
            for pair in range(3)
        ]
        scans = [SimpleNamespace(
            sourcename=filename, mjd=mjd + scan / 1440, NNch=len(channels),
            rest=np.arange(6600., 6604.), bw=np.full(4, 4.), vlsr=np.arange(4.),
            tsys=np.full(4, 1000.), AZ=45., EL=60., isotime="1995-10-12T00:00:00",
            rah=1, ram=2, ras=3, decd=4, decm=5, decs=6,
        ) for scan in range(6)]
        return SimpleNamespace(scans=scans, mergedScans=pairs, mjd=mjd, isOnOff=onoff)

    monkeypatch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", load)

    def construct(name, onoff=False, bbcs=(3, 2), cache=None):
        reducer = dataContainter(None, name, onoff, load_calibration=cache is not None,
                                 bbcs=bbcs, calibration_cache=cache)
        reducer.setFitOrder(2)
        reducer.fitBoundsChannels = [[1, 8], [25, 32]]
        reducer.finalFitBoundChannels = [[0, 5], [10, len(reducer.velTab[0])]]
        return reducer

    return construct


def prepare(reducer, pol):
    reducer.select_polarization(pol)
    bbc = reducer.actualBBC
    reducer.addToStack(0)
    original = reducer.scan_samples(bbc, 0).copy()
    reducer.remove_channels(bbc, 0, [[10, 13]])
    assert 0 not in reducer.scansInStack
    assert not np.array_equal(reducer.scan_samples(bbc, 0), original)
    reducer.cancel_removal(bbc, 0)
    np.testing.assert_array_equal(reducer.scan_samples(bbc, 0), original)
    reducer.addToStack(0)
    reducer.addToStack(1)
    reducer.discardFromStack(2)
    reducer.calculateSpectrumFromStack(pol)


def snapshot(reducer):
    discrete = (
        reducer.selection, reducer.isOnOff, reducer.obs.mjd, reducer.obs.scans[0].sourcename,
        reducer.scansInStack, reducer.scans_proceed, reducer.fitOrder, reducer.fitBoundsChannels,
        reducer.finalFitBoundChannels, reducer.bbcs_used, reducer.available_calibration,
        reducer.applied_coefficients, reducer.applied_provenance, reducer.saved_calibration,
        reducer.convertVelsToChannels(reducer.actualBBC - 1, [(-15., 15.)]),
    )
    arrays = [
        reducer.freqTab, reducer.velTab, reducer.zTab, reducer.tsysTab, reducer.timeTab,
        reducer.totalFluxTab, *reducer.stack, reducer.meanStack, reducer._final_unscaled,
        reducer.finalFitRes, reducer.finalLHC, reducer.finalRHC,
    ]
    for index, pair in enumerate(reducer.obs.mergedScans):
        arrays.append(pair.pols)
        arrays.extend(reducer.scan_samples(bbc, index) for bbc in range(1, 5))
    return copy.deepcopy(discrete), [np.array(array, copy=True) for array in arrays]


def assert_state(actual, expected):
    assert actual[0] == expected[0]
    assert len(actual[1]) == len(expected[1])
    for array, reference in zip(actual[1], expected[1]):
        np.testing.assert_allclose(array, reference, atol=1e-12, rtol=1e-10)


def test_interleaved_sessions_and_failures(synthetic_sessions):
    first = synthetic_sessions("alpha")
    second = synthetic_sessions("alpha", bbcs=(1, 4))
    third = synthetic_sessions("beta", onoff=True, bbcs=(4, 1))
    first.select_bbc("LHC", 2)
    prepare(first, "RHC")
    prepare(second, "LHC")
    prepare(third, "LHC")
    first.calibrate(False, 2.)
    second.calibrate(True, 3.)
    third.calibrate(True, 4.)
    preserved = snapshot(second)
    untouched = snapshot(third)

    first.setFitOrder(1)
    first.fitBoundsChannels[0][1] = 5
    first.finalFitBoundChannels[0][1] = 4
    first.fitChebyToFinalSpec(first.actualBBC)
    first.removeChansOnFinalSpectrum([[6, 8]])
    first.uncalibrate(False)
    first.cancelChangesFinal()
    np.testing.assert_array_equal(first.finalFitRes, first.meanStack)
    with pytest.raises(ValueError, match="distinct"):
        first.fitChebyToFinalSpec(first.actualBBC, [[0, 1]])
    with pytest.raises(ValueError, match="positive"):
        first.calibrate(False, -2.)
    first.clearStackedData()
    with pytest.raises(ValueError, match="nonempty"):
        first.calculateSpectrumFromStack()
    assert_state(snapshot(second), preserved)
    assert_state(snapshot(third), untouched)

    released = weakref.ref(first)
    del first
    replacement = synthetic_sessions("alpha")
    assert released() is None
    assert replacement.scansInStack == []
    for pol, factor in (("LHC", 4.), ("RHC", 5.)):
        prepare(third, pol)
        third.calibrate(pol == "LHC", factor)
        third.clearStack(pol)
    with fits.open(save_fits(third)) as hdus:
        header = hdus[1].header
        assert (header["OBJECT"], header["BBC1"], header["BBC2"]) == ("beta", 4, 1)
        assert (header["CALCOEF1"], header["CALCOEF2"]) == (4., 5.)
    assert_state(snapshot(second), preserved)
    second.clearStack("LHC")
    assert second.bbcs_used == [1, None]


def test_mutable_array_isolation(synthetic_sessions):
    sessions = [synthetic_sessions("alpha") for _ in range(3)]
    groups = []
    for reducer in sessions:
        prepare(reducer, "LHC")
        reducer.calibrate(True, 2.)
        reducer.clearStack("LHC")
        prepare(reducer, "RHC")
        scaled = reducer.calibrate(False, 3.)
        pair = reducer.obs.mergedScans[0]
        assert pair.backupPols is pair.pols
        groups.append([pair.pols, reducer.stack[0], reducer.meanStack,
                       reducer._final_unscaled, scaled, reducer.finalLHC])
    for left, right in combinations(groups, 2):
        for a in left:
            for b in right:
                assert not np.shares_memory(a, b)
    for group in groups:
        for a, b in combinations(group, 2):
            assert not np.shares_memory(a, b)
    preserved = [snapshot(reducer) for reducer in sessions[1:]]
    scaled_reference = [group[-2].copy() for group in groups[1:]]
    for array in (*groups[0][:2], *groups[0][-2:]):
        with pytest.raises(ValueError, match="read-only"):
            array.flat[0] += 1000
    for array in groups[0][2:-2]:
        array.flat[0] += 1000
    for reducer, expected, group, scaled in zip(sessions[1:], preserved, groups[1:], scaled_reference):
        assert_state(snapshot(reducer), expected)
        np.testing.assert_array_equal(group[-2], scaled)


def test_sessions_borrowing_same_raw_storage_keep_independent_edits(synthetic_sessions, monkeypatch):
    first = synthetic_sessions("alpha", onoff=True)
    monkeypatch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", lambda *_: first.obs)
    second = synthetic_sessions("alpha", onoff=True)
    first_bbc, pair = first.actualBBC, 0
    clean = second.scan_samples(first_bbc, pair).copy()
    assert np.shares_memory(first.scan_samples(first_bbc, pair), second.scan_samples(first_bbc, pair))
    first.addToStack(pair)
    second.addToStack(pair)
    second_contribution = second.stack[0].copy()
    first.remove_channels(first_bbc, pair, [(10, 13)])
    assert not np.array_equal(first.scan_samples(first_bbc, pair), clean)
    assert first.scansInStack == [] and second.scansInStack == [pair]
    np.testing.assert_array_equal(second.scan_samples(first_bbc, pair), clean)
    np.testing.assert_array_equal(second.stack[0], second_contribution)
    first.cancel_removal(first_bbc, pair)
    np.testing.assert_array_equal(first.scan_samples(first_bbc, pair), clean)


def save_fits(reducer):
    reducer.saveReducedDataToFits()
    return Path(exports.fits_filename(reducer.obs))


def _reduce(construct, spec, factor, checkpoint=lambda: None):
    checkpoint()
    reducer = construct(*spec)
    stages = []
    for pol in ("LHC", "RHC"):
        checkpoint()
        prepare(reducer, pol)
        reducer.fitChebyToFinalSpec(reducer.actualBBC)
        fitted = reducer.finalFitRes
        reducer.removeChansOnFinalSpectrum([[6, 8]])
        reducer.calibrate(pol == "LHC", factor)
        reducer.uncalibrate(pol == "LHC")
        reducer.cancelChangesFinal()
        reducer.fitChebyToFinalSpec(reducer.actualBBC)
        reducer.calibrate(pol == "LHC", factor)
        stages.append((fitted, snapshot(reducer)))
        checkpoint()
        spectrum_json = reducer.export_final_spectrum()
        expected_json = {f"BBC_{reducer.actualBBC}": reducer.finalFitRes.tolist()}
        assert json.loads(Path(spectrum_json).read_text()) == expected_json
        reducer.clearStack(pol)
    filename = save_fits(reducer)
    merged = json.loads(Path(reducer.export_scans()).read_text())
    for item, pair in zip(merged, reducer.obs.mergedScans, strict=True):
        assert item == {f"BBC_{i}": array.tolist() for i, array in enumerate(pair.pols, 1)}
    with fits.open(filename) as hdus:
        hdus.verify("exception")
        products = (hdus[1].header.copy(), [hdus[1].data[name].copy() for name in hdus[1].columns.names])
    return stages, snapshot(reducer), products, (reducer.finalLHC, reducer.finalRHC)


@pytest.mark.parametrize("repeat", range(3))
def test_threaded_reductions_match_sequential(synthetic_sessions, repeat, tmp_path, monkeypatch):
    arguments = [
        (("alpha", False, (3, 2)), 2. + repeat),
        (("beta", True, (4, 1)), 4. + repeat),
        (("gamma", False, (2, 3)), 6. + repeat),
    ]
    oracle = tmp_path / "sequential"
    oracle.mkdir()
    with monkeypatch.context() as patch:
        patch.chdir(oracle)
        sequential = [_reduce(synthetic_sessions, *args) for args in arguments]
    barrier = Barrier(len(arguments), timeout=10)
    with ThreadPoolExecutor(max_workers=len(arguments)) as pool:
        futures = [pool.submit(_reduce, synthetic_sessions, *args, barrier.wait) for args in arguments]
        threaded = [future.result(timeout=30) for future in futures]

    for reference, actual in zip(sequential, threaded):
        stages, completed, (header, spectra), finals = actual
        for (fit, state), (expected_fit, expected_state) in zip(stages, reference[0]):
            assert_state(state, expected_state)
            np.testing.assert_allclose(fit, expected_fit, atol=1e-12, rtol=1e-10)
            assert state[0][4:6] == ([0, 1], ["ADDED", "ADDED", "DISCARDED"])
        assert_state(completed, reference[1])
        assert header == reference[2][0]
        np.testing.assert_allclose(spectra, reference[2][1], atol=1e-12, rtol=6e-8)
        np.testing.assert_allclose(spectra, [spectrum[::-1] for spectrum in finals],
                                   atol=1e-12, rtol=6e-8)


@pytest.mark.parametrize("failure_stage", ["serialization", "publication"])
def test_failed_export_and_shared_destination(synthetic_sessions, tmp_path, monkeypatch, failure_stage):
    from ncu_salsa_rt4 import reduced_fits

    first = synthetic_sessions("alpha")
    second = synthetic_sessions("beta")
    _reduce(lambda: first, (), 2.)
    _reduce(lambda: second, (), 3.)
    preserved = snapshot(first)
    first_path = save_fits(first)
    original = first_path.read_bytes()
    write = reduced_fits.write_reduced_fits
    replace = exports.os.replace
    barrier = Barrier(2, timeout=10)

    def fail_one(product, path, **kwargs):
        barrier.wait()
        if path.name == first_path.name:
            path.write_bytes(b"partial FITS product")
            raise OSError("injected serialization failure")
        return write(product, path, **kwargs)

    def fail_replacement(source, destination):
        barrier.wait()
        if destination.name == first_path.name:
            raise OSError("injected publication failure")
        return replace(source, destination)

    with monkeypatch.context() as patch:
        if failure_stage == "serialization":
            patch.setattr(reduced_fits, "write_reduced_fits", fail_one)
        else:
            patch.setattr(exports.os, "replace", fail_replacement)
        with ThreadPoolExecutor(max_workers=2) as pool:
            failed = pool.submit(first.saveReducedDataToFits)
            succeeded = pool.submit(save_fits, second)
            with pytest.raises(OSError, match="injected"):
                failed.result(timeout=20)
            with fits.open(succeeded.result(timeout=20)) as hdus:
                assert hdus[1].header["OBJECT"] == "beta"
    assert first_path.read_bytes() == original
    assert_state(snapshot(first), preserved)

    # Control publication order while both independently staged payloads exist.
    barrier = Barrier(2, timeout=10)
    published = Event()

    def publish_json(label):
        def stage(path):
            path.write_text(json.dumps({"session": label}))
            barrier.wait()
            if label == "beta":
                assert published.wait(10)
        exports.publish("shared.json", stage)
        if label == "alpha":
            published.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(publish_json, label) for label in ("alpha", "beta")]
        for future in futures:
            future.result(timeout=20)
    assert json.loads(Path("shared.json").read_text()) == {"session": "beta"}
    assert not any(path.is_dir() for path in tmp_path.iterdir())


def test_calibration_snapshots_across_active_sessions(synthetic_sessions, tmp_path):
    sources = tmp_path / "sources.ini"
    sources.write_text("[test]\nminFreq=6\nmaxFreq=7\n"
                       "lhcCaltab=https://example.test/left\nrhcCaltab=https://example.test/right\n")
    factor = 2.
    broken = False
    downloading = Event()
    finish_download = Event()

    @contextmanager
    def get(url, **kwargs):
        if factor == 8. and url.endswith("/right"):
            downloading.set()
            assert finish_download.wait(10)
        value = factor if url.endswith("/left") else factor + 1
        content = b"" if broken and url.endswith("/right") else f"1 {value}\n4 {value}\n".encode()
        yield SimpleNamespace(status_code=200, headers={}, raise_for_status=lambda: None,
                              iter_content=lambda **_: [content])

    cache = CalibrationCache(tmp_path / "cache", sources, get=get)
    old = cache.refresh()
    first = synthetic_sessions("alpha", cache=cache)
    second = synthetic_sessions("beta", cache=cache)
    for reducer in (first, second):
        assert reducer.caltabs[0].generation == old[0].generation
        assert not reducer.caltabs[0].samples(True)[0].flags.writeable
        prepare(reducer, "LHC")
        reducer.prepare_table_calibration()
        reducer.calibrate()
    first.clearStack("LHC")
    original_lhc = first.finalLHC.copy()
    assert first.saved_calibration["LHC"][0] == 2.
    np.testing.assert_array_equal(second.uncalibrate(), second.meanStack)
    np.testing.assert_array_equal(first.finalLHC, original_lhc)
    second.calibrate()
    preserved = snapshot(second)
    factor = 8.
    with ThreadPoolExecutor(max_workers=1) as pool:
        refresh = pool.submit(cache.refresh)
        try:
            assert downloading.wait(10)
            assert cache.load()[0].generation == old[0].generation
            assert second.findCalCoefficients()[1] == 2.
            assert_state(snapshot(second), preserved)
        finally:
            finish_download.set()
        fresh = refresh.result(timeout=20)
    third = synthetic_sessions("gamma", cache=cache)
    assert third.caltabs[0].generation == fresh[0].generation != old[0].generation
    assert_state(snapshot(second), preserved)
    np.testing.assert_array_equal(first.finalLHC, original_lhc)
    first.replace_calibration_tables(fresh)
    assert second.caltabs[0].generation == old[0].generation
    assert first.findCalCoefficients()[1] == third.findCalCoefficients()[1] == 8.
    assert second.findCalCoefficients()[1] == 2.
    broken = True
    assert not first.download_caltabs()
    assert cache.load()[0].generation == fresh[0].generation
    assert_state(snapshot(second), preserved)
    prepare(first, "RHC")
    first.prepare_table_calibration(False)
    first.calibrate(False)
    first.clearStack("RHC")
    with fits.open(save_fits(first)) as hdus:
        header = hdus[1].header
        assert (header["CALCOEF1"], header["CALGEN1"]) == (2., old[0].generation)
        assert (header["CALCOEF2"], header["CALGEN2"]) == (9., fresh[0].generation)


def test_adopting_tables_takes_a_snapshot_of_the_collection(synthetic_sessions, tmp_path):
    from simpleSingleDishDataReductor.data.caltabClass import caltab

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.write_text("1 2\n4 2\n")
    right.write_text("1 3\n4 3\n")
    table = caltab("local", (left, right), (6., 7.))
    supplied = [table]
    cache = SimpleNamespace(load=lambda: supplied)
    first = synthetic_sessions("alpha", cache=cache)
    second = synthetic_sessions("beta")
    second.replace_calibration_tables(supplied)

    supplied.clear()

    assert first.findCalCoefficients()[1] == 2.
    assert second.findCalCoefficients(False)[1] == 3.
    assert first.caltabs[0] is second.caltabs[0] is table


def test_review_preserves_two_polarizations_even_with_the_same_bbc(synthetic_sessions):
    reducer = synthetic_sessions("alpha", onoff=True, bbcs=(3, 3))
    bbc = reducer.actualBBC
    reducer.remove_channels(bbc, 0, [[10, 13]])
    original_edit = reducer.scan_samples(bbc, 0).copy()
    reducer.addToStack(0)
    reducer.discardFromStack(1)
    reducer.calculateSpectrumFromStack("LHC")
    reducer.fitChebyToFinalSpec(bbc)
    reducer.clearStack("LHC")
    left = reducer.polarization_reviews["LHC"]

    reducer.select_polarization("RHC")
    reducer.cancel_removal(bbc, 0)
    reducer.setFitOrder(1)
    reducer.addToStack(1)
    reducer.discardFromStack(0)
    reducer.calculateSpectrumFromStack("RHC")
    reducer.clearStack("RHC")
    right = reducer.polarization_reviews["RHC"]

    assert left.accepted == (0,) and right.accepted == (1,)
    assert left.decisions == ("ADDED", "DISCARDED", "NOT_PROCEEDED")
    assert right.decisions == ("DISCARDED", "ADDED", "NOT_PROCEEDED")
    assert left.accepted_baselines[0].order == 2 and right.accepted_baselines[1].order == 1
    assert left.final_baseline.order == 2 and right.final_baseline is None
    np.testing.assert_array_equal(left.edited_scans[0], original_edit)
    assert right.edited_scans == {}
    assert not np.shares_memory(left.mean, right.mean)
    assert not np.shares_memory(left.residuals[0], right.residuals[0])


def test_revision_drafts_restore_independent_edits_for_one_shared_bbc(synthetic_sessions, tmp_path):
    reducer = synthetic_sessions("alpha", onoff=True, bbcs=(3, 3))
    for pol in ("LHC", "RHC"):
        prepare(reducer, pol)
        reducer.clearStack(pol)
    pair = reducer.obs.mergedScans[0]
    original = pair.backupPols[2].copy()
    output = tmp_path / "revision.fits"

    reducer.open_revision("LHC")
    reducer.remove_channels(3, 0, [[10, 13]])
    left = reducer.scan_samples(3, 0).copy()
    assert reducer.scansInStack == [1]
    assert reducer.scans_proceed[0] == "NOT_PROCEEDED"
    assert not reducer.has_editable_final
    reducer.addToStack(0)
    reducer.calculateSpectrumFromStack("LHC")
    reducer.confirm_revision("LHC")

    reducer.open_revision("RHC")
    np.testing.assert_array_equal(reducer.scan_samples(3, 0), original)
    assert reducer.scansInStack == [0, 1]
    reducer.remove_channels(3, 0, [[15, 17]])
    right = reducer.scan_samples(3, 0).copy()
    assert not np.array_equal(left, right)
    reducer.addToStack(0)
    reducer.calculateSpectrumFromStack("RHC")
    reducer.confirm_revision("RHC")

    reducer.open_revision("LHC")
    np.testing.assert_array_equal(reducer.scan_samples(3, 0), left)
    assert reducer.has_editable_final
    reducer.publish_revisions(output, overwrite=False)
    assert output.exists()
    assert not reducer.revised_polarizations
    np.testing.assert_array_equal(reducer.polarization_reviews["LHC"].edited_scans[0], left)
    np.testing.assert_array_equal(reducer.polarization_reviews["RHC"].edited_scans[0], right)
