"""Generate experimental spectral decisions for the shared reduction engine."""

from dataclasses import dataclass, replace
from operator import index

import numpy as np

from ..ml.segmentation import SegmentationModel
from .numerics import DEFAULT_EDGE_FRACTION, validate_edge_fraction
from .review import BaselineSettings, FinalProposal, ScanProposal


# Donor output order: continuum, emission, RFI, edge.
# SSDDR display order: continuum, RFI, emission, edge.
DONOR_TO_SSDDR = np.array([0, 2, 1, 3], dtype=np.uint8)


@dataclass(frozen=True)
class DecisionConfig:
    max_tsys_k: float | None = None
    min_span_k: float = 0.0
    min_continuum_fraction: float = 0.50
    min_continuum_span: float = 0.50
    scan_order: int = 10
    final_order: int = 10
    repair_rfi: bool = True
    use_calibration_tables: bool = False
    use_nearest_calibration: bool = False
    edge_fraction: float = DEFAULT_EDGE_FRACTION

    def __post_init__(self):
        validate_edge_fraction(self.edge_fraction)
        if self.max_tsys_k is not None and (not np.isfinite(self.max_tsys_k) or self.max_tsys_k <= 0):
            raise ValueError("Maximum Tsys must be finite and positive.")
        if not np.isfinite(self.min_span_k) or self.min_span_k < 0:
            raise ValueError("Minimum spectral span must be finite and nonnegative.")
        for threshold in (self.min_continuum_fraction, self.min_continuum_span):
            if not 0 <= threshold <= 1:
                raise ValueError("Continuum thresholds must be between zero and one.")
        if index(self.scan_order) < 0 or index(self.final_order) < 0:
            raise ValueError("Baseline orders must be nonnegative.")
        if self.use_nearest_calibration and not self.use_calibration_tables:
            raise ValueError("Endpoint calibration requires table calibration.")


def translate_probabilities(probabilities, shape):
    """Check donor N × L × 4 probabilities before translating hard labels."""
    probabilities = np.asarray(probabilities)
    if probabilities.shape != (*shape, 4):
        raise ValueError(f"Segmentation output shape {probabilities.shape} does not match {(*shape, 4)}.")
    if (probabilities.dtype.kind != "f" or not np.isfinite(probabilities).all()
            or np.any(probabilities < 0) or np.any(probabilities > 1)
            or not np.allclose(probabilities.sum(axis=-1), 1, rtol=0, atol=1e-5)):
        raise ValueError("Segmentation output must contain finite, normalized class probabilities.")
    return DONOR_TO_SSDDR[np.argmax(probabilities, axis=-1)]


def _runs(mask, *, offset=0, inclusive=False):
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return tuple((int(first) + offset, int(stop) + offset - int(inclusive))
                 for first, stop in edges.reshape(-1, 2))


def _final_continuum(labels):
    """Keep short holes inside predicted emission out of the fit."""
    continuum = labels == 0
    for first, stop in _runs(continuum):
        if stop - first <= 3 and first > 0 and stop < labels.size and labels[first - 1] == labels[stop] == 2:
            continuum[first:stop] = False
    return continuum


class DecisionProvider:
    """One deterministic policy using independently identified scan and final models."""

    def __init__(self, config=DecisionConfig(), *, device="cpu", batch_size=32, scan_model=None, final_model=None,
                 checkpoint=lambda: None):
        self.config = config
        self.device = device
        self.batch_size = index(batch_size)
        if self.batch_size < 1:
            raise ValueError("Inference batch size must be positive.")
        self.scan_model = scan_model
        self.final_model = final_model
        self.checkpoint = checkpoint

    @property
    def use_calibration_tables(self):
        return self.config.use_calibration_tables

    def _quality_reason(self, spectrum, temperatures):
        # The locked reader substitutes 1000 K for negative raw Tsys.
        if not np.isfinite(temperatures).all() or np.any(temperatures <= 0) or np.any(temperatures == 1000):
            return "Invalid Tsys in raw pair"
        limit = self.config.max_tsys_k
        if limit is not None and np.max(temperatures) > limit:
            return f"Raw-pair Tsys exceeds {limit:g} K"
        with np.errstate(over="ignore", invalid="ignore"):
            values = np.asarray(spectrum, dtype=np.float32)
        if not np.isfinite(values).all():
            return "Nonfinite spectral samples in float32"
        span = float(values.max()) - float(values.min())
        if span <= self.config.min_span_k:
            return f"Spectral span at or below {self.config.min_span_k:g} K"
        return ""

    def _support_reason(self, continuum, order):
        channels = np.flatnonzero(continuum)
        if len(channels) <= order:
            return f"Baseline order {order} needs at least {order + 1} continuum channels"
        if len(channels) / continuum.size < self.config.min_continuum_fraction:
            return "Continuum fraction below threshold"
        span = (channels[-1] - channels[0]) / max(continuum.size - 1, 1)
        if span < self.config.min_continuum_span:
            return "Continuum span below threshold"
        return ""

    def propose_scans(self, session):
        bbc = session.actualBBC - 1
        pending, spectra, decisions = [], [], {}
        for pair, scan in enumerate(session.obs.mergedScans):
            self.checkpoint()
            spectrum = scan.pols[bbc]
            reason = self._quality_reason(spectrum, session.tsysTab[bbc, 2 * pair:2 * pair + 2])
            if reason:
                decisions[pair] = ScanProposal(False, reason=reason)
            else:
                pending.append(pair)
                spectra.append(spectrum)
        if pending:
            if self.scan_model is None:
                self.scan_model = SegmentationModel("scan", device=self.device, batch_size=self.batch_size,
                                                    checkpoint=self.checkpoint)
            batch = np.stack(spectra)
            labels = translate_probabilities(self.scan_model.predict(batch), batch.shape)
            order = self.config.scan_order
            for pair, row in zip(pending, labels, strict=True):
                self.checkpoint()
                continuum = row == 0
                reason = self._support_reason(continuum, order)
                baseline = None if reason else BaselineSettings(
                    order, _runs(continuum, offset=1, inclusive=True), self.config.edge_fraction,
                )
                rfi = _runs(row == 1, offset=1, inclusive=True) if not reason and self.config.repair_rfi else ()
                decisions[pair] = ScanProposal(not reason, baseline, rfi, reason, tuple(row), self.scan_model.identity)
        return tuple(decisions[pair] for pair in range(len(session.obs.mergedScans)))

    def propose_final(self, session):
        self.checkpoint()
        if session.isOnOff:
            proposal = FinalProposal(reason="Final segmentation is disabled for on-off observations")
        else:
            if self.final_model is None:
                self.final_model = SegmentationModel("final", device=self.device, batch_size=self.batch_size,
                                                     checkpoint=self.checkpoint)
            stack = session.stack_mean()[None, :]
            labels, = translate_probabilities(self.final_model.predict(stack), stack.shape)
            continuum = _final_continuum(labels)
            excluded = int(np.count_nonzero(labels == 0) - np.count_nonzero(continuum))
            order = self.config.final_order
            reason = self._support_reason(continuum, order)
            baseline = None if reason else BaselineSettings(order, _runs(continuum), self.config.edge_fraction)
            rfi = _runs(labels == 1, inclusive=True) if not reason and self.config.repair_rfi else ()
            note = f"Final edits skipped: {reason}" if reason else ""
            if excluded and not reason:
                note = f"Excluded {excluded} short continuum-gap channels bracketed by predicted emission."
            proposal = FinalProposal(baseline, rfi, labels=tuple(labels), model=self.final_model.identity, reason=note)
        if self.use_calibration_tables:
            lhc = session.selection.polarization == "LHC"
            table, factor = session.findCalCoefficients(lhc, use_nearest=self.config.use_nearest_calibration)
            proposal = replace(proposal, coefficient=factor, calibration=table.provenance(session.obs.mjd, lhc))
        return proposal
