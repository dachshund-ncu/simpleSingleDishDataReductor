"""Qt-independent observation reduction session and compatibility API."""

from dataclasses import replace
from functools import cached_property
import logging
from operator import index as integer_index
from pathlib import Path

import numpy as np

from ..directories import app_directories
from .calibration_cache import CalibrationCache
from .caltabClass import CalibrationProvenance, X_RETIRED, check_provenance, covers_frequency, is_x_band, retired_table
from .exports import observation_stem, publish_reduced_fits, write_json
from .observation import load_observation, protect_pair_samples, readonly_samples, validate_observation
from .review import BaselineSettings, FinalFitTrace, FinalProposal, PolarizationDraft, PolarizationReview, ScanFitError, ScanProposal
from .session import DEFAULT_BBCS, DEFAULT_EDGE_FRACTION, Polarization, ReductionSelection, validate_edge_fraction

logger = logging.getLogger(__name__)


class dataContainter:
    def __init__(self,
                 software_path: str | None,
                 target_filename: str | None = None,
                 onOff: bool | None = None,
                 load_calibration: bool = True, *, bbcs=DEFAULT_BBCS, calibration_cache=None, edge_fraction=DEFAULT_EDGE_FRACTION,
                 original=None, detection=None):
        self.isOnOff = bool(onOff)
        self.caltabs = []
        self.DE_CAT = software_path if software_path is not None else str(Path(__file__).parents[1])
        self.configDir = str(app_directories().user_config_path)
        self.calibration_cache = calibration_cache

        self.bbcs_used = [None, None]
        self.applied_coefficients = dict(LHC=None, RHC=None)
        self._working_pol = None
        self.noOfBBC = 4
        if len(bbcs) != 2 or any(type(bbc) is not int or not 1 <= bbc <= self.noOfBBC for bbc in bbcs):
            raise ValueError("Two one-based BBC selections between 1 and 4 are required.")
        self._selection = ReductionSelection(tuple(bbcs))
        self.applied_provenance = dict(LHC=None, RHC=None)
        self.available_calibration = {}
        self.saved_calibration = {}
        self.polarization_reviews: dict[Polarization, PolarizationReview] = {}
        self.revision_polarization: Polarization | None = None
        self.revision_needs_calibration = False
        self.revised_polarizations: set[Polarization] = set()
        self._confirmed_revisions: set[Polarization] = set()
        self._revision_drafts: dict[Polarization, PolarizationDraft] = {}
        self._accepted_baselines: dict[int, BaselineSettings] = {}
        self.prepared_observation = None
        self._tsys_limits = {}
        self._edited_scan_rows: dict[tuple[int, int], np.ndarray] = {}
        self._scan_fit_cache = None
        self._stack_cache = None
        self._proposed_contributions = {}
        self._working_calibration = None
        self._working_product_row = None
        self._confirmed_rows = {}
        self._combined_product = None
        self._clear_decision_details()
        self._final_edits = []
        self.set_edge_fraction(edge_fraction)
        self.fitOrder = 10
        if target_filename is not None:
            from ncu_salsa_rt4.programmatic import observation_diagnostics
            from .mode import select_geometry
            from .salsa_backend import prepare_raw_observation

            if original is None:
                original = load_observation(target_filename, self.isOnOff)
                validate_observation(original, self.noOfBBC, self.isOnOff)
                protect_pair_samples(original)
            self.obs, self.prepared_observation, self.detection, self.mode_choice = select_geometry(
                original, onOff, detection, prepare_raw_observation,
            )
            self.isOnOff = self.prepared_observation.on_off
            diagnostic = observation_diagnostics(self.prepared_observation)
            self.zTab = diagnostic.zenith_deg
            self.tsysTab = self.prepared_observation.raw_tsys_k
            self.totalFluxTab = diagnostic.total_amplitude
            self.startEpoch = diagnostic.start_mjd
            self.timeTab = diagnostic.scan_hours
            self.mergedTimeTab = diagnostic.pair_hours
            grids = tuple(bbc.grid for bbc in self.prepared_observation.bbcs)
            self.freqTab = np.stack([grid.frequency_mhz for grid in grids])
            self.velTab = np.stack([grid.velocity_kms for grid in grids])
            self.scans_proceed = self.__makeScansProceedTable()

        # Compatibility callers can supply rows after constructing an empty session.
        self.fitBoundsChannels = self.finalFitBoundChannels = None
        if target_filename is not None:
            self._default_scan_bounds(self.obs.scans[0].NNch)
            self._default_final_bounds(self.velTab.shape[1])
        self.scan_origin = self.final_origin = "Default"
        self.stack = []
        self.scansInStack = []
        
        self.meanStack = np.empty(0)
        self._final_unscaled = np.empty(0)
        self._final_baseline = None
        self._final_fit_trace = None
        self.finalRHC = []
        self.finalLHC = []
        self.calCoeffLHC = None
        self.calCoeffRHC = None
        if load_calibration:
            self.__load_caltabs_wrapper()

    def with_mode(self, request):
        """Keep edits on a provenance-only change, otherwise stage an independent session."""
        from .mode import resolve

        choice = resolve(request, self.detection)
        if choice.effective == self.mode_choice.effective:
            self.mode_choice = choice
            return self
        candidate = type(self)(self.DE_CAT, getattr(self.obs, "archive_filename", ""),
                               request, load_calibration=False, bbcs=self.selection.bbcs,
                               calibration_cache=self.calibration_cache, original=self.obs, detection=self.detection)
        candidate.replace_calibration_tables(self.caltabs)
        return candidate

    @property
    def has_mode_work(self):
        return bool(
            any(self._tsys_limits.values()) or self._edited_scan_rows or self.polarization_reviews
            or self._scan_proposals or any(status != "NOT_PROCEEDED" for status in self.scans_proceed)
            or self.fitOrder != 10 or self.scan_origin != "Default" or self.edge_fraction != DEFAULT_EDGE_FRACTION
        )

    @property
    def caltabsLoaded(self) -> bool:
        return bool(self.caltabs)

    def _calibration_service(self):
        if self.calibration_cache is None:
            self.calibration_cache = CalibrationCache(sources=Path(self.DE_CAT) / "caltabPaths.ini")
        return self.calibration_cache

    def replace_calibration_tables(self, tables):
        """Adopt a stable collection of table objects treated as read-only."""
        self.caltabs = tuple(t for t in tables if not retired_table(t.label, t.freqRange))
        for pol in self.available_calibration:
            setattr(self, f"calCoeff{pol}", None)
        self.available_calibration.clear()
        for pol, draft in self._revision_drafts.items():
            self._revision_drafts[pol] = replace(draft, available=None, available_factor=None)

    def download_caltabs(self) -> bool:
        try:
            self.replace_calibration_tables(self._calibration_service().refresh())
        except (OSError, ValueError):
            logger.exception("Could not update calibration tables")
            return False
        return True

    def __load_caltabs_wrapper(self):
        self.replace_calibration_tables(self._calibration_service().load())

    def export_scans(self, *, destination=None, overwrite=True) -> str:
        payload = [
            {f"BBC_{bbc}": self.scan_samples(bbc, pair).tolist()
             for bbc in range(1, scan.pols.shape[0] + 1)}
            for pair, scan in enumerate(self.obs.mergedScans)
        ]
        return write_json(destination or observation_stem(self.obs) + "_scans.json", payload, overwrite=overwrite)

    def export_final_spectrum(self, *, destination=None, overwrite=True) -> str:
        label = f"BBC_{self.actualBBC}"
        return write_json(destination or f"{observation_stem(self.obs)}_{label}.json",
                          {label: self.finalFitRes.tolist()}, overwrite=overwrite)

    def save_scans_to_json(self) -> str | None:
        try:
            return self.export_scans()
        except (OSError, ValueError, TypeError):
            logger.exception("Could not export scans")
            return None

    def save_final_spectrum_to_json(self) -> str | None:
        try:
            return self.export_final_spectrum()
        except (OSError, ValueError, TypeError):
            logger.exception("Could not export final spectrum")
            return None

    def set_edge_fraction(self, fraction):
        validate_edge_fraction(fraction)
        self.edge_fraction = fraction

    def _original_scan_samples(self, bbc: int, scan_index: int) -> np.ndarray:
        if self.prepared_observation is None:
            # Compatibility for callers supplying rows to an empty container.
            return self.obs.mergedScans[scan_index].pols[bbc - 1]
        slot = self.prepared_observation.bbc(bbc).slot
        return self.prepared_observation.pair(scan_index).row(slot)

    def scan_samples(self, bbc: int, scan_index: int) -> np.ndarray:
        """Return the active row for one one-based BBC and zero-based pair."""
        edited = self._edited_scan_rows.get((bbc, scan_index))
        return self._original_scan_samples(bbc, scan_index) if edited is None else edited

    def _default_scan_bounds(self, size):
        from ncu_salsa_rt4.reduction import default_scan_ranges
        self.fitBoundsChannels = list(map(list, default_scan_ranges(size, on_off=self.isOnOff)))

    def _default_final_bounds(self, size):
        from ncu_salsa_rt4.reduction import default_final_ranges
        self.finalFitBoundChannels = list(map(list, default_final_ranges(size)))

    def scan_fit(self, bbc: int, order: int, scan_index: int, ranges=None, *, edge_fraction=None):
        """Reuse the last fit for an unchanged pair, converter and continuum."""
        from .salsa_backend import fit_scan_row

        if ranges is None:
            if self.fitBoundsChannels is None:
                self._default_scan_bounds(self.scan_samples(bbc, scan_index).size)
            ranges = self.fitBoundsChannels
        fraction = self.edge_fraction if edge_fraction is None else edge_fraction
        settings = BaselineSettings(order, tuple(map(tuple, ranges)), fraction)
        key = (bbc, scan_index, self.isOnOff, settings)
        if self._scan_fit_cache is not None and self._scan_fit_cache[0] == key:
            return self._scan_fit_cache[1]
        result = fit_scan_row(self.scan_samples(bbc, scan_index), settings, on_off=self.isOnOff)
        if self.prepared_observation is not None:
            self._scan_fit_cache = (key, result)
        return result

    def fitChebyForScan(self, bbc: int, order: int, scannr: int, ranges=None, *, edge_fraction=None):
        result = self.scan_fit(bbc, order, scannr, ranges, edge_fraction=edge_fraction)
        return (readonly_samples(result.channels), readonly_samples(result.fit.baseline),
                readonly_samples(result.contribution))

    def calculateFitRMS(self, data):
        from ncu_salsa_rt4.reduction import scan_residual_rms

        return scan_residual_rms(data)

    def alternateRMSCalc(self, data):
        from ncu_salsa_rt4.reduction import scan_edge_rms

        return scan_edge_rms(data)

    @property
    def max_tsys_k(self):
        return self._tsys_limits.get((self.selection.polarization, self.actualBBC))

    def tsys_checks(self, index):
        if self.prepared_observation is None:
            return ()
        return self.prepared_observation.check_tsys(index, self.actualBBC, max_tsys_k=self.max_tsys_k)

    def set_tsys_limit(self, value):
        """Revalidate this hand only. Loosening a limit never adds scans implicitly."""
        from ncu_salsa_rt4.tsys import maximum_override, rejection_reason

        limit = maximum_override(value)
        if limit == self.max_tsys_k:
            return
        self._tsys_limits[self.selection.polarization, self.actualBBC] = limit
        self._mark_revision()
        for index in tuple(self.scansInStack):
            if reason := rejection_reason(self.tsys_checks(index)):
                self._remove_contribution(index, "DISCARDED")
                self._rejection_reasons[index] = reason
                self._record_scan_override(index)

    def _require_tsys(self, index):
        if self.prepared_observation is not None:
            self.prepared_observation.require_tsys(index, self.actualBBC, max_tsys_k=self.max_tsys_k)

    def _scan_contribution(self, scan_index, baseline=None):
        self._require_tsys(scan_index)
        if not 0 <= scan_index < len(self.scans_proceed):
            raise ValueError("Scan index is outside the observation.")
        if baseline is None:
            _, _, residuals = self.fitChebyForScan(self.actualBBC, self.fitOrder, scan_index)
        else:
            _, _, residuals = self.fitChebyForScan(
                self.actualBBC, baseline.order, scan_index, baseline.bounds, edge_fraction=baseline.edge_fraction,
            )
        return self._validated_contribution(residuals)

    def _validated_contribution(self, residuals):
        if residuals.shape != self.velTab[self.actualBBC - 1].shape:
            raise ValueError("Scan residuals do not match the selected BBC grid.")
        if not residuals.size or not np.isfinite(residuals).all():
            raise ValueError("Cannot stack a scan with empty or nonfinite residuals.")
        return readonly_samples(residuals if not residuals.flags.writeable else residuals.copy())

    def addToStack(self, scan_index: int, *, baseline: BaselineSettings | None = None) -> None:
        """Accept or replace this scan using its current data and fit settings."""
        residuals = self._scan_contribution(scan_index, baseline)
        settings = self._baseline_settings(self.fitBoundsChannels) if baseline is None else baseline
        self._accept_contribution(scan_index, residuals, settings)

    def _accept_contribution(self, scan_index, residuals, baseline, *, scientific=None):
        if scan_index in self.scansInStack:
            position = self.scansInStack.index(scan_index)
            if (self.revision_polarization and np.array_equal(self.stack[position], residuals)
                    and self._accepted_baselines.get(scan_index) == baseline):
                return
            self.stack[position] = residuals
        else:
            self.stack.append(residuals)
            self.scansInStack.append(scan_index)
        self._accepted_baselines[scan_index] = baseline
        if scientific is None:
            self._proposed_contributions.pop(scan_index, None)
        else:
            self._proposed_contributions[scan_index] = (residuals, scientific)
        self._stack_cache = None
        self._mark_revision()
        self.scans_proceed[scan_index] = 'ADDED'
        self._rejection_reasons.pop(scan_index, None)
        self._record_scan_override(scan_index)
        self._reset_working_spectrum()

    def discardFromStack(self, scanIndex):
        if self._rejection_reasons.get(scanIndex) == "Operator rejected":
            return
        self._remove_contribution(scanIndex, 'DISCARDED')
        self._rejection_reasons[scanIndex] = "Operator rejected"
        self._record_scan_override(scanIndex)

    def _record_scan_override(self, scan_index):
        if scan_index in self._scan_proposals:
            self._scan_overrides.add(scan_index)
            self._mark_revision()

    def _clear_decision_details(self):
        self._scan_rfi = {}
        self._rejection_reasons = {}
        self._proposal_bbc = None
        self._scan_proposals = {}
        self._original_scan_proposals = {}
        self._scan_overrides = set()
        self._final_proposal = None
        self._original_final_proposal = None
        self._original_final_input = None

    def scan_proposal(self, scan_index):
        """Return the original decision and optional full-channel labels."""
        return self._scan_proposals.get(scan_index)

    def scan_segmentation(self, scan_index):
        """Return display labels for the BBC on which they were proposed."""
        proposal = self.scan_proposal(scan_index)
        if proposal is not None and self._proposal_bbc == self.actualBBC:
            return proposal.labels
        return None

    def scan_rejection_reason(self, scan_index):
        return self._rejection_reasons.get(scan_index, "")

    def scan_rfi_edits(self, scan_index):
        return tuple(self._scan_rfi.get(scan_index, ()))

    def scan_was_overridden(self, scan_index):
        return scan_index in self._scan_overrides

    @property
    def final_proposal(self):
        return self._final_proposal

    @property
    def original_final_input(self):
        return self._original_final_input

    @property
    def final_fit_trace(self):
        return self._final_fit_trace

    @property
    def final_fit_coverage(self):
        from ncu_salsa_rt4.reduction import baseline_coverage

        if self._final_fit_trace is None or self._final_baseline is None:
            return None
        return baseline_coverage(self._fit_velocity(self.actualBBC), self._final_fit_trace.mask,
                                 self._final_baseline.order)

    @property
    def final_edit_steps(self):
        return tuple(self._final_edits)

    def scan_review_baseline(self, scan_index):
        if self._proposal_bbc != self.actualBBC:
            return None
        proposal = self.scan_proposal(scan_index)
        if proposal is not None:
            return self._accepted_baselines.get(scan_index, proposal.baseline)
        return None

    def apply_scan_proposal(self, scan_index: int, proposal: ScanProposal, *, original: ScanProposal | None = None, automatic=False) -> None:
        """Validate an input decision before changing the scan or its contribution."""
        from ncu_salsa_rt4 import programmatic, reduction as scan_science
        from .salsa_backend import fit_scan_row, scan_decision

        scan_index = integer_index(scan_index)
        if not 0 <= scan_index < len(self.scans_proceed):
            raise ValueError("Scan index is outside the observation.")
        if scan_index in self._scan_proposals:
            raise ValueError("This scan already has an original proposal.")
        if self._proposal_bbc not in (None, self.actualBBC):
            raise ValueError("The original proposals belong to another BBC.")
        if proposal.accepted:
            self._require_tsys(scan_index)
        raw = self.scan_samples(self.actualBBC, scan_index)
        labels = proposal.labels
        if labels is not None:
            labels = tuple(integer_index(label) for label in labels)
            if len(labels) != raw.size:
                raise ValueError("Segmentation labels must match the merged scan channels.")
        rfi = tuple(tuple(bounds) for bounds in proposal.rfi)
        baseline = proposal.baseline
        if baseline is not None:
            baseline = BaselineSettings(integer_index(baseline.order),
                                        tuple(tuple(bounds) for bounds in baseline.bounds), baseline.edge_fraction)
            scan_science.channel_mask(raw.size, baseline.bounds, offset=1)
            if baseline.order < 0:
                raise ValueError("Baseline order must be nonnegative.")
        if proposal.accepted and baseline is None:
            raise ValueError("An accepted scan needs baseline settings.")
        prepared = self.prepared_observation
        use_prepared = prepared is not None and (self.actualBBC, scan_index) not in self._edited_scan_rows
        if not use_prepared:
            removal = scan_science.channel_mask(raw.size, rfi, offset=1)
        else:
            decision = scan_decision(prepared, scan_index, baseline, rfi=rfi)
            # Keep invalid range input distinct from failures during scientific execution.
            if rfi:
                scan_science.channel_mask(raw.size, rfi, offset=1)
        scientific = None
        try:
            if use_prepared:
                result = programmatic.reduce_scan(prepared, self.actualBBC, decision, fit=proposal.accepted)
                edited = result.interpolated
                scientific = result.contribution
            else:
                edited = scan_science.interpolate_channels(raw, removal) if rfi else raw
            if proposal.accepted:
                trace = result.fit if use_prepared else fit_scan_row(edited, baseline, on_off=self.isOnOff)
                if automatic:
                    trace.fit.coverage.require_automatic_support()
                contribution = self._validated_contribution(trace.contribution)
        except (ValueError, np.linalg.LinAlgError) as exc:
            raise ScanFitError(getattr(exc, 'diagnostic', str(exc))) from exc
        stored = replace(proposal, baseline=baseline, labels=labels, rfi=rfi)
        if rfi:
            self._store_scan_edit(self.actualBBC, scan_index, edited)
            self._scan_rfi.setdefault(scan_index, []).append(rfi)
        if proposal.accepted:
            self._accept_contribution(scan_index, contribution, baseline, scientific=scientific)
        else:
            self._remove_contribution(scan_index, 'DISCARDED')
            self._rejection_reasons[scan_index] = proposal.reason or "Proposal rejected"
        self._mark_revision()
        self._proposal_bbc = self.actualBBC
        self._scan_proposals[scan_index] = stored
        if original is not None:
            self._original_scan_proposals[scan_index] = replace(
                stored, accepted=original.accepted, rfi=tuple(map(tuple, original.rfi)), reason=original.reason,
            )

    def _remove_contribution(self, scan_index, status):
        if not 0 <= scan_index < len(self.scans_proceed):
            raise ValueError("Scan index is outside the observation.")
        if scan_index in self.scansInStack:
            position = self.scansInStack.index(scan_index)
            self.scansInStack.pop(position)
            self.stack.pop(position)
            self._stack_cache = None
            self._proposed_contributions.pop(scan_index, None)
            self._accepted_baselines.pop(scan_index, None)
            self._reset_working_spectrum()
        if status != self.scans_proceed[scan_index]:
            self._mark_revision()
        self.scans_proceed[scan_index] = status
        self._rejection_reasons.pop(scan_index, None)

    def stack_mean(self):
        """Return the accepted mean without changing the editable spectrum."""
        from ncu_salsa_rt4.programmatic import stack_scans
        from ncu_salsa_rt4.reduction import stack_mean

        if not self.stack:
            return stack_mean((), channel_count=0)
        for index in self.scansInStack:
            self._require_tsys(index)
        count = self.velTab[self.actualBBC - 1].size
        if self._stack_cache is not None:
            bbc, cached_count, contributions, mean, _ = self._stack_cache
            if bbc == self.actualBBC and count == cached_count and len(self.stack) == len(contributions) and all(
                row is saved for row, saved in zip(self.stack, contributions, strict=True)
            ):
                return mean
        scientific = None
        prepared = self.prepared_observation
        if len(self.stack) == len(self.scansInStack) == len(self._proposed_contributions) and prepared is not None:
            accepted = tuple(self._proposed_contributions.get(pair) for pair in self.scansInStack)
            if count == prepared.bbc(self.actualBBC).grid.velocity_kms.size and all(
                saved is not None and row is saved[0] and saved[1].bbc_slot == self.actualBBC
                for row, saved in zip(self.stack, accepted, strict=True)
            ):
                scientific = stack_scans(prepared, self.actualBBC, (saved[1] for saved in accepted),
                                         max_tsys_k=self.max_tsys_k)
        mean = scientific.mean if scientific is not None else stack_mean(self.stack, channel_count=count)
        self._stack_cache = None
        if all(not row.flags.writeable for row in self.stack):
            mean = readonly_samples(mean)
            self._stack_cache = self.actualBBC, count, tuple(self.stack), mean, scientific
        return mean

    def _require_stack_mean(self):
        mean = self.stack_mean()
        if not mean.size or not np.isfinite(mean).all():
            raise ValueError("A finite, nonempty stack is required to finish a polarization.")
        return mean

    def calculateSpectrumFromStack(self, pol=None):
        mean = self._require_stack_mean()
        self._reset_working_spectrum()
        self._working_pol = pol
        if pol is not None and pol != self.revision_polarization:
            self.applied_coefficients[pol] = self.applied_provenance[pol] = None
        self.meanStack = mean.copy()
        self._final_unscaled = mean.copy()
        return self.finalFitRes

    def apply_final_proposal(self, proposal: FinalProposal, *, original: FinalProposal | None = None, automatic=False) -> None:
        """Prepare the stack and final edits together, committing only on success."""
        from ncu_salsa_rt4.programmatic import calibrate_final, finish_stack
        from ncu_salsa_rt4.reduction import finalize_spectrum
        from .salsa_backend import applied_calibration, final_decision

        if self._final_proposal is not None:
            raise ValueError("This polarization already has an original final proposal.")
        pol = self.selection.polarization
        mean = self._require_stack_mean()
        labels = proposal.labels
        if labels is not None:
            labels = tuple(integer_index(label) for label in labels)
            if len(labels) != mean.size:
                raise ValueError("Final segmentation labels must match the stack channels.")
        bounds = tuple(tuple(interval) for interval in proposal.rfi)
        baseline = proposal.baseline
        if baseline is not None:
            baseline = BaselineSettings(integer_index(baseline.order),
                                        tuple(tuple(interval) for interval in baseline.bounds), baseline.edge_fraction)
        decision = final_decision(replace(proposal, rfi=bounds, baseline=baseline))
        grid = self.velTab[self.actualBBC - 1]
        stack = self._stack_cache[4] if self._stack_cache is not None else None
        final = None
        if stack is not None and np.array_equal(grid, stack.bbc.grid.velocity_kms):
            final = finish_stack(stack, decision)
            edited, fit = final.unscaled.samples, final.baseline_fit
            interpolated = final.interpolated
        else:
            result = finalize_spectrum(self._fit_velocity(self.actualBBC), mean, rfi_ranges=decision.rfi_ranges, baseline=decision.baseline,
                                       retain_interpolation=True)
            edited, fit, interpolated = result.spectrum, result.fit, result.interpolated
        if automatic and fit is not None:
            fit.coverage.require_automatic_support()
        trace = None if fit is None else FinalFitTrace(interpolated, fit.mask, fit.baseline)
        factor = None if proposal.coefficient is None else float(proposal.coefficient)
        if proposal.calibration is not None and factor is None:
            raise ValueError("Calibration provenance requires a coefficient.")
        source = None if factor is None else proposal.calibration or CalibrationProvenance("MANUAL")
        check_provenance(source)
        if source is not None and source.method != "MANUAL" and self.x_band():
            raise ValueError(X_RETIRED)
        row = None
        if (final is not None and edited.size > 1 and self._matches_grid(final.bbc.grid, self.actualBBC)
                and final.bbc.systemic_kms == self.obs.scans[0].vlsr[self.actualBBC - 1]):
            calibration = applied_calibration(factor, source)
            if self._matches_calibration(calibration, source, pol, self.actualBBC):
                row = calibrate_final(final, pol, calibration)
        calibrated = row.spectrum if row is not None else self._calibrate_row(
            edited, factor, source, unscaled=final.unscaled if final is not None else None,
        )
        self._mark_revision()
        self._reset_working_spectrum()
        self._working_pol = pol
        self.meanStack = mean
        self._final_unscaled = edited
        self._working_calibration = (edited, factor, source, calibrated)
        self._working_product_row = row
        self._final_baseline = baseline
        if bounds:
            self._final_edits.append(bounds)
        if baseline is not None:
            self._final_edits.append(baseline)
            self.finalFitBoundChannels = [list(interval) for interval in baseline.bounds]
            self.final_origin = 'Model' if automatic else 'Plan'
        self._final_fit_trace = trace
        self._original_final_input = (self.actualBBC, readonly_samples(mean))
        self._final_proposal = replace(proposal, baseline=baseline, rfi=bounds, coefficient=factor, labels=labels)
        if original is not None:
            original_baseline = original.baseline
            if original_baseline is not None:
                original_baseline = replace(original_baseline, bounds=tuple(map(tuple, original_baseline.bounds)))
            self._original_final_proposal = replace(
                self._final_proposal, baseline=original_baseline, rfi=tuple(map(tuple, original.rfi)),
                reason=original.reason,
            )
        self.applied_coefficients[pol] = factor
        self.applied_provenance[pol] = source

    def deleteFromStack(self, scanIndex):
        self.discardFromStack(scanIndex)

    def auto_select(self, threshold):
        """Replace decisions using the original merged-scan amplitude diagnostic."""
        if not np.isfinite(threshold):
            raise ValueError("Automatic selection needs a finite threshold.")
        from ncu_salsa_rt4.tsys import rejection_reason

        selected = self.totalFluxTab[self.actualBBC - 1] < threshold
        reasons = [rejection_reason(self.tsys_checks(i)) for i in range(len(selected))]
        for i, reason in enumerate(reasons):
            if reason:
                selected[i] = False
        indices = np.flatnonzero(selected).tolist()
        contributions = [self._scan_contribution(scan) for scan in indices]
        baseline = self._baseline_settings(self.fitBoundsChannels)
        decisions = ['ADDED' if keep else 'DISCARDED' for keep in selected]
        if (self.revision_polarization and decisions == self.scans_proceed
                and indices == self.scansInStack
                and self._accepted_baselines == dict.fromkeys(indices, baseline)
                and all(np.array_equal(a, b) for a, b in zip(self.stack, contributions, strict=True))):
            return bool(indices)
        self._mark_revision()
        self.stack = contributions
        self._stack_cache = None
        self._proposed_contributions.clear()
        self.scansInStack = indices
        self._accepted_baselines = dict.fromkeys(indices, baseline)
        self.scans_proceed = decisions
        self._rejection_reasons = {i: reasons[i] or "Amplitude threshold" for i, keep in enumerate(selected) if not keep}
        self._scan_overrides.update(self._scan_proposals)
        self._reset_working_spectrum()
        return bool(indices)

    def setLHCTab(self):
        self.LHCTab = self.stack_mean()
    def setRHCTab(self):
        self.RHCTab = self.stack_mean()

    def remove_channels(self, bbc_index, scan_index, remove_tab):
        from ncu_salsa_rt4 import reduction as scan_science

        spectrum = self.scan_samples(bbc_index, scan_index)
        bounds = tuple(tuple(interval) for interval in remove_tab)
        if not bounds:
            return
        mask = scan_science.channel_mask(len(spectrum), bounds, offset=1)
        interpolated = scan_science.interpolate_channels(spectrum, mask)
        if not np.array_equal(interpolated, spectrum, equal_nan=True):
            self._remove_contribution(scan_index, 'NOT_PROCEEDED')
            if bbc_index == self.actualBBC:
                self._scan_rfi.setdefault(scan_index, []).append(bounds)
                self._record_scan_override(scan_index)
            self._store_scan_edit(bbc_index, scan_index, interpolated)
            self._mark_revision()

    def _store_scan_edit(self, bbc, scan_index, samples):
        key = (bbc, scan_index)
        if np.array_equal(samples, self._original_scan_samples(*key), equal_nan=True):
            self._edited_scan_rows.pop(key, None)
        else:
            samples.setflags(write=False)
            self._edited_scan_rows[key] = readonly_samples(samples)
        self._invalidate_scan_fit(*key)

    def _invalidate_scan_fit(self, bbc, scan_index):
        if self._scan_fit_cache is not None and self._scan_fit_cache[0][:2] == (bbc, scan_index):
            self._scan_fit_cache = None

    def cancel_removal(self, bbc_index, scan_index):
        self._original_scan_samples(bbc_index, scan_index)
        edited = self._edited_scan_rows.pop((bbc_index, scan_index), None) is not None
        if edited or (bbc_index == self.actualBBC and scan_index in self._scan_rfi):
            self._invalidate_scan_fit(bbc_index, scan_index)
            self._remove_contribution(scan_index, 'NOT_PROCEEDED')
            if bbc_index == self.actualBBC:
                self._scan_rfi.pop(scan_index, None)
                self._record_scan_override(scan_index)
            self._mark_revision()

    @property
    def finalFitRes(self):
        if not self._final_unscaled.size:
            return self._final_unscaled.copy()
        return self._working_spectrum().samples

    @finalFitRes.setter
    def finalFitRes(self, spectrum):
        from ncu_salsa_rt4.calibration import unscale_supplied_calibrated_row

        coefficient = self.applied_coefficients.get(self._working_pol)
        assigned = np.asarray(spectrum, dtype=float)
        if coefficient is None:
            unscaled = assigned.copy()
        else:
            if np.array_equal(assigned, self.finalFitRes, equal_nan=True):
                return
            unscaled = unscale_supplied_calibrated_row(assigned, coefficient)
        if not np.array_equal(self._final_unscaled, unscaled, equal_nan=True):
            self._mark_revision()
            self._final_fit_trace = None
        self._final_unscaled = unscaled

    def fitChebyToFinalSpec(self, BBC, ranges=None, *, origin='Manual'):
        from ncu_salsa_rt4.reduction import channel_mask, interpolate_channels
        from .salsa_backend import fit_final_row

        spectrum = self._final_unscaled
        explicit = ranges is not None
        if ranges is None:
            if self.finalFitBoundChannels is None:
                self._default_final_bounds(spectrum.size)
            ranges = self.finalFitBoundChannels
        baseline = self._baseline_settings(ranges)
        previous = None
        pending_edits = ()
        if self._final_fit_trace is not None:
            spectrum = self._final_fit_trace.spectrum
            previous = max(i for i, step in enumerate(self._final_edits) if isinstance(step, BaselineSettings))
            pending_edits = self._final_edits[previous + 1:]
            # Reapply edits made after the last fit to its pre-baseline row before refitting.
            for bounds in pending_edits:
                spectrum = interpolate_channels(spectrum, channel_mask(spectrum.size, bounds))
        fit = fit_final_row(self._fit_velocity(BBC), spectrum, baseline)
        if (pending_edits or baseline != self._final_baseline
                or not np.array_equal(self._final_unscaled, fit.residual, equal_nan=True)):
            self._mark_revision()
            if previous is not None:
                del self._final_edits[previous]
            self._final_edits.append(baseline)
            self._final_unscaled = fit.residual
        self._final_baseline = baseline
        self._final_fit_trace = FinalFitTrace(spectrum, fit.mask, fit.baseline)
        if explicit:
            self.finalFitBoundChannels = list(baseline.bounds)
            self.final_origin = origin

    def convertVelsToChannels(self, BBC, velTab):
        """Map physical intervals to inclusive, zero-based indices in array order."""
        from ncu_salsa_rt4.reduction import velocity_intervals

        return [list(bounds) for bounds in velocity_intervals(self.velTab[BBC], velTab)]

    def removeChansOnFinalSpectrum(self, channelsToRemove):
        from ncu_salsa_rt4.reduction import channel_mask, interpolate_channels

        bounds = tuple(tuple(interval) for interval in channelsToRemove)
        mask = channel_mask(len(self._final_unscaled), bounds)
        edited = interpolate_channels(self._final_unscaled, mask)
        if not np.array_equal(edited, self._final_unscaled, equal_nan=True):
            self._mark_revision()
            self._final_edits.append(bounds)
            self._final_unscaled = edited

    def cancelChangesFinal(self):
        if self._final_edits or not np.array_equal(self._final_unscaled, self.meanStack):
            self._mark_revision()
        self._final_unscaled = self.meanStack.copy()
        self._final_baseline = None
        self._final_fit_trace = None
        self._final_edits.clear()

    def _reset_working_spectrum(self):
        self._working_calibration = None
        self._working_product_row = None
        if self._working_pol is not None and self._working_pol != self.revision_polarization:
            pol = self._working_pol
            self.applied_coefficients[pol], self.applied_provenance[pol] = self.saved_calibration.get(pol, (None, None))
        self._working_pol = None
        self.meanStack = np.empty(0)
        self._final_unscaled = np.empty(0)
        self._final_baseline = None
        self._final_fit_trace = None
        self._final_edits.clear()

    def _baseline_settings(self, bounds):
        return BaselineSettings(self.fitOrder, tuple(tuple(interval) for interval in bounds or ()), self.edge_fraction)

    def _polarization_review(self):
        edited = {scan: samples for (bbc, scan), samples in self._edited_scan_rows.items() if bbc == self.actualBBC}
        factor = self.applied_coefficients.get(self._working_pol)
        source = self.applied_provenance.get(self._working_pol)
        cached = self._working_calibration
        calibrated = (cached[3] if cached is not None and cached[0] is self._final_unscaled
                      and cached[1] == factor and cached[2] is source else None)
        if self.finalFitBoundChannels is None and self._final_unscaled.size:
            self._default_final_bounds(self._final_unscaled.size)
        return PolarizationReview(
            self.actualBBC, tuple(self.scans_proceed), tuple(self.scansInStack), tuple(self.stack),
            self._accepted_baselines.copy(), self._baseline_settings(self.fitBoundsChannels),
            self._final_baseline, edited, self.meanStack, self._final_unscaled,
            tuple(tuple(interval) for interval in self.finalFitBoundChannels or ()),
            {scan: tuple(edits) for scan, edits in self._scan_rfi.items()}, self._rejection_reasons.copy(),
            self._proposal_bbc, self._scan_proposals.copy(), frozenset(self._scan_overrides),
            self._final_proposal, tuple(self._final_edits), self._original_final_input, self._final_fit_trace, calibrated,
            original_scan_proposals=self._original_scan_proposals.copy(),
            original_final_proposal=self._original_final_proposal,
            scan_origin=self.scan_origin, final_origin=self.final_origin,
        )

    def _mark_revision(self):
        if self.revision_polarization is not None:
            self.revised_polarizations.add(self.revision_polarization)
            self._confirmed_revisions.discard(self.revision_polarization)

    @property
    def unconfirmed_revisions(self):
        return self.revised_polarizations - self._confirmed_revisions

    def _snapshot_revision(self, pol):
        return PolarizationDraft(
            self._polarization_review(), (self.applied_coefficients[pol], self.applied_provenance[pol]),
            self.available_calibration.get(pol), getattr(self, f"calCoeff{pol}"), self.revision_needs_calibration,
        )

    def _restore_edited_scans(self, bbc, edited):
        self._edited_scan_rows = {key: samples for key, samples in self._edited_scan_rows.items() if key[0] != bbc}
        self._edited_scan_rows.update(((bbc, scan), samples) for scan, samples in edited.items())
        self._scan_fit_cache = None

    def open_revision(self, pol: Polarization):
        """Activate the retained reduction or draft for this polarization."""
        origin = self.revision_polarization
        if origin == pol:
            return
        if origin is not None:
            self._revision_drafts[origin] = self._snapshot_revision(origin)
        draft = self._revision_drafts.get(pol)
        if draft is None:
            draft = PolarizationDraft(self.polarization_reviews[pol], self.saved_calibration[pol],
                                      self.available_calibration.get(pol), getattr(self, f"calCoeff{pol}"))
        record = draft.review
        self.revision_polarization = pol
        self.revision_needs_calibration = draft.needs_calibration
        self._selection = replace(self.selection.with_bbc(pol, record.bbc), polarization=pol)
        self._restore_edited_scans(record.bbc, record.edited_scans)
        self.scans_proceed = list(record.decisions)
        self.scansInStack = list(record.accepted)
        self.stack = list(record.residuals)
        self._stack_cache = None
        self._proposed_contributions.clear()
        self._accepted_baselines = record.accepted_baselines.copy()
        self.fitOrder = record.scan_baseline.order
        self.scan_origin, self.final_origin = record.scan_origin, record.final_origin
        self.fitBoundsChannels = [list(bounds) for bounds in record.scan_baseline.bounds]
        self.finalFitBoundChannels = [list(bounds) for bounds in record.final_bounds]
        self.meanStack = record.mean
        self._final_unscaled = record.final_unscaled
        self._final_baseline = record.final_baseline
        self._final_edits = list(record.final_edits)
        self._scan_rfi = {scan: list(edits) for scan, edits in record.scan_rfi.items()}
        self._rejection_reasons = record.rejection_reasons.copy()
        self._proposal_bbc = record.proposal_bbc
        self._scan_proposals = record.scan_proposals.copy()
        self._original_scan_proposals = record.original_scan_proposals.copy()
        self._scan_overrides = set(record.scan_overrides)
        self._final_proposal = record.final_proposal
        self._original_final_proposal = record.original_final_proposal
        self._original_final_input = record.original_final_input
        self._final_fit_trace = record.final_fit_trace
        self._working_pol = pol if record.final_unscaled.size else None
        self.applied_coefficients[pol], self.applied_provenance[pol] = draft.applied
        self._working_calibration = (record.final_unscaled, *draft.applied, record.calibrated) if record.calibrated else None
        self._working_product_row = None
        self.available_calibration.pop(pol, None)
        if draft.available is not None:
            self.available_calibration[pol] = draft.available
        setattr(self, f"calCoeff{pol}", draft.available_factor)

    @property
    def has_editable_final(self):
        return self._working_pol == self.selection.polarization and bool(self._final_unscaled.size)

    def confirm_revision(self, pol):
        """Save the editable candidate pending publication with the other polarization."""
        if pol != self.revision_polarization or not self.has_editable_final:
            raise ValueError(f"{pol} needs a final spectrum from its current stack.")
        if pol in self.revised_polarizations:
            self._revision_drafts[pol] = self._snapshot_revision(pol)
            self._confirmed_revisions.add(pol)

    def publish_revisions(self, destination, *, overwrite, before_publish=None):
        if not self.revised_polarizations or self.unconfirmed_revisions:
            raise ValueError("Confirm the summaries for all revised polarizations before exporting.")
        spectra = [self.finalLHC, self.finalRHC]
        bbcs = self.bbcs_used.copy()
        calibration = self.saved_calibration.copy()
        rows = self._confirmed_rows.copy()
        for index, pol in enumerate(("LHC", "RHC")):
            if pol in self.revised_polarizations:
                draft = self._revision_drafts[pol]
                factor, source = draft.applied
                calibrated = draft.review.calibrated or self._calibrate_row(draft.review.final_unscaled, factor, source)
                spectra[index] = calibrated.samples
                bbcs[index] = draft.review.bbc
                calibration[pol] = draft.applied
                rows[pol] = self._product_row(calibrated, bbcs[index], pol, source, draft.review.accepted)
        coefficients = {pol: pair[0] for pol, pair in calibration.items()}
        provenance = {pol: pair[1] for pol, pair in calibration.items()}
        path = self._write_fits(*spectra, *bbcs, coefficients, provenance,
                                destination=destination, overwrite=overwrite, before_publish=before_publish, rows=rows)

        self.finalLHC, self.finalRHC = spectra
        self.bbcs_used = bbcs
        self._confirmed_rows = rows
        self.saved_calibration = calibration
        self.applied_coefficients.update(coefficients)
        self.applied_provenance.update(provenance)
        for pol in self.revised_polarizations:
            self.polarization_reviews[pol] = self._revision_drafts[pol].review
        self.revised_polarizations.clear()
        self._confirmed_revisions.clear()
        self._revision_drafts.clear()
        self.revision_polarization = None
        self.revision_needs_calibration = False
        self.clearStackedData()
        return path

    def clearStack(self, pol='LHC', *, export=False, destination=None, overwrite=True, before_publish=None):
        spectrum = self.finalFitRes
        if spectrum.shape != self.velTab[self.actualBBC - 1].shape or not np.isfinite(spectrum).all():
            raise ValueError(f"A finite {pol} spectrum on the selected grid is required.")
        if self._working_pol not in (None, pol):
            raise ValueError("The editable spectrum belongs to the other polarization.")
        calibrated = self._working_spectrum()
        row = self._working_product_row
        if row is None or row.spectrum is not calibrated or not self._matches_grid(row.grid, self.actualBBC):
            row = self._product_row(calibrated, self.actualBBC, pol, self.applied_provenance[pol],
                                    self.scansInStack)
        rows = self._confirmed_rows | {pol: row}
        review = self._polarization_review()
        path = None
        if pol == 'RHC':
            args = (np.asarray(self.finalLHC), spectrum, self.bbcs_used[0], self.actualBBC)
            if export:
                if destination is None and overwrite and before_publish is None:
                    path = self._export_fits(*args, rows=rows)
                else:
                    path = self._export_fits(*args, destination=destination, overwrite=overwrite,
                                             before_publish=before_publish, rows=rows)
            else:
                coefficients, _ = self._result_calibration("RHC")
                self._validate_polarizations(*args, coefficients=coefficients)
        setattr(self, f"final{pol}", spectrum)
        self._confirmed_rows = rows
        if path is None:
            self._combined_product = None
        self.bbcs_used[0 if pol == 'LHC' else 1] = self.actualBBC
        self.saved_calibration[pol] = (self.applied_coefficients[pol], self.applied_provenance[pol])
        self.polarization_reviews[pol] = review
        self._working_pol = None
        self.clearStackedData()
        return path

    def clearStackedData(self, *, retain_proposals=False):
        self._scan_fit_cache = None
        self._stack_cache = None
        self._proposed_contributions.clear()
        self._reset_working_spectrum()
        self.stack = []
        self.scansInStack = []
        self._accepted_baselines.clear()
        if retain_proposals:
            self._scan_rfi.clear()
            self._rejection_reasons.clear()
            self._scan_overrides.update(self._scan_proposals)
        else:
            self._clear_decision_details()
        self.scans_proceed = self.__makeScansProceedTable()

    @property
    def selection(self) -> ReductionSelection:
        return self._selection

    @property
    def actualBBC(self) -> int:
        return self.selection.bbcs[self.selection.index]

    @actualBBC.setter
    def actualBBC(self, bbc: int) -> None:
        if not hasattr(self, "_selection"):
            self._selection = ReductionSelection()
        pol = self.selection.polarization
        if self.available_calibration.pop(pol, None) is not None:
            setattr(self, f"calCoeff{pol}", None)
        self._selection = self.selection.with_bbc(pol, bbc)

    def select_bbc(self, polarization: Polarization, bbc: int) -> None:
        if polarization not in ("LHC", "RHC"):
            raise ValueError(f"Unknown polarization: {polarization}")
        if not isinstance(bbc, (int, np.integer)) or not 1 <= bbc <= len(self.velTab):
            raise ValueError(f"BBC {bbc} is outside the observation.")
        if self.revision_polarization == polarization:
            if bbc == self.actualBBC:
                return
            self._mark_revision()
            self.revision_needs_calibration = True
            self.applied_coefficients[polarization] = self.applied_provenance[polarization] = None
            self._restore_edited_scans(bbc, {})
        if polarization == self.selection.polarization:
            self.clearStackedData(retain_proposals=self.revision_polarization == polarization)
        if self.available_calibration.pop(polarization, None) is not None:
            setattr(self, f"calCoeff{polarization}", None)
        self._selection = self.selection.with_bbc(polarization, bbc)

    def select_polarization(self, polarization: Polarization, *, fresh_scans=False) -> None:
        if polarization not in ("LHC", "RHC"):
            raise ValueError(f"Unknown polarization: {polarization}")
        if self.revision_polarization is not None:
            self.open_revision(polarization)
        elif polarization != self.selection.polarization:
            self.clearStackedData()
            self._selection = replace(self.selection, polarization=polarization)
            if fresh_scans:
                self._restore_edited_scans(self.actualBBC, {})

    def setActualBBC(self, BBC):
        if BBC != self.actualBBC:
            self.clearStackedData()
            self.actualBBC = BBC

    def _validate_polarizations(self, lhc, rhc, lhc_bbc, rhc_bbc, *, coefficients=None):
        if lhc_bbc is None or rhc_bbc is None:
            raise ValueError("Both polarizations must be reduced before combining them.")
        lhc_grid, rhc_grid = self.velTab[lhc_bbc - 1], self.velTab[rhc_bbc - 1]
        if lhc.shape != rhc.shape:
            raise ValueError(
                f"Polarization dimensions differ (LHC {lhc.shape}, RHC {rhc.shape}). "
                "Channel-wise Stokes and the shared FITS table require equal dimensions."
            )
        if (lhc.ndim != 1 or not lhc.size or lhc.shape != lhc_grid.shape
                or rhc.shape != rhc_grid.shape
                or lhc.shape != self.freqTab[lhc_bbc - 1].shape
                or rhc.shape != self.freqTab[rhc_bbc - 1].shape
                or not np.isfinite(lhc).all() or not np.isfinite(rhc).all()):
            raise ValueError("Both polarizations need finite spectra matching their BBC grid dimensions.")
        coefficients = self.applied_coefficients if coefficients is None else coefficients
        if (coefficients['LHC'] is None) != (coefficients['RHC'] is None):
            raise ValueError("Both polarizations must have the same calibration units (K or Jy).")

    def final_grid_differences(self):
        """Return max coordinate differences for a mismatch, or None for a match."""
        return self._grid_differences(*self.bbcs_used)

    def selected_grid_differences(self):
        """Return max coordinate differences for the current BBC selections."""
        return self._grid_differences(*self.selection.bbcs)

    def _grid_differences(self, lhc_bbc, rhc_bbc):
        from ncu_salsa_rt4.reduction import grid_differences

        return grid_differences(self._reduction_grid(lhc_bbc), self._reduction_grid(rhc_bbc))

    def _fit_velocity(self, bbc):
        # Keep the exact pre-RT4-014 abscissa for the polynomial solver alone.
        prepared = getattr(self, "prepared_observation", None)
        if prepared is not None and self._matches_grid(prepared.bbc(bbc).grid, bbc):
            return prepared.bbc(bbc).fit_velocity_kms
        return self.velTab[bbc - 1]

    def _reduction_grid(self, bbc):
        from ncu_salsa_rt4.reduction import ReductionGrid

        index = bbc - 1
        return ReductionGrid(float(self.obs.scans[0].rest[index]), self.freqTab[index], self.velTab[index])

    def _matches_grid(self, grid, bbc):
        index = bbc - 1
        velocity, frequency = self.velTab[index], self.freqTab[index]
        return (grid.rest_mhz == self.obs.scans[0].rest[index]
                and grid.velocity_kms.dtype == velocity.dtype and grid.frequency_mhz.dtype == frequency.dtype
                and np.array_equal(grid.velocity_kms, velocity)
                and np.array_equal(grid.frequency_mhz, frequency))

    def _matches_calibration(self, decision, source, pol, bbc):
        from .salsa_backend import hardware_bbc_id, retains_fits_provenance

        first = self.obs.scans[0]
        rest_mhz = first.rest[bbc - 1]
        if source is not None and (
            (source.polarization is not None and source.polarization != pol)
            or (source.bbc_slot is not None and source.bbc_slot != bbc)
            or (source.hardware_id is not None and source.hardware_id != hardware_bbc_id(first, bbc))
            or (source.rest_mhz is not None and source.rest_mhz != rest_mhz)
        ):
            return False
        table = decision.table
        return retains_fits_provenance(decision, source) and (table is None or (
            table.polarization == pol and table.rest_mhz == rest_mhz and table.observation_mjd == self.obs.mjd
        ))

    def _product_row(self, calibrated, bbc, pol, source, accepted):
        from ncu_salsa_rt4.reduced_product import ProductPolarization, SelectionProvenance

        if self.prepared_observation is None or calibrated.samples.size < 2:
            return None
        if not self._matches_calibration(calibrated.calibration, source, pol, bbc):
            return None
        metadata = self.prepared_observation.bbc(bbc)
        grid = metadata.grid
        if not self._matches_grid(grid, bbc) or metadata.systemic_kms != self.obs.scans[0].vlsr[bbc - 1]:
            return None
        selection = None
        if accepted:
            prepared = self.prepared_observation
            selection = SelectionProvenance(
                prepared.identity.observation_id, bbc, prepared.rest_policy, tuple(accepted),
                prepared.tuning_diagnostics(bbc, accepted),
                prepared.registry.digest if prepared.registry else None,
            )
        return ProductPolarization(calibrated, grid, bbc_slot=bbc, systemic_kms=metadata.systemic_kms,
                                   hardware_id=metadata.hardware_id, first_tsys_mk=metadata.first_tsys_mk,
                                   selection=selection)

    def _science_product(self, rows, spectra, bbcs):
        from ncu_salsa_rt4.reduced_product import ReducedProduct

        left, right = rows.get("LHC"), rows.get("RHC")
        for row, samples, bbc in zip((left, right), spectra, bbcs, strict=True):
            if row is None or row.bbc_slot != bbc:
                return None
            validated_samples = row.spectrum.samples
            if (not np.shares_memory(validated_samples, samples)
                    or validated_samples.strides != samples.strides
                    or not np.array_equal(validated_samples, samples)
                    or not self._matches_grid(row.grid, bbc)):
                return None
        existing = self._combined_product
        if existing is not None and existing.lhc is left and existing.rhc is right:
            return existing
        # Explicit-plan and automatic gates remain with the application. Manual review permits mismatch.
        return ReducedProduct(self.prepared_observation.metadata, left, right, allow_grid_mismatch=True)

    def getFinalPols(self):
        from ncu_salsa_rt4.reduction import stokes_from_circular

        lhc, rhc = np.asarray(self.finalLHC), np.asarray(self.finalRHC)
        coefficients, _ = self._result_calibration()
        self._validate_polarizations(lhc, rhc, *self.bbcs_used, coefficients=coefficients)
        product = self._science_product(self._confirmed_rows, (lhc, rhc), self.bbcs_used)
        self._combined_product = product
        stokes = product.stokes if product is not None else stokes_from_circular(lhc, rhc)
        return stokes.i, stokes.v, lhc, rhc

    def x_band(self, bbc=None):
        scans = getattr(getattr(self, "obs", None), "scans", ())
        if not len(scans) or not hasattr(scans[0], "rest"):
            return False
        slot = self.actualBBC if bbc is None else bbc
        return is_x_band(scans[0].rest[slot - 1])

    @cached_property
    def _calibration_ranges(self):
        try:
            return self._calibration_service().configured_ranges()
        except ValueError as exc:
            logger.warning("%s", exc)
            return ()

    def supports_table(self, bbc=None):
        """Check the selected slot against this session's configured open bands."""
        slot = self.actualBBC if bbc is None else bbc
        if self.x_band(slot):
            return False
        frequency = self.obs.scans[0].rest[slot - 1] / 1000.0
        return any(covers_frequency(bounds, frequency) for bounds in self._calibration_ranges)

    def findProperCaltabIndex(self, bbc=None):
        bbc = self.actualBBC if bbc is None else bbc
        frequency = self.obs.scans[0].rest[bbc - 1] / 1000.0
        if self.x_band(bbc):
            return None
        matches = [i for i, table in enumerate(self.caltabs)
                   if not retired_table(table.label, table.freqRange) and table.inRange(frequency)]
        if len(matches) > 1:
            raise ValueError(f"Multiple calibration tables cover BBC {bbc} at {frequency:g} GHz.")
        return matches[0] if matches else None

    def findCalCoefficients(self, lhc=True, *, use_nearest=False, bbc=None):
        """Return the table and valid coefficient for the active BBC and polarization."""
        table, decision = self._table_decision(lhc, use_nearest=use_nearest, bbc=bbc)
        return table, decision.factor

    def _table_decision(self, lhc, *, use_nearest, bbc=None):
        bbc = self.actualBBC if bbc is None else bbc
        if self.x_band(bbc):
            raise ValueError(X_RETIRED)
        table_index = self.findProperCaltabIndex(bbc)
        if table_index is None:
            raise ValueError(f"No calibration table covers BBC {bbc}.")
        table = self.caltabs[table_index]
        return table, table.evaluate(self.obs.mjd, lhc, use_nearest=use_nearest,
                                     rest_mhz=self.obs.scans[0].rest[bbc - 1])

    def table_calibration_proposal(self, lhc, *, use_nearest):
        table, decision = self._table_decision(lhc, use_nearest=use_nearest)
        return decision.factor, self._table_provenance(table, decision, lhc, self.actualBBC)

    def _table_provenance(self, table, decision, lhc, bbc):
        from .salsa_backend import hardware_bbc_id

        return replace(table.provenance_for(decision, lhc), bbc_slot=bbc,
                       hardware_id=hardware_bbc_id(self.obs.scans[0], bbc))

    def prepare_table_calibration(self, lhc=True, *, use_nearest=False):
        pol = 'LHC' if lhc else 'RHC'
        self.available_calibration.pop(pol, None)
        setattr(self, f"calCoeff{pol}", None)
        bbc = self.selection.bbcs[0 if lhc else 1]
        table, decision = self._table_decision(lhc, use_nearest=use_nearest, bbc=bbc)
        coefficient = decision.factor
        source = self._table_provenance(table, decision, lhc, bbc)
        self.available_calibration[pol] = (coefficient, source)
        setattr(self, f"calCoeff{pol}", coefficient)
        if source.method == "ENDPOINT":
            logger.warning("%s %s BBC %s uses factor %g from MJD %g for observation MJD %g",
                           table.label, pol, bbc, coefficient, source.epochs[0], self.obs.mjd)
        return table, source

    def calibrate(self, lhc=True, coefficient=None):
        from ncu_salsa_rt4.calibration import manual_calibration

        pol = 'LHC' if lhc else 'RHC'
        source = CalibrationProvenance("MANUAL")
        if coefficient is None:
            if self.x_band():
                raise ValueError(X_RETIRED)
            coefficient = self.calCoeffLHC if lhc else self.calCoeffRHC
            available = self.available_calibration.get(pol)
            if available is not None and available[0] == coefficient:
                source = available[1]
        check_provenance(source)
        coefficient = manual_calibration(coefficient).factor
        if not self._final_unscaled.size or self._working_pol not in (None, pol):
            raise ValueError(f"No editable {pol} spectrum is available for calibration.")
        scaled = self._working_spectrum(coefficient, source)
        if (self.applied_coefficients[pol], self.applied_provenance[pol]) != (coefficient, source):
            self._mark_revision()
        self._working_pol = pol
        self.applied_coefficients[pol] = float(coefficient)
        self.applied_provenance[pol] = source
        return scaled.samples

    @staticmethod
    def _calibrate_row(samples, factor, source, *, unscaled=None):
        from ncu_salsa_rt4.calibration import UnscaledSpectrum, apply_calibration
        from .salsa_backend import applied_calibration

        if unscaled is None:
            unscaled = UnscaledSpectrum(samples, amplitude_unit="K")
        return apply_calibration(unscaled, applied_calibration(factor, source))

    def _working_spectrum(self, factor=None, source=None):
        if source is None:
            factor = self.applied_coefficients.get(self._working_pol)
            source = self.applied_provenance.get(self._working_pol)
        samples = self._final_unscaled
        cached = self._working_calibration
        unscaled = None
        if cached is not None and cached[0] is samples:
            if cached[1] == factor and (cached[2] is source or (cached[2] == source and (
                source is None or source.method == "MANUAL"
            ))):
                self._working_calibration = (samples, factor, source, cached[3])
                return cached[3]
            unscaled = cached[3].unscaled
        calibrated = self._calibrate_row(samples, factor, source, unscaled=unscaled)
        self._working_calibration = (samples, factor, source, calibrated)
        return calibrated

    def uncalibrate(self, lhc=True):
        pol = 'LHC' if lhc else 'RHC'
        if self._working_pol == pol:
            if self.applied_coefficients[pol] is not None:
                self._mark_revision()
            self.applied_coefficients[pol] = None
            self.applied_provenance[pol] = None
        return self.finalFitRes

    def __makeScansProceedTable(self) -> list[str]:
        return ["NOT_PROCEEDED"] * len(self.obs.mergedScans)
    
    def checkIfAllScansProceeded(self):
        if 'NOT_PROCEEDED' in self.scans_proceed:
            return False
        else:
            return True
    
    def setFitOrder(self, fitOrder):
        if self.fitOrder != fitOrder:
            self._mark_revision()
        self.fitOrder = fitOrder

    def set_scan_fit_bounds(self, bounds, *, origin='Manual'):
        self.scan_origin = origin
        if self.fitBoundsChannels != bounds:
            self._mark_revision()
        self.fitBoundsChannels = bounds
    
    def _result_calibration(self, pending=None):
        coefficients = self.applied_coefficients.copy()
        provenance = self.applied_provenance.copy()
        for pol, (factor, source) in self.saved_calibration.items():
            check_provenance(source)
            if pol != pending:
                coefficients[pol], provenance[pol] = factor, source
        return coefficients, provenance

    def _export_fits(self, lhc, rhc, lhc_bbc, rhc_bbc, *, pending="RHC", destination=None, overwrite=True,
                     before_publish=None, rows=None):
        coefficients, provenance = self._result_calibration(pending)
        return self._write_fits(lhc, rhc, lhc_bbc, rhc_bbc, coefficients, provenance,
                                destination=destination, overwrite=overwrite, before_publish=before_publish, rows=rows)

    def _write_fits(self, lhc, rhc, lhc_bbc, rhc_bbc, coefficients, provenance, *, destination, overwrite,
                    before_publish=None, rows=None):
        from ncu_salsa_rt4.scientific_contracts import SALSA_FITS
        from .salsa_backend import supplied_product

        spectra, bbcs = (lhc, rhc), (lhc_bbc, rhc_bbc)
        self._validate_polarizations(*spectra, *bbcs, coefficients=coefficients)
        rows = self._confirmed_rows if rows is None else rows
        for pol, row in rows.items():
            if row is not None and row.selection is not None:
                for index in row.selection.accepted:
                    self.prepared_observation.require_tsys(
                        index, row.bbc_slot, max_tsys_k=self._tsys_limits.get((pol, row.bbc_slot)),
                    )
        product = self._science_product(rows, spectra, bbcs)
        if product is not None and any(
            row.spectrum.calibration.factor != coefficients[pol]
            or not self._matches_calibration(row.spectrum.calibration, provenance.get(pol), pol, row.bbc_slot)
            for pol, row in (("LHC", product.lhc), ("RHC", product.rhc))
        ):
            product = None
        serialized = product
        # The strict reader-compatible profile requires channels outside both edge windows.
        if product is None or lhc.size <= 2 * SALSA_FITS.edge_zero_channels:
            serialized = supplied_product(
                self.obs, spectra, bbcs, self.freqTab, self.velTab, coefficients, provenance,
                prepared_metadata=getattr(self.prepared_observation, "metadata", None),
                full_bandwidths={
                    slot: self.prepared_observation.bbc(slot).nominal_bandwidth_mhz for slot in bbcs
                    if self.prepared_observation is not None
                    and self._matches_grid(self.prepared_observation.bbc(slot).grid, slot)
                    and self.prepared_observation.bbc(slot).systemic_kms == self.obs.scans[0].vlsr[slot - 1]
                },
            )
        path = publish_reduced_fits(self.obs, serialized, destination=destination, overwrite=overwrite,
                                    before_publish=before_publish)
        self._combined_product = product
        return path

    def saveReducedDataToFits(self, *, destination=None, overwrite=True, before_publish=None):
        if self.revised_polarizations:
            raise ValueError("Confirm and publish the revised polarizations before exporting.")
        return self._export_fits(np.asarray(self.finalLHC), np.asarray(self.finalRHC), *self.bbcs_used,
                                 pending=None, destination=destination, overwrite=overwrite,
                                 before_publish=before_publish)

    def append0(self, napis):
        if napis[0] == "-":
            return "-0" + napis[1] if len(napis) == 2 else napis
        return "0" + napis if len(napis) == 1 else napis

    def calculateSNR(self, spectrum=None):
        """Historical SNR for a running stack or an explicitly supplied row."""
        from ncu_salsa_rt4.reduction import stack_peak_snr

        stack = self.stack_mean() if spectrum is None else spectrum
        return stack_peak_snr(stack)
