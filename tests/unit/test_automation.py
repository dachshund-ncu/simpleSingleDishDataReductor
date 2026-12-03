from types import SimpleNamespace
import sys

import numpy as np
import pytest

from simpleSingleDishDataReductor.data.automation import DecisionConfig, DecisionProvider, translate_probabilities
from simpleSingleDishDataReductor.data.programmatic import NoAcceptedScans, prepare_reduction
from simpleSingleDishDataReductor.data.review import ModelIdentity
from simpleSingleDishDataReductor.ml import segmentation
from simpleSingleDishDataReductor.ml.segmentation import SegmentationModel


def test_label_mapping_and_exact_scan_mask_boundaries():
    classes = np.array([[2, 1, 3, 0, 0, 0, 0, 2]])
    model = SimpleNamespace(predict=lambda batch: np.eye(4)[classes], identity="fixture")
    provider = DecisionProvider(DecisionConfig(scan_order=2, min_continuum_span=0.4), scan_model=model)
    raw = SimpleNamespace(pols=[np.arange(8.)])
    session = SimpleNamespace(obs=SimpleNamespace(mergedScans=[raw]), actualBBC=1, tsysTab=np.array([[19., 20.]]))
    proposal, = provider.propose_scans(session)
    assert proposal.accepted
    assert proposal.labels == (1, 2, 3, 0, 0, 0, 0, 1)
    assert proposal.rfi == ((1, 1), (8, 8))
    assert proposal.baseline.bounds == ((4, 7),)
    assert proposal.model == "fixture"

    provider.final_model = model
    provider.config = DecisionConfig(final_order=2, min_continuum_span=0.4)
    session.isOnOff = False
    session.stack_mean = lambda: raw.pols[0]
    final = provider.propose_final(session)
    assert final.baseline.bounds == ((3, 7),)
    assert final.rfi == ((0, 0), (7, 7))


@pytest.mark.parametrize("failure", ["shape", "nan", "negative", "sum", "integer"])
def test_invalid_probabilities_are_explicit(failure):
    probabilities = np.full((2, 8, 4), 0.25)
    if failure == "shape":
        probabilities = probabilities[:, :, :3]
    elif failure == "nan":
        probabilities[0, 0, 0] = np.nan
    elif failure == "negative":
        probabilities[0, 0] = (-0.1, 0.3, 0.4, 0.4)
    elif failure == "sum":
        probabilities[0, 0] = 0.1
    else:
        probabilities = probabilities.astype(int)
    with pytest.raises(ValueError, match="Segmentation output"):
        translate_probabilities(probabilities, (2, 8))


def test_quality_filter_passes_only_usable_pairs_to_inference():
    spectra = [np.arange(8.) for _ in range(6)]
    spectra[3][0] = np.nan
    spectra[4][:] = 1
    model = SimpleNamespace(
        predict=lambda batch: np.broadcast_to(np.array([1., 0, 0, 0]), (len(batch), 8, 4)),
        identity="fixture",
    )
    provider = DecisionProvider(DecisionConfig(max_tsys_k=70, scan_order=2), scan_model=model)
    session = SimpleNamespace(
        obs=SimpleNamespace(mergedScans=[SimpleNamespace(pols=[spectrum]) for spectrum in spectra]),
        actualBBC=1, tsysTab=np.array([[0, 20, 1000, 20, 70, 71, 20, 20, 20, 20, 20, 70]]),
    )
    proposals = provider.propose_scans(session)
    assert [scan.accepted for scan in proposals] == [False, False, False, False, False, True]
    assert [scan.reason for scan in proposals] == [
        "Invalid Tsys in raw pair", "Invalid Tsys in raw pair", "Raw-pair Tsys exceeds 70 K",
        "Nonfinite spectral samples in float32", "Spectral span at or below 0 K", "",
    ]
    assert all(scan.labels is None for scan in proposals[:-1])


def test_empty_cohort_exposes_all_rejection_reasons():
    class EmptySession:
        obs = SimpleNamespace(mergedScans=[SimpleNamespace(pols=[np.arange(8.)])])
        actualBBC = 1
        tsysTab = np.array([[71., 72.]])
        scansInStack = []
        selected_grid_differences = lambda self: None

        def select_polarization(self, pol, *, fresh_scans):
            assert fresh_scans and pol == "LHC"

        def apply_scan_proposal(self, scan, proposal):
            assert scan == 0 and not proposal.accepted
            self.proposal = proposal

        def scan_proposal(self, scan):
            return self.proposal

    with pytest.raises(NoAcceptedScans, match="pair 1: Raw-pair Tsys") as failure:
        prepare_reduction(EmptySession(), provider=DecisionProvider(DecisionConfig(max_tsys_k=70)))
    assert failure.value.polarization == "LHC"
    assert not failure.value.decisions[0].accepted


def test_missing_torch_has_actionable_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(RuntimeError, match="installed PyTorch"):
        SegmentationModel("scan")


@pytest.mark.parametrize("stage,channels", [("scan", 4096), ("final", 2048)])
def test_checkpoints_cpu_batches(stage, channels):
    pytest.importorskip("torch", reason="optional ML runtime")
    spectra = np.vstack((np.zeros(channels), np.random.default_rng(42).normal(size=(2, channels))))
    model = SegmentationModel(stage, device="cpu", batch_size=2)
    assert isinstance(model.identity, ModelIdentity)
    probabilities = model.predict(spectra)
    labels = translate_probabilities(probabilities, spectra.shape)
    np.testing.assert_array_equal(labels[0], np.zeros(channels))
    model.batch_size = 1
    sequential = model.predict(spectra)
    np.testing.assert_allclose(sequential, probabilities, rtol=2e-5, atol=1e-6)
    np.testing.assert_array_equal(translate_probabilities(sequential, spectra.shape), labels)
    with pytest.raises(ValueError, match="finite"):
        model.predict([[1e300, 0.]])
    with pytest.raises(ValueError, match="matrix"):
        model.predict(np.zeros(4))


@pytest.mark.parametrize("present", [False, True])
def test_checkpoint_missing_or_modified(tmp_path, monkeypatch, present):
    pytest.importorskip("torch", reason="optional ML runtime")
    monkeypatch.setattr(segmentation, "files", lambda _: tmp_path)
    if present:
        (tmp_path / segmentation.CHECKPOINTS["scan"][0]).write_bytes(b"modified")
        with pytest.raises(ValueError, match="Checksum mismatch"):
            SegmentationModel("scan")
    else:
        with pytest.raises(RuntimeError, match="Could not read the scan checkpoint"):
            SegmentationModel("scan")


def test_final_polynomial_preserves_narrow_emission_and_excludes_prediction_holes():
    from simpleSingleDishDataReductor.data.dataClass import dataContainter

    axis = np.linspace(-1, 1, 128)
    baseline = 3 + 0.8 * axis - 1.1 * axis ** 2
    emission = np.zeros_like(axis)
    emission[[31, 32, 33, 75]] = [20., 45., 30., 80.]
    spectrum = baseline + emission
    spectrum[90] += 100.  # RFI excluded even after interpolation.
    raw_labels = np.zeros(axis.size, dtype=int)
    raw_labels[[31, 33, 75]] = 1  # Index 32 is a hole in the donor prediction.
    raw_labels[90] = 2
    raw_labels[[0, -1]] = 3
    model = SimpleNamespace(predict=lambda batch: np.eye(4)[raw_labels][None, ...], identity=None)
    provider = DecisionProvider(DecisionConfig(final_order=2), final_model=model)

    session = dataContainter(None, load_calibration=False)
    session.isOnOff = False
    session.velTab = axis[None, :]
    session.stack = [spectrum]
    proposal = provider.propose_final(session)
    assert proposal.labels[32] == 0
    assert proposal.labels[75] == 2 and proposal.labels[90] == 1 and proposal.labels[0] == 3
    assert proposal.rfi == ((90, 90),)
    session.apply_final_proposal(proposal)

    trace = session.final_fit_trace
    mask = np.ones(axis.size, dtype=bool)
    mask[[0, 31, 32, 33, 75, 90, 127]] = False
    np.testing.assert_array_equal(trace.mask, mask)
    np.testing.assert_allclose(trace.polynomial, baseline, atol=1e-12, rtol=0)
    np.testing.assert_allclose(session.finalFitRes[emission > 0], emission[emission > 0], atol=1e-12, rtol=0)
