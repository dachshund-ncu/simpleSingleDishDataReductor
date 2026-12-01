"""Data retained when a polarization is finalized."""

from dataclasses import dataclass

import numpy as np

from .caltabClass import CalibrationProvenance


@dataclass(frozen=True)
class BaselineSettings:
    order: int
    bounds: tuple[tuple[int, int], ...]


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


@dataclass(frozen=True)
class PolarizationDraft:
    review: PolarizationReview
    applied: tuple[float | None, CalibrationProvenance | None]
    available: tuple[float, CalibrationProvenance] | None
    available_factor: float | None
    needs_calibration: bool = False
