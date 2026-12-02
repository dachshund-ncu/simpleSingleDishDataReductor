"""Paint a rounded selection across adjacent selected cells."""

from PyQt6 import QtCore, QtGui, QtWidgets

from ..appearance import ROW_SELECTION_RADIUS, current_theme, row_selection_color


def style_row_selection(table, *, highlight_focus=False):
    table.setProperty("roundedSelection", True)
    delegate = _RowSelectionDelegate(table, highlight_focus)
    table.setItemDelegate(delegate)
    if highlight_focus:
        table.installEventFilter(delegate)


class _RowSelectionDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, table, highlight_focus):
        super().__init__(table)
        self.highlight_focus = highlight_focus

    def eventFilter(self, watched, event):
        if watched is self.parent():
            if event.type() in (QtCore.QEvent.Type.FocusIn, QtCore.QEvent.Type.FocusOut):
                watched.viewport().update()
            return False
        return super().eventFilter(watched, event)

    def paint(self, painter, option, index):
        if not option.state & QtWidgets.QStyle.StateFlag.State_Selected:
            super().paint(painter, option, index)
            return

        table = self.parent()
        opt = QtWidgets.QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        bounds = self._selection_rect(table, opt.rect, index)
        band = QtGui.QPainterPath()
        band.addRoundedRect(QtCore.QRectF(bounds).adjusted(2, 1, -2, -1),
                            ROW_SELECTION_RADIUS, ROW_SELECTION_RADIUS)

        painter.save()
        painter.setClipRect(opt.rect, QtCore.Qt.ClipOperation.IntersectClip)
        if opt.features & QtWidgets.QStyleOptionViewItem.ViewItemFeature.Alternate:
            painter.fillRect(opt.rect, opt.palette.alternateBase())
            opt.features &= ~QtWidgets.QStyleOptionViewItem.ViewItemFeature.Alternate
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.fillPath(band, row_selection_color(current_theme(), focused=self.highlight_focus and table.hasFocus()))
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
