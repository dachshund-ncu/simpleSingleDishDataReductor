# Reduce an observation manually {#manual}

## Verify the BBCs and read the scan plots {#bbc}

1. Open a row with **Start reduction**. Manual reduction starts with left-hand circular polarization (**LHC**). The active polarization and BBC appear above the scan controls.
2. Check **Advanced → BBC for LHC** and **Advanced → BBC for RHC**. The factory defaults are **BBC 3** for LHC and **BBC 4** for right-hand circular polarization (**RHC**). The numbers are one-based slots in the observation. Consult the observation setup and **Advanced → Observation properties** to verify the band and transition. Select the pair appropriate to the observation. Changing an active BBC clears its current stack. You can change the active BBC in the scan stage before opening its summary.
3. Use the toolbar arrows or **Left** and **Right** to step through merged scans. Navigation wraps. Inspect the input spectrum, polynomial baseline, residual, stack preview and the time diagnostics for system temperature (Tsys) and total flux. Compare neighbouring scans for stable line behavior, distorted baselines and anomalous noise or interference.

In a short or narrow window, the spectrum stays at the top. Scroll down in the plot area to reach the diagnostics, stack and Tsys controls. The tools scroll separately below the pair decisions.

For a polynomial fit or channel removal, choose **Interval bounds…**. Click pairs of points on the plot or use **Add numerical interval**. Edit **First** and **Last** with **Tab** and check the markers. Scan coordinates count from 1. Both endpoints include channel centres on the boundary. On the final spectrum enter velocities in km/s. Use a decimal point. **×** removes a row. **Enter** in a field runs the active operation. **Escape** in the editor or **Cancel interval edits** restores the bounds from when you opened it.

The screenshots use the Cep A frequency-switch observation `cepa_20220208.tar.bz2` at a rest frequency of 6668.518 MHz. The workflow uses BBC 3 for LHC and BBC 4 for RHC. Both show emission near −2.4 km/s on matching grids. The example stays in K.

![Cep A on LHC BBC 3. The lower plots show the continuum fit and the folded residual](../../screenshots/manual-scan-reduction.png)

**Tsys limit** applies to each raw scan in the selected BBC slot. SALSA accepts up to 70 K for CH₃OH 6668 and 300 K for every other or unidentified transition. The two rows show each scan number, measured value, maximum in K, origin and failure reason. Hover for details. Enter a positive maximum for this polarization or set **0** for **Automatic**. A tighter limit removes ineligible pairs from the stack. Review them before adding them again. Nonpositive, nonfinite and substituted readings always fail. Inspect other BBCs if the stack is empty.

## Fit a continuum baseline {#baseline}

The status bar shows the origin, order, effective channel count, first and last fitted centres and extrapolated fraction. Scan defaults protect two switching features in FS. ON/OFF and final defaults protect a central region. Inspect offset lines in each polarization. Select **Samples used in last fit** in the final legend. **Advanced → Refit with default continuum** replaces the current intervals at the current order. A warning leaves manual control with you. Automatic processing rejects unsafe scan fits and skips unsafe final edits.

1. Choose **Fit polynomial mode** or press **F**. In the upper scan spectrum, click two channel bounds per continuum interval. Add intervals on either side of the line where possible. Keep astronomical lines, switching artifacts and interference out of the samples used to constrain the baseline.
2. Click **Perform Polyfit**. Inspect the baseline and the residual. SSDDR fits finite samples within the selected intervals and evaluates the polynomial over the full axis. By default SSDDR excludes the outer 1% at each end, rounded down to whole channels with at least one channel excluded per side. **Advanced → Baseline edge exclusion…** changes that fraction for subsequent fits in the session.
3. Press **1–9** for fit orders 1–9 or **T** for order 10. The shortcut refits with the active bounds. In scan view **Advanced → Change fit order** also opens a numeric control. Start with a low order and increase it only when the line-free residual supports a more flexible fit. An overly flexible polynomial can distort a line or create large excursions at the edges.

![Three continuum intervals in Fit polynomial mode with both frequency-switched line features outside the bounds](../../screenshots/baseline-region-selection.png)

## Remove interference and decide which scans to stack {#scan-decisions}

1. To repair a narrow contaminated interval, choose **Remove channels** or press **R**. Click its two bounds on the scan plot and choose **Perform Removal**. SSDDR replaces covered channel centers by interpolation from surviving finite samples. An interval covering no channel center has no effect. Interpolation also removes any real structure in the edited interval. Reject the scan when contamination is broad or coincides with the feature being measured.
2. **Cancel Removal** restores that scan’s original samples. Any edit that changes the samples clears the scan’s previous decision. Recheck the fit and decide again.
3. Choose **Accept pair** (**K**) to accept the current fitted residual or **Reject pair** (**D**) to reject it. These actions usually advance to the next scan. Use **Remove from stack** to reject a previously accepted scan while keeping it in view. The stack is the equal-weight mean of the accepted residuals. Accept at least one before finishing the polarization.
4. Choose **Review stack** to open the corresponding summary. During initial scan selection, the summary can also open when all scans have a decision and the stack is nonempty. If you have returned from the summary to scan editing, use Review stack to reopen it.

The polarization, BBC slot, pair number and state appear above the decisions. **Accepted** counts stack members, **decided** includes accepted and rejected pairs, and **pending** counts pairs without a decision. **Next pending** skips decided pairs and wraps at the end. Use the arrows to revisit any pair. Check the decision again after editing samples. **Review stack** opens the summary without confirming the result.

![Two accepted Cep A pairs and one excluded pair on the total flux diagnostic, with the running mean below](../../screenshots/scan-acceptance-and-rejection.png)

**Optional threshold selection.** In scan view choose **Automatic mode** or press **I**, click in the total flux diagnostic to position the threshold, inspect the preview, and select **Process scans** or press **A**. This replaces decisions for the active BBC, accepting values strictly below the threshold. If scans pass, the summary opens. Review the decisions and stack scientifically. The [model-assisted workflow](#automation) starts separately in the workspace.

## Review the averaged spectrum and finish both polarizations {#final-spectrum}

1. Inspect the summary on the selected polarization’s radio LSR velocity axis in km/s. **Zoom** enables plot navigation. Use **Set default range** or **B** to restore the full view.
2. If a residual baseline remains, choose **Fit Polynomial**, click pairs of line-free velocity bounds and select **Perform Fit**. For a narrow unwanted feature, choose **Remove channels**, mark velocity bounds and click **Perform removal**. **Abandon changes** restores the original stack mean and retains the applied calibration. **Return to scan edit** takes you back to the scan decisions. Changing which residuals contribute rebuilds the stack and invalidates the affected final edits.
3. Check [calibration](#calibration) and units before confirmation. In the LHC summary, select **Confirm LHC** to save LHC and open RHC scan selection. Repeat the BBC check, fits, scan selection and summary review for RHC.
4. During initial RHC reduction, use **Return to LHC** if the LHC stack needs rebuilding. If there is RHC work, confirm before it is cleared. The saved LHC result is kept until its replacement is confirmed.
5. In the RHC summary, choose **Choose FITS destination…** if you need a specific path. Click **Confirm RHC** to validate and publish both polarizations together. The combined view opens after publication. Use **Save to JSON** to export the current spectrum samples under the selected BBC key.

![Averaged Cep A LHC spectrum with line-free velocity intervals bracketing the emission](../../screenshots/averaged-spectrum-editing.png)

**Fit residual RMS** describes the scan residual. **Stack SNR** uses the running stack. **Pooled noise σ** estimates the scatter within the two edge windows of the current final spectrum in K or Jy. These indicators do not select scans.
