"""Light/dark color pairs for the reducer's PyQtGraph items."""

# The blue, coral and green pairs use RT4SV++ single-spectrum colors.
PLOT_COLORS = {
    "panel": ("#fbf0f3", "#252525"),
    "axis": ("#82737a", "#827782"),
    "text": ("#34252d", "#e7dce4"),
    "spectrum": ("#21191d", "#f4eff1"),
    "continuum": ("#087b83", "#61d4d7"),
    "emission": ("#4e731b", "#c5e87f"),
    "muted": ("#67616b", "#a9a0ab"),
    "blue": ("#1764b7", "#68afff"),
    "fit": ("#9d2538", "#ff8294"),
    "accepted": ("#137b65", "#55d4ae"),
    "rejected": ("#a82c43", "#ff8294"),
    "removal": ("#bc4b00", "#ffad65"),
    "stack": ("#aa5000", "#ffad65"),
    "current": ("#9b378b", "#e292cf"),
    "cursor": ("#625669", "#9d8fa4"),
}


def plot_color(theme, role):
    return PLOT_COLORS[role][int(theme == "dark")]
