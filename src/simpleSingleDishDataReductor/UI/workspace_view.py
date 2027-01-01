"""Compact archive list for the shared reduction window."""

from PyQt6 import QtCore, QtSvgWidgets, QtWidgets

from ..data.mode import LABELS, details
from ..data.workspace import Lifecycle, Stage
from .appearance import set_style_property
from .icons import application_icon_svg, bind_icon
from .ui_elements.custom_widget import Panel
from .ui_elements.row_selection import style_row_selection


STATUS_ICONS = {
    Lifecycle.NOT_STARTED: "play-solid",
    Lifecycle.IN_PROGRESS: "chart-line-solid",
    Lifecycle.COMPLETED: "check-solid",
}
STATUS_TEXT = {status.name: status.value for status in Lifecycle}
STATUS_TEXT["COMPLETED_WARNING"] = "Completed with warning"

OPEN_LABELS = {
    Lifecycle.NOT_STARTED: "&Start reduction",
    Lifecycle.IN_PROGRESS: "&Resume reduction",
    Lifecycle.COMPLETED: "Re&view reduction",
}


def status_role(entry):
    return "COMPLETED_WARNING" if entry.completion_warnings else entry.status.name


def _branding_header(spacing):
    header = QtWidgets.QWidget()
    header.setObjectName("applicationBrandingHeader")
    layout = QtWidgets.QHBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)

    logo = QtSvgWidgets.QSvgWidget(header)
    logo.setObjectName("applicationBrandingLogo")
    logo.setFixedSize(46, 46)
    if svg := application_icon_svg():
        logo.load(QtCore.QByteArray(svg))
        logo.renderer().setAspectRatioMode(QtCore.Qt.AspectRatioMode.KeepAspectRatio)
    logo.setVisible(logo.renderer().isValid())
    layout.addWidget(logo)

    text = QtWidgets.QVBoxLayout()
    text.setSpacing(2)
    for label_text, name in (("SSDDR", "applicationBrandingTitle"),
                             ("Simple single-dish data reduction tool", "applicationBrandingSubtitle")):
        label = QtWidgets.QLabel(label_text)
        label.setObjectName(name)
        text.addWidget(label)
    layout.addLayout(text)
    layout.addStretch()
    return header


class _WorkspaceActionButton(QtWidgets.QPushButton):
    # Qt adds 4 px between a push button's icon and text. A third-em space
    # increases the gap without changing the label or its keyboard mnemonic.
    _icon_gap = "\u2004"

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(size.width() + self.fontMetrics().horizontalAdvance(self._icon_gap))
        return size

    def paintEvent(self, event):
        option = QtWidgets.QStyleOptionButton()
        self.initStyleOption(option)
        option.text = self._icon_gap + option.text
        painter = QtWidgets.QStylePainter(self)
        painter.drawControl(QtWidgets.QStyle.ControlElement.CE_PushButton, option)


def needs_review(entry):
    return bool(entry.automation_error or entry.load_error or entry.export_error
                or entry.completion_warnings or entry.archive_missing)


class WorkspaceView(QtWidgets.QWidget):
    CALIBRATION_COLUMN = 5

    open_requested = QtCore.pyqtSignal(object)
    remove_requested = QtCore.pyqtSignal(object)
    reset_requested = QtCore.pyqtSignal(object)
    changed = QtCore.pyqtSignal()
    relocate_requested = QtCore.pyqtSignal(object)
    add_requested = QtCore.pyqtSignal()
    automation_requested = QtCore.pyqtSignal(object)

    def __init__(self, workspace):
        super().__init__()
        self.setObjectName("observationWorkspace")
        self.workspace = workspace
        self.entries = []
        self._selection = None
        self._scroll_position = 0

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 18, 0, 24)
        outer.setSpacing(16)
        branding = QtWidgets.QVBoxLayout()
        branding.setContentsMargins(24, 0, 24, 0)
        branding.addWidget(_branding_header(outer.spacing()))
        outer.addLayout(branding)
        content = QtWidgets.QVBoxLayout()
        content.setContentsMargins(12, 0, 12, 0)
        content.setSpacing(12)
        outer.addLayout(content, 1)
        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Observation workspace")
        title.setObjectName("startupTitle")
        header.addWidget(title)
        header.addStretch()
        add = QtWidgets.QPushButton("Add observation archives…")
        add.setProperty("role", "primary")
        bind_icon(add, "satellite-dish-solid", on_accent=True)
        add.clicked.connect(self.add_requested)
        header.addWidget(add)
        content.addLayout(header)

        panel = Panel()
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        content.addWidget(panel, 1)

        self.disable_calibration = QtWidgets.QCheckBox("Disable automatic calibration")
        self.disable_calibration.setObjectName("workspaceCalibrationDefault")
        self.disable_calibration.setChecked(not workspace.default_calibrate)
        self.disable_calibration.setToolTip("Default for unstarted archives. Archive overrides take precedence.")
        self.disable_calibration.toggled.connect(self._change_default_calibration)
        calibration_controls = QtWidgets.QHBoxLayout()
        calibration_controls.addWidget(self.disable_calibration)
        self.reset_calibration = QtWidgets.QPushButton("Use workspace calibration default")
        self.reset_calibration.setToolTip("Clear the selected archive's calibration override.")
        self.reset_calibration.clicked.connect(self._reset_archive_calibration)
        self.reset_calibration.hide()
        calibration_controls.addWidget(self.reset_calibration)
        calibration_controls.addStretch()
        layout.addLayout(calibration_controls)
        self.summary = QtWidgets.QLabel()
        filters = QtWidgets.QHBoxLayout()
        self.summary.setWordWrap(True)
        filters.addWidget(self.summary, 1)
        self.all_observations = QtWidgets.QRadioButton("All observations")
        self.needs_review = QtWidgets.QRadioButton("Needs review")
        self.all_observations.setChecked(True)
        self.needs_review.setToolTip("Show warnings, errors and cancellations. Reduce all still uses the whole workspace.")
        self.needs_review.toggled.connect(self._filter_entries)
        filters.addWidget(self.all_observations)
        filters.addWidget(self.needs_review)
        layout.addLayout(filters)
        self.batch_summary = QtWidgets.QLabel()
        self.batch_summary.setWordWrap(True)
        self.batch_summary.hide()
        layout.addWidget(self.batch_summary)
        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setObjectName("workspaceTable")
        style_row_selection(self.table, highlight_focus=True)
        self.table.setHorizontalHeaderLabels(
            ["Archive", "Status", "Mode", "Source", "Stage / FITS / Warning", "Auto calibration"]
        )
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(True)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, self.CALIBRATION_COLUMN):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.resizeSection(3, 150)
        header.setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(
            self.table.resizeRowsToContents, QtCore.Qt.ConnectionType.QueuedConnection
        )
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellActivated.connect(self._activate_cell)
        self.table.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_entry_menu)
        self.table.itemChanged.connect(self._change_archive_calibration)
        layout.addWidget(self.table)

        self.detail = QtWidgets.QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail)
        mode_controls = QtWidgets.QHBoxLayout()
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["FS", "ON/OFF", "Auto", "Use job default (Auto)"])
        self.mode.currentIndexChanged.connect(self._change_mode)
        self.mode_label = QtWidgets.QLabel("Observing &mode")
        self.mode_label.setBuddy(self.mode)
        self.diagnostics = QtWidgets.QPushButton("Review issue")
        self.diagnostics.clicked.connect(self._review_issue)
        mode_controls.addWidget(self.diagnostics)
        mode_controls.addWidget(self.mode_label)
        mode_controls.addWidget(self.mode)
        mode_controls.addStretch()
        layout.addLayout(mode_controls)

        actions = QtWidgets.QWidget()
        actions.setObjectName("workspaceActions")
        controls = QtWidgets.QHBoxLayout(actions)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        controls.addStretch()
        self._automation_running = False
        self.automate_all = _WorkspaceActionButton("Auto reduce all")
        bind_icon(self.automate_all, "bolt-solid")
        self.automate_all.setToolTip("Run automatic reduction on all available unstarted archives.")
        self.automate_all.clicked.connect(self._automate_all)
        controls.addWidget(self.automate_all)
        self.automate = _WorkspaceActionButton("Auto reduce selected")
        bind_icon(self.automate, "bolt-solid")
        self.automate.setToolTip("Run experimental automatic reduction on the selected unstarted archives.")
        self.automate.clicked.connect(self._automate_selected)
        controls.addWidget(self.automate)
        self.remove = _WorkspaceActionButton("&Remove entry")
        bind_icon(self.remove, "trash-can-solid")
        self.remove.clicked.connect(self._remove_selected)
        controls.addWidget(self.remove)
        self.open = _WorkspaceActionButton()
        self.open.setProperty("role", "primary")
        bind_icon(self.open, STATUS_ICONS[Lifecycle.NOT_STARTED], on_accent=True)
        self.open.clicked.connect(self._open_selected)
        controls.addWidget(self.open)
        layout.addWidget(actions)
        retention = QtWidgets.QLabel("Drafts last until you quit. Recent workspaces can locate saved FITS files only.")
        retention.setWordWrap(True)
        layout.addWidget(retention)

    def _filter_entries(self):
        self.set_entries(self.workspace.entries.values())

    def set_entries(self, entries, *, select=None):
        target = self._selection if select is None else select
        all_entries = list(entries)
        problems = [entry for entry in all_entries if needs_review(entry)]
        self.needs_review.setText(f"Needs review ({len(problems)})")
        self.entries = problems if self.needs_review.isChecked() else all_entries
        with QtCore.QSignalBlocker(self.table):
            self.table.clearSelection()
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
        for entry in all_entries:
            counts[status_role(entry)] += 1
        self.summary.setText("   ·   ".join(f"{STATUS_TEXT[role]} {count}" for role, count in counts.items()))

    def remember_position(self):
        self._scroll_position = self.table.verticalScrollBar().value()

    def _set_row(self, row, entry):
        stage = entry.stage_label
        if entry.automation_error:
            if entry.automation_cancelled:
                stage = "No product published"
            else:
                stage = entry.automation_issue or entry.automation_error.split(" · ")[-1][:100]
        elif entry.load_error:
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
        elif entry.stage is Stage.FINAL:
            stage = "Final spectra · Publish FITS"
        elif entry.status is Lifecycle.NOT_STARTED and entry.historical_exports:
            stage = "Historical exports"
        if entry.archive_missing:
            stage = f"Missing archive · {stage}" if stage else "Missing archive"
        info = entry.automation_mode or entry.mode_info
        label = info["label"] if info else "Unresolved" if entry.automation_error or entry.load_error else LABELS[entry.on_off]
        texts = (entry.filename, "", label, entry.source, stage)
        for column, value in enumerate(texts):
            item = QtWidgets.QTableWidgetItem(value)
            tooltip = str(entry.archive) if column == 0 else value
            if column == 2 and info and "detection" in info:
                tooltip = details(info)
            if column == 4 and entry.completion_warnings:
                tooltip = "\n".join(entry.completion_warnings)
            item.setToolTip(tooltip)
            self.table.setItem(row, column, item)
        # A label gives the lifecycle its own centralized, theme-aware QSS role.
        role = status_role(entry)
        status_text = STATUS_TEXT[role]
        if entry.automation_error:
            status_text = "Cancelled" if entry.automation_cancelled else "Auto failed"
        status = QtWidgets.QPushButton(status_text)
        status.setObjectName("workspaceStatus")
        status.setFlat(True)
        status.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        status.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        set_style_property(status, "lifecycle", role)
        bind_icon(status, STATUS_ICONS[entry.status])
        self.table.setCellWidget(row, 1, status)
        self._set_calibration_cell(row, entry)

    def _set_calibration_cell(self, row, entry):
        flags = QtCore.Qt.ItemFlag
        state = "On" if entry.calibrate else "Off"
        with QtCore.QSignalBlocker(self.table):
            item = self.table.item(row, self.CALIBRATION_COLUMN)
            if item is None:
                item = QtWidgets.QTableWidgetItem()
                self.table.setItem(row, self.CALIBRATION_COLUMN, item)
            item.setText(state)
            item.setFlags(flags.ItemIsEnabled | flags.ItemIsSelectable)
            if entry.status is Lifecycle.NOT_STARTED:
                item.setFlags(item.flags() | flags.ItemIsUserCheckable)
                item.setCheckState(QtCore.Qt.CheckState.Checked if entry.calibrate else QtCore.Qt.CheckState.Unchecked)
                setting = "Workspace default" if entry.calibration_override is None else "Archive override"
            else:
                item.setData(QtCore.Qt.ItemDataRole.CheckStateRole, None)
                setting = "Set when the reduction started"
            item.setToolTip(f"Automatic calibration {state.lower()} · {setting}")

    def _change_default_calibration(self, disabled):
        self.workspace.set_default_calibration(not disabled)
        for row, entry in enumerate(self.entries):
            self._set_calibration_cell(row, entry)
        self._selection_changed()
        self.changed.emit()

    def _change_archive_calibration(self, item):
        if item.column() != self.CALIBRATION_COLUMN:
            return
        entry = self.entries[item.row()]
        if entry.status is not Lifecycle.NOT_STARTED:
            return
        enabled = item.checkState() == QtCore.Qt.CheckState.Checked
        self.workspace.set_archive_calibration(entry, enabled)
        self._set_calibration_cell(item.row(), entry)
        self._selection_changed()
        self.changed.emit()

    def _reset_archive_calibration(self):
        if entry := self._selected():
            self.workspace.set_archive_calibration(entry, None)
            self._set_calibration_cell(self.table.currentRow(), entry)
            self._selection_changed()
            self.changed.emit()

    def _selected(self):
        row = self.table.currentRow()
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def _unstarted_selection(self):
        rows = sorted(index.row() for index in self.table.selectionModel().selectedRows())
        return [self.entries[row] for row in rows if self.entries[row].can_start]

    def _automate_selected(self):
        entries = self._unstarted_selection()
        if entries:
            self.automation_requested.emit(entries)

    def _automate_all(self):
        entries = [entry for entry in self.workspace.entries.values() if entry.can_start]
        if entries:
            self.automation_requested.emit(entries)

    def set_automation_running(self, running):
        self._automation_running = running
        self._update_automation_actions()

    def _update_automation_actions(self):
        self.automate.setEnabled(not self._automation_running and bool(self._unstarted_selection()))
        self.automate_all.setEnabled(not self._automation_running and any(entry.can_start for entry in self.workspace.entries.values()))

    def _selection_changed(self):
        entry = self._selected()
        self._selection = entry.id if entry else None
        missing = entry is not None and entry.session is None and entry.archive_missing
        self.open.setEnabled(entry is not None and (entry.session is not None or
                                                     entry.status is Lifecycle.NOT_STARTED or missing))
        self.remove.setEnabled(entry is not None)
        self.diagnostics.setVisible(entry is not None and needs_review(entry))
        self.diagnostics.setText("Review " + entry.automation_issue.split(" · ")[0]
                                 if entry and entry.automation_issue else "Review issue")
        self._update_automation_actions()
        uninitialized = entry is not None and entry.status is Lifecycle.NOT_STARTED
        self.mode.setEnabled(uninitialized)
        self.reset_calibration.setVisible(uninitialized and entry.calibration_override is not None)
        if entry is None:
            self.open.setText("Start reduction")
            self.detail.setText("No observations need review." if self.needs_review.isChecked()
                                else "Add observation archives to begin.")
            return
        with QtCore.QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(int(entry.on_off) if entry.on_off is not None else 2 if entry.mode_override else 3)
        label = "Re&try loading" if entry.load_error and entry.session is None else OPEN_LABELS[entry.status]
        if entry.status is Lifecycle.COMPLETED and entry.session is None:
            label = "FITS saved"
        self.open.setText("Locate archive…" if missing else label)
        icon = "satellite-dish-solid" if missing else STATUS_ICONS[entry.status]
        bind_icon(self.open, icon, on_accent=True)
        detail = str(entry.archive)
        if entry.archive_missing:
            detail += "\nArchive missing. Relocate it or remove the entry."
        if entry.status is Lifecycle.COMPLETED and entry.session is None:
            detail += "\nRestored from workspace history. Reset reduction to reduce this archive again."
        if entry.fits_path is not None:
            label = "Last published FITS" if entry.status is Lifecycle.IN_PROGRESS else "FITS saved to"
            detail += f"\n{label} {entry.fits_path}"
        if entry.historical_exports:
            detail += "".join(f"\nHistorical export: {path}" for path in sorted(entry.historical_exports))
        if entry.completion_warnings:
            detail += "\n" + "\n".join(entry.completion_warnings)
        if error := entry.load_error or entry.export_error:
            detail += f"\n{error}"
        self.detail.setText(detail)

    def _review_issue(self):
        entry = self._selected()
        if entry is None:
            return
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(entry.filename)
        layout = QtWidgets.QVBoxLayout(dialog)
        text = QtWidgets.QPlainTextEdit()
        text.setReadOnly(True)
        lines = [entry.filename, entry.automation_issue, entry.automation_error,
                 entry.load_error, entry.export_error, *entry.completion_warnings]
        if entry.archive_missing:
            lines.append("Archive missing. Locate it before starting.")
        if entry.automation_error and not entry.automation_cancelled:
            lines.append("The failed attempt has no editable draft. Start manual reduction from LHC.")
        text.setPlainText("\n\n".join(line.replace("; pair ", "\npair ") for line in lines if line))
        layout.addWidget(text)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(740, 460)
        dialog.exec()
        dialog.deleteLater()

    def _change_mode(self, index):
        entry = self._selected()
        if entry is not None and entry.status is Lifecycle.NOT_STARTED:
            entry.on_off = (False, True, None, None)[index]
            entry.mode_override = index != 3
            entry.saved_mode = None
            self._set_row(self.table.currentRow(), entry)
            self.changed.emit()

    def _show_entry_menu(self, position):
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        entry = self.entries[index.row()]
        self.table.setCurrentCell(index.row(), index.column())
        menu = QtWidgets.QMenu(self.table)
        open_action = None
        if entry.session is not None or entry.can_start:
            open_action = menu.addAction(OPEN_LABELS[entry.status])
            bind_icon(open_action, STATUS_ICONS[entry.status])
        relocate = None
        if entry.session is None and entry.archive_missing:
            relocate = menu.addAction("Relocate missing archive…")
        menu.addSeparator()
        reset = menu.addAction("Reset reduction")
        reset.setEnabled(entry.status is not Lifecycle.NOT_STARTED)
        bind_icon(reset, "rotate-left-solid")
        remove = menu.addAction("Remove from workspace")
        bind_icon(remove, "trash-can-solid")

        action = menu.exec(self.table.viewport().mapToGlobal(position))
        menu.deleteLater()
        if action is None:
            return
        if action is open_action:
            self.open_requested.emit(entry)
        elif action is relocate:
            self.relocate_requested.emit(entry)
        elif action is reset and reset.isEnabled():
            self.reset_requested.emit(entry)
        elif action is remove:
            self.remove_requested.emit(entry)

    def _activate_cell(self, _row, column):
        if column != self.CALIBRATION_COLUMN:
            self._open_selected()

    def _open_selected(self):
        if self.open.isEnabled() and (entry := self._selected()):
            if entry.session is None and entry.archive_missing:
                self.relocate_requested.emit(entry)
            else:
                self.open_requested.emit(entry)

    def _remove_selected(self):
        if entry := self._selected():
            self.remove_requested.emit(entry)
