"""Sequential experimental automation shared by the GUI worker and headless CLI."""

from dataclasses import dataclass, replace
from threading import Event

from .automation import DecisionConfig, DecisionProvider
from .programmatic import load_session
from .workspace import ObservationEntry


@dataclass(frozen=True)
class AutomationOptions:
    bbcs: tuple[int, int] = (3, 2)
    batch_size: int = 32
    policy: DecisionConfig = DecisionConfig()
    allow_grid_mismatch: bool = False
    inherit_calibration: bool = False
    force_overwrite: bool = False

    def __post_init__(self):
        if self.batch_size < 1:
            raise ValueError("Inference batch size must be positive.")


class ReductionCancelled(Exception):
    """The current candidate reached a cooperative cancellation boundary."""


@dataclass(frozen=True)
class BatchUpdate:
    entry: ObservationEntry
    number: int
    total: int
    percent: int
    message: str
    outcome: str | None = None

    @property
    def overall(self):
        return ((self.number - 1) * 100 + self.percent) // self.total


@dataclass(frozen=True)
class BatchResult:
    completed: int
    failed: int
    cancelled: bool


def output_name(archive):
    name = archive.name
    for suffix in (".tar.bz2", ".tbz2", ".bz2"):
        if name.casefold().endswith(suffix):
            return name[:-len(suffix)] + ".fits"
    return name + ".fits"


def run_batch(workspace, options, *, cancelled: Event, report, loader=None):
    """Run one candidate at a time and report failures without stopping later work."""
    entries = tuple(workspace.entries.values())
    inputs = {entry.archive for entry in entries}
    published = set()
    completed = failed = 0

    def checkpoint():
        if cancelled.is_set():
            raise ReductionCancelled

    def load_candidate(*args):
        session = (loader or load_session)(*args)
        session.set_edge_fraction(options.policy.edge_fraction)
        return session

    provider = DecisionProvider(options.policy, batch_size=options.batch_size, checkpoint=checkpoint)
    bundle = model_error = None
    if entries:
        try:
            checkpoint()
            bundle = provider.prepare_models()
        except ReductionCancelled:
            return BatchResult(completed, failed, True)
        except Exception as exc:
            model_error = str(exc) or type(exc).__name__
    for number, entry in enumerate(entries, start=1):
        if cancelled.is_set():
            return BatchResult(completed, failed, True)
        percent_done = 0

        def progress(percent, message, outcome=None):
            nonlocal percent_done
            percent_done = percent
            report(BatchUpdate(entry, number, len(entries), percent, message, outcome))

        provider.config = (
            replace(options.policy, use_calibration_tables=entry.calibrate, use_nearest_calibration=False)
            if options.inherit_calibration else options.policy
        )
        if model_error is not None:
            failed += 1
            progress(100, model_error, "failed")
            continue
        message = f"Starting reduction · model bundle {bundle.identity.version}" if bundle else "Starting reduction"
        progress(0, message)
        try:
            destination = workspace.output_directory / output_name(entry.archive)
            canonical = destination.resolve()
            if canonical in inputs or canonical in published:
                raise FileExistsError(f"FITS destination conflicts with an input or a completed batch output: {destination}")
            path = workspace.reduce(
                entry, provider=provider, destination=destination, force_overwrite=options.force_overwrite,
                allow_grid_mismatch=options.allow_grid_mismatch, loader=load_candidate,
                checkpoint=checkpoint, progress=progress,
            )
        except ReductionCancelled:
            progress(percent_done, "Cancelled before publication", "cancelled")
            return BatchResult(completed, failed, True)
        except Exception as exc:
            failed += 1
            progress(100, str(exc) or type(exc).__name__, "failed")
        else:
            completed += 1
            published.add(canonical)
            summary = ", ".join(f"{pol} {len(review.accepted)}/{len(review.decisions)}"
                                for pol, review in entry.session.polarization_reviews.items())
            progress(100, f"Accepted pairs {summary}. Wrote {path}", "completed")

    return BatchResult(completed, failed, False)
