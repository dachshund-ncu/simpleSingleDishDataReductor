# Phase 4 — Automated reduction workflows

## Workspace

Select one or more unstarted rows and choose **Automatic reduction…**. The experimental settings dialog sets BBC slots, calibration policy, device, inference batch size, Tsys and continuum gates, fit orders, RFI repair and grid mismatch policy. Each archive keeps its workspace observing mode. Calibration can inherit each archive's setting or use a single explicit policy for the selection.

A Qt worker runs the shared sequential batch pipeline against an isolated workspace snapshot. The dialog shows the current archive, stage and overall progress. Cancellation is checked between stages, scan decisions, inference batches and before final publication. A reader call or individual inference batch must return before it can stop. Completed results stay available, failed rows show their error, and later rows continue unless the operator cancels.

The GUI adopts completed sessions on its main thread. Review uses the existing scan and final views and retains original decisions when an operator changes the fit, masks or accepted scans. Automatic outputs use the archive basename with a `.fits` extension in the workspace output directory. Existing destinations cause per-observation failures, and revisions still require confirmation before replacing an existing FITS file.

## Headless usage

```sh
python -m simpleSingleDishDataReductor.headless auto \
  tests/sample_data/g30p398_20160517.tar.bz2 --output-dir /tmp/ssddr-auto \
  --bbcs 3 2 --device cpu --batch-size 4 --calibration none
```

Supply additional archive paths for a batch. All CLI inputs share one observing mode. Use `--onoff` for on-off archives, `--calibration table` to require local table coverage or `--calibration endpoint` to explicitly allow endpoints. `auto --help` lists the policy parameters. The original predefined-decision syntax remains available. CLI sessions are transient, and manual operation requires no Torch.

Exit codes are **0** for success, **1** when every reduction fails, **2** for invalid arguments or an unusable output directory, **3** for partial failure and **130** for cancellation. Logs identify each input, stage, output or error, and final counts. Duplicate input paths are logged and reduced once.

## Verification and limits

- **153 unit tests and 57 offscreen integration tests passed** on Linux with the existing environments, cached astronomy data and the optional Torch runtime on CPU. Ruff, offline lock validation and `git diff --check` passed. Integration emitted 144 known SALSA autocorrelation warnings. Focused workspace tests passed without Torch, and a standalone automatic CLI run published FITS with Qt imports blocked.
- Automated GUI and CLI FITS headers and spectral columns matched exactly on the frequency-switch and on-off reference archives under identical settings. Tests cover multi-selection, worker execution, progress, collisions, per-input failure isolation, cancellation before publication, retained review, and manual correction with proposal preservation.
- Automation remains experimental. CUDA execution and scientific model quality remain unverified. GUI and CLI batches run sequentially, and session review remains in memory. An output basename collision is reported as a failure and leaves the existing file intact.
