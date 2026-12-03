"""CPU ONNX Runtime execution with versioned NumPy preprocessing."""

from dataclasses import dataclass

import numpy as np

from ..data.review import ModelIdentity


CPU_PROVIDER = "CPUExecutionProvider"
SUPPORTED_LENGTHS = (2048, 4096)
PREPROCESSING_V1 = {
    "location": "NumPy client before ONNX inference",
    "statistics_dtype": "float64",
    "quartiles": "linear interpolation",
    "center": "median",
    "scale": "Q75 - Q25; use 1 when IQR is below the floor",
    "iqr_floor": 1e-8,
    "clip": [-64.0, 64.0],
    "nonfinite": "reject",
    "pytorch_required": False,
}


def preprocess(spectra, lengths=SUPPORTED_LENGTHS):
    """Apply preprocessing version 1 to raw (L,), (B,L) or (B,1,L) spectra."""
    values = np.asarray(spectra)
    if values.dtype.kind not in "iuf":
        raise ValueError("Spectra must contain real numbers.")
    if values.ndim == 1:
        values = values[None, None, :]
    elif values.ndim == 2:
        values = values[:, None, :]
    if values.ndim != 3 or not values.shape[0] or values.shape[1] != 1:
        raise ValueError("Expected a nonempty spectrum or batch with one series per item.")
    if values.shape[-1] not in lengths:
        raise ValueError(f"Spectrum length {values.shape[-1]} is unsupported. Expected {lengths} channels.")
    if not np.isfinite(values).all():
        raise ValueError("Spectra must be finite.")
    with np.errstate(over="ignore"):
        values = values.astype(np.float64, copy=False)
    if np.any(np.abs(values) > np.finfo(np.float32).max):
        raise ValueError("Spectra must be in the finite float32 range.")
    q25, median, q75 = np.quantile(values, [0.25, 0.5, 0.75], axis=-1, keepdims=True, method="linear")
    iqr = q75 - q25
    scale = np.where(iqr >= PREPROCESSING_V1["iqr_floor"], iqr, 1.0)
    return np.ascontiguousarray(np.clip((values - median) / scale, *PREPROCESSING_V1["clip"]), dtype=np.float32)


@dataclass(frozen=True)
class SegmentationModel:
    session: object
    identity: ModelIdentity
    lengths: tuple[int, ...]
    class_ids: tuple[int, ...]

    def logits(self, normalized):
        logits, = self.session.run(["logits"], {"spectrum": normalized})
        expected = (len(normalized), len(self.class_ids), normalized.shape[-1])
        if logits.shape != expected or logits.dtype != np.float32 or not np.isfinite(logits).all():
            raise ValueError(f"{self.identity.stage} model must return finite float32 logits shaped {expected}; "
                             f"received {logits.shape} with dtype {logits.dtype}.")
        return logits

    def predict(self, spectra, *, batch_size=32, checkpoint=lambda: None):
        """Return B × L × C class probabilities in manifest order."""
        spectra = np.asarray(spectra)
        if spectra.ndim != 2 or not spectra.shape[0]:
            raise ValueError("Segmentation requires a nonempty spectra-by-channel matrix.")
        if batch_size < 1:
            raise ValueError("Inference batch size must be positive.")
        probabilities = []
        for start in range(0, len(spectra), batch_size):
            checkpoint()
            normalized = preprocess(spectra[start:start + batch_size], self.lengths)
            logits = self.logits(normalized).astype(np.float64)
            weights = np.exp(logits - logits.max(axis=1, keepdims=True))
            probabilities.append((weights / weights.sum(axis=1, keepdims=True)).transpose(0, 2, 1))
        return np.concatenate(probabilities, axis=0)
