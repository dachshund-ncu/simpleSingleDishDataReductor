"""Apply supplied decisions to a new session using the manual reduction engine."""

from dataclasses import dataclass, replace

from .dataClass import dataContainter
from .review import FinalProposal, ScanFitError, ScanProposal


@dataclass(frozen=True)
class PolarizationPlan:
    """One explicit decision per merged scan, in archive pair order."""

    scans: tuple[ScanProposal, ...]
    final: FinalProposal = FinalProposal()
    max_tsys_k: float | None = None


def load_session(archive, on_off, calibrate, bbcs):
    return dataContainter(None, str(archive), on_off, load_calibration=calibrate, bbcs=bbcs)


class NoAcceptedScans(ValueError):
    def __init__(self, polarization, decisions):
        self.polarization = polarization
        self.decisions = tuple(decisions)
        super().__init__(f"No scans accepted for {polarization}. "
                         + "; ".join(f"pair {i}: {scan.reason}" for i, scan in enumerate(decisions, 1)))


def prepare_reduction(session, plans=None, *, provider=None, allow_grid_mismatch=False,
                      checkpoint=lambda: None, progress=lambda *_: None):
    """Populate an isolated candidate and leave RHC ready for atomic publication."""
    from ncu_salsa_rt4.reduction import BaselineSupportError

    if (plans is None) == (provider is None):
        raise ValueError("Supply either polarization plans or a decision provider.")
    if plans is not None and len(plans) != 2:
        raise ValueError("Supply one plan each for LHC and RHC.")
    count = len(session.obs.mergedScans)
    mismatch = session.selected_grid_differences()
    if mismatch is not None and not allow_grid_mismatch:
        raise ValueError("Selected BBC grids differ. Explicitly allow index-wise pairing to publish.")

    pairs = zip(("LHC", "RHC"), plans if plans is not None else (None, None), strict=True)
    for column, (pol, plan) in enumerate(pairs):
        start = 10 + 42 * column
        checkpoint()
        progress(start, f"{pol} scan segmentation" if provider else f"{pol} scan decisions")
        session.select_polarization(pol, fresh_scans=True)
        if isinstance(session, dataContainter):
            config = plan if provider is None else getattr(provider, "config", None)
            session.set_tsys_limit(getattr(config, "max_tsys_k", None))
        proposals = plan.scans if provider is None else provider.propose_scans(session)
        if len(proposals) != count:
            raise ValueError("Supply exactly one decision per merged scan for each polarization.")
        baseline = next((scan.baseline for scan in proposals if scan.accepted), None)
        if baseline is not None:
            session.setFitOrder(baseline.order)
            session.set_scan_fit_bounds([list(interval) for interval in baseline.bounds],
                                        origin="Model" if provider else "Plan")
        for index, proposal in enumerate(proposals):
            checkpoint()
            progress(start + 10 + 24 * index // count, f"{pol} scan {index + 1}/{count}")
            try:
                session.apply_scan_proposal(index, proposal, automatic=provider is not None)
            except ScanFitError as exc:
                if provider is None or not proposal.accepted:
                    raise
                session.apply_scan_proposal(index, replace(
                    proposal, accepted=False, rfi=(), reason=f"Fit support: {exc}",
                ), original=proposal)
        if provider is not None and not session.scansInStack:
            raise NoAcceptedScans(pol, [session.scan_proposal(i) for i in range(count)])
        checkpoint()
        progress(start + 34, f"{pol} final spectrum and calibration")
        final = plan.final if provider is None else provider.propose_final(session)
        checkpoint()
        try:
            session.apply_final_proposal(final, automatic=provider is not None)
        except BaselineSupportError as exc:
            if provider is None:
                raise
            session.apply_final_proposal(replace(
                final, baseline=None, rfi=(), reason=f"Final edits skipped: {exc.diagnostic}",
            ), original=final)
        checkpoint()
        if pol == "LHC":
            session.clearStack(pol)
    return mismatch
