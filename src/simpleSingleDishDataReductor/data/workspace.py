"""In-memory observation registration and lifecycle, independent of Qt."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from .dataClass import dataContainter


class Lifecycle(Enum):
    NOT_STARTED = "Not started"
    IN_PROGRESS = "In progress"
    COMPLETED = "Completed"


class Stage(Enum):
    SCANS = "Scan selection"
    SUMMARY = "Final-spectrum editing"
    FINAL = "Final spectra"


@dataclass
class ObservationEntry:
    archive: Path
    filename: str
    on_off: bool
    calibrate: bool
    default_bbcs: tuple[int, int]
    calibration_override: bool | None = field(default=None, init=False)
    id: UUID = field(default_factory=uuid4, init=False)
    session: "dataContainter | None" = field(default=None, init=False)
    stage: Stage = Stage.SCANS
    load_error: str | None = None
    export_error: str | None = None
    fits_destination: Path | None = None
    fits_path: Path | None = field(default=None, init=False)
    historical_exports: set[Path] = field(default_factory=set, init=False)
    calibration_warnings: dict[str, str] = field(default_factory=dict, init=False)
    grid_warning: str | None = field(default=None, init=False)

    @property
    def completion_warnings(self) -> tuple[str, ...]:
        if self.status is not Lifecycle.COMPLETED:
            return ()
        warnings = tuple(self.calibration_warnings.values())
        return (*warnings, self.grid_warning) if self.grid_warning else warnings

    @property
    def status(self) -> Lifecycle:
        if self.fits_path is not None and not self.session.revised_polarizations:
            return Lifecycle.COMPLETED
        return Lifecycle.NOT_STARTED if self.session is None else Lifecycle.IN_PROGRESS

    @property
    def bbcs(self) -> tuple[int, int]:
        return self.default_bbcs if self.session is None else self.session.selection.bbcs

    @property
    def source(self) -> str:
        return "" if self.session is None else str(self.session.obs.scans[0].sourcename)

    @property
    def stage_label(self) -> str:
        if self.session is None:
            return ""
        if self.stage is Stage.FINAL:
            return self.stage.value
        return f"{self.session.selection.polarization} · {self.stage.value}"

    def initialize(
        self, loader: "Callable[[Path, bool, bool, tuple[int, int]], dataContainter]",
        *, on_off: bool | None = None, calibrate: bool | None = None, reload: bool = False,
    ) -> bool:
        """Bind a candidate only after loading succeeds. The loader owns error reporting."""
        if self.session is not None and not reload:
            return False
        mode = self.on_off if on_off is None else on_off
        automatic = self.calibrate if calibrate is None else calibrate
        try:
            candidate = loader(self.archive, mode, automatic, self.bbcs)
        except Exception as exc:
            self.load_error = str(exc) or type(exc).__name__
            raise
        self.session = candidate
        self.on_off = mode
        self.calibrate = automatic
        self._clear_reduction_state()
        return True

    def _clear_reduction_state(self) -> None:
        self.stage = Stage.SCANS
        self.load_error = self.export_error = None
        self.fits_path = self.fits_destination = None
        self.calibration_warnings.clear()
        self.grid_warning = None

    def publish_fits(self, destination: Path, *, overwrite: bool) -> Path:
        """Finalize RHC and publish as one operation, keeping it editable on failure."""
        if self.status is not Lifecycle.IN_PROGRESS:
            raise ValueError("An in-progress reduction is required.")
        try:
            if self.session.revision_polarization is None:
                path = self.session.clearStack("RHC", export=True, destination=destination, overwrite=overwrite)
            else:
                path = self.session.publish_revisions(destination, overwrite=overwrite)
        except Exception as exc:
            self.export_error = str(exc) or type(exc).__name__
            raise
        self.fits_path = Path(path).absolute()
        self.export_error = None
        self.stage = Stage.FINAL
        return self.fits_path


class Workspace:
    def __init__(self, output_directory: Path, *, calibrate: bool = True):
        self.output_directory = output_directory.absolute()
        self.default_calibrate = calibrate
        self.entries: dict[UUID, ObservationEntry] = {}
        self._archives: dict[Path, UUID] = {}
        self._products: dict[Path, UUID] = {}

    def set_default_calibration(self, calibrate: bool) -> None:
        self.default_calibrate = calibrate
        for entry in self.entries.values():
            if entry.session is None and entry.calibration_override is None:
                entry.calibrate = calibrate

    def set_archive_calibration(self, entry: ObservationEntry, override: bool | None) -> None:
        if entry.session is None:
            entry.calibration_override = override
            entry.calibrate = self.default_calibrate if override is None else override

    def add(
        self, paths: Iterable[str | Path], *, on_off: bool, bbcs: tuple[int, int], calibrate: bool | None = None,
    ) -> tuple[list[ObservationEntry], list[Path]]:
        added, duplicates = [], []
        automatic = self.default_calibrate if calibrate is None else calibrate
        for filename in paths:
            original = Path(filename)
            try:
                archive = original.resolve()
            except (OSError, RuntimeError):
                # Let the reader report an inaccessible path when the entry is opened.
                archive = original.absolute()
            if archive in self._archives:
                duplicates.append(original)
                continue
            entry = ObservationEntry(archive, original.name, on_off, automatic, bbcs)
            if calibrate is not None and calibrate != self.default_calibrate:
                entry.calibration_override = calibrate
            self.entries[entry.id] = entry
            self._archives[archive] = entry.id
            added.append(entry)
        return added, duplicates

    def reset(self, entry: ObservationEntry) -> bool:
        """Discard the retained reduction while keeping its archive and output ownership."""
        if self.entries.get(entry.id) is not entry or entry.session is None:
            return False
        entry.historical_exports.update(path for path, owner in self._products.items() if owner == entry.id)
        if entry.fits_path is not None:
            entry.historical_exports.add(entry.fits_path)
        if entry.calibration_override is None and entry.calibrate != self.default_calibrate:
            entry.calibration_override = entry.calibrate
        entry.session = None
        entry._clear_reduction_state()
        return True

    def remove(self, entry: ObservationEntry) -> None:
        del self.entries[entry.id]
        del self._archives[entry.archive]

    def product_owner(self, destination: Path) -> UUID | None:
        return self._products.get(destination.resolve())

    def record_product(self, entry: ObservationEntry, destination: Path) -> None:
        canonical = destination.resolve()
        self._products[canonical] = entry.id
        entry.historical_exports.discard(canonical)
        entry.historical_exports.discard(destination.absolute())
