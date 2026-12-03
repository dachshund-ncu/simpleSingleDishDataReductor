"""Light/dark color pairs for the reducer's PyQtGraph items."""

import numpy as np

from .appearance import COLORS

SEGMENTATION_STYLES = (("Continuum", "continuum"), ("RFI", "muted"), ("Emission", "emission"), ("Edge", "blue"))


def set_segmentation_points(points, axis, spectrum, labels):
    categories = None if labels is None else np.asarray(labels)
    for code, item in enumerate(points):
        if categories is None:
            item.setData([], [])
        else:
            selected = categories == code
            item.setData(axis[selected], spectrum[selected])

# The blue, coral and green pairs use RT4SV++ single-spectrum colors.
PLOT_COLORS = {
    "axis": ("#514349", "#ffffff"),
    "spectrum": ("#21191d", "#ffffff"),
    "continuum": ("#087b83", "#61d4d7"),
    "emission": ("#4e731b", "#c5e87f"),
    "muted": ("#67616b", "#a9a0ab"),
    "blue": ("#1764b7", "#68afff"),
    "fit": ("#b23548", "#ff8294"),
    "accepted": ("#137b65", "#55d4ae"),
    "rejected": ("#a82c43", "#ff8294"),
    "removal": ("#bc4b00", "#ffad65"),
    "stack": ("#aa5000", "#ffad65"),
    "current": ("#9b378b", "#e292cf"),
    "cursor": ("#625669", "#9d8fa4"),
}


def plot_color(theme, role):
    if role in ("view", "legend", "legend_border"):
        return COLORS[theme][role]
    return PLOT_COLORS[role][int(theme == "dark")]
