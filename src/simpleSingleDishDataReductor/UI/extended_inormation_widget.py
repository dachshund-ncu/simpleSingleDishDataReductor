"""Read-only observation metadata."""

from html import escape

from PyQt6 import QtCore, QtGui, QtWidgets

from .icons import bind_icon
from .ui_elements.row_selection import style_row_selection


class ObservationPropertiesDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Observation properties")
        bind_icon(self, "gears-solid", window=True)
        layout = QtWidgets.QVBoxLayout(self)
        self.table = QtWidgets.QTableWidget(0, 2, self)
        self.table.setObjectName("observationProperties")
        style_row_selection(self.table)
        self.table.setHorizontalHeaderLabels(["Property", "Value"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setTextElideMode(QtCore.Qt.TextElideMode.ElideNone)
        self.table.setWordWrap(True)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(True)
        # Measure wrapped text after the header commits the new column widths.
        header.sectionResized.connect(
            self.table.resizeRowsToContents, QtCore.Qt.ConnectionType.QueuedConnection
        )
        layout.addWidget(self.table)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        copy = buttons.addButton("Copy selection", QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)
        copy.setEnabled(False)
        self.table.itemSelectionChanged.connect(
            lambda: copy.setEnabled(bool(self.table.selectedItems()))
        )
        copy.clicked.connect(self.copy_selection)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Close).setFocus()
        self.copy_shortcut = QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Copy, self.table)
        self.copy_shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.copy_shortcut.activated.connect(self.copy_selection)

        available = self.screen().availableGeometry()
        self.resize(min(620, available.width()), min(620, available.height() - 48))

    def copy_selection(self):
        rows = {}
        for item in sorted(self.table.selectedItems(), key=lambda item: (item.row(), item.column())):
            rows.setdefault(item.row(), []).append(item.text())
        if rows:
            QtWidgets.QApplication.clipboard().setText(
                "\n".join("\t".join(cells) for cells in rows.values())
            )

    def set_scans(self, scans):
        first = scans[0]
        chronological = sorted(scans, key=lambda scan: scan.mjd)
        sections = [
            ("Observation", [
                ("Source", str(first.sourcename)),
                ("UTC start", chronological[0].isotime),
                ("UTC end", chronological[-1].isotime),
                ("Number of scans", str(len(scans))),
            ]),
            ("Source coordinates", [
                ("Right ascension (RA)", f"{first.rah:02.0f}h{first.ram:02.0f}m{first.ras:02.0f}s"),
                ("Declination (Dec)", f"{first.decd:02.0f}d{first.decm:02.0f}m{first.decs:02.0f}s"),
            ]),
            ("Telescope pointing", [
                ("Elevation angle", f"{min(s.EL for s in scans):.2f} : {max(s.EL for s in scans):.2f} deg"),
                ("Azimuth angle", f"{min(s.AZ for s in scans):.2f} : {max(s.AZ for s in scans):.2f} deg"),
            ]),
            ("Rest frequencies", [
                (f"BBC {index}", f"{frequency} MHz")
                for index, frequency in enumerate(first.rest, start=1)
            ]),
        ]
        self.table.clearSpans()
        self.table.clearContents()
        self.table.setRowCount(sum(1 + len(properties) for _, properties in sections))
        vertical = QtCore.Qt.AlignmentFlag.AlignVCenter
        row = 0
        for title, properties in sections:
            heading = QtWidgets.QTableWidgetItem(title)
            heading.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)
            font = self.table.font()
            font.setBold(True)
            heading.setFont(font)
            self.table.setItem(row, 0, heading)
            self.table.setSpan(row, 0, 1, 2)
            row += 1
            for name, value in properties:
                for column, text in enumerate((name, value)):
                    item = QtWidgets.QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                    alignment = (QtCore.Qt.AlignmentFlag.AlignRight if column and name != "Source"
                                 else QtCore.Qt.AlignmentFlag.AlignLeft)
                    if column:
                        item.setToolTip(f"<p>{escape(text)}</p>")
                    item.setTextAlignment(alignment | vertical)
                    self.table.setItem(row, column, item)
                row += 1
        self.table.resizeColumnToContents(0)
        self.table.resizeRowsToContents()
