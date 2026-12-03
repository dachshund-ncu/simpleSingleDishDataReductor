# Phase 3 — Automated decisions and ML integration

## Models and interface

- `ml/` contains the donor U-Net inference architecture, the two unchanged November 9 checkpoints and the donor MIT notice. The scan model has widths **4, 8, 16, 32** and the final model has **8, 16, 32, 64**. Both use one input channel, four classes and the original float32 Torch lower-median/IQR scaling with IQR zero replaced by one. The loader verifies checkpoint SHA-256 and architecture and uses weights-only deserialization.
- `DecisionProvider` in `data/automation.py` accepts explicit `cpu`, `cuda` or `cuda:N` and a positive `batch_size` (default 32). Inference takes a spectra-by-channel matrix and produces finite, normalized N × L × 4 probabilities. The adapter verifies the output before argmax. Donor order **continuum, emission, RFI, edge** maps to SSDDR codes **0, 2, 1, 3**. The donor category test names all four classes and the production masks confirm that only class 0 enters fits and only class 2 is repaired.
- Pass `provider=DecisionProvider(...)` to `Workspace.reduce(entry, destination=...)` or to the existing GUI `reduce_observation()` entry point. The provider emits `ScanProposal` and `FinalProposal` objects. SSDDR applies the proposals, prepares the stack for final inference, and publishes atomically using the Phase 2 path. Workspace review retains labels, reasons, ordered masks, original proposals and checkpoint filename, digest, runtime and device. An empty stack reports the rejected pairs with reasons. The `ml` install extra supplies Torch, and manual reduction can run without importing it.

## Decision policy

| Parameter | Default and behavior |
|---|---|
| `max_tsys_k` | No upper cap by default. When set, either raw pair member above it rejects the pair. Nonfinite, nonpositive and the reader's 1000 K replacement sentinel are rejected. |
| `min_span_k` | 0 K. Rejects spectra at or below this peak-to-peak span or with samples nonfinite in float32. This deterministic screen replaces the donor IsolationForest and does not apply an upper amplitude cut. |
| `min_continuum_fraction`, `min_continuum_span` | 0.50 each. Gates use the exact continuum count and distance between its outermost channels as fractions of the spectrum. The existing fit validates sample count, rank and finite residuals. |
| `scan_order`, `final_order`, `repair_rfi` | 10, 10 and enabled. Only translated RFI bins are repaired. Masks preserve singleton and edge channels. The final model runs on the folded stack in frequency-switch mode. Insufficient final coverage retains the unedited stack with a reason. On-off skips final inference, as in the donor. Final proposals follow SSDDR's RFI-then-baseline edit order. |
| `use_calibration_tables`, `use_nearest_calibration` | Both disabled. The former uses SSDDR's local table snapshot with independent BBC/polarization lookup, preserving applied provenance. Missing or out-of-coverage calibration fails unless an available endpoint is explicitly permitted. Uncalibrated output is in K. |

## Verification and limitations

- Linux x86-64, Python 3.12.13, Torch 2.14.1+cu130 using CPU, locked SALSA 0.1.4 and cached IERS B/DE430. **152 unit tests and 53 offscreen integration tests passed**. Ruff 0.15.10, offline lock validation and `git diff --check` passed. A temporary-source wheel and sdist built using cached Hatchling. Both wheel checkpoint digests and the donor notice were verified, and both models ran on CPU directly from the wheel. Integration emitted 132 known SALSA autocorrelation warnings.
- A direct comparison with donor inference on constant, zero and seeded-noise inputs at 2048 and 4096 channels produced bit-identical probabilities for both checkpoints. End-to-end CPU runs of both reference archives produced FITS and repeated exactly the same proposals and spectra. Offscreen tests inspect accepted and rejected scans, exercise masked edges and table calibration, and verify that malformed inference leaves the previous session and FITS intact.
- CUDA selection is explicit. GPU execution was unavailable on the test host. The unlabelled archives establish pipeline execution and repeatability. Training lineage, grouped held-out labels, recovery of weak or overlapping lines, instrument conventions and scientific performance remain unverified. The checkpoints and default thresholds remain experimental.
