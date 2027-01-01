"""In-memory observation registration and lifecycle, independent of Qt."""

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from stat import S_ISREG
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from .exports import fits_filename, reserve_fits_destination
from .session import DEFAULT_BBCS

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


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@dataclass
class ObservationEntry:
    archive: Path
    filename: str
    on_off: bool | None
    calibrate: bool
    default_bbcs: tuple[int, int]
    mode_override: bool = False
    saved_mode: dict | None = field(default=None, init=False)
    calibration_override: bool | None = field(default=None, init=False)
    id: UUID = field(default_factory=uuid4, init=False)
    session: "dataContainter | None" = field(default=None, init=False)
    stage: Stage = Stage.SCANS
    load_error: str | None = None
    export_error: str | None = None
    automation_error: str | None = field(default=None, init=False)
    automation_cancelled: bool = field(default=False, init=False)
    automation_issue: str | None = field(default=None, init=False)
    automation_mode: dict | None = field(default=None, init=False)
    fits_destination: Path | None = None
    fits_path: Path | None = field(default=None, init=False)
    historical_exports: set[Path] = field(default_factory=set, init=False)
    calibration_warnings: dict[str, str] = field(default_factory=dict, init=False)
    grid_warning: str | None = field(default=None, init=False)
    programmatic: bool = field(default=False, init=False)
    programmatic_table_calibration: bool = field(default=False, init=False)

    @property
    def mode_info(self):
        from .mode import record
        return record(self.session) if hasattr(self.session, "mode_choice") else self.saved_mode

    @property
    def completion_warnings(self) -> tuple[str, ...]:
        if self.status is not Lifecycle.COMPLETED:
            return ()
        warnings = tuple(self.calibration_warnings.values())
        return (*warnings, self.grid_warning) if self.grid_warning else warnings

    @property
    def status(self) -> Lifecycle:
        if self.fits_path is not None and (self.session is None or not self.session.revised_polarizations):
            return Lifecycle.COMPLETED
        return Lifecycle.NOT_STARTED if self.session is None else Lifecycle.IN_PROGRESS

    @property
    def archive_missing(self) -> bool:
        try:
            return not self.archive.is_file()
        except OSError:
            return True

    @property
    def can_start(self) -> bool:
        return self.status is Lifecycle.NOT_STARTED and not self.archive_missing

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
        self, loader: "Callable[[Path, bool | None, bool, tuple[int, int]], dataContainter]",
        *, on_off: bool | None = None, calibrate: bool | None = None, reload: bool = False,
    ) -> bool:
        """Bind a candidate only after loading succeeds. The loader owns error reporting."""
        if (self.session is None and self.fits_path is not None) or (self.session is not None and not reload):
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
        destination = self.fits_destination if not reload else None
        self._clear_reduction_state()
        self.fits_destination = destination
        return True

    def _clear_reduction_state(self) -> None:
        self.stage = Stage.SCANS
        self.load_error = self.export_error = None
        self.automation_cancelled = False
        self.automation_error = self.automation_issue = self.automation_mode = None
        self.fits_path = self.fits_destination = None
        self.calibration_warnings.clear()
        self.grid_warning = None
        self.programmatic = False
        self.programmatic_table_calibration = False

    def publish_fits(self, destination: Path, *, overwrite: bool, before_publish=None) -> Path:
        """Publish the current reduction and keep edits available on failure."""
        if self.status is not Lifecycle.IN_PROGRESS:
            raise ValueError("An in-progress reduction is required.")
        try:
            options = dict(overwrite=overwrite)
            if before_publish is not None:
                options["before_publish"] = before_publish
            if self.stage is Stage.FINAL and not self.session.revised_polarizations:
                path = self.session.saveReducedDataToFits(destination=destination, **options)
            elif self.session.revision_polarization is None:
                path = self.session.clearStack("RHC", export=True, destination=destination, **options)
            else:
                path = self.session.publish_revisions(destination, **options)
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
        self._input_archives: set[Path] = set()
        self._products: dict[Path, tuple[UUID, tuple[int, ...]]] = {}

    def set_default_calibration(self, calibrate: bool) -> None:
        self.default_calibrate = calibrate
        for entry in self.entries.values():
            if entry.status is Lifecycle.NOT_STARTED and entry.calibration_override is None:
                entry.calibrate = calibrate

    def set_archive_calibration(self, entry: ObservationEntry, override: bool | None) -> None:
        if entry.status is Lifecycle.NOT_STARTED:
            entry.calibration_override = override
            entry.calibrate = self.default_calibrate if override is None else override

    def add(
        self, paths: Iterable[str | Path], *, on_off: bool | None = None, bbcs: tuple[int, int] = DEFAULT_BBCS,
        calibrate: bool | None = None,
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
            self._input_archives.add(archive)
            added.append(entry)
        return added, duplicates

    def reduce(self, entry: ObservationEntry, plans=None, *, provider=None, destination: Path | None = None,
               allow_grid_mismatch=False, loader=None, checkpoint=lambda: None, progress=lambda *_: None,
               force_overwrite=False) -> Path:
        """Publish and attach a new candidate after a successful reduction."""
        if self.entries.get(entry.id) is not entry or entry.status is not Lifecycle.NOT_STARTED:
            raise ValueError("Programmatic reduction requires an uninitialized workspace entry.")

        from .programmatic import load_session

        def load():
            checkpoint()
            prepare_models = getattr(provider, "prepare_models", None)
            if prepare_models is not None:
                prepare_models()
            progress(0, "Loading archive")
            tables = provider is not None and provider.use_calibration_tables
            session = (loader or load_session)(entry.archive, entry.on_off, tables, entry.bbcs)
            if any(other.session is session for other in self.entries.values()):
                raise ValueError("The loader must return an independent reduction session.")
            return session

        session = None
        if destination is None:
            session = load()
            destination = self.output_directory / fits_filename(session.obs)
        checkpoint()
        with self._fits_publication(entry, destination, force_overwrite, checkpoint) as publication:
            destination, overwrite, before_publish = publication
            return self._reduce_candidate(
                entry, plans, provider, destination, allow_grid_mismatch,
                session if session is not None else load(), checkpoint, progress,
                before_publish=before_publish, overwrite=overwrite,
            )

    def is_input_archive(self, path: Path) -> bool:
        return path.resolve() in self._input_archives

    def _destination_state(self, entry: ObservationEntry, destination: Path, force_overwrite: bool):
        if self.is_input_archive(destination):
            raise FileExistsError(f"FITS destination belongs to an input archive: {destination}")
        try:
            info = destination.lstat()
        except FileNotFoundError:
            return None
        if not force_overwrite:
            owner = self.product_owner(destination)
            if owner is not None and owner != entry.id:
                raise FileExistsError(f"FITS destination already exists and belongs to another workspace session: "
                                      f"{destination}")
            raise FileExistsError(f"FITS destination already exists: {destination}")
        if not S_ISREG(info.st_mode) or destination.suffix.lower() != ".fits":
            raise FileExistsError(f"Force overwrite requires a regular .fits file: {destination}")
        return file_identity(info)

    @contextmanager
    def _fits_publication(self, entry, destination, force_overwrite, checkpoint=lambda: None):
        destination = Path(destination).absolute()
        destination = destination.parent.resolve() / destination.name
        with reserve_fits_destination(destination):
            initial = self._destination_state(entry, destination, force_overwrite)

            def before_publish():
                checkpoint()
                if self._destination_state(entry, destination, force_overwrite) != initial:
                    raise FileExistsError(f"FITS destination changed during reduction: {destination}")

            yield destination, initial is not None, before_publish

    def publish_fits(self, entry, destination, *, force_overwrite=False):
        """Publish a retained manual reduction under the shared FITS destination policy."""
        if self.entries.get(entry.id) is not entry:
            raise ValueError("The reduction does not belong to this workspace.")
        try:
            with self._fits_publication(entry, destination, force_overwrite) as publication:
                destination, overwrite, before_publish = publication
                path = entry.publish_fits(destination, overwrite=overwrite, before_publish=before_publish)
                self.record_product(entry, path)
        except Exception as exc:
            entry.export_error = str(exc) or type(exc).__name__
            raise
        entry.fits_destination = path
        return path

    def _reduce_candidate(self, entry, plans, provider, destination, allow_grid_mismatch,
                          session, checkpoint, progress, *, before_publish, overwrite):
        from .programmatic import prepare_reduction

        tables = provider is not None and provider.use_calibration_tables
        mismatch = prepare_reduction(session, plans, provider=provider, allow_grid_mismatch=allow_grid_mismatch,
                                     checkpoint=checkpoint, progress=progress)
        session.clearStack("RHC")
        warnings = {}
        for pol, (factor, source) in session.saved_calibration.items():
            if source is not None and source.method == "ENDPOINT" and source.coverage and source.epochs:
                lower, upper = source.coverage
                warnings[pol] = (
                    f"{pol}: MJD {source.observation_mjd:.6f} outside table coverage "
                    f"({lower:.6f}–{upper:.6f}). Applied {factor:g} Jy/K from MJD {source.epochs[0]:.6f}."
                )
        progress(95, "Publishing FITS")
        checkpoint()
        path = session.saveReducedDataToFits(destination=destination, overwrite=overwrite, before_publish=before_publish)

        entry._clear_reduction_state()
        entry.session = session
        entry.programmatic = True
        entry.programmatic_table_calibration = tables
        entry.fits_path = entry.fits_destination = Path(path)
        entry.stage = Stage.FINAL
        if mismatch is not None:
            entry.grid_warning = "LHC and RHC spectral grids differ."
        entry.calibration_warnings.update(warnings)
        self.record_product(entry, entry.fits_path)
        return entry.fits_path

    def automation_snapshot(self, entries, bbcs):
        """Create a worker-owned workspace with the original destination protections."""
        snapshot = Workspace(self.output_directory)
        snapshot._archives = self._archives.copy()
        snapshot._input_archives = self._input_archives.copy()
        snapshot._products = self._products.copy()
        for entry in entries:
            if self.entries.get(entry.id) is not entry or entry.status is not Lifecycle.NOT_STARTED:
                raise ValueError("Select uninitialized observations for automatic reduction.")
            candidate = replace(entry, default_bbcs=bbcs, load_error=None, export_error=None, fits_destination=None)
            snapshot.entries[candidate.id] = candidate
        return snapshot

    def adopt_automation(self, entry, candidate, *, identity=None):
        """Adopt a completed worker result on the workspace owner's thread."""
        if (self.entries.get(entry.id) is not entry or entry.status is not Lifecycle.NOT_STARTED
                or entry.archive != candidate.archive or candidate.status is not Lifecycle.COMPLETED):
            raise ValueError("The completed result no longer matches an uninitialized workspace entry.")
        entry._clear_reduction_state()
        entry.on_off = candidate.on_off
        entry.session = candidate.session
        entry.programmatic = True
        entry.programmatic_table_calibration = candidate.programmatic_table_calibration
        if entry.calibrate != candidate.programmatic_table_calibration:
            entry.calibrate = candidate.programmatic_table_calibration
            entry.calibration_override = None if entry.calibrate == self.default_calibrate else entry.calibrate
        entry.stage = Stage.FINAL
        entry.grid_warning = candidate.grid_warning
        entry.calibration_warnings.update(candidate.calibration_warnings)
        path = candidate.fits_path
        try:
            current_identity = file_identity(path.stat())
        except FileNotFoundError:
            return
        if identity is None or current_identity == identity:
            entry.fits_path = entry.fits_destination = path
            self.record_product(entry, path, identity=current_identity)

    def reset(self, entry: ObservationEntry) -> bool:
        """Discard the retained reduction while keeping its archive and output ownership."""
        if self.entries.get(entry.id) is not entry or entry.status is Lifecycle.NOT_STARTED:
            return False
        entry.historical_exports.update(path for path, (owner, _) in self._products.items() if owner == entry.id)
        if entry.fits_path is not None:
            entry.historical_exports.add(entry.fits_path)
        if entry.calibration_override is None and entry.calibrate != self.default_calibrate:
            entry.calibration_override = entry.calibrate
        entry.session = None
        entry.saved_mode = None
        entry._clear_reduction_state()
        return True

    def relocate(self, entry: ObservationEntry, replacement: Path) -> None:
        if self.entries.get(entry.id) is not entry or entry.session is not None or not entry.archive_missing:
            raise ValueError("Only missing archives without an active reduction can be relocated.")
        replacement = replacement.resolve()
        if not replacement.is_file():
            raise ValueError("Choose an existing observation archive.")
        if replacement in self._archives:
            raise ValueError("That archive is already in the workspace.")
        del self._archives[entry.archive]
        entry.saved_mode = None
        entry.archive = replacement
        entry.filename = replacement.name
        self._archives[replacement] = entry.id
        self._input_archives.add(replacement)
        entry.load_error = None

    def remove(self, entry: ObservationEntry) -> None:
        del self.entries[entry.id]
        del self._archives[entry.archive]

    def product_owner(self, destination: Path) -> UUID | None:
        canonical = destination.resolve()
        product = self._products.get(canonical)
        if product is not None:
            if canonical.suffix.lower() != ".fits":
                return product[0]
            try:
                if file_identity(canonical.stat()) == product[1]:
                    return product[0]
            except FileNotFoundError:
                pass
        return None

    def record_product(self, entry: ObservationEntry, destination: Path, *, identity=None) -> None:
        canonical = destination.resolve()
        old_product = self._products.get(canonical)
        previous_owner = old_product[0] if old_product is not None else None
        self._products[canonical] = entry.id, identity if identity is not None else file_identity(canonical.stat())
        paths = {canonical, destination.absolute()}
        for previous in self.entries.values():
            previous.historical_exports.difference_update(paths)
            if previous is not entry and previous.fits_path in paths:
                previous.fits_path = None
            if previous is not entry and previous.id == previous_owner and previous.fits_destination in paths:
                previous.fits_destination = None

    def product_identity(self, entry: ObservationEntry, path: Path):
        product = self._products.get(path.resolve())
        return product[1] if product is not None and product[0] == entry.id else None

    def fits_products(self, entry: ObservationEntry) -> set[Path]:
        return {path for path in entry.historical_exports if path.suffix.lower() == ".fits"} | {
            path for path, (owner, _) in self._products.items() if owner == entry.id and path.suffix.lower() == ".fits"
        }
