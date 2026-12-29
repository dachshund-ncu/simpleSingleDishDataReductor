"""Data retained when a polarization is finalized."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

from .session import DEFAULT_EDGE_FRACTION, validate_edge_fraction

from .caltabClass import CalibrationProvenance

if TYPE_CHECKING:
    from ncu_salsa_rt4.calibration import CalibratedSpectrum


@dataclass(frozen=True)
class BaselineSettings:
    order: int
    bounds: tuple[tuple[int, int], ...]
    edge_fraction: float = DEFAULT_EDGE_FRACTION

    def __post_init__(self):
        validate_edge_fraction(self.edge_fraction)


ChannelRanges = tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class ModelIdentity:
    stage: str
    filename: str
    sha256: str
    device: str
    runtime: str
    bundle_version: str | None = None
    bundle_sha256: str | None = None

    def describe(self):
        bundle = (f"\nBundle {self.bundle_version} · SHA-256 {self.bundle_sha256}"
                  if self.bundle_version else "")
        return f"{self.filename} · {self.runtime} ({self.device})\nSHA-256 {self.sha256}{bundle}"


class ScanFitError(ValueError):
    """A proposed scan cannot produce a valid stack contribution."""


@dataclass(frozen=True)
class ScanProposal:
    """Input decision for one merged scan. Ranges are one-based inclusive."""

    accepted: bool
    baseline: BaselineSettings | None = None
    rfi: ChannelRanges = ()
    reason: str = ""
    labels: tuple[int, ...] | None = None
    model: ModelIdentity | None = None


@dataclass(frozen=True)
class FinalProposal:
    """Final RFI (zero-based inclusive), baseline (half-open), then calibration."""

    baseline: BaselineSettings | None = None
    rfi: ChannelRanges = ()
    coefficient: float | None = None
    calibration: CalibrationProvenance | None = None
    labels: tuple[int, ...] | None = None
    model: ModelIdentity | None = None
    reason: str = ""


@dataclass(frozen=True)
class FinalFitTrace:
    spectrum: np.ndarray
    mask: np.ndarray
    polynomial: np.ndarray


@dataclass(frozen=True)
class PolarizationReview:
    bbc: int
    decisions: tuple[str, ...]
    accepted: tuple[int, ...]
    residuals: tuple[np.ndarray, ...]
    accepted_baselines: dict[int, BaselineSettings]
    scan_baseline: BaselineSettings
    final_baseline: BaselineSettings | None
    edited_scans: dict[int, np.ndarray]
    mean: np.ndarray

    final_unscaled: np.ndarray
    final_bounds: tuple[tuple[int, int], ...]
    scan_rfi: dict[int, tuple[ChannelRanges, ...]]
    rejection_reasons: dict[int, str]
    proposal_bbc: int | None
    scan_proposals: dict[int, ScanProposal]
    scan_overrides: frozenset[int]
    final_proposal: FinalProposal | None
    final_edits: tuple[BaselineSettings | ChannelRanges, ...]
    original_final_input: tuple[int, np.ndarray] | None
    final_fit_trace: FinalFitTrace | None
    calibrated: "CalibratedSpectrum | None" = None
    original_scan_proposals: dict[int, ScanProposal] = field(default_factory=dict)
    original_final_proposal: FinalProposal | None = None
    scan_origin: str = "Saved"
    final_origin: str = "Saved"


@dataclass(frozen=True)
class PolarizationDraft:
    review: PolarizationReview
    applied: tuple[float | None, CalibrationProvenance | None]
    available: tuple[float, CalibrationProvenance] | None
    available_factor: float | None
    needs_calibration: bool = False
