"""Publish the frozen SSDDR decisions through the application and compare its final products."""

import argparse
from contextlib import nullcontext
from dataclasses import replace
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from astropy.config import set_temp_cache, set_temp_config
from astropy.io import fits
from astropy.utils import data, iers
import numpy as np
from ncu_salsa_rt4 import NativeSpectrum, reduced_fits, reduction

from simpleSingleDishDataReductor.data import dataClass
from simpleSingleDishDataReductor.data.programmatic import load_session
from simpleSingleDishDataReductor.data.workspace import Workspace


def compare_fits(actual, historical, product, compare_records):
    differences = set()
    with fits.open(actual) as found, fits.open(historical) as expected:
        found.verify("exception")
        assert found[0].header["VERSION"] == version("simpleSingleDishDataReductor")
        for index, (hdu, reference) in enumerate(zip(found, expected, strict=True)):
            assert type(hdu) is type(reference)
            for new, old in zip(hdu.header.cards, reference.header.cards, strict=True):
                assert (new.keyword, new.comment, type(new.value)) == (old.keyword, old.comment, type(old.value))
                if new.value == old.value:
                    continue
                if index == 1 and new.keyword == "DOPP_VSU":
                    assert new.value == product.observation.lsr_kms
                    assert abs(new.value - old.value) <= 2 * abs(np.spacing(old.value))
                elif not (index == 0 and new.keyword == "VERSION"):
                    raise AssertionError((actual, new, old))
                differences.add(new.keyword)

    # Check every byte after substituting just the permitted original header cards.
    normalized = bytearray(actual.read_bytes())
    golden = historical.read_bytes()
    for key in differences:
        tag = key.encode("ascii").ljust(8)
        [offset] = (i for i in range(0, len(golden), 80) if golden[i:i + 8] == tag)
        normalized[offset:offset + 80] = golden[offset:offset + 80]
    assert normalized == golden, (actual, differences)

    def decode(path):
        spectrum = NativeSpectrum.from_fits(path)
        metadata = spectrum.metadata
        return replace(spectrum, metadata=replace(metadata, header_cards=tuple(
            card for card in metadata.header_cards if card.keyword not in differences
        )))

    compare_records(decode(actual), decode(historical))
    return sorted(differences)


def verify_case(session, decision, arrays, final_results, exact):
    product = session._combined_product
    assert product is not None
    i, v, _, _ = session.getFinalPols()
    exact(i, arrays["final.stokes_i"])
    exact(v, arrays["final.stokes_v_writer_convention"] / 2)
    assert product.stokes.convention == "ssddr_working_stokes_v2"
    for (pol, review), (axis, reduced), row in zip(session.polarization_reviews.items(), final_results,
                                                  (product.lhc, product.rhc), strict=True):
        settings = decision["effective"][pol]
        assert review.bbc == row.bbc_slot == settings["bbc"]
        assert review.accepted == tuple(settings["acceptance_order_zero_based"])
        assert review.decisions == tuple(settings["statuses"])
        exact(np.stack(review.residuals), arrays[f"{pol}.stack.residuals"])
        exact(review.mean, arrays[f"{pol}.stack.mean"])
        exact(row.grid.velocity_kms, axis)
        exact(row.grid.frequency_mhz, arrays["observation.freqTab"][review.bbc - 1])
        exact(row.grid.velocity_kms, arrays["observation.velTab"][review.bbc - 1])
        key = f"{pol}.final"
        exact(reduced.edit_mask, arrays[f"{key}.edit_mask"])
        exact(reduced.interpolated, arrays[f"{key}.after_interpolation"])
        if reduced.fit is not None:
            fit = reduced.fit
            exact(fit.mask, arrays[f"{key}.fit_mask"])
            for field in ("coefficients", "baseline", "rank", "singular_values", "rcond"):
                exact(getattr(fit, field), arrays[f"{key}.{field}"])
        exact(row.spectrum.unscaled.samples, arrays[f"{key}.unscaled"])
        exact(row.spectrum.samples, arrays[f"{key}.calibrated_or_original"])
        exact(row.rms, arrays[f"{key}.rms"])
        exact(row.snr, arrays[f"{key}.snr"])
        assert row.spectrum.calibration.factor == settings["final"]["coefficient"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salsa-source", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--de430", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.append(str(args.salsa_source.resolve()))
    from tests.reference.ssddr.capture import HERE, load_tables, read_json, restore_plans, setup_astronomy, synthetic_observation
    from tests.reference.ssddr.test_calibration_products import compare_records, exact

    root = Path(__file__).resolve().parents[1]
    fixtures = read_json(HERE / "cases.json")
    args.output.mkdir()
    with TemporaryDirectory() as temporary, set_temp_cache(temporary), set_temp_config(temporary), (
        data.conf.set_temp("allow_internet", False)
    ), iers.conf.set_temp("auto_download", False):
        setup_astronomy(Path(temporary), args.de430, read_json(HERE / "manifest.json"))
        tables = load_tables()
        for name, case in fixtures.items():
            if "archive" in case:
                archive = root / case["archive"]
                with archive.open("rb") as stream:
                    assert file_digest(stream, "sha256").hexdigest() == case["sha256"]
                reader = nullcontext()
            else:
                archive = args.output / "synthetic.tar.bz2"
                observation = synthetic_observation()
                observation.isOnOff = case["on_off"]
                reader = patch.object(dataClass, "load_observation", return_value=observation)
            with reader:
                session = load_session(archive, case["on_off"], False, case["bbcs"])
            session.replace_calibration_tables(tables)
            decision = read_json(args.replay / f"{name}.json")
            final_results = []
            finalize = reduction.finalize_spectrum

            def observe(axis, mean, **kwargs):
                result = finalize(axis, mean, **kwargs)
                final_results.append((axis, result))
                return result

            with np.load(args.replay / f"{name}.npz", allow_pickle=False) as arrays:
                plans = list(restore_plans(decision["effective"], arrays))
                mode = case["calibration"]
                if mode.startswith("table"):
                    for j, plan in enumerate(plans):
                        table, selected = session._table_decision(j == 0, use_nearest=mode == "table_endpoint",
                                                                  bbc=case["bbcs"][j])
                        source = table.provenance_for(selected, j == 0)
                        assert source == plan.final.calibration and selected.factor == plan.final.coefficient
                        plans[j] = replace(plan, final=replace(plan.final, calibration=source))
                workspace = Workspace(args.output, calibrate=False)
                (entry,), _ = workspace.add([archive], on_off=case["on_off"], bbcs=case["bbcs"])
                with (patch.object(reduction, "finalize_spectrum", side_effect=observe),
                      patch.object(dataClass, "write_fits", side_effect=AssertionError("Legacy FITS writer ran")),
                      patch.object(reduced_fits, "write_reduced_fits", wraps=reduced_fits.write_reduced_fits) as writer):
                    result = workspace.reduce(entry, plans, destination=args.output / f"{name}.fits",
                                              allow_grid_mismatch=case.get("allow_grid_mismatch", False),
                                              loader=lambda *_: session)
                assert writer.call_count == 1 and len(final_results) == 2
                assert workspace.product_owner(result) == entry.id
                verify_case(session, decision, arrays, final_results, exact)
            cards = compare_fits(result, args.replay / result.name, session._combined_product, compare_records)
            print(f"{name}: exact science and FITS payload, differing cards {cards}", flush=True)


if __name__ == "__main__":
    main()
