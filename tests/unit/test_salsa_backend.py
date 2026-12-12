from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

import numpy as np
import pytest
from ncu_salsa_rt4 import programmatic as science
from ncu_salsa_rt4.calibration import (
    CalibrationDomainError, CalibrationUnavailableError, InvalidCalibrationError,
)
from ncu_salsa_rt4.reduced_fits import build_reduced_fits

from simpleSingleDishDataReductor.data import salsa_backend as adapter
from simpleSingleDishDataReductor.data.caltabClass import CalibrationProvenance
from simpleSingleDishDataReductor.data.programmatic import PolarizationPlan
from simpleSingleDishDataReductor.data.review import BaselineSettings, FinalProposal, ScanProposal


@pytest.fixture
def raw():
    channels = np.arange(128, dtype=float)
    pairs = [SimpleNamespace(
        mjd=60001.0,
        pols=np.stack([slot + np.sin(channels / (index + slot)) for slot in (1, 2, 3, 4)]),
    ) for index in range(5)]
    headers = [SimpleNamespace(
        NNch=128, mjd=60001.0, isotime="2023-02-26T00:00:00", sourcename="Adapter test",
        fname=f"raw_{i}.dat", AZ=22.0, EL=39.0, rah=12, ram=5, ras=2.1, decd=-2, decm=8, decs=1.5,
        rest=(6668.518, 6668.518, 22235.08, 22235.08), bw=(4.0, 4.0, 8.0, 8.0),
        vlsr=(10.0, 10.0, 10.0, 10.0), tsys=(20000., 21000., 50000., 51000.), bbcnr=(17, 4, 8, 29),
    ) for i in range(10)]
    return SimpleNamespace(isOnOff=False, archive_filename="observation.tar.bz2", mjd=60001.0,
                           scans=headers, mergedScans=pairs)


def frozen_plan(orders, final_order):
    # Decisions from SALSA's frozen SSDDR synthetic-short case, on local test rows.
    scan_bounds = ((2, 25), (42, 64), (96, 126))
    scans = tuple(ScanProposal(
        order is not None, None if order is None else BaselineSettings(order, scan_bounds, 0.015),
        ((13, 15), (64, 64)) if index == 2 else (), reason="Explicit audit rejection" if order is None else "",
    ) for index, order in enumerate(orders))
    final = FinalProposal(BaselineSettings(final_order, ((2, 16), (48, 62)), 0.015), ((6, 8),))
    return PolarizationPlan(scans, final)


@pytest.fixture
def table_snapshot():
    tables = []
    for member, text in (("CALTAB_L1", "10000 2\n10002 4\n"), ("CALTAB_R1", "10000 3\n10002 7\n")):
        tables.append(dict(name=member, text=text, coverage_mjd=[60000.0, 60002.0],
                           sha256=sha256(text.encode()).hexdigest()))
    return dict(version=1, generation="test-generation", bands=[
        dict(label="CALTAB_M", bounds_ghz=[6.5, 6.8], tables=tables),
    ])


def test_frozen_decisions_fit_and_stack_in_supplied_order(raw):
    prepared = adapter.prepare_raw_observation(raw)
    left = adapter.polarization_plan(prepared, 1, frozen_plan((None, 1, 2, None, 1), 0),
                                     accepted_order=[4, 1, 2])
    right = adapter.polarization_plan(prepared, 2, frozen_plan((2, None, 3, 2, 2), 1))
    result = science.reduce_observation(prepared, science.ReductionPlan(left, right), retain_intermediates=True)
    assert prepared.identity.filename == "observation.tar.bz2"
    assert (left.bbc_slot, right.bbc_slot) == (1, 2)
    assert (result.product.lhc.hardware_id, result.product.rhc.hardware_id) == (17, 4)
    assert tuple(decision.pair_index for decision in left.scans) == (0, 1, 2, 3, 4)
    left_trace, right_trace = result.traces
    assert left_trace.stack.accepted == (4, 1, 2)
    assert right_trace.stack.accepted == (0, 2, 3, 4)
    assert [row.contribution is None for row in left_trace.scans] == [True, False, False, True, False]
    scan = left_trace.scans[2]
    assert scan.pair is prepared.pair(2)
    assert tuple(member.index for member in scan.pair.members) == (4, 5)
    assert scan.decision.baseline.order == 2
    assert scan.decision.baseline.edge_fraction == 0.015
    np.testing.assert_array_equal(np.flatnonzero(scan.edit_mask), [12, 13, 14, 63])
    np.testing.assert_array_equal(np.flatnonzero(scan.fit.fit.mask), np.r_[1:25, 41:64, 95:126])
    np.testing.assert_array_equal(scan.contribution.samples,
                                  (scan.fit.fit.residual[:64] - scan.fit.fit.residual[64:]) / 2)
    np.testing.assert_array_equal(left_trace.stack.mean, np.mean([
        left_trace.scans[i].contribution.samples for i in (4, 1, 2)
    ], axis=0))
    assert left_trace.final.decision.baseline.order == 0
    np.testing.assert_array_equal(np.flatnonzero(left_trace.final.edit_mask), [6, 7, 8])
    np.testing.assert_array_equal(np.flatnonzero(left_trace.final.baseline_fit.mask), np.r_[2:16, 48:62])

    product = result.product
    lhc, rhc = product.lhc.spectrum.samples, product.rhc.spectrum.samples
    assert product.stokes.convention == "ssddr_working_stokes_v2"
    assert np.any(lhc != rhc)
    np.testing.assert_array_equal(product.stokes.i, (rhc + lhc) / 2)
    np.testing.assert_array_equal(product.stokes.v, (rhc - lhc) / 2)
    with build_reduced_fits(product, producer_release="test") as hdus:
        assert hdus[1].columns.names == ["Pol 1", "Pol 2"]
        assert hdus[1].header["CALMETH1"] == "NONE"
        np.testing.assert_array_equal(hdus[1].data["Pol 1"], lhc[::-1].astype(np.float32))
        np.testing.assert_array_equal(hdus[1].data["Pol 2"], rhc[::-1].astype(np.float32))


def test_reuse_prepared_rows_and_copy_only_the_working_row(raw):
    prepared = adapter.prepare_raw_observation(raw)
    baseline = BaselineSettings(1, ((2, 25), (42, 64), (96, 126)))
    unchanged = science.reduce_scan(prepared, 1, adapter.scan_decision(prepared, 1, baseline))
    edited = science.reduce_scan(prepared, 1, adapter.scan_decision(prepared, 1, baseline, rfi=((13, 15),)))
    assert unchanged.pair is edited.pair
    source = raw.mergedScans[1].pols[0]
    before = source.copy()
    assert np.shares_memory(edited.original, source)
    assert np.shares_memory(unchanged.interpolated, source)
    assert not np.shares_memory(edited.interpolated, source)
    assert not np.shares_memory(edited.contribution.samples, source)
    stack = science.stack_scans(prepared, 1, (edited.contribution,))
    final = science.finish_stack(stack, adapter.final_decision(FinalProposal()))
    for row in (edited.original, edited.interpolated, edited.contribution.samples, stack.mean, final.unscaled.samples):
        assert not row.flags.writeable
        with pytest.raises(ValueError, match="read-only"):
            row[0] = 100.0
    working_row = edited.interpolated.copy()
    working_row[0] = 100.0
    assert edited.interpolated[0] != 100.0
    np.testing.assert_array_equal(source, before)
    del source
    raw.mergedScans.clear()
    np.testing.assert_array_equal(prepared.pair(1).row(1), before)


@pytest.mark.parametrize("mode,epoch,slot,factor,method", [
    ("table", 60001.0, 1, 3.0, "INTERP"),
    ("endpoint", 60003.0, 1, 4.0, "ENDPOINT"),
    ("manual", 60001.0, 3, 1.0, "MANUAL"),
    ("uncalibrated", 60001.0, 3, None, "NONE"),
])
def test_calibration_configurations(raw, table_snapshot, mode, epoch, slot, factor, method):
    raw.mjd = epoch
    prepared = adapter.prepare_raw_observation(raw)
    plan = frozen_plan((None, 1, 2, None, 1), 0)
    choice = adapter.table_calibration_decision(table_snapshot, use_nearest=mode == "endpoint")
    if mode == "manual":
        plan = replace(plan, final=replace(plan.final, coefficient=1.0, calibration=CalibrationProvenance("MANUAL")))
    mapped = adapter.polarization_plan(prepared, slot, plan, table=choice if mode in ("table", "endpoint") else None,
                                       uncalibrated_reason="no resource at 22 GHz")
    scan = science.reduce_scan(prepared, slot, mapped.scans[1])
    final = science.finish_stack(science.stack_scans(prepared, slot, (scan.contribution,)), mapped.final)
    row = science.calibrate_final(final, "LHC", mapped.calibration).spectrum
    assert row.unscaled is final.unscaled
    assert row.calibration.method == method
    assert row.calibration.factor == factor
    assert row.amplitude_unit == ("K" if factor is None else "Jy")
    np.testing.assert_array_equal(row.samples, final.unscaled.samples if factor is None else final.unscaled.samples * factor)
    if mode in ("table", "endpoint"):
        provenance = row.calibration.table
        assert provenance.band.generation == "test-generation"
        assert provenance.curve.identity == "CALTAB_M/CALTAB_L1"
        assert provenance.curve.checksum == table_snapshot["bands"][0]["tables"][0]["sha256"]
        assert provenance.epochs == ((60000.0, 60002.0) if mode == "table" else (60002.0, 60002.0))
        assert science.calibrate_final(final, "RHC", choice).spectrum.calibration.factor == (5.0 if mode == "table" else 7.0)
    if mode == "endpoint":
        with pytest.raises(CalibrationDomainError):
            science.calibrate_final(final, "LHC", replace(choice, use_nearest=False))
    if mode == "uncalibrated":
        assert row.calibration.reason == "no resource at 22 GHz"
        with pytest.raises(CalibrationUnavailableError):
            science.calibrate_final(final, "LHC", choice)


@pytest.mark.parametrize("slot,order,error", [
    (0, None, "BBC slot"), (17, None, "BBC slot"), (1, (4, 1, 1), "each accepted scan"),
    (1, (4, 1, 3), "each accepted scan"), (1, (-1, 1, 2), "Pair index"),
])
def test_reject_invalid_bbc_and_stack_membership(raw, slot, order, error):
    with pytest.raises(ValueError, match=error):
        adapter.polarization_plan(adapter.prepare_raw_observation(raw), slot,
                                  frozen_plan((None, 1, 2, None, 1), 0), accepted_order=order)


def test_reject_invalid_raw_and_decisions(raw, table_snapshot):
    prepared = adapter.prepare_raw_observation(raw)
    plan = frozen_plan((None, 1, 2, None, 1), 0)
    with pytest.raises(ValueError, match="one decision per merged scan"):
        adapter.polarization_plan(prepared, 1, replace(plan, scans=plan.scans[1:]))
    with pytest.raises(ValueError, match="accepted scan needs baseline"):
        adapter.polarization_plan(prepared, 1, replace(plan, scans=(ScanProposal(True), *plan.scans[1:])))
    with pytest.raises(ValueError, match="Pair index"):
        adapter.scan_decision(prepared, len(raw.mergedScans), None)
    with pytest.raises(ValueError, match="outside"):
        science.reduce_scan(prepared, 1, adapter.scan_decision(prepared, 1, None, rfi=((0, 0),)))
    raw.mergedScans[0].pols = np.ones((3, 128))
    with pytest.raises(ValueError, match="four floating-point rows"):
        adapter.prepare_raw_observation(raw)

    with pytest.raises(InvalidCalibrationError, match="positive"):
        adapter.calibration_decision(FinalProposal(coefficient=0.0))
    with pytest.raises(ValueError, match="original calibration snapshot"):
        adapter.calibration_decision(FinalProposal(coefficient=1.0, calibration=CalibrationProvenance("EXACT")))
    table_snapshot["bands"][0]["tables"][0]["sha256"] = "0" * 64
    with pytest.raises(InvalidCalibrationError, match="checksum mismatch"):
        adapter.table_calibration_decision(table_snapshot, use_nearest=False)
