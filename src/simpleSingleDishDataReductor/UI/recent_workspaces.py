"""Startup chooser for saved workspace metadata."""

from PyQt6 import QtCore, QtWidgets

from ..data.workspace import Lifecycle
from .ui_elements.row_selection import style_row_selection


class RecentWorkspacesDialog(QtWidgets.QDialog):
    def __init__(self, parent, history, records, output_directory):
        super().__init__(parent)
        self.setWindowTitle("Recent workspaces")
        self.resize(702, 340)
        self.history = history
        self.records = records
        self.record = None
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 4)
        style_row_selection(self.table, highlight_focus=True)
        self.table.setHorizontalHeaderLabels(["Last used", "Observations", "Completed", "Archive paths"])
        header = self.table.horizontalHeader()
        resize = QtWidgets.QHeaderView.ResizeMode
        header.setSectionResizeMode(resize.ResizeToContents)
        header.setSectionResizeMode(3, resize.Stretch)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self._resume)
        layout.addWidget(self.table)

        buttons = QtWidgets.QDialogButtonBox()
        role = QtWidgets.QDialogButtonBox.ButtonRole
        self.resume = buttons.addButton("Resume selected workspace", role.AcceptRole)
        self.resume.setDefault(True)
        self.resume.clicked.connect(self._resume)
        new = buttons.addButton("New empty workspace", role.RejectRole)
        new.clicked.connect(self.reject)
        self.remove = buttons.addButton("Remove from history", role.ActionRole)
        self.remove.clicked.connect(self._remove)
        layout.addWidget(buttons)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        self.table.setRowCount(len(records))
        for index, record in enumerate(records):
            workspace, _, _ = record.restore(output_directory)
            entries = workspace.entries.values()
            local = QtCore.QDateTime.fromSecsSinceEpoch(int(record.last_used.timestamp()))
            date = QtCore.QLocale().toString(local, QtCore.QLocale.FormatType.ShortFormat)
            paths = [str(entry.archive) for entry in entries]
            completed = sum(entry.status is Lifecycle.COMPLETED for entry in entries)
            for column, value in enumerate((date, len(entries), completed, " · ".join(paths))):
                item = QtWidgets.QTableWidgetItem(str(value))
                item.setToolTip("\n".join(paths))
                self.table.setItem(index, column, item)
        self.table.selectRow(0)
        self._selection_changed()

    def _selection_changed(self):
        selected = bool(self.table.selectedItems())
        self.resume.setEnabled(selected)
        self.remove.setEnabled(selected)

    def _resume(self):
        if self.table.selectedItems():
            self.record = self.records[self.table.currentRow()]
            self.accept()

    def _remove(self):
        row = self.table.currentRow()
        if not self.table.selectedItems():
            return
        try:
            self.history.remove(self.records[row].id)
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "Recent workspaces", f"Could not remove workspace history. {exc}")
            return
        del self.records[row]
        self.table.removeRow(row)
        if self.records:
            self.table.selectRow(min(row, len(self.records) - 1))
        self._selection_changed()
