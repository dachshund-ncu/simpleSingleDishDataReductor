"""Generate experimental spectral decisions for the shared reduction engine."""

from dataclasses import dataclass, replace
from operator import index

import numpy as np

from ncu_salsa_rt4.tsys import legacy_pair_reason, maximum_override, rejection_reason

from ..ml.bundles import BundleManager
from .session import DEFAULT_EDGE_FRACTION, validate_edge_fraction
from .review import BaselineSettings, FinalProposal, ScanProposal


# Default order for injected probability models. ONNX models use their manifest mapping.
EXPORTED_CLASS_IDS = (0, 2, 1, 3)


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
        maximum_override(self.max_tsys_k)
        if not np.isfinite(self.min_span_k) or self.min_span_k < 0:
            raise ValueError("Minimum spectral span must be finite and nonnegative.")
        for threshold in (self.min_continuum_fraction, self.min_continuum_span):
            if not 0 <= threshold <= 1:
                raise ValueError("Continuum thresholds must be between zero and one.")
        if index(self.scan_order) < 0 or index(self.final_order) < 0:
            raise ValueError("Baseline orders must be nonnegative.")
        if self.use_nearest_calibration and not self.use_calibration_tables:
            raise ValueError("Endpoint calibration requires table calibration.")


def translate_probabilities(probabilities, shape, class_ids=None):
    """Validate N × L × C probabilities and map labels to SSDDR class IDs."""
    probabilities = np.asarray(probabilities)
    if (probabilities.ndim != 3 or probabilities.shape[:2] != shape or probabilities.shape[2] not in (3, 4)
            or (class_ids is not None and len(class_ids) != probabilities.shape[2])):
        raise ValueError(f"Segmentation output shape {probabilities.shape}; "
                         f"expected {shape} followed by the model's three or four classes.")
    if (probabilities.dtype.kind != "f" or not np.isfinite(probabilities).all()
            or np.any(probabilities < 0) or np.any(probabilities > 1)
            or not np.allclose(probabilities.sum(axis=-1), 1, rtol=0, atol=1e-5)):
        raise ValueError("Segmentation output must contain finite, normalized class probabilities.")
    mapping = EXPORTED_CLASS_IDS[:probabilities.shape[2]] if class_ids is None else class_ids
    return np.asarray(mapping, dtype=np.uint8)[np.argmax(probabilities, axis=-1)]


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

    def __init__(self, config=DecisionConfig(), *, batch_size=32, scan_model=None, final_model=None,
                 checkpoint=lambda: None, bundle_manager=None, inherit_calibration=False):
        self.config = config
        self.batch_size = index(batch_size)
        if self.batch_size < 1:
            raise ValueError("Inference batch size must be positive.")
        self.scan_model = scan_model
        self.final_model = final_model
        self.checkpoint = checkpoint
        self.bundle_manager = bundle_manager
        self.inherit_calibration = inherit_calibration
        self.bundle = None

    def prepare_models(self):
        """Pin the active bundle before a batch or the first direct inference call."""
        if self.bundle is None and (self.scan_model is None or self.final_model is None):
            self.checkpoint()
            self.bundle = (self.bundle_manager or BundleManager()).load()
        return self.bundle

    def _predict(self, stage, spectra):
        injected = self.scan_model if stage == "scan" else self.final_model
        if injected is not None:
            mapping = EXPORTED_CLASS_IDS if stage == "scan" else None
            return translate_probabilities(injected.predict(spectra), spectra.shape, mapping), injected.identity
        model = getattr(self.prepare_models(), stage)
        probabilities = model.predict(spectra, batch_size=self.batch_size, checkpoint=self.checkpoint)
        return translate_probabilities(probabilities, spectra.shape, model.class_ids), model.identity

    @property
    def use_calibration_tables(self):
        return self.config.use_calibration_tables

    def _quality_reason(self, spectrum, temperatures=None):
        if temperatures is not None and (reason := legacy_pair_reason(temperatures, self.config.max_tsys_k)):
            return reason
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
        for pair in range(len(session.obs.mergedScans)):
            self.checkpoint()
            spectrum = session.scan_samples(bbc + 1, pair)
            prepared = getattr(session, "prepared_observation", None)
            if prepared is None:
                reason = self._quality_reason(spectrum, session.tsysTab[bbc, 2 * pair:2 * pair + 2])
            else:
                checks = prepared.check_tsys(pair, bbc + 1, max_tsys_k=self.config.max_tsys_k)
                failure = rejection_reason(checks)
                reason = f"Raw-pair Tsys. {failure}" if failure else self._quality_reason(spectrum)
            if reason:
                decisions[pair] = ScanProposal(False, reason=reason)
            else:
                pending.append(pair)
                spectra.append(spectrum)
        if pending:
            batch = np.stack(spectra)
            labels, identity = self._predict("scan", batch)
            order = self.config.scan_order
            for pair, row in zip(pending, labels, strict=True):
                self.checkpoint()
                continuum = row == 0
                reason = self._support_reason(continuum, order)
                baseline = None if reason else BaselineSettings(
                    order, _runs(continuum, offset=1, inclusive=True), self.config.edge_fraction,
                )
                rfi = _runs(row == 1, offset=1, inclusive=True) if not reason and self.config.repair_rfi else ()
                decisions[pair] = ScanProposal(not reason, baseline, rfi, reason, tuple(row), identity)
        return tuple(decisions[pair] for pair in range(len(session.obs.mergedScans)))

    def propose_final(self, session):
        self.checkpoint()
        if session.isOnOff:
            proposal = FinalProposal(reason="Final segmentation is disabled for on-off observations")
        else:
            stack = session.stack_mean()[None, :]
            predicted, identity = self._predict("final", stack)
            labels, = predicted
            continuum = _final_continuum(labels)
            excluded = int(np.count_nonzero(labels == 0) - np.count_nonzero(continuum))
            order = self.config.final_order
            reason = self._support_reason(continuum, order)
            baseline = None if reason else BaselineSettings(order, _runs(continuum), self.config.edge_fraction)
            rfi = _runs(labels == 1, inclusive=True) if not reason and self.config.repair_rfi else ()
            note = f"Final edits skipped: {reason}" if reason else ""
            if excluded and not reason:
                note = f"Excluded {excluded} short continuum-gap channels bracketed by predicted emission."
            proposal = FinalProposal(baseline, rfi, labels=tuple(labels), model=identity, reason=note)
        if self.use_calibration_tables and (not self.inherit_calibration or session.supports_table()):
            lhc = session.selection.polarization == "LHC"
            factor, source = session.table_calibration_proposal(lhc, use_nearest=self.config.use_nearest_calibration)
            proposal = replace(proposal, coefficient=factor, calibration=source)
        return proposal
