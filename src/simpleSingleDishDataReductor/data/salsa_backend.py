"""Translate SSDDR decisions at the boundary of the SALSA scientific API."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING

from ncu_salsa_rt4 import reduction
from ncu_salsa_rt4.calibration import (
    Calibration, ImportedCalibration, manual_calibration, no_calibration, parse_calibration_snapshot,
)
from ncu_salsa_rt4.reduced_product import ProductObservation, SuppliedPolarization, SuppliedSpectralProduct
from ncu_salsa_rt4.programmatic import (
    FinalDecision, PolarizationPlan, PreparedObservation, ScanBaseline, ScanDecision,
    TableCalibration, prepare_observation,
)
from ncu_salsa_rt4.reduction import FinalBaseline

from .calibration_cache import active_snapshot
from .caltabClass import X_RETIRED, check_provenance, retired_table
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
    return reduction.fit_scan_residual(
        samples, baseline.bounds, baseline.order, edge_fraction=baseline.edge_fraction, on_off=on_off,
    )


def final_decision(proposal: FinalProposal) -> FinalDecision:
    """Keep inclusive final RFI and half-open final continuum ranges as supplied."""
    baseline = proposal.baseline
    fit = None if baseline is None else FinalBaseline(baseline.order, baseline.bounds, baseline.edge_fraction)
    return FinalDecision(fit, proposal.rfi)


def fit_final_row(axis, samples, settings: BaselineSettings):
    mask = reduction.channel_mask(axis.size, settings.bounds, inclusive=False)
    return reduction.fit_baseline(axis, samples, mask, settings.order, edge_fraction=settings.edge_fraction)


def applied_calibration(factor, source):
    """Use a snapshot-backed decision when its saved factor is still current."""
    if factor is None:
        return no_calibration()
    check_provenance(source)
    decision = source.scientific if source is not None else None
    return decision if decision is not None and decision.factor == factor else manual_calibration(factor)


def retains_fits_provenance(calibration, source):
    """Check whether a verified decision represents the saved declaration."""
    if calibration.factor is None:
        return True
    if source is None or (source.method == "MANUAL" and source.epochs is None):
        return calibration.method == "MANUAL"
    table = calibration.table
    return table is not None and (
        calibration.method, table.curve.identity, table.curve.checksum, table.band.generation,
        table.epochs, table.observation_mjd,
    ) == (source.method, source.table, source.checksum, source.generation, source.epochs, source.observation_mjd)


def hardware_bbc_id(first_scan, bbc):
    ids = getattr(first_scan, "bbcnr", ())
    return int(ids[bbc - 1]) if bbc <= len(ids) else None


def _imported_calibration(factor, source):
    check_provenance(source)
    if factor is None:
        return ImportedCalibration(None, "NONE")
    if source is None:
        return ImportedCalibration(factor, "MANUAL")
    table = getattr(getattr(source, "scientific", None), "table", None)
    original_mjd = getattr(source, "observation_mjd", None)
    polarization = getattr(source, "polarization", None)
    rest_mhz = getattr(source, "rest_mhz", None)
    return ImportedCalibration(
        factor, source.method, table_identity=getattr(source, "table", None),
        table_checksum=getattr(source, "checksum", None), generation=getattr(source, "generation", None),
        observation_mjd=original_mjd if original_mjd is not None else getattr(table, "observation_mjd", None),
        epochs=getattr(source, "epochs", None), coverage_mjd=getattr(source, "coverage", None),
        polarization=polarization if polarization is not None else getattr(table, "polarization", None),
        bbc_slot=getattr(source, "bbc_slot", None), hardware_id=getattr(source, "hardware_id", None),
        rest_mhz=rest_mhz if rest_mhz is not None else getattr(table, "rest_mhz", None),
    )


def supplied_product(obs, spectra, bbcs, frequency_grids, velocity_grids, coefficients, provenance,
                     *, prepared_metadata=None, full_bandwidths=None):
    """Project existing circular samples, coordinate order and first-scan metadata."""
    first = obs.scans[0]
    metadata = ProductObservation(
        first.sourcename, obs.mjd, first.isotime,
        (first.rah, first.ram, first.ras), (first.decd, first.decm, first.decs),
        first.AZ, first.EL, getattr(first, "lsrvel", None), getattr(first, "baryvel", None),
        integration_seconds=getattr(obs, "integration_seconds", getattr(prepared_metadata, "integration_seconds", None)),
        observation_id=getattr(obs, "observation_id", getattr(prepared_metadata, "observation_id", None)),
        # A supplied row cannot establish which RAW pairs contributed. Retain
        # this binding so SALSA records the missing selection in FITS HISTORY.
        raw_provenance=getattr(prepared_metadata, "raw_provenance", getattr(obs, "reduction_provenance", None)),
    )
    rows = []
    for pol, samples, bbc in zip(("LHC", "RHC"), spectra, bbcs, strict=True):
        i = bbc - 1
        factor = coefficients[pol]
        rows.append(SuppliedPolarization(
            samples, frequency_grids[i], velocity_grids[i], rest_mhz=first.rest[i], bbc_slot=bbc,
            nominal_bandwidth_mhz=full_bandwidths.get(bbc) if full_bandwidths else None,
            systemic_kms=first.vlsr[i], amplitude_unit="K" if factor is None else "Jy",
            hardware_id=hardware_bbc_id(first, bbc), first_tsys_mk=first.tsys[i],
            calibration=_imported_calibration(factor, provenance.get(pol)),
        ))
    return SuppliedSpectralProduct(metadata, *rows)


def table_calibration_decision(snapshot: Mapping, *, use_nearest: bool) -> TableCalibration:
    """Use a complete app-owned cache snapshot with an explicit endpoint choice."""
    if type(use_nearest) is not bool:
        raise ValueError("Endpoint fallback must be explicitly True or False.")
    active = active_snapshot(snapshot)
    if snapshot["bands"] and not active["bands"]:
        raise ValueError(X_RETIRED)
    return TableCalibration(parse_calibration_snapshot(active), use_nearest=use_nearest)


def calibration_decision(
    proposal: FinalProposal, *, table: TableCalibration | None = None,
    uncalibrated_reason: str = "disabled",
) -> Calibration | TableCalibration:
    """Translate a new table request, an explicit manual factor or no calibration."""
    factor = proposal.coefficient
    provenance = proposal.calibration
    check_provenance(provenance)
    if provenance is not None and factor is None:
        raise ValueError("Calibration provenance requires a coefficient.")
    if table is not None:
        if any(retired_table(b.label, b.bounds_ghz) for b in table.bands):
            raise ValueError(X_RETIRED)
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
