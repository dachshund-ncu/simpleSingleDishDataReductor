"""Presentation state saved when the shared views are rebound."""

from copy import deepcopy
from dataclasses import dataclass, field

import numpy as np

from ..data.review import BaselineSettings
from ..data.workspace import Stage


@dataclass
class ScanPreview:
    fit: tuple[np.ndarray, np.ndarray, np.ndarray] | None
    rms: float
    stack: np.ndarray
    snr: float
    samples: np.ndarray
    baseline: BaselineSettings | None = None


@dataclass
class ViewState:
    scan_index: int = 0
    manual_summary: set[str] = field(default_factory=set)
    scan_mode: str = "polyfit"
    scan_selection: dict = field(default_factory=dict)
    scan_lines: tuple = ()
    amplitude_roles: tuple[str, ...] = ()
    summary_mode: str = "fit"
    summary_selection: dict = field(default_factory=dict)
    summary_lines: tuple = ()
    ranges: dict = field(default_factory=dict)
    properties_scroll: int = 0
    status_message: str = ""
    calibration_points: tuple = ()
    preview: ScanPreview | None = None
    combined: tuple | None = None
    stage: Stage = Stage.SCANS
    polarization_views: dict[str, "ViewState"] = field(default_factory=dict)


def save_fields(widget, names):
    return {name: deepcopy(getattr(widget, name)) for name in names}


def restore_fields(widget, state):
    for name, value in state.items():
        setattr(widget, name, deepcopy(value))


def save_ranges(plots):
    return {
        name: (tuple(tuple(axis) for axis in plot.viewRange()), tuple(plot.vb.autoRangeEnabled()))
        for name, plot in plots.items()
    }


def restore_ranges(plots, state):
    for name, plot in plots.items():
        if name in state:
            (x_range, y_range), auto = state[name]
            plot.setRange(xRange=x_range, yRange=y_range, padding=0)
            for axis, enabled in enumerate(auto):
                plot.enableAutoRange(axis=axis, enable=enabled)
