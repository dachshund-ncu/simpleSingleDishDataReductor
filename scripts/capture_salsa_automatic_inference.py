"""Capture comparable CPU inference and science signatures from an installed SSDDR."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from astropy.config import set_temp_cache, set_temp_config
from astropy.utils import data, iers
from ncu_salsa_rt4 import NativeSpectrum
import numpy as np

from simpleSingleDishDataReductor.data.automation import DecisionProvider
from simpleSingleDishDataReductor.data.workspace import Workspace
from simpleSingleDishDataReductor.ml import segmentation
from simpleSingleDishDataReductor.ml.bundles import BundleManager


CASES = (
    ("frequency_switch", "tests/sample_data/g30p398_20160517.tar.bz2", False),
    ("on_off", "tests/sample_data_k/g111p25_20170318.tar.bz2", True),
)


def signature(values):
    array = np.asarray(values)
    return array.shape, array.dtype.str, sha256(array.tobytes()).hexdigest()


def capture(workspace, entry, provider, path, *, historical_working_v):
    records = {name: [] for name in ("tensors", "logits", "probabilities", "spectra_and_labels")}
    preprocess = segmentation.preprocess
    logits = segmentation.SegmentationModel.logits
    predict = segmentation.SegmentationModel.predict
    choose = provider._predict

    def observe_preprocessing(*args, **kwargs):
        tensor = preprocess(*args, **kwargs)
        records["tensors"].append(signature(tensor))
        return tensor

    def observe_logits(model, inputs):
        output = logits(model, inputs)
        records["logits"].append((model.identity.stage, signature(output)))
        return output

    def observe_predict(model, *args, **kwargs):
        output = predict(model, *args, **kwargs)
        records["probabilities"].append((model.identity.stage, signature(output)))
        return output

    def observe_policy(stage, samples):
        labels, identity = choose(stage, samples)
        records["spectra_and_labels"].append((stage, signature(samples), signature(labels), asdict(identity)))
        return labels, identity

    with (patch.object(segmentation, "preprocess", observe_preprocessing),
          patch.object(segmentation.SegmentationModel, "logits", observe_logits),
          patch.object(segmentation.SegmentationModel, "predict", observe_predict),
          patch.object(provider, "_predict", observe_policy)):
        workspace.reduce(entry, provider=provider, destination=path)

    session = entry.session
    records["review"] = {}
    for pol, review in session.polarization_reviews.items():
        records["review"][pol] = {
            "accepted": review.accepted,
            "decisions": review.decisions,
            "residuals": signature(review.residuals),
            "mean": signature(review.mean),
            "unscaled": signature(review.final_unscaled),
            "scan_proposals": [asdict(review.scan_proposals[i]) for i in sorted(review.scan_proposals)],
            "final_proposal": asdict(review.final_proposal),
            "final_fit_mask": signature(review.final_fit_trace.mask) if review.final_fit_trace else None,
        }
    i, v, left, right = session.getFinalPols()
    if historical_working_v:
        v = v / 2
    np.testing.assert_array_equal(v, (right - left) / 2)
    records["working"] = [signature(row) for row in (i, v, left, right)]

    decoded = NativeSpectrum.from_fits(path)
    records["fits_readback"] = {
        "samples": {pol: signature(decoded.samples(pol)) for pol in ("LHC", "RHC", "I", "V")},
        "velocity": signature(decoded.velocity),
        "rms": asdict(decoded.rms),
    }
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--astropy-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--historical-working-v", action="store_true", help="use only for the pre-v2 SSDDR reference")
    args = parser.parse_args()
    args.output.mkdir()

    results = {}
    with TemporaryDirectory() as temp, set_temp_cache(args.astropy_cache), set_temp_config(temp), (
        data.conf.set_temp("allow_internet", False)
    ), iers.conf.set_temp("auto_download", False):
        provider = DecisionProvider(batch_size=4, bundle_manager=BundleManager(Path(temp) / "models"))
        provider.prepare_models()
        for name, archive, on_off in CASES:
            workspace = Workspace(args.output, calibrate=False)
            (entry,), _ = workspace.add([args.archive_root / archive], bbcs=(3, 2), on_off=on_off)
            results[name] = capture(workspace, entry, provider, args.output / f"{name}.fits",
                                    historical_working_v=args.historical_working_v)
    evidence = json.dumps(results, indent=2, sort_keys=True, default=lambda scalar: scalar.item())
    (args.output / "evidence.json").write_text(evidence + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
