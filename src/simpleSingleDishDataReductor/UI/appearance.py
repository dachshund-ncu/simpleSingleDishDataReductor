"""Application styling and institutional branding."""

from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from PyQt6 import QtCore, QtGui, QtWidgets

from .preferences import DEFAULT_THEME, THEMES

APP_NAME = "Simple Single Dish Data Reductor"

# RT4SV++ uses magenta for selection and the primary light-theme controls.
ACCENTS = {
    "dark": dict(accent="#c2185b", focus="#ff8fba", hover="#58122f", active="#842049"),
    "light": dict(accent="#9c2055", focus="#881441", hover="#f9dbe8", active="#f0aeca"),
}


def stylesheet(theme):
    qss = files(__package__).joinpath("styles", f"{theme}.qss").read_text(encoding="utf-8")
    for role, color in ACCENTS[theme].items():
        qss = qss.replace(f"@{role}@", color)
    return qss


def current_theme():
    app = QtWidgets.QApplication.instance()
    return (app.property("ssddrTheme") if app else None) or DEFAULT_THEME


def apply_theme(theme):
    if theme not in THEMES:
        theme = DEFAULT_THEME
    app = QtWidgets.QApplication.instance()
    app.setProperty("ssddrTheme", theme)
    dark = theme == "dark"
    palette = QtGui.QPalette()
    role = QtGui.QPalette.ColorRole
    foreground = "#f4eff1" if dark else "#21191d"
    surface = "#121212" if dark else "#fff8fa"
    panel = "#252525" if dark else "#fbf0f3"
    accent = ACCENTS[theme]["accent"]
    for key, color in {
        role.Window: surface, role.Base: panel, role.AlternateBase: surface,
        role.Button: panel, role.WindowText: foreground, role.Text: foreground,
        role.ButtonText: foreground, role.Highlight: accent, getattr(role, "Accent", role.Highlight): accent,
        role.HighlightedText: "#ffffff", role.ToolTipBase: panel,
        role.ToolTipText: foreground, role.Link: "#8cc9ff" if dark else "#1764b7",
    }.items():
        palette.setColor(key, QtGui.QColor(color))
    for key in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QtGui.QPalette.ColorGroup.Disabled, key,
                         QtGui.QColor("#949094" if dark else "#74686d"))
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
    layout = QtWidgets.QHBoxLayout(widget)
    layout.setContentsMargins(8, 2, 8, 2)
    layout.setSpacing(6)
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
