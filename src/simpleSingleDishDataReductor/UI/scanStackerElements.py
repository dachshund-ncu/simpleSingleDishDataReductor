from .moreEfficentFigureTemplate import templateFigurePG
from .plot_style import SEGMENTATION_STYLES, set_segmentation_points
import pyqtgraph as pg
from PyQt6 import QtGui, QtWidgets
from PyQt6 import QtCore
import numpy as np

class newScanStackingFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        self.__makeCrossHair()
        self.vlineTabTop = []
        self.vlineTabZoom = []
        self.pTop.setMouseEnabled(x=False, y=False)
        self.pZoom.setMouseEnabled(x=False, y=False)

    def mouseClicked(self, event):
        mp = self.pTop.vb.mapSceneToView(event.scenePos())

    def __setUpNewFigure(self):
        # self.newScanFigure()
        self.pTop = self.add_themed_plot(name='TopPlot')
        self.nextRow()
        self.pZoom = self.add_themed_plot(name='ZoomPlot')
        self.pTop.setXLink(self.pZoom)
        self.pZoom.setLabel("bottom", "Channel (one-based)")
        roles = {"continuum": "continuum", "emission": "emission", "rfi": "muted", "edge": "blue"}
        self.fullYScanPlots = {key: self.curve(self.pTop, [], role) for key, role in roles.items()}
        self.zoomedYScanPlots = {key: self.curve(self.pZoom, [], role) for key, role in roles.items()}
        self.segmentation_points = [
            self.point_curve(self.pZoom, [], role, size=4)
            for _, role in SEGMENTATION_STYLES
        ]
        self.fitChebyPlotShadow = self.curve(self.pZoom, [], "view", width=4)
        self.fitChebyPlot = self.curve(self.pZoom, [], "fit", width=2)
        # --
        self.pTop.disableAutoRange()
        self.pZoom.disableAutoRange()
        self.pTop.autoRange(0.0)
        self.pZoom.autoRange(0.0)
        # --
        self.pTop.scene().setMoveDistance(QtWidgets.QApplication.startDragDistance())
        # --
        cursor = QtGui.QCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.pTop.setCursor(cursor)
        self.pZoom.setCursor(cursor)

    def set_segmentation(self, channels, spectrum, labels):
        """Overlay proposed classifications while keeping fit-mask colors visible."""
        set_segmentation_points(self.segmentation_points, channels, spectrum, labels)

    def __makeCrossHair(self):
        self.xTopCross = self.marker(self.pTop, 0.0, "cursor")
        self.xZoomCross = self.marker(self.pZoom, 0.0, "cursor")
        self.pTop.scene().sigMouseMoved.connect(self.__mouseMovedEvent)

    def channel_at(self, position):
        # Linked views can have different left margins for their y ticks.
        for view in (self.pTop.vb, self.pZoom.vb):
            if view.sceneBoundingRect().contains(position):
                return view.mapSceneToView(position).x()
        return None

    def __mouseMovedEvent(self, event):
        x = self.channel_at(event)
        if x is None:
            return
        self.xTopCross.setValue(x)
        self.xZoomCross.setValue(x)

    def drawVline(self, pos, role):
        self.vlineTabTop.append(self.marker(self.pTop, pos, role, dashed=True))
        self.vlineTabZoom.append(self.marker(self.pZoom, pos, role, dashed=True))

    def selection_lines(self):
        return tuple((line.value(), self._colored_items[line][0]) for line in self.vlineTabTop)

    def clearVlines(self):
        [self.pTop.removeItem(i) for i in self.vlineTabTop]
        [self.pZoom.removeItem(i) for i in self.vlineTabZoom]
        self.vlineTabTop.clear()
        self.vlineTabZoom.clear()

    def __autoscaleZoomedPlotY(self):
        '''
        we need to define our own methood for autoscaling
        the zoomedYScanPlot, because we want it zoomed ;)
        '''
        x, y = self.fitChebyPlot.getData()
        if y is None or not y.size:
            return
        max = y.max()
        min = y.min()
        diff = max - min
        lowerEnd = min - 2.0 * diff
        upperEnd = max + 2.0 * diff
        self.pZoom.setYRange(lowerEnd, upperEnd)
        self.pZoom.setXRange(x.min(), x.max(), padding=0.0)

    def drawData(self):
        self.__autoscaleZoomedPlotY()
        self.autoscale()

    def gather_data_from_plot_d(self):
        # gather data from all plots
        x = []
        y = []
        for key in self.fullYScanPlots.keys():
            tmp_x, tmp_y = self.fullYScanPlots[key].getData()
            if tmp_x is not None and tmp_y is not None:
                x.extend(tmp_x)
                y.extend(tmp_y)
        x = np.asarray(x)
        y = np.asarray(y)
        # Use zero for gaps when estimating the legacy plot range.
        x[np.isnan(x)] = 0.0
        y[np.isnan(y)] = 0.0
        return x, y

    def autoscale(self):
        _, y = self.gather_data_from_plot_d()
        if not y.size:
            return
        diff = abs(y.max() - y.min())
        maxRange = y.max() + 0.05 * diff
        minRange = y.min() - 0.05 * diff
        self.pTop.setYRange(minRange, maxRange, padding=0.0)


class stackedSpectrumFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        self.p.setMouseEnabled(x=False, y=False)

    def __setUpNewFigure(self):
        # self.newScanFigure()
        self.p = self.add_themed_plot(name='Stacked Plot')
        self.add_legend(self.p, offset=(-12, 12))
        self.spectrumToStackPlot = self.curve(self.p, [np.nan], "muted", name="Current residual")
        self.stackPlot = self.curve(self.p, [np.nan], "stack", name="Stack mean")
        self.p.setLabel("bottom", "Stack channel (zero-based)")
        self.p.scene().setMoveDistance(100)
        # -
        cursor = QtGui.QCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.p.setCursor(cursor)


class otherPropsFigure(templateFigurePG):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.__setUpNewFigure()
        self.pTSys.setMouseEnabled(x=False, y=False)
        self.pTotal.setMouseEnabled(x=False, y=False)
        self.totalFluxPoints = []
        self.__makeHorizontalCrossHair()

    def clear_plots(self):
        for item in self.totalFluxPoints:
            self.pTotal.removeItem(item)
        self.totalFluxPoints = []
        self.tsysPlot.setData([])
        self.actualTsysPlot.setData([])
        self.dot1Tsys.setData([])
        self.dot2Tsys.setData([])

    def __setUpNewFigure(self):
        self.pTSys = self.add_themed_plot(name='tsysPlot')
        self.nextRow()
        self.pTotal = self.add_themed_plot(name='totalPlot')
        self.pTSys.setXLink(self.pTotal)
        self.tsysPlot = self.point_curve(self.pTSys, [], "blue")
        self.actualTsysPlot = self.point_curve(self.pTSys, [], "accepted")
        self.dot1Tsys = self.point_curve(self.pTSys, [], "current", size=7)
        self.dot2Tsys = self.point_curve(self.pTSys, [], "current", size=7)
        self.dotTF = self.point_curve(self.pTotal, [], "current", size=7)
        self.tsysVline = self.marker(self.pTSys, 0.0, "current")
        self.totalFluxVline = self.marker(self.pTotal, 0.0, "current")
        self.dotTF.setZValue(50)

        self.pTSys.setLabel(axis='left', text="Tsys (K)")
        self.pTotal.setLabel(axis='left', text="Original scan amplitude sum")
        self.pTotal.setLabel(axis='bottom', text="Hours since start")
        # --
        self.pTotal.scene().setMoveDistance(100)
        self.pTSys.scene().setMoveDistance(100)
        # --
        cursor = QtGui.QCursor(QtCore.Qt.CursorShape.CrossCursor)
        self.pTotal.setCursor(cursor)
        self.pTSys.setCursor(cursor)

    def appendToTotalFluxPool(self, x, y):
        point = pg.ScatterPlotItem([x], [y], symbol="o", size=6, pen=None)
        self.color_item(point, "blue", "setBrush")
        self.pTotal.addItem(point)
        self.totalFluxPoints.append(point)

    def setTotalFluxStacked(self, index):
        if index < len(self.totalFluxPoints):
            self.color_item(self.totalFluxPoints[index], "accepted", "setBrush")

    def setTotalFluxDiscarded(self, index):
        if index < len(self.totalFluxPoints):
            self.color_item(self.totalFluxPoints[index], "rejected", "setBrush")

    def setDataForIndex(self, index, x, y):
        self.totalFluxPoints[index].setData([x], [y])

    def setTotalFluxDefaultBrush(self):
        for point in self.totalFluxPoints:
            self.color_item(point, "blue", "setBrush")

    def amplitude_roles(self):
        return tuple(self._colored_items[point][0] for point in self.totalFluxPoints)

    def restore_amplitude_roles(self, roles):
        for point, role in zip(self.totalFluxPoints, roles, strict=True):
            self.color_item(point, role, "setBrush")

    def __makeHorizontalCrossHair(self):
        self.yTFCross = self.marker(self.pTotal, 0.0, "blue", angle=0)
        self.pTotal.scene().sigMouseMoved.connect(self.__mouseMovedEventTF)

    def __mouseMovedEventTF(self, event):
        mp = self.pTotal.vb.mapSceneToView(event)
        y = mp.y()
        self.yTFCross.setValue(y)

    def colorizePoints(self, threshold):
        for i in range(len(self.totalFluxPoints)):
            x, y = self.totalFluxPoints[i].getData()
            if y.max() > threshold:
                self.setTotalFluxDiscarded(i)
            else:
                self.setTotalFluxStacked(i)
