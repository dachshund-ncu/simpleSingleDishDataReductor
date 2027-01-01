"""Sequential experimental automation shared by the GUI worker and headless CLI."""

from collections import deque
from dataclasses import dataclass, replace
from threading import Event

from .automation import DecisionConfig, DecisionProvider
from .mode import MODES, record
from .programmatic import NoAcceptedScans, load_session
from .session import DEFAULT_BBCS
from .workspace import ObservationEntry


@dataclass(frozen=True)
class AutomationOptions:
    bbcs: tuple[int, int] = DEFAULT_BBCS
    batch_size: int = 32
    policy: DecisionConfig = DecisionConfig()
    allow_grid_mismatch: bool = False
    inherit_calibration: bool = False
    force_overwrite: bool = False
    mode: str | None = None

    def __post_init__(self):
        if self.mode is not None and self.mode not in MODES:
            raise ValueError("Select Auto, FS or ON/OFF.")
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
    product_identity: tuple[int, ...] | None = None
    mode_info: dict | None = None
    issue: str | None = None

    @property
    def overall(self):
        return ((self.number - 1) * 100 + self.percent) // self.total


@dataclass(frozen=True)
class BatchResult:
    completed: int
    failed: int
    cancelled: bool


def run_batch(workspace, options, *, cancelled: Event, report, loader=None):
    """Run one candidate at a time and report failures without stopping later work."""
    queue = deque(workspace.entries.values())
    total = len(queue)
    completed = failed = 0

    def checkpoint():
        if cancelled.is_set():
            raise ReductionCancelled

    def load_candidate(archive, _on_off, calibrate, bbcs):
        nonlocal mode_info
        session = (loader or load_session)(archive, requested, calibrate, bbcs)
        if hasattr(session, "mode_choice"):
            mode_info = record(session)
        session.set_edge_fraction(options.policy.edge_fraction)
        return session

    provider = DecisionProvider(options.policy, batch_size=options.batch_size, checkpoint=checkpoint,
                                inherit_calibration=options.inherit_calibration)
    bundle = model_error = None
    if queue:
        try:
            checkpoint()
            bundle = provider.prepare_models()
        except ReductionCancelled:
            return BatchResult(completed, failed, True)
        except Exception as exc:
            model_error = str(exc) or type(exc).__name__
    for number in range(1, total + 1):
        if cancelled.is_set():
            return BatchResult(completed, failed, True)
        entry = queue.popleft()
        percent_done = 0
        stage = ""
        mode_info = None
        requested = entry.on_off
        if options.mode is not None and not entry.mode_override and requested is None:
            requested = MODES[options.mode]

        def progress(percent, message, outcome=None, product_identity=None, *, issue=None):
            nonlocal percent_done, stage
            if not outcome:
                stage = message
            percent_done = percent
            if outcome and mode_info:
                message = f"{mode_info['label']} · {mode_info['reason']} · {message}"
            report(BatchUpdate(entry, number, total, percent, message, outcome, product_identity, mode_info, issue))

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
            path = workspace.reduce(
                entry, provider=provider, force_overwrite=options.force_overwrite,
                allow_grid_mismatch=options.allow_grid_mismatch, loader=load_candidate,
                checkpoint=checkpoint, progress=progress,
            )
        except ReductionCancelled:
            progress(percent_done, "Cancelled before publication", "cancelled")
            return BatchResult(completed, failed, True)
        except NoAcceptedScans as exc:
            failed += 1
            slot = entry.bbcs[("LHC", "RHC").index(exc.polarization)]
            issue = f"{exc.polarization} · BBC {slot} · No accepted pairs"
            if exc.decisions and exc.decisions[0].reason.startswith("Raw-pair Tsys. "):
                issue += " · " + exc.decisions[0].reason.split(" · ")[0].split(", ", 2)[-1]
            progress(100, str(exc), "failed", issue=issue)
        except Exception as exc:
            failed += 1
            message = str(exc) or type(exc).__name__
            pol = stage.partition(" ")[0]
            issue = None
            if pol in ("LHC", "RHC"):
                slot = entry.bbcs[("LHC", "RHC").index(pol)]
                issue = f"{pol} · BBC {slot} · {stage.removeprefix(pol).strip()} · {message[:100]}"
            progress(100, message, "failed", issue=issue)
        else:
            entry.on_off = requested
            completed += 1
            summary = ", ".join(f"{pol} {len(review.accepted)}/{len(review.decisions)}"
                                for pol, review in entry.session.polarization_reviews.items())
            notes = []
            for pol, (factor, source) in entry.session.saved_calibration.items():
                origin = (source.table or source.method) if source else "MANUAL"
                unit = "K" if factor is None else f"Jy ({origin})"
                notes.append(f"{pol} · {unit}")
            for pol, review in entry.session.polarization_reviews.items():
                for index, proposal in review.scan_proposals.items():
                    if proposal.reason.startswith("Fit support:"):
                        notes.append(f"{pol} scan {index + 1} · {proposal.reason}")
                final = review.final_proposal
                if final and final.reason.startswith("Final edits skipped"):
                    notes.append(f"{pol} · {final.reason}")
            message = " ".join([f"Accepted pairs {summary}. Wrote {path}", *notes])
            progress(100, message, "completed",
                     workspace.product_identity(entry, path))

    return BatchResult(completed, failed, False)
