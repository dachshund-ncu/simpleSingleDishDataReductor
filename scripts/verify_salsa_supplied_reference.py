#!/usr/bin/env python3
"""Verify the SSDDR supplied path against the independent SALSA S.6F.1 capture."""

import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np
from ncu_salsa_rt4 import calibration, reduced_fits
from ncu_salsa_rt4.reduced_product import SuppliedSpectralProduct

from simpleSingleDishDataReductor.data import exports
from simpleSingleDishDataReductor.data.caltabClass import CalibrationProvenance
from simpleSingleDishDataReductor.data.dataClass import dataContainter


def verify(salsa_source, historical, output):
    sys.path.append(str(salsa_source))
    from tests.reference.ssddr.supplied_compatibility import FITS_CASES, INVERSE_CASES, TABLE_TEXT, session_for
    from tests.reference.ssddr.verify_supplied_integration import check_manual_edits

    reference = json.loads((salsa_source / "tests/reference/ssddr/supplied_compatibility.json").read_text())
    output.mkdir(parents=True, exist_ok=False)

    def compare(session, name, reference_name):
        target = output / f"{name}.fits"
        with (patch.object(exports, "version", return_value=reference["producer_release"]),
              patch.object(reduced_fits, "write_reduced_fits", wraps=reduced_fits.write_reduced_fits) as writer):
            session.saveReducedDataToFits(destination=target, overwrite=False)
        writer.assert_called_once()
        product, stage = writer.call_args.args
        assert isinstance(product, SuppliedSpectralProduct)
        assert writer.call_args.kwargs["profile"] is reduced_fits.FitsSerializationProfile.SSDDR_SUPPLIED
        assert stage.parent.parent == output and not stage.parent.exists()
        expected = (historical / f"{reference_name}.fits").read_bytes()
        assert sha256(expected).hexdigest() == reference["fits_sha256"][reference_name]
        assert target.read_bytes() == expected, name
        return product

    for name in FITS_CASES:
        compare(session_for(name, dataContainter, CalibrationProvenance), name, name)

    name = "flattened-and-replaced"
    session = session_for(name, dataContainter, CalibrationProvenance)
    original = calibration.table_calibration(
        (calibration.CalibrationBand("CALTAB_M", (5.9, 7.0), lhc=TABLE_TEXT[0], rhc=TABLE_TEXT[1],
                                     generation="old-generation"),),
        rest_mhz=6035.092, observation_mjd=51500., polarization="LHC",
    )
    _, flat = session.saved_calibration["LHC"]
    session.saved_calibration["LHC"] = (
        original.factor, replace(flat, scientific=original, bbc_slot=3, hardware_id=92),
    )
    product = compare(session, "different-original-binding", name)
    binding = product.lhc.calibration
    assert (binding.polarization, binding.bbc_slot, binding.hardware_id, binding.rest_mhz) == ("LHC", 3, 92, 6035.092)
    assert binding.observation_mjd == 51500. and binding.coverage_mjd == (51000., 52000.)
    assert (product.observation.observation_mjd, product.lhc.bbc_slot, product.lhc.rest_mhz) == (58908.6, 2, 6668.518)
    np.testing.assert_array_equal(product.lhc.samples, session.finalLHC)

    for name, (samples, factor) in INVERSE_CASES.items():
        session = dataContainter(None, load_calibration=False)
        session.finalFitRes = np.ones(3)
        session.calibrate(coefficient=factor)
        with (np.errstate(over="ignore"),
              patch.object(calibration, "unscale_supplied_calibrated_row",
                           wraps=calibration.unscale_supplied_calibrated_row) as inverse):
            session.finalFitRes = samples
        inverse.assert_called_once()
        checkpoint = session._final_unscaled
        assert checkpoint.flags.writeable and not np.shares_memory(checkpoint, samples)
        assert checkpoint.astype("<f8").tobytes().hex() == reference["inverse_float64_le_hex"][name]

    session = dataContainter(None, load_calibration=False)
    original = np.array([0.1, 0.2, 0.7])
    session.finalFitRes = original
    checkpoint = session._final_unscaled
    working = session.calibrate(coefficient=3.)
    assert (working / 3.).tobytes() != original.tobytes()
    with patch.object(calibration, "unscale_supplied_calibrated_row") as inverse:
        session.finalFitRes = working.copy()
        inverse.assert_not_called()
    assert session._final_unscaled is checkpoint
    np.testing.assert_array_equal(session.calibrate(coefficient=2.), original * 2.)
    np.testing.assert_array_equal(session.uncalibrate(), original)
    check_manual_edits(dataContainter)
    print(f"{len(FITS_CASES) + 1} exact FITS files, seven inverse assignments, checkpoint and sequential edits verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salsa-source", required=True, type=Path)
    parser.add_argument("--historical", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    verify(args.salsa_source.resolve(), args.historical, args.output.resolve())
