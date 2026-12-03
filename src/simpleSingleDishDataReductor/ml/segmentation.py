"""Load and execute the two packaged donor checkpoints on an explicit device."""

from contextlib import nullcontext
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
from operator import index

import numpy as np

from ..data.review import ModelIdentity


CHECKPOINTS = {
    "scan": (
        "2026-11-09T19_47_47.523597+00_00_scan_annotator.pt",
        "0e50e91811c3693c9aafb00f150910ea804fc143f925eb0c270e1301b1d5201d",
        [4, 8, 16, 32],
    ),
    "final": (
        "2026-11-09T19_50_15.829894+00_00_last_scan_annotator.pt",
        "693089a743f60eb79124244fdf96bb0d280abc0c501e4087c83628653695f274",
        [8, 16, 32, 64],
    ),
}


class SegmentationModel:
    def __init__(self, stage, *, device="cpu", batch_size=32, checkpoint=lambda: None):
        filename, checksum, widths = CHECKPOINTS[stage]
        self.batch_size = index(batch_size)
        self.checkpoint = checkpoint
        if self.batch_size < 1:
            raise ValueError("Inference batch size must be positive.")
        try:
            import torch
        except (ImportError, OSError) as exc:
            raise RuntimeError("Spectral segmentation requires an installed PyTorch runtime.") from exc

        target = torch.device(device)
        if target.type not in ("cpu", "cuda"):
            raise ValueError("Segmentation device must be cpu, cuda or cuda:N.")
        if target.type == "cuda":
            gpu = 0 if target.index is None else target.index
            if not torch.cuda.is_available() or gpu >= torch.cuda.device_count():
                raise RuntimeError(f"Requested CUDA device {target} is unavailable.")
            target = torch.device("cuda", gpu)

        from .network import UNet1D

        resource = files(__package__).joinpath(filename)
        try:
            payload = resource.read_bytes()
        except OSError as exc:
            raise RuntimeError(f"Could not read the {stage} checkpoint {filename}.") from exc
        if sha256(payload).hexdigest() != checksum:
            raise ValueError(f"Checksum mismatch for the {stage} checkpoint {filename}.")
        expected = dict(in_channels=1, num_classes=4, features=widths, use_robust_scaling=True)
        try:
            checkpoint = torch.load(BytesIO(payload), map_location="cpu", weights_only=True)
            if checkpoint["init_kwargs"] != expected:
                raise ValueError("Unexpected checkpoint architecture.")
            self.model = UNet1D(**expected)
            self.model.load_state_dict(checkpoint["state_dict"], strict=True)
            self.model.eval().to(target)
        except (KeyError, RuntimeError, ValueError, TypeError) as exc:
            raise RuntimeError(f"Could not load the {stage} checkpoint {filename}: {exc}") from exc
        self.torch = torch
        self.device = target
        self.identity = ModelIdentity(stage, filename, checksum, str(target), str(torch.__version__))

    def predict(self, spectra):
        """Return N × L × 4 donor probabilities for unnormalized N × L spectra."""
        with np.errstate(over="ignore", invalid="ignore"):
            spectra = np.asarray(spectra, dtype=np.float32, order="C")
        if spectra.ndim != 2 or not spectra.shape[0] or not spectra.shape[1]:
            raise ValueError("Segmentation requires a nonempty spectra-by-channel matrix.")
        if not np.isfinite(spectra).all():
            raise ValueError("Segmentation input must be finite in float32.")
        probabilities = []
        torch = self.torch
        cudnn = torch.backends.cudnn
        backend = nullcontext() if self.device.type == "cpu" else cudnn.flags(
            enabled=cudnn.enabled, benchmark=False, deterministic=True, allow_tf32=cudnn.allow_tf32,
        )
        with torch.no_grad(), backend:
            for start in range(0, len(spectra), self.batch_size):
                self.checkpoint()
                batch = torch.from_numpy(spectra[start:start + self.batch_size, None, :]).to(self.device)
                logits = self.model(batch)
                probabilities.append(torch.softmax(logits, dim=1).permute(0, 2, 1).cpu().numpy())
        return np.concatenate(probabilities, axis=0)
