# Feature migration matrix

Source abbreviations are defined in [AUDIT_SUMMARY.md](AUDIT_SUMMARY.md). Complexity describes the SSDDR integration effort.

| Legacy feature and evidence | Classification | Dependencies, effort and rationale |
|---|---|---|
| RT4 raw tar.bz2 ingestion, temporary extraction and scan pairing, `L/dataClass.py:48–58`, `R/scan_set.py:41–107,233–245` | ALREADY AVAILABLE | SALSA and Astropy. Low. Use `S/observation.py:18–45`. Add physical pairing checks under SCI-08. |
| Fixed-directory extraction and odd-file truncation, `L/dataClass.py:160–188` | DISCARD | tarfile and process cwd. Dormant private helpers. Active shared reader uses a temporary extraction directory and rejects odd count. |
| Mode switch and independent BBC selection, `services/main.py:50–54,362–393` | ALREADY AVAILABLE | SSDDR CLI/workspace and `S/dataClass.py:497–540`. Low. Preserve target CLI and GUI defaults and use saved selections for result provenance. |
| Time, zenith, TSYS and total amplitude diagnostics, `L/dataClass.py:215–243` | ALREADY AVAILABLE | NumPy and SALSA metadata in `S/observation.py:48–69`. Low. |
| Paired TSYS rule and early rejection, `M:83–114,193–208` | ADAPT | Pair metadata and instrument thresholds. Medium. Retain reason codes and validate the pairing and physical range. |
| IsolationForest broken detection, `L/dataClass.py:243–265`, `M:116–144` | REIMPLEMENT | scikit-learn presently. Medium. Validate interpretable, deterministic quality indicators first. Compare any model as an optional review score. |
| Optional broken-scan neural classifier, `M:22,132–144` | INVESTIGATE | No configured model in `services/main.py:280–292`. No current quality evidence or artifact identified. Low to exclude from initial scope. |
| Pre-fit batched channel proposals, `M:146–169,248–271` | ADAPT | Optional model and validated input contract. High. Keep only proposal semantics and batching, with abstention and model versioning. |
| Minimum continuum fraction and guard, `M:258–271`, `L/dataClass.py:824–855` | ADAPT | NumPy and fit policy. Medium. Unify threshold and fit validity. A nominal fraction alone does not ensure rank or adequate coverage. |
| Range extraction, RFI repair and baseline masks, `L/dataClass.py:337–354,831–866` | REIMPLEMENT | SSDDR masks and interpolation. Medium. Reuse shared edit primitives. Defective zero/one-based boundary translations and anchors must be replaced. |
| Polynomial subtraction and mode-dependent folding, `L/dataClass.py:144–157` | ALREADY AVAILABLE | NumPy, `S/numerics.py:36–65`. Low. SCI-05/08 govern acceptance. |
| Scan decisions, retained contributions and equal-weight mean, `L/dataClass.py:356–365,435–449,868–870` | ALREADY AVAILABLE | `S/dataClass.py:156–241` and review records. Low. Empty mean must fail. |
| Final scan annotation, continuum re-fit and RFI repair, `L/dataClass.py:368–432` | ADAPT | Separate checkpoint and final mask. High. Gate by domain and support review or skip. SSDDR already edits on the actual selected grid. |
| Legacy manual fit, channel editing and undo helpers, `L/dataClass.py:485–553` | ALREADY AVAILABLE | `S/dataClass.py:259–337`. Medium complexity only if unifying new automation/edit commands. Dormant donor methods include stale reader method names. |
| Fit RMS, edge RMS and SNR, `L/dataClass.py:190–212,800–805` | ALREADY AVAILABLE | `S/numerics.py:68–85`, `S/dataClass.py:695–end`. Low. Existing metrics are diagnostics, with validation needed before using them to reject scans. |
| Polarization finalization, I/V and both-pol requirement, `L/dataClass.py:557–578`, `M:382–419` | ALREADY AVAILABLE | `S/dataClass.py:463–489,545–581`. Low. Keep target warnings and dimension/unit validation. |
| Band/epoch Jy conversion and native/uncalibrated output, `L/dataClass.py:598–670` | ALREADY AVAILABLE | `S/dataClass.py:583–643`. Low. Correct target semantics replace donor fallback and repeated scaling. |
| Download, cache and reuse calibration tables, `L/dataClass.py:81–142,580–596`, `L/caltabClass.py:27–79` | ALREADY AVAILABLE | SSDDR Requests and atomic calibration snapshots. Low. Discard shared temporary file and unconditional startup writes. |
| FITS columns and archive-specific product, `L/dataClass.py:688–764` | ALREADY AVAILABLE | Astropy, `S/exports.py:15–46,60–134`. Low. Corrected metadata and explicit output boundary supersede legacy. |
| End-to-end per-file automation and multi-file loop, `M:334–435` | MIGRATE | SSDDR core and workspace. High. Bring the use case into a Qt-independent entry point with per-file outcomes and explicit publication. |
| Progress and no-scan skips, `M:190–332,341–435` | ADAPT | Stage events and reason codes. Medium. Replace Streamlit progress dependency and add cooperative cancellation and error isolation. |
| Upload, temporary staging, tarball download and browser form, `services/main.py:109–425` | DISCARD | Streamlit, tarfile, bytes buffers. GUI archive selection and explicit batch destinations cover the useful workflow. Revisit archive bundling only if users require it. |
| Web launcher and globally cached model instances, `services/main.py:61–84,433–476` | DISCARD | Streamlit plus Torch. Runtime optional adapter should own inference resources and explicit device selection. |
| Checkpoint definitions and existing artifacts, `services/templates/scan_annotation_template.py:89–215`, `services/models/` | INVESTIGATE | Torch offline evaluation. High. Retain exact versions. Promote only after quality and rights gates. |
| Plot-only legacy tests, `tests/test_data_reduction.py:29–87` | REIMPLEMENT | pytest and held-out labels. Medium. Assert scientific and task metrics. Keep visualization as an offline analysis aid. |

Minimum useful workflow: select archive, mode, BBC pair and calibration policy; load and validate via SSDDR; propose quality flags, accepted pairs and continuum masks per BBC; apply them through shared fit/fold/stack operations; optionally propose bounded RFI and final edits; resolve calibration independently for each polarization; validate both results and atomically publish FITS with a replayable decision record. Multi-file control adds per-archive outcomes. A deterministic baseline policy plus review can deliver usefulness while ML qualification is underway. No runtime import from the donor is needed.
