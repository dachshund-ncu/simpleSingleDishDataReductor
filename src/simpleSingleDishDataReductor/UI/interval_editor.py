"""Edit graph coordinates without rounding or converting channel/velocity bounds."""

from math import isfinite

from PyQt6 import QtCore, QtGui, QtWidgets

from .ui_elements.customButton import custom_button
from .workspace_state import restore_fields, save_fields


class Bound(QtWidgets.QLineEdit):
    def __init__(self, value):
        super().__init__("" if value is None else str(value))
        validator = QtGui.QDoubleValidator(self)
        locale = QtCore.QLocale.c()
        locale.setNumberOptions(QtCore.QLocale.NumberOption.RejectGroupSeparator)
        validator.setLocale(locale)
        self.setValidator(validator)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)

    def event(self, event):
        if event.type() == QtCore.QEvent.Type.ShortcutOverride:
            event.accept()  # Digits and arrows belong to this field, not the reduction shortcuts.
            return True
        return super().event(event)

    def number(self):
        if self.hasAcceptableInput():
            value = float(self.text())
            if isfinite(value):
                return value
        return None


class IntervalEditor(QtWidgets.QWidget):
    """The reduction widget owns the draft, including a pending first click."""

    def __init__(self, owner, figure, fit_field, unit, apply_fit):
        super().__init__()
        self.owner = owner
        self.figure = figure
        self.fit_field = fit_field
        self.unit = unit
        self.apply_fit = apply_fit
        self.toggle = custom_button("Interval bounds…")
        self.toggle.clicked.connect(self.open)
        self.title = QtWidgets.QLabel()
        self.title.setWordWrap(True)
        self.rows = []
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.addWidget(self.title, 0, 0, 1, 3)
        for column, name in enumerate(("First", "Last")):
            self.grid.addWidget(QtWidgets.QLabel(name), 1, column)
            self.grid.setColumnStretch(column, 1)
        self.add = custom_button("Add numerical interval")
        self.add.clicked.connect(lambda: self.append())
        self.cancel = custom_button("Cancel interval edits")
        self.cancel.clicked.connect(self.revert)
        QtGui.QShortcut(QtGui.QKeySequence("Escape"), self, activated=self.revert,
                        context=QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.hide()

    def reset(self):
        self.hide()
        self.toggle.setVisible(self.owner.polyFitMode or self.owner.removeChannelsMode)

    def open(self):
        owner = self.owner
        self.fit = owner.polyFitMode
        self.field = self.fit_field if self.fit else "removeChannelsTab"
        self.done = "fitDone" if self.fit else "removeDone"
        self.snapshot = save_fields(owner, (self.field, self.done, "tmpChans", "clickedOnce"))
        self.lines = self.figure.selection_lines()
        self.toggle.hide()
        self.show()
        self._load_rows()
        (self.rows[0][0] if self.rows else self.add).setFocus()

    def revert(self):
        restore_fields(self.owner, self.snapshot)
        self.figure.clearVlines()
        for value, role in self.lines:
            self.figure.drawVline(value, role)
        self.reset()
        self.toggle.setFocus()

    def _load_rows(self):
        for row in self.rows:
            for widget in row:
                self.grid.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
        self.rows.clear()
        if not getattr(self.owner, self.done):
            for first, last in getattr(self.owner, self.field):
                self._create_row(first, last)
        if self.owner.clickedOnce:
            self._create_row(self.owner.tmpChans[0], None)
        self._layout_rows()

    def append(self, first=None):
        self._create_row(first, None)
        self._layout_rows()
        if first is None:
            self.rows[-1][0].setFocus()

    def _create_row(self, first, last):
        row = Bound(first), Bound(last), QtWidgets.QPushButton("×")
        self.rows.append(row)
        for field in row[:2]:
            field.textChanged.connect(self._update)
            field.returnPressed.connect(self._apply)
        row[2].clicked.connect(lambda: self._remove(row))

    def _layout_rows(self):
        tool = "Continuum" if self.fit else "Removal"
        self.title.setText(f"{tool} · {self.unit}")
        previous = None
        for index, row in enumerate(self.rows, 1):
            for col, (widget, name) in enumerate(zip(row, ("First", "Last", "Remove"))):
                widget.setAccessibleName(f"Interval {index}, {name}")
                self.grid.addWidget(widget, index + 1, col)
                if previous:
                    self.setTabOrder(previous, widget)
                previous = widget
        self.grid.addWidget(self.add, len(self.rows) + 2, 0, 1, 3)
        self.grid.addWidget(self.cancel, len(self.rows) + 3, 0, 1, 3)
        if previous:
            self.setTabOrder(previous, self.add)
        self.setTabOrder(self.add, self.cancel)

    def _remove(self, row):
        self.rows.remove(row)
        for widget in row:
            self.grid.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self._layout_rows()
        self._update()
        self.add.setFocus()

    def _update(self):
        completed = []
        self.figure.clearVlines()
        self.owner.tmpChans = []
        for first, last, _ in self.rows:
            pair = [first.number(), last.number()]
            for value in pair:
                if value is not None:
                    self.figure.drawVline(value, "accepted" if self.fit else "removal")
            if None not in pair:
                completed.append(pair)
            elif pair[0] is not None:
                self.owner.tmpChans = pair[:1]
        self.owner.clickedOnce = bool(self.owner.tmpChans)
        setattr(self.owner, self.field, completed)
        setattr(self.owner, self.done, False)

    def complete(self):
        if self.isHidden():
            return True
        if not self.fit and not self.rows:
            self.add.setFocus()
            return False
        for row in self.rows:
            for field in row[:2]:
                if field.number() is None:
                    field.setFocus()
                    return False
        return True

    def click(self, value):
        """Fill an unfinished numerical row before appending another pair."""
        owner = self.owner
        if not owner.polyFitMode and not owner.removeChannelsMode:
            return
        if self.isHidden():
            fit = owner.polyFitMode
            field = self.fit_field if fit else "removeChannelsTab"
            done = "fitDone" if fit else "removeDone"
            if getattr(owner, done):
                setattr(owner, field, [])
                setattr(owner, done, False)
            owner.tmpChans.append(value)
            if owner.clickedOnce:
                getattr(owner, field).append(owner.tmpChans)
                owner.tmpChans = []
            owner.clickedOnce = not owner.clickedOnce
            self.figure.drawVline(value, "accepted" if fit else "removal")
            return
        for row in self.rows:
            for field in row[:2]:
                if field.number() is None:
                    field.setText(str(value))
                    return
        self.append(value)
        self._update()

    def _apply(self):
        if self.complete():
            (self.apply_fit if self.fit else self.owner.performRemoval).click()

    def keyPressEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.revert()
        else:
            super().keyPressEvent(event)
