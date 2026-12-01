"""Load packaged Font Awesome SVGs and paint them at the requested size."""

from functools import lru_cache
from importlib.resources import files

from PyQt6 import QtCore, QtGui, QtSvg

from ..appearance import current_theme


class _SvgIcon(QtGui.QIconEngine):
    def __init__(self, source):
        super().__init__()
        self.source = source

    def clone(self):
        return _SvgIcon(self.source)

    def paint(self, painter, rect, mode, state):
        source = QtSvg.QSvgRenderer(QtCore.QByteArray(self.source))
        size = source.defaultSize()
        size.scale(rect.size(), QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        bounds = QtCore.QRect(QtCore.QPoint(), size)
        bounds.moveCenter(rect.center())
        painter.save()
        if mode == QtGui.QIcon.Mode.Disabled:
            painter.setOpacity(0.45)
        source.render(painter, QtCore.QRectF(bounds))
        painter.restore()

    def pixmap(self, size, mode, state):
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size, mode, state, scale):
        pixmap = QtGui.QPixmap(size * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(QtCore.Qt.GlobalColor.transparent)
        painter = QtGui.QPainter(pixmap)
        self.paint(painter, QtCore.QRect(QtCore.QPoint(), size), mode, state)
        painter.end()
        return pixmap


@lru_cache(maxsize=None)
def load_icon(name, theme):
    svg = files(__package__).joinpath(f"{name}.svg").read_bytes()
    if theme == "light":
        svg = svg.replace(b'fill="#ffffff"', b'fill="#382832"')
    else:
        svg = svg.replace(b'fill="#db0000"', b'fill="#ff9aa6"')
    return QtGui.QIcon(_SvgIcon(svg))


def bind_icon(target, name, *, window=False):
    target.setProperty("ssddrWindowIcon" if window else "ssddrIcon", name)
    refresh_icon(target, current_theme())


def refresh_icon(target, theme):
    if name := target.property("ssddrIcon"):
        target.setIcon(load_icon(name, theme))
    if name := target.property("ssddrWindowIcon"):
        target.setWindowIcon(load_icon(name, theme))
