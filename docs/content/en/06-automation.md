# Run and review automatic reduction {#automation}

## Run a batch {#run-batch}

1. In the workspace, set the correct **Observing mode** for each archive. Select one or more eligible rows and click **Auto reduce selected**, or select **Auto reduce all** to process all available unstarted archives. To change an existing result, use its retained review workflow. A reset is required to send a started entry through the unstarted queue again.
2. In **Automatic reduction (experimental)**, verify the number of observations and FITS output folder at the top. In the GUI this folder is the directory from which you launched SSDDR. Verify **LHC BBC slot** and **RHC BBC slot**. The chosen slots apply to the entire batch. Run separate batches for observations that require different slots.
3. Choose a **Calibration** policy. **Use each archive's setting** uses each archive’s checkbox, requiring local table coverage where enabled. **Uncalibrated (K)** keeps both polarizations in K. **Local tables, require coverage** requires a valid coefficient within the table dates. **Local tables, allow endpoints** permits the nearest endpoint for a finite epoch outside coverage. A required factor can fail the observation if the corresponding table is missing or unusable.
4. Review the screening and fit settings. **Maximum scan Tsys (K)** defaults to **Automatic by transition**. Each pair must pass the [manual Tsys checks](#bbc) before inference. A positive override applies to the batch. Set **0** to restore automatic selection. **Minimum spectral span (K)** screens nearly flat inputs. **Minimum continuum fraction** and **Minimum continuum span** require enough predicted continuum samples across the band for a fit. **Scan baseline order**, **Final baseline order** and **Baseline edge exclusion per side (%)** control the fits. **Repair predicted RFI channels** permits interpolation over model-identified interference. **Spectra per batch** sets the size of inference groups within the processing of an observation. Keep **Force overwrite** off unless you intend to replace existing products. Use **Allow index-wise pairing of different grids** only after inspecting the implications in [Results and export](#spectral-grids).
5. Click **Start automatic reduction**. The dialog shows overall and current-observation progress. SSDDR processes the queue in order and can continue after an individual observation fails. **Cancel reduction** requests a stop at a processing boundary. FITS files already published remain on disk. Check the workspace status and select any failed row to read its error.

The last batch separates successes without warnings, products with warnings, failures and cancellations. **Needs review** shows problems across the workspace. **All observations** restores the list. Filtering leaves **Auto reduce all** unchanged. Choose **Review RHC**, **Review LHC** or **Review issue** for diagnostics. Check the applied mode, BBC slot, Tsys readings and limit. A failed attempt leaves no draft. Start manually from LHC and confirm it before reviewing RHC. Other products remain available.

![Automatic reduction settings for one Cep A archive, with BBC 3 and BBC 4 and uncalibrated output](../../screenshots/automatic-reduction-controls.png)

![Live segmentation progress during automatic reduction of Cep A](../../screenshots/automatic-reduction-progress.png)

Each batch uses one [model bundle](#model-bundles) on the CPU via ONNX Runtime. SSDDR uses NumPy preprocessing and model labels for continuum, line, and interference handling. Frequency-switch uses scan segmentation and a final-spectrum segmentation stage. On-off uses scan segmentation and the averaged spectrum without the final segmentation stage. Models can miss faint lines, confuse interference with emission or choose inadequate continuum regions. **Review every automated result before scientific use.** A completed row records publication, and scientific validity still depends on your review.

![The completed automatic Cep A reduction and its published FITS path](../../screenshots/completed-reductions.png)

## Inspect and correct model decisions {#review-automation}

1. While the workspace session is still open, select a completed automatic result and click **Review reduction**. Inspect both polarizations, calibration and output warnings. Compare the expected line velocities, noise and baseline structure with the plots.
2. Click **Edit LHC** or **Edit RHC**. Step through the scans. Check the current decision, rejection reason where shown, **Original proposal**, and the model classification overlay. Use the plot legend and hover over the decision details to inspect the effective baseline bounds, edge exclusion, applied RFI edits and model identity.
3. Change a decision with **Accept pair**, **Reject pair** or **Remove from stack**. Adjust continuum bounds, fit order and channel edits as needed. Check retained model labels against the effective fit, particularly near faint emission and band edges. After a scientific edit the row becomes **In progress**. Opening an edit view by itself preserves the completed status.
4. Click **Review stack** to inspect the resulting stack and make any final edits. Where a final model fit was applied, compare its overlay and fit samples with the actual spectrum. A rebuilt stack on the same BBC retains the applied coefficient. A BBC change requires a new stack and calibration. The other polarization keeps its published values and provenance unless you edit it.
5. Click **Confirm LHC or Confirm RHC** in each edited polarization’s summary. If you have changed both, confirm both before publication. Review the output destination. The prior FITS stays available until the replacement succeeds.

![Review of the automatic Cep A reduction. The close-up shows model classifications around the line](../../screenshots/automatic-scan-review.png)

## Run from the command line {#headless}

An automatic batch requires an explicit output directory. Set **Default observing mode** in the dialog or use `--mode auto|frequency-switch|on-off`. Each explicit row choice wins, including Auto. For example, append `--mode frequency-switch --archive-mode second.tar.bz2 auto` to detect the second input independently. Repeat `--archive-mode PATH MODE` for other entries. Reports include the decision and BBC evidence. Defaults are Auto, BBCs 3 and 4, uncalibrated output and protection for existing files.

```sh
ssddr --headless auto first.tar.bz2 second.tar.bz2 --output-dir ./reduced
ssddr --headless auto --help
```

Use `--onoff` for on-off, `--bbcs LHC RHC` to override the slots, `--calibration table` to require coverage, or `--calibration endpoint` to allow a nearest endpoint. Add `--allow-grid-mismatch` only after assessing the implications of index-wise pairing. `--force-overwrite` permits replacing existing FITS files.

For an explicit reduction without inference, supply an archive, output path, accepted merged pair numbers and inclusive continuum channel ranges. Pair and channel numbers start at 1. The plan applies to both polarizations. Repeat `--baseline` for multiple intervals and use `--factors` to supply LHC and RHC coefficients in Jy/K. Choose intervals and pairs from your observation.

```sh
ssddr --headless observation.tar.bz2 output.fits --accept 1 2 --baseline 100 300
ssddr --headless --help
```

The same commands work in a checkout with the prefix `uv run --locked --no-sync`. Use the GUI batch when you need retained model overlays and editable scan decisions after publication.
