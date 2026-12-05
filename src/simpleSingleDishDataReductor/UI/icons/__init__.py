"""Load packaged SVGs and paint them at the requested size."""

from functools import lru_cache
from importlib.resources import files

from PyQt6 import QtCore, QtGui, QtSvg

from ..appearance import COLORS, current_theme


class _SvgIcon(QtGui.QIconEngine):
    def __init__(self, source, disabled):
        super().__init__()
        self.source = source
        self.disabled = disabled
        self.normal_renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(source))
        self.disabled_renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(disabled))

    def clone(self):
        return _SvgIcon(self.source, self.disabled)

    def paint(self, painter, rect, mode, state):
        renderer = self.disabled_renderer if mode == QtGui.QIcon.Mode.Disabled else self.normal_renderer
        size = renderer.defaultSize()
        size.scale(rect.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        bounds = QtCore.QRect(QtCore.QPoint(), size)
        bounds.moveCenter(rect.center())
        renderer.render(painter, QtCore.QRectF(bounds))

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        # QIconEngine received physical pixels before Qt 6.8.
        logical_size = size if QtCore.QT_VERSION >= 0x060800 else size / scale
        pixmap = QtGui.QPixmap(logical_size * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pixmap)
        self.paint(painter, QtCore.QRect(QtCore.QPoint(), logical_size), mode, state)
        painter.end()
        return pixmap


@lru_cache(maxsize=None)
def load_icon(name, theme, *, on_accent=False):
    svg = files(__package__).joinpath(f"{name}.svg").read_bytes()
    colors = COLORS[theme]
    foreground = "#ffffff" if on_accent else colors["icon"]
    normal = svg.replace(b"#ffffff", foreground.encode("ascii"))
    if theme == "dark":
        normal = normal.replace(b"#db0000", b"#ff9aa6")
    disabled_color = colors["disabled"].encode("ascii")
    disabled = svg.replace(b"#ffffff", disabled_color).replace(b"#db0000", disabled_color)
    return QtGui.QIcon(_SvgIcon(normal, disabled))


def application_icon_svg():
    try:
        return files(__package__).joinpath("deathstardeleter.svg").read_bytes()
    except OSError:
        return b""


@lru_cache(maxsize=1)
def application_icon():
    svg = application_icon_svg()
    if svg:
        engine = _SvgIcon(svg, svg)
        if engine.normal_renderer.isValid():
            return QtGui.QIcon(engine)
    return QtGui.QIcon()


def bind_icon(target, name, *, window=False, on_accent=False):
    target.setProperty("ssddrWindowIcon" if window else "ssddrIcon", name)
    if on_accent:
        target.setProperty("ssddrIconOnAccent", True)
    refresh_icon(target, current_theme())


def refresh_icon(target, theme):
    if name := target.property("ssddrIcon"):
        on_accent = bool(target.property("ssddrIconOnAccent"))
        target.setIcon(load_icon(name, theme, on_accent=True) if on_accent else load_icon(name, theme))
    if name := target.property("ssddrWindowIcon"):
        target.setWindowIcon(load_icon(name, theme))
