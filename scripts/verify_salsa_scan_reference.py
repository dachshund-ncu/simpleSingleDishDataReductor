"""Replay S.6A scan decisions through the SSDDR session against frozen arrays."""

import argparse
from hashlib import file_digest
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from astropy.config import set_temp_cache, set_temp_config
from astropy.utils import data, iers
import numpy as np
from ncu_salsa_rt4 import reduction
from ncu_salsa_rt4.scan_set import ScanSet

from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.review import BaselineSettings, ScanProposal


def compare(name, session, decision, arrays):
    matched = set()

    def exact(key, value):
        actual = np.asarray(value)
        expected = arrays[key]
        assert actual.shape == expected.shape and actual.dtype == expected.dtype, (name, key)
        assert actual.tobytes() == expected.tobytes(), (name, key)
        matched.add(key)

    prepared = session.prepared_observation
    assert isinstance(session.obs, ScanSet)
    assert prepared.on_off is decision["on_off"]
    assert prepared.metadata.source == decision["source"]
    assert prepared.metadata.observation_mjd == decision["observation_mjd"]
    assert [member.filename for member in prepared.scans] == decision["raw_member_basenames"]
    exact("input.pairs", np.stack([pair.pols for pair in session.obs.mergedScans]))
    exact("input.pair_mjd", [pair.mjd for pair in prepared.pairs])
    exact("input.pair_members_zero_based", [[member.index for member in pair.members] for pair in prepared.pairs])
    exact("input.raw_bbc_ids", [member.hardware_ids for member in prepared.scans])
    for key in ("freqTab", "velTab", "timeTab", "mergedTimeTab", "tsysTab", "zTab", "totalFluxTab"):
        exact(f"observation.{key}", getattr(session, key))

    for pol, settings in decision["effective"].items():
        session.select_polarization(pol, fresh_scans=True)
        bbc = session.actualBBC
        assert bbc == settings["bbc"]
        for pair, scan in enumerate(settings["scans"]):
            key = f"{pol}.scan.{pair}"
            saved = scan["baseline"]
            baseline = BaselineSettings(saved["order"], saved["bounds"], saved["edge_fraction"]) if saved else None
            labels = arrays[f"{key}.labels"] if scan["has_labels"] else None
            proposal = ScanProposal(scan["accepted"], baseline, scan["rfi"], scan["reason"], labels)
            with patch.object(reduction, "interpolate_channels", wraps=reduction.interpolate_channels) as interpolate:
                session.apply_scan_proposal(pair, proposal)
            if labels is not None:
                exact(f"{key}.labels", np.asarray(session.scan_segmentation(pair), dtype=labels.dtype))
            # The frozen masks also cover rejected scans and isolated edge channels.
            assert interpolate.call_count == bool(scan["rfi"])
            mask = (interpolate.call_args.args[1] if scan["rfi"] else
                    np.zeros(prepared.pair(pair).row(bbc).size, dtype=bool))
            exact(f"{key}.edit_mask", mask)
            row = session.scan_samples(bbc, pair)
            if f"{key}.after_interpolation" in arrays:
                exact(f"{key}.after_interpolation", row)
            if not scan["accepted"]:
                continue
            result = session.scan_fit(bbc, baseline.order, pair, baseline.bounds, edge_fraction=baseline.edge_fraction)
            fit = result.fit
            for field in ("coefficients", "baseline", "rank", "singular_values", "rcond"):
                exact(f"{key}.{field}", getattr(fit, field))
            exact(f"{key}.fit_mask", fit.mask)
            exact(f"{key}.fit_x", result.channels[fit.mask])
            exact(f"{key}.fit_y", row[fit.mask])
            exact(f"{key}.lstsq_residuals", fit.least_squares_residuals)
            exact(f"{key}.preview_fit_rms", session.calculateFitRMS(fit.residual))
            exact(f"{key}.residual_rms", session.calculateFitRMS(result.contribution))
            if not prepared.on_off:
                exact(f"{key}.unfolded_residual", fit.residual)
            # Reaccept through the manual API to exercise its projection and in-place replacement.
            slot = session.scansInStack.index(pair)
            assert session.stack[slot].tobytes() == result.contribution.tobytes()
            session.addToStack(pair, baseline=baseline)
            assert np.shares_memory(session.stack[slot], result.contribution)
        assert session.scans_proceed == settings["statuses"]
        assert session.scansInStack == settings["acceptance_order_zero_based"]
        exact(f"{pol}.stack.accepted", session.scansInStack)
        exact(f"{pol}.stack.residuals", np.stack(session.stack))
        exact(f"{pol}.stack.mean", session.stack_mean())
        historical_mean = arrays[f"{pol}.stack.mean"]
        historical_noise = arrays[f"{pol}.stack.edge_rms"]
        assert session.calculateSNR() == historical_mean.max() / historical_noise

    return len(matched)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salsa-source", type=Path, required=True)
    parser.add_argument("--replay", type=Path, required=True, help="Existing independent full SSDDR captures")
    parser.add_argument("--de430", type=Path, required=True)
    args = parser.parse_args()
    sys.path.append(str(args.salsa_source.resolve()))
    from tests.reference.ssddr.capture import HERE, read_json, setup_astronomy

    cases = read_json(HERE / "cases.json")
    manifest = read_json(HERE / "manifest.json")
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temporary, set_temp_cache(temporary), set_temp_config(temporary), (
        data.conf.set_temp("allow_internet", False)
    ), iers.conf.set_temp("auto_download", False):
        setup_astronomy(Path(temporary), args.de430, manifest)
        for name, case in cases.items():
            if "archive" not in case:
                continue
            archive = root / case["archive"]
            with archive.open("rb") as stream:
                assert file_digest(stream, "sha256").hexdigest() == case["sha256"]
            decision = read_json(args.replay / f"{name}.json")
            session = dataContainter(None, str(archive), case["on_off"], load_calibration=False, bbcs=case["bbcs"])
            with np.load(args.replay / f"{name}.npz", allow_pickle=False) as arrays:
                count = compare(name, session, decision, arrays)
            print(f"{name}: {count} exact array comparisons", flush=True)


if __name__ == "__main__":
    main()
