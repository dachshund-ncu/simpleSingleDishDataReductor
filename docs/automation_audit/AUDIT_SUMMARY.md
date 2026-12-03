# Consolidation audit summary

Make SSDDR the single production reducer. Retain its observation adapter, numerical operations, session state, calibration cache and FITS boundary. Bring over the automated workflow as reviewable scan and spectral decisions. The donor's calibration lookup, channel-boundary handling and FITS coordinate serialization would carry confirmed critical errors into SSDDR.

## Repository snapshots and scope

| Repository | Branch and revision | Working tree and entry points |
|---|---|---|
| SSDDR | `version_2`, `af1aa3114b2d3a54033fd3d2d8caf5b8495bcc1b` | Clean relative to tracked files at discovery, tracking `origin/version_2`. `ssddr` or `python -m simpleSingleDishDataReductor` parses CLI settings then launches PyQt6. |
| Automated Data Reductor | `main`, `d3f362bd9e35f005d506a4fb36ad357c2a29c1f1` | Clean at discovery, tracking `origin/main`. `auto_ssddr` launches Streamlit and forwards arguments. |

Source keys used throughout: `S/` means SSDDR `src/simpleSingleDishDataReductor/data/`; `UI/` means its sibling `UI/` directory. `L/` means legacy `services/data/`; `M` means legacy `services/data/dataReductorMultipleFiles.py`. `R/` means `ncu_salsa_rt4/` at the locked reader revision `401ff26360ce2358d5ebc1b7147a6e92bcafdb09` in the local uv checkout. Other paths are relative to the repository identified in context. Line numbers refer to the audited snapshots.

SSDDR's README, AGENTS.md, AUDIT.md and phase reports describe the maintained workflow and compatibility boundaries. The donor has a README but no repository AGENTS.md found. Both use Hatchling and MIT project licenses and share the same locked SALSA revision with LFS enabled. SSDDR requires Python ≥3.11 and declares Qt/PyQtGraph, NumPy, Astropy, Requests, Validators and platformdirs. The donor declares Python ≥3.11,<3.13, Streamlit, NumPy, platformdirs, Validators, Requests, Torch, TensorFlow, scikit-learn, Matplotlib, pytest and SALSA. Astropy is used directly by legacy FITS code and is available via SALSA. Its `requirements.txt` and README reflect older dependency choices. Neither project is a general FITS input reducer; their input is the RT4 raw-format tar.bz2 supported by SALSA. Both expose frequency switch and position switch (on-off). On-off donor support is partial at the workflow level, since its final segmenter is bypassed and the observed archive was rejected by the default TSYS rule.

The common ancestry of the reduction logic is apparent in the paired implementations of scan-fit defaults, fold/mean, Stokes, diagnostics and the old calibration/FITS methods. The two Git roots are distinct (`064d47c`, `e5ec8ea`), so matching code establishes shared implementation history without implying a shared commit graph. Donor `ad1af1c` moved processing to external SALSA, `be8b841` moved models to Torch, `c1ff8c3` batched processing, and `71cfe3f` added final RFI editing. SSDDR's `96dcd1d`, `1cc8baa`, `4451012`, `3610ab9` and `882d51a` trace the FITS, core, calibration and review evolution. The current target already corrects the global-axis final fit, first-slot FITS metadata, on-off endpoint span and cumulative calibration problems documented in its older audit.

The target manually loads or resumes a workspace entry, selects and edits pairs, fits/folds, builds each polarization stack, edits/calibrates the final spectra and publishes a validated FITS pair. Completed entries retain polarization drafts and products for review. The donor stages uploaded observations, filters and labels per polarization using thresholding, IsolationForest and two active segmenters, fits and stacks, applies calibration, and bundles FITS. Streamlit progress, output and scientific state are coupled in the batch class, and there is no science-facing headless CLI or manual correction workflow in the donor.

## Priorities

1. **Critical defects to exclude** (SCI-01, SCI-02, SCI-04). Wrong legacy FITS spectral coordinates, wrong-band or hidden unity fallback, and offset/omitted fit-mask samples and flagged interpolation anchors.
2. **Target scientific verification** (SCI-06–09, SCI-12–13). Verify physical channel centers, Doppler, pair and polarization conventions, slot versus hardware ID, and reader warnings before qualifying automatic publication. Target internal metadata consistency is stronger than the donor's; the shared reader and conventions still need independent validation.
3. **Policy worth migrating** (SCI-10, PIPE-01/02, ARCH-01). Explicit TSYS and quality flags, baseline/RFI proposals, final review, batch progression and replay. The observed legacy cap excluded the on-off reference before inference.
4. **ML after the scientific gates** (ML-01–03). Current checkpoints ran in an explicit CPU smoke. Their performance, data lineage and generalization are unverified. Keep inference optional, with abstention and a reproducible manifest. Evaluate ONNX only after quality validation.

The executed SSDDR baseline was 116 unit and 44 integration tests passing. Identical-decision real probes found exactly equal matched spectra and reproduced the donor's 4 MHz endpoint span versus 8 MHz reported on-off bandwidth. The separate donor auto run wrote a frequency-switch FITS and skipped on-off. These results characterize the local inputs and test conditions. Independent instrument truth, labeled ML datasets, a training pipeline, live table validity, full donor web operation and ONNX parity were outside the verified evidence.

Start with Phase 0 and lock down exact masks, target metadata/calibration invariants and unsupported-input checks. Keep manual and automated reductions on one session engine. Use an optional proposal layer for automation plus the existing review and output paths.

## Reports

- [Scientific correctness](SCIENTIFIC_CORRECTNESS.md)
- [Feature migration matrix](FEATURE_MIGRATION_MATRIX.md)
- [Automated pipeline](AUTOMATED_PIPELINE.md)
- [Machine learning audit](ML_AUDIT.md)
- [Target architecture](TARGET_ARCHITECTURE.md)
- [Testing strategy and executed results](TESTING_STRATEGY.md)
- [Implementation roadmap](IMPLEMENTATION_ROADMAP.md)
- [Legacy retirement checklist](LEGACY_RETIREMENT_CHECKLIST.md)
