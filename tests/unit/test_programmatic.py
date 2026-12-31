from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys

import numpy as np
import pytest
from astropy.io import fits

from legacy_numerics import channel_mask

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.programmatic import PolarizationPlan
from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal, ScanProposal
from simpleSingleDishDataReductor.data.workspace import Lifecycle, Workspace


SCAN_BASELINE = BaselineSettings(1, ((1, 4), (13, 16)))
FINAL_BASELINE = BaselineSettings(1, ((0, 2), (6, 8)))


@pytest.fixture
def candidate(monkeypatch, tmp_path):
    def read(_filename, _on_off):
        x = np.arange(16.)
        pairs = []
        for pair in range(3):
            values = np.array([3 + 0.5 * x + (pair + bbc + 1) * np.sin(x)
                               for bbc in range(4)])
            values[:, 5] += 20
            pairs.append(SimpleNamespace(pols=values, backupPols=values.copy(), mjd=60000.))
        name = Path(_filename).name
        source, rest = ("synthetic", 6668.518)
        if name.startswith("x-band"):
            source, rest = "syntheticX", 12178.595
        elif name.startswith("k-band"):
            source, rest = "syntheticK", 22235.
        first = SimpleNamespace(
            sourcename=source, isotime="2023-02-25T00:00:00", mjd=60000.,
            NNch=16, rest=[rest] * 4, bw=[4.] * 4, vlsr=[0.] * 4,
            bbcnr=[71, 23, 42, 84], tsys=[22000.] * 4, AZ=1., EL=2.,
            rah=1, ram=2, ras=3, decd=4, decm=5, decs=6,
        )
        return SimpleNamespace(scans=[first] * 6, mergedScans=pairs, mjd=60000., isOnOff=_on_off)

    monkeypatch.setattr("simpleSingleDishDataReductor.data.dataClass.load_observation", read)
    return tmp_path / "synthetic.tar.bz2"


@pytest.mark.parametrize("stage", ["scan", "final"])
def test_automatic_fit_rejects_edge_only_support(candidate, stage):
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.programmatic import NoAcceptedScans, load_session, prepare_reduction

    def labels(batch, edge_only):
        classes = np.zeros(batch.shape, dtype=int)
        if edge_only:
            classes[:, 1:-1] = 1  # Predicted emission, leaving the two ends as continuum.
        return np.eye(4)[classes]

    scan_model = SimpleNamespace(identity=None, predict=lambda batch: labels(batch, stage == "scan"))
    final_model = SimpleNamespace(identity=None, predict=lambda batch: labels(batch, stage == "final"))
    provider = DecisionProvider(
        DecisionConfig(scan_order=1, final_order=1, min_continuum_fraction=0., min_continuum_span=0.),
        scan_model=scan_model, final_model=final_model,
    )
    session = load_session(candidate, False, False, (3, 2))
    if stage == "scan":
        with pytest.raises(NoAcceptedScans, match="after edge exclusion"):
            prepare_reduction(session, provider=provider, allow_grid_mismatch=True)
        assert not session.scansInStack
        assert session.scan_proposal(0).labels == (0,) + (2,) * 14 + (0,)
        review = session._polarization_review()
        assert not review.scan_proposals[0].accepted
        assert review.original_scan_proposals[0].accepted
        assert review.original_scan_proposals[0].reason == ""
    else:
        prepare_reduction(session, provider=provider, allow_grid_mismatch=True)
        assert session.final_fit_trace is None
        assert "after edge exclusion" in session.final_proposal.reason
        assert session.final_proposal.labels == (0,) + (2,) * 6 + (0,)
        review = session._polarization_review()
        assert review.original_final_proposal.baseline is not None
        assert review.final_proposal.baseline is None
        np.testing.assert_array_equal(session.finalFitRes, session.stack_mean())


def plans():
    labels = [0] * 16
    labels[5] = 1
    scans = (
        ScanProposal(True, SCAN_BASELINE, ((6, 6),), labels=labels),
        ScanProposal(False, SCAN_BASELINE, reason="RFI in line"),
        ScanProposal(True, BaselineSettings(2, ((1, 4), (13, 16)))),
    )
    return tuple(
        PolarizationPlan(scans, FinalProposal(FINAL_BASELINE, ((4, 4),), coefficient))
        for coefficient in (1., 2.)
    )


@pytest.mark.parametrize("on_off", [False, True])
def test_programmatic_and_manual_paths_match(candidate, tmp_path, on_off):
    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=on_off, bbcs=(3, 2))
    decisions = plans()
    program_path = workspace.reduce(entry, decisions, destination=tmp_path / "program.fits")
    program = entry.session
    manual = dataContainter(None, str(candidate), on_off, load_calibration=False, bbcs=(3, 2))
    for pol, plan in zip(("LHC", "RHC"), decisions, strict=True):
        manual.select_polarization(pol)
        for scan_index, scan in enumerate(plan.scans):
            if scan.accepted:
                manual.remove_channels(manual.actualBBC, scan_index, scan.rfi)
                manual.setFitOrder(scan.baseline.order)
                manual.set_scan_fit_bounds(scan.baseline.bounds)
                manual.addToStack(scan_index)
            else:
                manual.discardFromStack(scan_index)
        manual.calculateSpectrumFromStack(pol)
        manual.removeChansOnFinalSpectrum(plan.final.rfi)
        manual.setFitOrder(plan.final.baseline.order)
        manual.fitChebyToFinalSpec(manual.actualBBC, plan.final.baseline.bounds)
        manual.calibrate(pol == "LHC", plan.final.coefficient)
        manual.clearStack(pol)
        review = program.polarization_reviews[pol]
        reference = manual.polarization_reviews[pol]
        assert review.decisions == reference.decisions == ("ADDED", "DISCARDED", "ADDED")
        assert review.accepted == reference.accepted == (0, 2)
        assert review.accepted_baselines == reference.accepted_baselines
        assert review.scan_rfi == reference.scan_rfi == {0: (((6, 6),),)}
        assert review.final_edits == reference.final_edits == (((4, 4),), FINAL_BASELINE)
        assert review.rejection_reasons == {1: "RFI in line"}
        assert review.final_proposal == plan.final
        assert review.scan_proposals[0].labels[5] == 1
        assert not review.scan_overrides
        raw_mask = channel_mask(16, review.scan_rfi[0][0], offset=1)
        np.testing.assert_array_equal(np.flatnonzero(raw_mask), [5])
        fit_mask = channel_mask(16, review.accepted_baselines[0].bounds, offset=1)
        np.testing.assert_array_equal(np.flatnonzero(fit_mask), [0, 1, 2, 3, 12, 13, 14, 15])
        np.testing.assert_array_equal(review.edited_scans[0], reference.edited_scans[0])
        np.testing.assert_array_equal(review.residuals, reference.residuals)
        np.testing.assert_array_equal(review.mean, reference.mean)
        np.testing.assert_array_equal(review.final_unscaled, reference.final_unscaled)
        np.testing.assert_array_equal(getattr(program, f"final{pol}"), getattr(manual, f"final{pol}"))
    decisions[0].scans[0].labels[5] = 3
    assert program.polarization_reviews["LHC"].scan_proposals[0].labels[5] == 1
    assert entry.status is Lifecycle.COMPLETED
    assert workspace.product_owner(program_path) == entry.id
    assert program.saved_calibration == manual.saved_calibration
    manual_path = manual.saveReducedDataToFits(destination=tmp_path / "manual.fits", overwrite=False)
    with fits.open(program_path) as actual, fits.open(manual_path) as expected:
        assert actual[1].header == expected[1].header
        for column in ("Pol 1", "Pol 2"):
            np.testing.assert_array_equal(actual[1].data[column], expected[1].data[column])


def test_failed_stages_and_publication_keep_prior_state(candidate, tmp_path):
    session = dataContainter(None, str(candidate), True, load_calibration=False)
    assert session.selection.bbcs == (3, 4)
    session.apply_scan_proposal(0, plans()[0].scans[0])
    session.calculateSpectrumFromStack("LHC")
    spectrum = session.finalFitRes.copy()
    raw = session.scan_samples(session.actualBBC, 1).copy()
    with pytest.raises(ValueError, match="distinct finite"):
        session.apply_scan_proposal(1, ScanProposal(True, BaselineSettings(2, ((1, 1),)), ((6, 6),)))
    with pytest.raises(ValueError, match="Segmentation"):
        session.apply_scan_proposal(1, ScanProposal(False, labels=(0,)))
    assert session.scan_proposal(1) is None
    np.testing.assert_array_equal(session.scan_samples(session.actualBBC, 1), raw)
    with pytest.raises(ValueError, match="finite and positive"):
        session.apply_final_proposal(FinalProposal(FINAL_BASELINE, ((4, 4),), 0.))
    assert session.scansInStack == [0] and session.final_edit_steps == ()
    np.testing.assert_array_equal(session.finalFitRes, spectrum)

    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=True, bbcs=(3, 2))
    output = tmp_path / "product.fits"
    output.write_bytes(b"prior publication")
    with pytest.raises(FileExistsError):
        workspace.reduce(entry, plans(), destination=output)
    assert output.read_bytes() == b"prior publication"
    assert entry.status is Lifecycle.NOT_STARTED
    assert workspace.product_owner(output) is None
    original = workspace.reduce(entry, plans(), destination=tmp_path / "valid.fits")
    original_session = entry.session
    with pytest.raises(ValueError, match="uninitialized"):
        workspace.reduce(entry, plans(), destination=original)
    assert entry.session is original_session and entry.fits_path == original


def test_headless_help_imports_without_qt():
    result = subprocess.run(
        [sys.executable, "-c", """
import sys
sys.modules["PyQt6"] = None
from simpleSingleDishDataReductor.headless import main
main(["--help"])
"""],
        capture_output=True, text=True, cwd=Path(__file__).parents[2], check=True,
    )
    assert "--allow-grid-mismatch" in result.stdout


def test_shared_bbc_starts_each_polarization_with_its_own_scan_samples(candidate, tmp_path):
    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=True, bbcs=(3, 3))
    left = plans()[0]
    right = PolarizationPlan((
        ScanProposal(True, SCAN_BASELINE),
        ScanProposal(False, reason="Excluded"),
        ScanProposal(False, reason="Excluded"),
    ), FinalProposal(coefficient=1.))
    workspace.reduce(entry, (left, right), destination=tmp_path / "shared.fits")
    reducer = entry.session
    saved_left = reducer.polarization_reviews["LHC"]
    saved_right = reducer.polarization_reviews["RHC"]
    assert saved_left.scan_rfi == {0: (((6, 6),),)}
    assert saved_right.edited_scans == saved_right.scan_rfi == {}
    reducer.open_revision("RHC")
    pair = reducer.obs.mergedScans[0]
    np.testing.assert_array_equal(reducer.scan_samples(3, 0), pair.pols[2])
    _, _, clean = reducer.fitChebyForScan(3, SCAN_BASELINE.order, 0, SCAN_BASELINE.bounds)
    np.testing.assert_array_equal(saved_right.residuals[0], clean)
    reducer.open_revision("LHC")
    np.testing.assert_array_equal(reducer.scan_samples(3, 0), saved_left.edited_scans[0])
    assert not reducer.revised_polarizations


def test_programmatic_grid_policy_requires_explicit_opt_in(candidate, tmp_path):
    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=False, bbcs=(3, 2))

    def load(archive, on_off, calibrate, bbcs):
        session = dataContainter(None, str(archive), on_off, load_calibration=calibrate, bbcs=bbcs)
        session.freqTab[1] += 0.1
        return session

    destination = tmp_path / "mismatch.fits"
    with pytest.raises(ValueError, match="Explicitly allow index-wise pairing"):
        workspace.reduce(entry, plans(), destination=destination, loader=load)
    assert entry.status is Lifecycle.NOT_STARTED
    assert not destination.exists()
    workspace.reduce(entry, plans(), destination=destination, loader=load, allow_grid_mismatch=True)
    assert entry.completion_warnings == ("LHC and RHC spectral grids differ.",)
    with fits.open(destination) as hdus:
        assert hdus[1].header["GRIDMATCH"] is False


def test_cancellation_after_serialization_keeps_fits_unpublished(candidate, tmp_path):
    from simpleSingleDishDataReductor.data.batch import ReductionCancelled

    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=True, bbcs=(3, 2))
    destination = tmp_path / "cancelled.fits"
    staging = []
    publishing = False

    def progress(_percent, message):
        nonlocal publishing
        publishing = message == "Publishing FITS"

    def checkpoint():
        if publishing:
            staged = list(tmp_path.glob("*/cancelled.fits"))
            if staged:
                with fits.open(staged[0]) as hdus:
                    assert hdus[1].header["NAXIS2"] == 16
                staging.extend(staged)
                raise ReductionCancelled

    with pytest.raises(ReductionCancelled):
        workspace.reduce(entry, plans(), destination=destination, progress=progress, checkpoint=checkpoint)
    assert entry.status is Lifecycle.NOT_STARTED
    assert workspace.product_owner(destination) is None
    assert not destination.exists()
    assert len(staging) == 1 and not staging[0].exists()


def test_batch_releases_headless_candidate_between_items(candidate, tmp_path, monkeypatch):
    from threading import Event
    from weakref import ref

    from simpleSingleDishDataReductor.data import batch
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.programmatic import load_session

    def predict(rows):
        labels = np.zeros(rows.shape, dtype=np.intp)
        return np.eye(4)[labels]

    model = SimpleNamespace(identity=None, predict=predict)
    monkeypatch.setattr(batch, "DecisionProvider", lambda *args, **kwargs: DecisionProvider(
        *args, **kwargs, scan_model=model, final_model=model,
    ))
    workspace = Workspace(tmp_path)
    workspace.add([candidate, tmp_path / "second.tar.bz2"], on_off=True, bbcs=(3, 2))
    refs = []
    owners = []

    def loader(*args):
        assert all(previous() is None for previous in refs)
        session = load_session(*args)
        refs.append(ref(session))
        return session

    def report(update):
        if update.outcome == "completed":
            owners.append((update.entry.fits_path, update.entry.id))
            workspace.remove(update.entry)  # Match headless automatic reporting.

    options = batch.AutomationOptions(policy=DecisionConfig(scan_order=1), force_overwrite=True)
    result = batch.run_batch(workspace, options, cancelled=Event(), report=report, loader=loader)
    assert result == batch.BatchResult(2, 0, False)
    assert all(previous() is None for previous in refs)
    assert owners[0][0] == owners[1][0]
    assert workspace.product_owner(owners[1][0]) == owners[1][1]


@pytest.mark.parametrize("historical", [False, True])
@pytest.mark.parametrize("stale", [False, True])
def test_workspace_fits_ownership_transfer(candidate, tmp_path, historical, stale):
    workspace = Workspace(tmp_path)
    (entry, other), _ = workspace.add([candidate, tmp_path / "other.tar.bz2"], on_off=True, bbcs=(3, 2))
    output = tmp_path / "history.fits"
    workspace.reduce(entry, plans(), destination=output)
    original_session = entry.session
    if historical:
        assert workspace.reset(entry)
        assert entry.historical_exports == {output}
    assert workspace.product_owner(output) == entry.id
    snapshot = workspace.automation_snapshot([other], (3, 2))
    (other_candidate,) = snapshot.entries.values()
    if stale:
        output.unlink()
        assert workspace.product_owner(output) is None
    else:
        with pytest.raises(FileExistsError, match="another workspace session"):
            snapshot.reduce(other_candidate, plans(), destination=output)
        assert workspace.product_owner(output) == entry.id

    snapshot.reduce(other_candidate, plans(), destination=output, force_overwrite=not stale)
    workspace.adopt_automation(other, other_candidate)
    assert workspace.product_owner(output) == other.id
    assert workspace.fits_products(other) == {output}
    assert not workspace.fits_products(entry)
    assert entry.fits_path is None and entry.fits_destination is None
    assert not entry.historical_exports
    assert entry.status is (Lifecycle.NOT_STARTED if historical else Lifecycle.IN_PROGRESS)
    assert entry.session is (None if historical else original_session)


@pytest.mark.parametrize("remove_archive_entry", [False, True])
@pytest.mark.parametrize("force_overwrite", [False, True])
def test_input_archive_collision(candidate, tmp_path, remove_archive_entry, force_overwrite):
    workspace = Workspace(tmp_path)
    raw = tmp_path / "original.fits"
    raw.write_bytes(b"raw input")
    (entry, archive), _ = workspace.add([candidate, raw], on_off=True, bbcs=(3, 2))
    if remove_archive_entry:
        workspace.remove(archive)
    link = tmp_path / "raw-link.fits"
    link.symlink_to(raw)
    for destination in (raw, link):
        with pytest.raises(FileExistsError, match="input archive"):
            workspace.reduce(entry, plans(), destination=destination, force_overwrite=force_overwrite)
    assert raw.read_bytes() == b"raw input"
    assert link.is_symlink() and entry.session is None


@pytest.mark.parametrize("failure", ["cancel", "replace"])
def test_force_overwrite_failure_preserves_prior_file(candidate, tmp_path, monkeypatch, failure):
    from simpleSingleDishDataReductor.data.batch import ReductionCancelled
    from simpleSingleDishDataReductor.data import exports

    workspace = Workspace(tmp_path)
    (previous, entry), _ = workspace.add([candidate, tmp_path / "other.tar.bz2"], on_off=True, bbcs=(3, 2))
    output = tmp_path / "existing.fits"
    workspace.reduce(previous, plans(), destination=output)
    prior = output.read_bytes()

    def checkpoint():
        if failure == "cancel" and list(tmp_path.glob("*/existing.fits")):
            raise ReductionCancelled

    if failure == "replace":
        def fail_replace(source, destination):
            assert source.is_file() and destination == output
            raise PermissionError("Replacement refused")

        monkeypatch.setattr(exports.os, "replace", fail_replace)
    with pytest.raises(ReductionCancelled if failure == "cancel" else PermissionError):
        workspace.reduce(entry, plans(), destination=output, force_overwrite=True, checkpoint=checkpoint)
    assert output.read_bytes() == prior
    assert entry.status is Lifecycle.NOT_STARTED
    assert previous.fits_path == output and previous.status is Lifecycle.COMPLETED
    assert workspace.product_owner(output) == previous.id
    assert not list(tmp_path.glob(".ssddr-*.lock"))


def test_foreign_update_during_forced_reduction_is_preserved(candidate, tmp_path):
    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=True, bbcs=(3, 2))
    output = tmp_path / "conflict.fits"
    output.write_bytes(b"previous output")

    def progress(_percent, message):
        if message == "Publishing FITS":
            output.write_bytes(b"updated by another writer")

    with pytest.raises(FileExistsError, match="changed during reduction"):
        workspace.reduce(entry, plans(), destination=output, force_overwrite=True, progress=progress)
    assert output.read_bytes() == b"updated by another writer"
    assert entry.session is None


def test_concurrent_forced_destination_is_reserved(candidate, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    first = Workspace(tmp_path)
    second = Workspace(tmp_path)
    (a,), _ = first.add([candidate], on_off=True, bbcs=(3, 2))
    (b,), _ = second.add([candidate], on_off=True, bbcs=(3, 2))
    output = tmp_path / "same.fits"
    locked, release = Event(), Event()

    def load(archive, on_off, calibrate, bbcs):
        locked.set()
        assert release.wait(5)
        return dataContainter(None, str(archive), on_off, load_calibration=calibrate, bbcs=bbcs)

    with ThreadPoolExecutor(1) as pool:
        job = pool.submit(first.reduce, a, plans(), destination=output, force_overwrite=True, loader=load)
        try:
            assert locked.wait(5)
            with pytest.raises(FileExistsError, match="reserved by another reduction"):
                second.reduce(b, plans(), destination=output, force_overwrite=True)
        finally:
            release.set()
        assert job.result(5) == output
    assert b.session is None and not list(tmp_path.glob(".ssddr-*.lock"))


def test_final_fit_insufficient_distinct_samples_is_skipped(candidate, tmp_path):
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider

    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([candidate], on_off=False, bbcs=(3, 2))

    def load(archive, on_off, calibrate, bbcs):
        session = dataContainter(None, str(archive), on_off, load_calibration=calibrate, bbcs=bbcs)
        session.velTab[:] = 1.
        return session

    def labels(batch):
        return np.broadcast_to([1., 0., 0., 0.], (*batch.shape, 4))

    model = SimpleNamespace(predict=labels, identity=None)
    provider = DecisionProvider(DecisionConfig(scan_order=1, final_order=2), scan_model=model, final_model=model)
    workspace.reduce(entry, provider=provider, loader=load, destination=tmp_path / "skip.fits")
    for record in entry.session.polarization_reviews.values():
        assert record.final_proposal.labels == (0,) * 8
        assert "Final edits skipped" in record.final_proposal.reason
        assert "distinct finite samples" in record.final_proposal.reason
        assert record.final_fit_trace is None
        np.testing.assert_array_equal(record.final_unscaled, record.mean)


@pytest.mark.parametrize("force_overwrite", [False, True])
def test_same_batch_destination_uses_queue_order(candidate, tmp_path, monkeypatch, force_overwrite):
    from threading import Event

    from simpleSingleDishDataReductor.data import batch
    from simpleSingleDishDataReductor.data.automation import DecisionProvider

    model = SimpleNamespace(
        predict=lambda spectra: np.broadcast_to([1., 0., 0., 0.], (*spectra.shape, 4)), identity=None,
    )
    monkeypatch.setattr(batch, "DecisionProvider", lambda *args, **kwargs: DecisionProvider(
        *args, scan_model=model, final_model=model, **kwargs,
    ))
    workspace = Workspace(tmp_path)
    (first, second), _ = workspace.add(
        [candidate, candidate.parent / "other" / candidate.name], on_off=True, bbcs=(3, 2),
    )
    second.default_bbcs = (1, 2)
    events = []

    def report(event):
        if event.outcome:
            events.append(event)

    result = batch.run_batch(workspace, batch.AutomationOptions(force_overwrite=force_overwrite),
                             cancelled=Event(), report=report)
    assert (result.completed, result.failed) == ((2, 0) if force_overwrite else (1, 1))
    assert events[0].entry is first and events[1].entry is second
    winner, other = (second, first) if force_overwrite else (first, second)
    assert winner.status is Lifecycle.COMPLETED and other.fits_path is None
    assert workspace.product_owner(winner.fits_path) == winner.id
    with fits.open(winner.fits_path) as product:
        assert product[1].header["BBC1"] == (1 if force_overwrite else 3)


@pytest.mark.parametrize(("bbc_args", "expected"), [
    ([], (3, 4, 42, 84)),
    (["--bbcs", "1", "2"], (1, 2, 71, 23)),
])
def test_explicit_headless_force_overwrite(candidate, tmp_path, bbc_args, expected):
    from simpleSingleDishDataReductor.headless import main

    output = tmp_path / "existing.fits"
    output.write_bytes(b"prior output")
    options = ["--onoff", "--accept", "1", "--baseline", "1", "4", "--baseline", "13", "16", *bbc_args]
    assert main([str(candidate), str(output), *options]) == 1
    assert output.read_bytes() == b"prior output"
    assert main([str(candidate), str(output), *options, "--force-overwrite"]) == 0
    with fits.open(output) as product:
        header = product[1].header
        assert header["NAXIS2"] == 16
        assert (header["BBC1"], header["BBC2"], header["BBCID1"], header["BBCID2"]) == expected


@pytest.mark.parametrize(("bbc_args", "expected"), [([], (3, 4)), (["--bbcs", "1", "2"], (1, 2))])
def test_manual_workspace_and_cli_default_fits_names(candidate, tmp_path, monkeypatch, bbc_args, expected):
    from simpleSingleDishDataReductor.data import batch
    from simpleSingleDishDataReductor.data.automation import DecisionProvider
    from simpleSingleDishDataReductor.headless import main

    archive = candidate.with_name("unrelated-archive-name.tar.bz2")
    automatic = tmp_path / "workspace"
    automatic.mkdir()
    workspace = Workspace(automatic)
    (entry,), _ = workspace.add([archive], on_off=True)
    automatic_path = workspace.reduce(entry, plans())
    assert entry.session.selection.bbcs == (3, 4)

    monkeypatch.chdir(tmp_path)
    manual_path = entry.session.saveReducedDataToFits()
    model = SimpleNamespace(
        predict=lambda spectra: np.broadcast_to([1., 0., 0., 0.], (*spectra.shape, 4)), identity=None,
    )
    monkeypatch.setattr(batch, "DecisionProvider", lambda *args, **kwargs: DecisionProvider(
        *args, scan_model=model, final_model=model, **kwargs,
    ))
    cli = tmp_path / "cli"
    assert main(["auto", str(archive), "--onoff", "--output-dir", str(cli), *bbc_args]) == 0
    assert manual_path == automatic_path.name == "synthetic_600000000.fits"
    assert [path.name for path in cli.glob("*.fits")] == [manual_path]
    with fits.open(cli / manual_path) as product:
        assert (product[1].header["BBC1"], product[1].header["BBC2"]) == expected


def test_x_fits_kelvin_manual_once_and_stale_provenance(candidate, tmp_path):
    from dataclasses import replace
    from simpleSingleDishDataReductor.data.caltabClass import CalibrationProvenance

    def reduce(name, factors, source=None):
        workspace = Workspace(tmp_path)
        (entry,), _ = workspace.add([tmp_path / "x-band.tar.bz2"], on_off=True, bbcs=(3, 2))
        decisions = tuple(replace(plan, final=replace(plan.final, coefficient=factor, calibration=source))
                          for plan, factor in zip(plans(), factors, strict=True))
        return workspace.reduce(entry, decisions, destination=tmp_path / name)

    k = reduce("kelvin.fits", (None, None))
    jy = reduce("manual.fits", (2., 3.))
    with fits.open(k) as raw, fits.open(jy) as scaled:
        for i, factor in enumerate((2., 3.), start=1):
            assert raw[1].header[f"TUNIT{i}"] == "K"
            assert raw[1].header[f"CALMETH{i}"] == "NONE"
            assert scaled[1].header[f"TUNIT{i}"] == "Jy"
            assert scaled[1].header[f"CALMETH{i}"] == "MANUAL"
            values = raw[1].data[f"Pol {i}"]
            assert np.any(values)
            np.testing.assert_allclose(scaled[1].data[f"Pol {i}"], values * factor, rtol=2e-7)
    stale = CalibrationProvenance("INTERPOLATED", table="CALTAB_X/CALTAB_L1")
    with pytest.raises(ValueError, match="CALTAB_X.*Jy/K"):
        reduce("stale.fits", (2., 3.), stale)
    assert not (tmp_path / "stale.fits").exists()


def test_mixed_batch_only_calibrates_supported_bands(candidate, tmp_path, monkeypatch):
    from threading import Event
    from simpleSingleDishDataReductor.data import batch
    from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider
    from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache

    table = tmp_path / "CALTAB_M"
    table.mkdir()
    for hand in ("L", "R"):
        (table / f"CALTAB_{hand}1").write_text("9999 2\n10001 4\n")
    cache = CalibrationCache(tmp_path / "cache")
    cache.publish_import(cache.prepare_import(table))
    model = SimpleNamespace(identity=None, predict=lambda rows: np.eye(4)[np.zeros(rows.shape, dtype=int)])
    monkeypatch.setattr(batch, "DecisionProvider", lambda *args, **kwargs: DecisionProvider(
        *args, **kwargs, scan_model=model, final_model=model,
    ))

    def load(archive, on_off, calibrate, bbcs):
        return dataContainter(None, str(archive), on_off, load_calibration=calibrate,
                              bbcs=bbcs, calibration_cache=cache)

    workspace = Workspace(tmp_path)
    (m, x, k), _ = workspace.add([candidate, tmp_path / "x-band.tar.bz2", tmp_path / "k-band.tar.bz2"],
                                  on_off=True, bbcs=(3, 2))
    policy = DecisionConfig(scan_order=1, final_order=1, use_calibration_tables=True)
    records = []
    result = batch.run_batch(workspace, batch.AutomationOptions(policy=policy, inherit_calibration=True),
                             cancelled=Event(), report=records.append, loader=load)
    assert result == batch.BatchResult(3, 0, False), [r.message for r in records if r.outcome]
    for entry, unit in ((m, "Jy"), (x, "K"), (k, "K")):
        with fits.open(entry.fits_path) as product:
            assert product[1].header["TUNIT1"] == product[1].header["TUNIT2"] == unit
    assert all(factor == 3 and source.table.startswith("CALTAB_M/") for factor, source in m.session.saved_calibration.values())
    assert all(factor is None for factor, _ in x.session.saved_calibration.values())
    assert "CALTAB_M" in next(r.message for r in records if r.entry is m and r.outcome)
    assert "LHC · K" in next(r.message for r in records if r.entry is x and r.outcome)
    with pytest.raises(ValueError, match="CALTAB_X.*Jy/K"):
        x.session.table_calibration_proposal(True, use_nearest=True)
