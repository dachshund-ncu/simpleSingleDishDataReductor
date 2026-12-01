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
    id: UUID = field(default_factory=uuid4, init=False)
    session: "dataContainter | None" = field(default=None, init=False)
    stage: Stage = Stage.SCANS
    load_error: str | None = None
    export_error: str | None = None
    fits_destination: Path | None = None
    fits_path: Path | None = field(default=None, init=False)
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
        self.stage = Stage.SCANS
        self.load_error = self.export_error = None
        self.fits_path = self.fits_destination = None
        self.calibration_warnings.clear()
        self.grid_warning = None
        return True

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
    def __init__(self, output_directory: Path):
        self.output_directory = output_directory.absolute()
        self.entries: dict[UUID, ObservationEntry] = {}
        self._archives: dict[Path, UUID] = {}
        self._products: dict[Path, UUID] = {}

    def add(
        self, paths: Iterable[str | Path], *, on_off: bool, calibrate: bool, bbcs: tuple[int, int],
    ) -> tuple[list[ObservationEntry], list[Path]]:
        added, duplicates = [], []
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
            entry = ObservationEntry(archive, original.name, on_off, calibrate, bbcs)
            self.entries[entry.id] = entry
            self._archives[archive] = entry.id
            added.append(entry)
        return added, duplicates

    def remove(self, entry: ObservationEntry) -> None:
        del self.entries[entry.id]
        del self._archives[entry.archive]

    def product_owner(self, destination: Path) -> UUID | None:
        return self._products.get(destination.resolve())

    def record_product(self, entry: ObservationEntry, destination: Path) -> None:
        self._products[destination.resolve()] = entry.id
