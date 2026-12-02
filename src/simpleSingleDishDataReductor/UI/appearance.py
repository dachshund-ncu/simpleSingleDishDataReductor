"""Application styling and institutional branding."""

import atexit
from contextlib import ExitStack
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import as_file, files

from PyQt6 import QtCore, QtGui, QtWidgets

from .preferences import DEFAULT_THEME, THEMES

APP_NAME = "Simple Single Dish Data Reductor"

# Material control colors follow RT4SV++'s light and dark roles.
ACCENTS = {
    "dark": dict(accent="#c2185b", focus="#c2185b", primary_hover="#ad1457",
                 primary_pressed="#880e4f", primary_focus="#ffffff"),
    "light": dict(accent="#8e3d61", focus="#8e3d61", primary_hover="#98506f",
                  primary_pressed="#9c5474", primary_focus="#421127"),
}
ROW_SELECTION_RADIUS = 6
ROW_SELECTION_ALPHA = {"dark": 108, "light": 44}


def row_selection_color(theme, *, focused=False):
    color = QtGui.QColor(ACCENTS[theme]["accent"])
    color.setAlpha(ROW_SELECTION_ALPHA[theme] + (32 if focused else 0))
    return color


COLORS = {
    "dark": dict(
        window="#121212", view="#1a1a1a", panel="#252525", dialog="#252525",
        menu="#252525", base="#1c1c1c", alternate="#222222", header="#2a2a2a",
        text="#ffffff", secondary_text="#bdbdbd", disabled="#8b8b8b",
        outline="#788087", divider="#484848", view_border="#303030",
        selection="#c2185b", selected_text="#ffffff", hover="#303030", pressed="#393939",
        selection_hover="#ad1457",
        input="#252525", disabled_surface="#1c1c1c", link="#8cc9ff",
        icon="#f5eff3", legend="#222222", legend_border="#505050",
    ),
    "light": dict(
        window="#fff8fa", view="#fffdfe", panel="#fbf0f3", dialog="#f5e9ee",
        menu="#efe3e8", base="#ffffff", alternate="#fbf0f3", header="#f5e9ee",
        text="#21191d", secondary_text="#514349", disabled="#74686d",
        outline="#82737a", divider="#d6c4cc", view_border="#d6c4cc",
        selection="#f3dfe7", selected_text="#34252d", hover="#f0e4e9", pressed="#e1d2da",
        selection_hover="#e4cfd9",
        input="#fff8fa", disabled_surface="#f5e9ee", link="#1764b7",
        icon="#34252d", legend="#fbf0f3", legend_border="#d6c4cc",
    ),
}

# Keep resource paths valid for as long as Qt can use the stylesheet's images.
_style_resources = ExitStack()
atexit.register(_style_resources.close)


@lru_cache(maxsize=len(THEMES))
def stylesheet(theme):
    styles = files(__package__).joinpath("styles")
    qss = "\n".join(styles.joinpath(name).read_text(encoding="utf-8")
                    for name in ("material.qss", f"{theme}.qss"))
    for role, color in (COLORS[theme] | ACCENTS[theme]).items():
        qss = qss.replace(f"@{role}@", color)
    rgba = ", ".join(map(str, row_selection_color(theme).getRgb()))
    qss = qss.replace("@row_selection@", f"rgba({rgba})")
    qss = qss.replace("@row_radius@", str(ROW_SELECTION_RADIUS))
    for icon, name in (("check", "check"), ("down", f"{theme}-chevron-down"),
                       ("up", f"{theme}-chevron-up")):
        asset = files(__package__).joinpath("icons", "lucide", f"{name}.svg")
        path = _style_resources.enter_context(as_file(asset))
        qss = qss.replace(f"@{icon}_icon@", path.as_posix())
    return qss


def current_theme():
    app = QtWidgets.QApplication.instance()
    return (app.property("ssddrTheme") if app else None) or DEFAULT_THEME


def apply_theme(theme):
    if theme not in THEMES:
        theme = DEFAULT_THEME
    app = QtWidgets.QApplication.instance()
    app.setProperty("ssddrTheme", theme)
    palette = QtGui.QPalette()
    role = QtGui.QPalette.ColorRole
    colors = COLORS[theme]
    for key, name in {
        role.Window: "window", role.Base: "base", role.AlternateBase: "alternate",
        role.Button: "panel", role.WindowText: "text", role.Text: "text",
        role.ButtonText: "text", role.Highlight: "selection",
        role.HighlightedText: "selected_text", role.ToolTipBase: "menu",
        role.ToolTipText: "text", role.Link: "link", role.PlaceholderText: "disabled",
        role.Light: "hover", role.Midlight: "pressed", role.Mid: "outline",
        role.Dark: "divider", role.Shadow: "window",
    }.items():
        palette.setColor(key, QtGui.QColor(colors[name]))
    if hasattr(role, "Accent"):
        palette.setColor(role.Accent, QtGui.QColor(ACCENTS[theme]["accent"]))
    for key in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QtGui.QPalette.ColorGroup.Disabled, key,
                         QtGui.QColor(colors["disabled"]))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet(theme))


def set_style_property(widget, name, value):
    """Refresh a selector after its dynamic property changes."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def branding_pixmap():
    logo = QtGui.QPixmap()
    logo.loadFromData(files(__package__).joinpath("branding", "logo-umk-en.png").read_bytes())
    return logo


def university_branding(parent):
    widget = QtWidgets.QWidget(parent)
    widget.setObjectName("universityBranding")
    layout = QtWidgets.QHBoxLayout(widget)
    layout.setContentsMargins(8, 5, 12, 3)
    layout.setSpacing(7)
    logo = QtWidgets.QLabel(widget)
    logo.setObjectName("universityLogo")
    pixmap = branding_pixmap()
    height = max(24, logo.fontMetrics().height() + 6)
    ratio = widget.devicePixelRatioF()
    pixmap = pixmap.scaledToHeight(round(height * ratio), QtCore.Qt.TransformationMode.SmoothTransformation)
    pixmap.setDevicePixelRatio(ratio)
    logo.setPixmap(pixmap)
    layout.addWidget(logo)
    label = QtWidgets.QLabel("<b>NCU</b> | Institute of Astronomy", widget)
    label.setObjectName("universityBrandingText")
    layout.addWidget(label)
    widget.setToolTip(f"Nicolaus Copernicus University in Toruń\n{APP_NAME} {application_release()}")
    return widget


def application_release():
    try:
        return version("simpleSingleDishDataReductor")
    except PackageNotFoundError:
        return "unknown"
