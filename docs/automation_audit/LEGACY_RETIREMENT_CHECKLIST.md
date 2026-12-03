# Legacy retirement checklist

Retirement is a later action. This audit leaves both repositories and datasets in place.

## Preserve evidence

| Asset | Disposition before retirement |
|---|---|
| Eight tracked checkpoints and constructor code | Archive full filenames, hashes, checkpoint schema, model selection history and source revision under suitable rights. Use content-addressed artifacts. Ship only validated, redistributable selected models in the optional SSDDR path. |
| Training and labels | Locate original scripts, manifests, split keys, licenses, rubric, config, objective, seeds and validation outputs. Archive externally if restricted; keep checksums and durable access references in SSDDR docs. Missing evidence must be recorded and can disqualify legacy checkpoints. |
| Reference raw observations | Keep verified in SSDDR test fixtures or an approved controlled archive. Record archive hashes, mode and BBC/phase mapping, reference outputs and independent approval. Preserve both tested mode cases plus intentionally difficult observations. |
| Legacy reference runs and configs | Archive exact donor/reader revisions, dependency lock, thresholds (70 K, 0.5 continuum, 0.2 IsolationForest contamination, order 10), selected BBCs, masks where available, model identities, calibration data provenance and FITS with known defects annotated. Store operator-approved outputs independently. Legacy examples characterize behavior. |
| Source, decisions and documentation | Preserve a read-only donor revision and history after separate authorization. Carry scientific conventions, actual supported scope, format/provenance notes and operator workflow into SSDDR. Document deliberate changes and unknowns. Keep both MIT notices where applicable and verify reader, model and data terms independently. |

## Acceptance and operational sign-off

- [ ] Every migrated function has a passing regression and there are no unresolved critical defects in any enabled release path.
- [ ] Instrument owners accept independent axes, fold/sign/gain, calibration/units and FITS metadata for both supported modes.
- [ ] Valid SSDDR examples cover manual, assisted and unattended workflows. Batch reporting isolates bad inputs, handles collisions and preserves prior outputs.
- [ ] Model quality meets held-out and injection gates for approved domains, with abstention and an operational non-ML route. Unsupported modes or bands are visible.
- [ ] Recipes reproduce exact decisions and compatible spectra from frozen inputs. Review edits, cancellation, retry and recovery have been rehearsed.
- [ ] The installed SSDDR release runs on supported systems with documented optional inference and astronomy requirements. No production code, operator workflow, scheduled job or deployment depends on the donor.
- [ ] Assets and licenses are accessible and checksums verified. Operators can locate and interpret historical products. The rollback path selects a known SSDDR build and preserves existing product files.
- [ ] Owners approve service retirement after a representative parallel evaluation period and direct users to SSDDR. Any archival or deletion is authorized separately.
