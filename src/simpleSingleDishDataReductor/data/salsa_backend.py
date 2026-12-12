"""Translate SSDDR decisions at the boundary of the SALSA scientific API."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from ncu_salsa_rt4 import programmatic, reduction
from ncu_salsa_rt4.calibration import (
    Calibration, manual_calibration, no_calibration, parse_calibration_snapshot,
)
from ncu_salsa_rt4.programmatic import (
    FinalDecision, PolarizationPlan, PreparedObservation, ScanBaseline, ScanDecision,
    TableCalibration, prepare_observation,
)
from ncu_salsa_rt4.reduction import FinalBaseline

from .numerics import BaselineSupportError
from .review import BaselineSettings, ChannelRanges, FinalProposal

if TYPE_CHECKING:
    from ncu_salsa_rt4.scan_set import ScanSet

    from .programmatic import PolarizationPlan as ApplicationPlan


def prepare_raw_observation(raw: ScanSet) -> PreparedObservation:
    """Prepare once from the loaded ScanSet before any working-row edits.

    The prepared observation borrows the pair storage. Keep those buffers stable
    while the view or its traces are live, and copy only rows that need editing.
    """
    return prepare_observation(raw)


def scan_decision(
    prepared: PreparedObservation, scan_index: int, baseline: BaselineSettings | None,
    *, rfi: ChannelRanges = (),
) -> ScanDecision:
    """Translate a zero-based merged-scan index and one-based inclusive ranges."""
    pair = prepared.pair(scan_index)
    fit = None if baseline is None else ScanBaseline(baseline.order, baseline.bounds, baseline.edge_fraction)
    return ScanDecision(pair.index, fit, rfi)


def fit_scan_row(samples, baseline: BaselineSettings, *, on_off: bool) -> reduction.ScanFit:
    """Fit the current row, including any sequential edits applied by the session."""
    try:
        return reduction.fit_scan_residual(
            samples, baseline.bounds, baseline.order, edge_fraction=baseline.edge_fraction, on_off=on_off,
        )
    except reduction.BaselineSupportError as exc:
        raise BaselineSupportError(str(exc)) from exc


def final_decision(proposal: FinalProposal) -> FinalDecision:
    """Keep inclusive final RFI and half-open final continuum ranges as supplied."""
    baseline = proposal.baseline
    fit = None if baseline is None else FinalBaseline(baseline.order, baseline.bounds, baseline.edge_fraction)
    return FinalDecision(fit, proposal.rfi)


def finalize_row(axis, mean, decision: FinalDecision, *, retain_interpolation: bool = True):
    try:
        return reduction.finalize_spectrum(axis, mean, rfi_ranges=decision.rfi_ranges,
                                           baseline=decision.baseline, retain_interpolation=retain_interpolation)
    except reduction.BaselineSupportError as exc:
        raise BaselineSupportError(str(exc)) from exc


def finish_proposed_stack(stack, decision: FinalDecision):
    try:
        return programmatic.finish_stack(stack, decision)
    except reduction.BaselineSupportError as exc:
        raise BaselineSupportError(str(exc)) from exc


def fit_final_row(axis, samples, settings: BaselineSettings):
    mask = reduction.channel_mask(axis.size, settings.bounds, inclusive=False)
    try:
        return reduction.fit_baseline(axis, samples, mask, settings.order, edge_fraction=settings.edge_fraction)
    except reduction.BaselineSupportError as exc:
        raise BaselineSupportError(str(exc)) from exc


def applied_calibration(factor, source):
    """Use a snapshot-backed decision when its saved factor is still current."""
    if factor is None:
        return no_calibration()
    decision = source.scientific if source is not None else None
    return decision if decision is not None and decision.factor == factor else manual_calibration(factor)


def retains_fits_provenance(calibration, source):
    """Check whether SALSA can serialize the original application provenance."""
    if source is None or (source.method == "MANUAL" and source.epochs is None):
        return True
    table = calibration.table
    return table is not None and (
        calibration.method, table.curve.identity, table.curve.checksum, table.band.generation,
        table.epochs, table.observation_mjd,
    ) == (source.method, source.table, source.checksum, source.generation, source.epochs, source.observation_mjd)


def table_calibration_decision(snapshot: Mapping, *, use_nearest: bool) -> TableCalibration:
    """Use a complete app-owned cache snapshot with an explicit endpoint choice."""
    if type(use_nearest) is not bool:
        raise ValueError("Endpoint fallback must be explicitly True or False.")
    return TableCalibration(parse_calibration_snapshot(snapshot), use_nearest=use_nearest)


def calibration_decision(
    proposal: FinalProposal, *, table: TableCalibration | None = None,
    uncalibrated_reason: str = "disabled",
) -> Calibration | TableCalibration:
    """Translate a new table request, an explicit manual factor or no calibration."""
    factor = proposal.coefficient
    provenance = proposal.calibration
    if provenance is not None and factor is None:
        raise ValueError("Calibration provenance requires a coefficient.")
    if table is not None:
        if factor is not None:
            raise ValueError("Choose a table request or an applied coefficient.")
        return table
    if factor is None:
        return no_calibration(reason=uncalibrated_reason)
    if provenance is not None and provenance.method != "MANUAL":
        decision = applied_calibration(factor, provenance)
        if not retains_fits_provenance(decision, provenance):
            raise ValueError("Reusing an applied table factor requires its original calibration snapshot.")
        return decision
    return manual_calibration(factor)


def polarization_plan(
    prepared: PreparedObservation, bbc: int, plan: ApplicationPlan, *,
    accepted_order: Iterable[int] | None = None, table: TableCalibration | None = None,
    uncalibrated_reason: str = "disabled",
) -> PolarizationPlan:
    """Map an explicit app plan and, when supplied, its retained stack order."""
    # SSDDR selections use one-based slot numbers. Hardware IDs are metadata.
    slot = prepared.bbc(bbc).slot
    if len(plan.scans) != len(prepared.pairs):
        raise ValueError("Supply exactly one decision per merged scan in archive order.")
    scans = tuple(scan_decision(prepared, index, scan.baseline, rfi=scan.rfi)
                  for index, scan in enumerate(plan.scans))
    accepted = tuple(decision.pair_index for proposal, decision in zip(plan.scans, scans, strict=True)
                     if proposal.accepted)
    if any(scans[pair].baseline is None for pair in accepted):
        raise ValueError("An accepted scan needs baseline settings.")
    if accepted_order is not None:
        ordered = tuple(prepared.pair(index).index for index in accepted_order)
        if len(ordered) != len(accepted) or set(ordered) != set(accepted):
            raise ValueError("Stack order must include each accepted scan exactly once.")
        accepted = ordered
    calibration = calibration_decision(plan.final, table=table, uncalibrated_reason=uncalibrated_reason)
    return PolarizationPlan(slot, scans, accepted, final_decision(plan.final), calibration)
