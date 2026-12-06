# Screenshot inventory

The guide uses 1440 × 900 offscreen captures from the running Linux Qt application in its default dark theme. Where needed, the actual Qt menus, dialogs and tooltip are shown over their parent window. The manual and automatic examples both use `tests/sample_data/cepa_20220208.tar.bz2` in frequency-switch mode, with LHC BBC 3 and RHC BBC 4. In the manual example, the continuum ranges exclude both frequency-switched features, and the final velocity view is zoomed around the Cep A emission near −2.4 km/s. The example stays in K. The discarded scan in each polarization had the highest measured scatter in the selected continuum intervals for that polarization.

Replace a file with a real PNG under the same name. Capture the full application at a readable scale, with no interpolation or upscaling. Aim for at least 1440 px in width. Check labels and axes after PDF scaling, especially for full-window screenshots. The last column gives the subject of the localized captions in `content/en/` and `content/pl/`.

| Filename | Section ID | Required application state | Educational purpose | Suggested caption |
| --- | --- | --- | --- | --- |
| `welcome.png` | `offline` | Initial workspace with no queued archives | Locate archive and workspace actions | The empty **Observation workspace** at first launch. |
| `workspace-observations.png` | `workspace` | The Cep A observation queued in Frequency-switch | Read mode, calibration and status | The Cep A frequency-switch archive queued for reduction. |
| `manual-scan-reduction.png` | `bbc` | LHC scan stage with loaded diagnostics and BBC | Orient users to the scan review panels | Cep A scan on LHC BBC 3 with continuum fit and folded residual. |
| `baseline-region-selection.png` | `baseline` | Pairs of continuum bounds marked before **Perform Polyfit** | Show how to mark line-free regions | Three continuum intervals exclude both frequency-switched line features. |
| `scan-acceptance-and-rejection.png` | `scan-decisions` | At least one accepted and one rejected scan | Read scan decisions and the accepted mean | Accepted and excluded Cep A pairs and the running mean. |
| `averaged-spectrum-editing.png` | `final-spectrum` | LHC summary with velocity bounds before **Perform Fit** | Locate final-spectrum controls and velocity axis | Averaged Cep A LHC spectrum with velocity intervals outside the emission. |
| `calibration-coverage.png` | `table-calibration` | Combined **Calibration coverage** prompt, empty table cache | Explain the coverage decision for both BBCs | Calibration coverage prompt with no local tables. |
| `manual-calibration.png` | `manual-calibration` | **Manual calibration** dialog open | Find the factor and unit | Manual entry of a coefficient in Jy/K. |
| `automatic-reduction-controls.png` | `run-batch` | Experimental settings for the Cep A observation | Locate BBC, calibration, screening, fitting and export options | Automatic settings for Cep A with BBC 3, BBC 4 and uncalibrated output. |
| `automatic-reduction-progress.png` | `run-batch` | Batch running with both progress bars visible | Identify queue progress, stage and cancellation | Live segmentation progress during automatic reduction of Cep A. |
| `completed-reductions.png` | `run-batch` | Completed automatic Cep A row with its FITS destination | Distinguish publication from scientific review | Completed automatic Cep A reduction and its FITS path. |
| `automatic-scan-review.png` | `review-automation` | Automated observation opened with **Edit LHC**, with model overlay and proposal visible | Compare the model’s classes and effective edits | Zoom on the model classifications around the Cep A line. |
| `combined-polarization-view.png` | `spectral-grids` | Combined view after a successful FITS export | Locate I, V, both polarizations, calibration and path | Final Cep A spectra in K around −2.4 km/s. |
| `appearance-preference.png` | `appearance` | **Appearance** expanded with **Dark** checked | Locate theme preferences | Appearance preference with **Dark** checked. |
| `application-update-feedback.png` | `app-updates` | Genuine manual check feedback | Locate the update check and read its response | Feedback from a live application check that could not connect. |
| `updates-available.png` (pending) | `app-updates` | **Updates** expanded with an actual newer application version available | Identify installed and available versions and the release action | Expanded **Updates** menu with a newer SSDDR release. |
| `model-bundle-management.png` | `model-bundles` | **Model bundles** open with active factory bundle | Locate check, install, rollback and restore controls | Model bundle management with the factory bundle active. |
| `calibration-update-preference.png` | `table-updates` | **Calibration update settings** in a fresh profile | Distinguish automatic refresh from per-archive calibration | Calibration update preference in a fresh profile. |

`dark-scan.png` is the 1440 × 900 manual Cep A scan capture linked from **Reduce an observation** in the root README. `light-scan.png` is the historical 1280 × 780 light-theme capture.

The authorization note for application branding also applies to the captures. [Branding provenance](../../src/simpleSingleDishDataReductor/UI/branding/README.md)
