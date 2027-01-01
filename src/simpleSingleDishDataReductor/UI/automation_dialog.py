"""Experimental automation settings and progress for the existing workspace."""

from copy import copy
from dataclasses import replace
from threading import Event

from PyQt6 import QtCore, QtWidgets

from ..data.automation import DecisionConfig
from ..data.batch import AutomationOptions, run_batch


class AutomationDialog(QtWidgets.QDialog):
    def __init__(self, parent, entries, destination, previous=None):
        super().__init__(parent)
        self.setWindowTitle("Automatic reduction (experimental)")
        layout = QtWidgets.QVBoxLayout(self)
        heading = QtWidgets.QLabel(
            f"{len(entries)} observations. FITS output folder: {destination}\n"
            "Inspect the results before scientific use."
        )
        heading.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        form = QtWidgets.QFormLayout()
        layout.addLayout(form)

        def integer(label, lo, hi, value):
            box = QtWidgets.QSpinBox()
            box.setRange(lo, hi)
            box.setValue(value)
            form.addRow(label, box)
            return box

        def decimal(label, hi, value, decimals=3):
            box = QtWidgets.QDoubleSpinBox()
            box.setRange(0, hi)
            box.setDecimals(decimals)
            box.setSingleStep(.05 if hi == 1 else 1)
            box.setValue(value)
            form.addRow(label, box)
            return box

        options = previous or AutomationOptions(entries[0].bbcs, inherit_calibration=True)
        defaults = options.policy
        self.mode = QtWidgets.QComboBox()
        self.mode.addItems(["Auto", "FS", "ON/OFF"])
        self.mode.setCurrentIndex((None, "frequency-switch", "on-off").index(options.mode if options.mode != "auto" else None))
        self.mode.setToolTip("Explicit archive settings take priority over this job default.")
        form.addRow("Default observing mode", self.mode)
        self.lhc = integer("LHC BBC slot", 1, 4, options.bbcs[0])
        self.rhc = integer("RHC BBC slot", 1, 4, options.bbcs[1])
        self.calibration = QtWidgets.QComboBox()
        self.calibration.addItems(["Use each archive's setting", "Uncalibrated (K)",
                                   "Local tables, require coverage", "Local tables, allow endpoints"])
        if not options.inherit_calibration:
            self.calibration.setCurrentIndex(
                2 + int(defaults.use_nearest_calibration) if defaults.use_calibration_tables else 1
            )
        form.addRow("Calibration", self.calibration)
        self.batch = integer("Spectra per batch", 1, 4096, options.batch_size)
        self.tsys = decimal("Maximum scan Tsys (K)", 1e6, defaults.max_tsys_k or 0)
        self.tsys.setSpecialValueText("Automatic by transition")
        self.min_span = decimal("Minimum spectral span (K)", 1e6, defaults.min_span_k, decimals=6)
        self.continuum_fraction = decimal("Minimum continuum fraction", 1, defaults.min_continuum_fraction)
        self.continuum_span = decimal("Minimum continuum span", 1, defaults.min_continuum_span)
        self.scan_order = integer("Scan baseline order", 0, 100, defaults.scan_order)
        self.final_order = integer("Final baseline order", 0, 100, defaults.final_order)
        self.edge_percent = decimal("Baseline edge exclusion per side (%)", 49.999,
                                    defaults.edge_fraction * 100)
        self.edge_percent.setToolTip("At least one channel is excluded at each end of every fit.")
        self.repair = QtWidgets.QCheckBox("Repair predicted RFI channels")
        self.repair.setChecked(defaults.repair_rfi)
        self.allow_mismatch = QtWidgets.QCheckBox("Allow index-wise pairing of different grids")
        self.allow_mismatch.setChecked(options.allow_grid_mismatch)
        self.force_overwrite = QtWidgets.QCheckBox("Force overwrite")
        self.force_overwrite.setChecked(options.force_overwrite)
        self.force_overwrite.setToolTip("Replace existing FITS files after a successful reduction. "
                                        "For shared destinations, the last successful reduction wins. "
                                        "Input archives are protected.")
        layout.addWidget(self.repair)
        layout.addWidget(self.allow_mismatch)
        layout.addWidget(self.force_overwrite)
        self.error = QtWidgets.QLabel()
        layout.addWidget(self.error)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Start automatic reduction")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        calibration = self.calibration.currentIndex()
        try:
            policy = DecisionConfig(
                max_tsys_k=self.tsys.value() or None, min_span_k=self.min_span.value(),
                min_continuum_fraction=self.continuum_fraction.value(),
                min_continuum_span=self.continuum_span.value(),
                scan_order=self.scan_order.value(), final_order=self.final_order.value(),
                repair_rfi=self.repair.isChecked(), use_calibration_tables=calibration >= 2,
                use_nearest_calibration=calibration == 3, edge_fraction=round(self.edge_percent.value() / 100, 5),
            )
            self.options = AutomationOptions(
                (self.lhc.value(), self.rhc.value()), self.batch.value(), policy,
                self.allow_mismatch.isChecked(), inherit_calibration=calibration == 0,
                force_overwrite=self.force_overwrite.isChecked(),
                mode=("auto", "frequency-switch", "on-off")[self.mode.currentIndex()],
            )
        except ValueError as exc:
            self.error.setText(str(exc))
            return
        super().accept()


class AutomationWorker(QtCore.QThread):
    progress = QtCore.pyqtSignal(object)

    def __init__(self, workspace, options, loader, parent):
        super().__init__(parent)
        self.workspace = workspace
        self.options = options
        self.loader = loader
        self.cancelled = Event()
        self.result = None
        self.error = None

    def run(self):
        def report(update):
            if update.outcome == "completed":
                # The worker may transfer this entry's product before Qt delivers the signal.
                update = replace(update, entry=copy(update.entry))
            self.progress.emit(update)

        try:
            self.result = run_batch(self.workspace, self.options, cancelled=self.cancelled,
                                    report=report, loader=self.loader)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class AutomationProgress(QtWidgets.QDialog):
    cancel_requested = QtCore.pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Automatic reduction (experimental)")
        self.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel("Overall progress"))
        self.overall = QtWidgets.QProgressBar()
        layout.addWidget(self.overall)
        self.current = QtWidgets.QLabel("Starting…")
        self.current.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.current.setWordWrap(True)
        layout.addWidget(self.current)
        self.observation = QtWidgets.QProgressBar()
        layout.addWidget(self.observation)
        self.cancel = QtWidgets.QPushButton("Cancel reduction")
        self.cancel.clicked.connect(self.reject)
        layout.addWidget(self.cancel)
        self.setMinimumWidth(420)

    def update_progress(self, update):
        self.overall.setValue(update.overall)
        self.observation.setRange(0, 0 if update.message == "Loading archive" else 100)
        self.observation.setValue(update.percent)
        if self.cancel.isEnabled():
            message = update.issue or update.message
            self.current.setText(f"{update.number}/{update.total} · {update.entry.filename}\n{message}")

    def reject(self):
        self.cancel.setEnabled(False)
        self.current.setText("Cancellation requested. Waiting for the current operation to finish…")
        self.cancel_requested.emit()
