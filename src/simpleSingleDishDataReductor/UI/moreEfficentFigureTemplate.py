"""PyQtGraph presentation shared by the reduction views."""

from weakref import WeakKeyDictionary

import pyqtgraph as pg
from PyQt6 import QtGui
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
        plot.showGrid(x=True, y=True, alpha=0.09)
        for side in ("left", "bottom", "right", "top"):
            plot.getAxis(side).setStyle(maxTickLevel=1)
        for side in ("top", "right"):
            plot.showAxis(side)
            plot.getAxis(side).setStyle(showValues=False)
        self._style_plot(plot)
        return plot

    def _style_plot(self, plot):
        axis_color = plot_color(self.theme, "axis")
        for side in ("left", "bottom", "right", "top"):
            axis = plot.getAxis(side)
            axis.setPen(axis_color)
            axis.setTickPen(axis_color)
            axis.setTextPen(axis_color)
        if plot.titleLabel.text:
            plot.titleLabel.setText(plot.titleLabel.text, color=axis_color)
        if plot.legend is not None:
            plot.legend.setLabelTextColor(axis_color)
            for _, label in plot.legend.items:
                # The legend setter changes defaults. Repaint existing labels as well.
                label.setText(label.text, color=axis_color)
            brush = QtGui.QColor(plot_color(self.theme, "legend"))
            if self.theme == "dark":
                brush.setAlpha(230)
            plot.legend.setBrush(brush)
            plot.legend.setPen(plot_color(self.theme, "legend_border"))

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

    def curve(self, plot, data, role, *, width=1, ignore_bounds=False, **options):
        item = pg.PlotDataItem(data, antialias=True, **options)
        plot.addItem(item, ignoreBounds=ignore_bounds)
        return self.color_item(item, role, width=width)

    def point_curve(self, plot, data, role, *, symbol="o", size=6, ignore_bounds=False):
        item = pg.PlotDataItem(data, symbol=symbol, symbolSize=size, symbolPen=None, pen=None)
        plot.addItem(item, ignoreBounds=ignore_bounds)
        return self.color_item(item, role, "setSymbolBrush")

    def marker(self, plot, pos, role, *, angle=90, dashed=False):
        item = pg.InfiniteLine(pos=pos, angle=angle)
        self.color_item(item, role, width=2, style=(
            Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        ))
        plot.addItem(item, ignoreBounds=True)
        return item
