"""Paint a rounded selection across adjacent selected cells."""

from PyQt6 import QtCore, QtGui, QtWidgets

from ..appearance import ROW_SELECTION_RADIUS, current_theme, row_selection_color


def style_row_selection(table):
    table.setProperty("roundedSelection", True)
    table.setItemDelegate(_RowSelectionDelegate(table))
    # Moving the current cell without changing the selection can move the focus band.
    table.selectionModel().currentChanged.connect(table.viewport().update)


class _RowSelectionDelegate(QtWidgets.QStyledItemDelegate):
    def paint(self, painter, option, index):
        if not option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            super().paint(painter, option, index)
            return

        table = self.parent()
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        bounds = self._selection_rect(table, opt.rect, index)
        current = table.currentIndex()
        focused = (table.hasFocus() and current.row() == index.row()
                   and bounds.contains(table.visualRect(current).center()))
        band = QtGui.QPainterPath()
        band.addRoundedRect(QtCore.QRectF(bounds).adjusted(2, 1, -2, -1),
                            ROW_SELECTION_RADIUS, ROW_SELECTION_RADIUS)

        painter.save()
        painter.setClipRect(opt.rect, QtCore.Qt.ClipOperation.IntersectClip)
        if opt.features & QtWidgets.QStyleOptionViewItem.ViewItemFeature.Alternate:
            painter.fillRect(opt.rect, opt.palette.alternateBase())
            opt.features &= ~QtWidgets.QStyleOptionViewItem.ViewItemFeature.Alternate
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillPath(band, row_selection_color(current_theme()))
        if focused:
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.setPen(opt.palette.mid().color())
            painter.drawPath(band)
        painter.restore()

        # The native cell focus panel would shade one cell inside the band.
        opt.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus
        table.style().drawControl(QtWidgets.QStyle.ControlElement.CE_ItemViewItem, opt, painter, table)

    @staticmethod
    def _selection_rect(table, rect, index):
        bounds = QtCore.QRect(rect)
        header = table.horizontalHeader()
        section = header.visualIndex(index.column())
        selection = table.selectionModel()
        for direction, limit in ((-1, -1), (1, header.count())):
            for visual in range(section + direction, limit, direction):
                column = header.logicalIndex(visual)
                if header.isSectionHidden(column):
                    continue
                neighbor = index.siblingAtColumn(column)
                if not selection.isSelected(neighbor):
                    break
                bounds = bounds.united(table.visualRect(neighbor))
        return bounds
