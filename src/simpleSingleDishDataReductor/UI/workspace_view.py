"""Compact archive list for the shared reduction window."""

from PyQt6 import QtCore, QtWidgets

from ..data.workspace import Lifecycle
from .appearance import set_style_property
from .icons import bind_icon


STATUS_ICONS = {
    Lifecycle.NOT_STARTED: "play-solid",
    Lifecycle.IN_PROGRESS: "chart-line-solid",
    Lifecycle.COMPLETED: "check-solid",
}
STATUS_TEXT = {status.name: status.value for status in Lifecycle}
STATUS_TEXT["COMPLETED_WARNING"] = "Completed with warning"


def status_role(entry):
    return "COMPLETED_WARNING" if entry.completion_warnings else entry.status.name


class WorkspaceView(QtWidgets.QWidget):
    open_requested = QtCore.pyqtSignal(object)
    remove_requested = QtCore.pyqtSignal(object)
    add_requested = QtCore.pyqtSignal()

    def __init__(self):
        super().__init__()
        self.entries = []
        self._selection = None
        self._scroll_position = 0

        layout = QtWidgets.QVBoxLayout(self)
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Observation workspace")
        title.setObjectName("startupTitle")
        header.addWidget(title)
        header.addStretch()
        add = QtWidgets.QPushButton("Add observation archives…")
        add.setProperty("role", "primary")
        bind_icon(add, "satellite-dish-solid")
        add.clicked.connect(self.add_requested)
        header.addWidget(add)
        layout.addLayout(header)

        self.summary = QtWidgets.QLabel()
        layout.addWidget(self.summary)
        self.table = QtWidgets.QTableWidget(0, 5)
        self.table.setObjectName("workspaceTable")
        self.table.setHorizontalHeaderLabels(["Archive", "Status", "Mode", "Source", "Stage / FITS / Warning"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.resizeSection(3, 150)
        header.setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(self.table.resizeRowsToContents)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellActivated.connect(lambda *_: self._open_selected())
        layout.addWidget(self.table)

        self.detail = QtWidgets.QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail)
        controls = QtWidgets.QHBoxLayout()
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["Frequency-switch", "On-off"])
        self.mode.currentIndexChanged.connect(self._change_mode)
        self.mode_label = QtWidgets.QLabel("Observing &mode")
        self.mode_label.setBuddy(self.mode)
        controls.addWidget(self.mode_label)
        controls.addWidget(self.mode)
        controls.addStretch()
        self.remove = QtWidgets.QPushButton("&Remove entry")
        bind_icon(self.remove, "trash-can-solid")
        self.remove.clicked.connect(self._remove_selected)
        controls.addWidget(self.remove)
        self.open = QtWidgets.QPushButton()
        self.open.setProperty("role", "primary")
        self.open.clicked.connect(self._open_selected)
        controls.addWidget(self.open)
        layout.addLayout(controls)

    def set_entries(self, entries, *, select=None):
        target = self._selection if select is None else select
        self.entries = list(entries)
        with QtCore.QSignalBlocker(self.table):
            self.table.clearContents()
            self.table.setRowCount(len(self.entries))
            for row, entry in enumerate(self.entries):
                self._set_row(row, entry)
            row = next((row for row, entry in enumerate(self.entries) if entry.id == target), 0)
            if self.entries:
                self.table.setCurrentCell(row, 0)
        self.table.resizeRowsToContents()
        self._selection_changed()
        self.table.verticalScrollBar().setValue(self._scroll_position)
        counts = dict.fromkeys(STATUS_TEXT, 0)
        for entry in self.entries:
            counts[status_role(entry)] += 1
        self.summary.setText("   ·   ".join(f"{STATUS_TEXT[role]} {count}" for role, count in counts.items()))

    def remember_position(self):
        self._scroll_position = self.table.verticalScrollBar().value()

    def _set_row(self, row, entry):
        stage = entry.stage_label
        if entry.load_error:
            stage = ("Load failed · Retry available" if entry.session is None
                     else f"{stage} · Reload failed")
        elif entry.export_error:
            stage = "FITS export failed · Retry available"
        elif entry.completion_warnings:
            warnings = [f"{pol} outside calibration coverage" for pol in entry.calibration_warnings]
            if entry.grid_warning:
                warnings.append(entry.grid_warning)
            stage = " · ".join(warnings)
        elif entry.status is Lifecycle.COMPLETED:
            stage = f"FITS saved · {entry.fits_path.name}"
        texts = (entry.filename, "",
                 "On-off" if entry.on_off else "Frequency-switch", entry.source, stage)
        for column, value in enumerate(texts):
            item = QtWidgets.QTableWidgetItem(value)
            tooltip = str(entry.archive) if column == 0 else value
            if column == 4 and entry.completion_warnings:
                tooltip = "\n".join(entry.completion_warnings)
            item.setToolTip(tooltip)
            self.table.setItem(row, column, item)
        # A label gives the lifecycle its own centralized, theme-aware QSS role.
        role = status_role(entry)
        status = QtWidgets.QPushButton(STATUS_TEXT[role])
        status.setObjectName("workspaceStatus")
        status.setFlat(True)
        status.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        status.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        set_style_property(status, "lifecycle", role)
        bind_icon(status, STATUS_ICONS[entry.status])
        self.table.setCellWidget(row, 1, status)

    def _selected(self):
        row = self.table.currentRow()
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def _selection_changed(self):
        entry = self._selected()
        self._selection = entry.id if entry else None
        self.open.setEnabled(entry is not None)
        self.remove.setEnabled(entry is not None)
        self.mode.setEnabled(entry is not None and entry.session is None)
        if entry is None:
            self.open.setText("Start reduction")
            self.detail.setText("Add observation archives to begin.")
            return
        with QtCore.QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(int(entry.on_off))
        action = {
            Lifecycle.NOT_STARTED: "&Start reduction",
            Lifecycle.IN_PROGRESS: "&Resume reduction",
            Lifecycle.COMPLETED: "Re&view reduction",
        }[entry.status]
        self.open.setText("Re&try loading" if entry.load_error and entry.session is None else action)
        bind_icon(self.open, STATUS_ICONS[entry.status])
        detail = str(entry.archive)
        if entry.fits_path is not None:
            label = "Last published FITS" if entry.status is Lifecycle.IN_PROGRESS else "FITS saved to"
            detail += f"\n{label} {entry.fits_path}"
        if entry.completion_warnings:
            detail += "\n" + "\n".join(entry.completion_warnings)
        if error := entry.load_error or entry.export_error:
            detail += f"\n{error}"
        self.detail.setText(detail)

    def _change_mode(self, index):
        entry = self._selected()
        if entry is not None and entry.session is None:
            entry.on_off = bool(index)
            self._set_row(self.table.currentRow(), entry)

    def _open_selected(self):
        if entry := self._selected():
            self.open_requested.emit(entry)

    def _remove_selected(self):
        if entry := self._selected():
            self.remove_requested.emit(entry)
