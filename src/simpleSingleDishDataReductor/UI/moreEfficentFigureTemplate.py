"""PyQtGraph presentation shared by the reduction views."""

from weakref import WeakKeyDictionary

import pyqtgraph as pg
from PyQt6.QtCore import Qt

from .appearance import current_theme
from .plot_style import plot_color


class templateFigurePG(pg.GraphicsLayoutWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.theme = current_theme()
        self._plots = []
        self._colored_items = WeakKeyDictionary()
        self.setProperty("plotSurface", True)
        self.setBackground(None)

    def add_themed_plot(self, *args, **kwargs):
        plot = self.addPlot(*args, **kwargs)
        self._plots.append(plot)
        plot.showGrid(x=True, y=True, alpha=0.16)
        self._style_plot(plot)
        return plot

    def _style_plot(self, plot):
        axis_color = plot_color(self.theme, "axis")
        text_color = plot_color(self.theme, "text")
        for side in ("left", "bottom", "right", "top"):
            axis = plot.getAxis(side)
            axis.setPen(axis_color)
            axis.setTickPen(axis_color)
            axis.setTextPen(text_color)
        if plot.titleLabel.text:
            plot.titleLabel.setText(plot.titleLabel.text, color=text_color)
        if plot.legend is not None:
            plot.legend.setLabelTextColor(text_color)
            for _, label in plot.legend.items:
                # The legend setter changes defaults. Repaint existing labels as well.
                label.setText(label.text, color=text_color)
            plot.legend.setBrush(plot_color(self.theme, "panel"))
            plot.legend.setPen(axis_color)

    def add_legend(self, plot, **options):
        plot.addLegend(**options)
        self._style_plot(plot)

    def set_theme(self, theme):
        if self.theme == theme:
            return
        self.theme = theme
        for plot in self._plots:
            self._style_plot(plot)
        for item, style in self._colored_items.items():
            self._style_item(item, *style)

    def _style_item(self, item, role, setter, options):
        color = plot_color(self.theme, role)
        getattr(item, setter)(color, **options)
        if isinstance(item, pg.InfiniteLine):
            item.setHoverPen(color, **options)

    def color_item(self, item, role, setter="setPen", **options):
        self._colored_items[item] = (role, setter, options)
        self._style_item(item, role, setter, options)
        return item

    def curve(self, plot, data, role, *, width=1, **options):
        return self.color_item(plot.plot(data, antialias=True, **options), role, width=width)

    def point_curve(self, plot, data, role, *, symbol="o", size=6):
        item = plot.plot(data, symbol=symbol, symbolSize=size, symbolPen=None, pen=None)
        return self.color_item(item, role, "setSymbolBrush")

    def marker(self, plot, pos, role, *, angle=90, dashed=False):
        item = pg.InfiniteLine(pos=pos, angle=angle)
        self.color_item(item, role, width=2, style=(
            Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        ))
        plot.addItem(item)
        return item
