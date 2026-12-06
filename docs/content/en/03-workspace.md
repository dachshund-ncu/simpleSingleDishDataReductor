# Work with observation archives {#workspace}

1. Click **Add observation archives…** or choose **File → Add observation archives…**. Select one or more original `.tar.bz2` archives. The workspace adds one row per archive. SSDDR reuses the same workspace entry when you add that archive again, including through a symbolic link.
2. Select a row. Check **Observing mode** and the **Auto calibration** column before starting. **Frequency-switch** is the initial default. Select **On-off** for a target/reference observation. The calibration checkbox refers to the selected archive.
3. Click **Start reduction**, double-click the row, or press **Enter** with the table focused. The archive name and a loading indicator appear while the reader processes it. If loading fails, the row remains available for retry.
4. Use **Back to workspace** during reduction to switch observations. Select a suspended row and click **Resume reduction** to return to the same stage, scan, plot ranges and pending selections. Click **Review reduction** for a completed row whose session is still open.

![The Cep A frequency-switch archive queued for reduction](../../screenshots/workspace-observations.png)

| Status | Meaning |
| --- | --- |
| **Not started** (orange) | The archive is queued. Set its observing mode and calibration policy here. A failed load or automatic attempt can leave the row available for retry. |
| **In progress** (blue) | A reduction or a scientific revision is underway. **Resume reduction** returns to the retained work. |
| **Completed** (green) | A FITS product was published. **Review reduction** opens the combined result. |
| **Completed with warning** (red) | A FITS product was published with a warning such as unequal grid coordinates or use of a calibration endpoint. Select the row to read its details. |

Right-click a row to find the available start, resume or review action, **Reset reduction**, or **Remove from workspace**. Reset discards the retained reduction and drafts after confirmation, unlocks configuration and returns the entry to **Not started**. Existing exports remain on disk as historical products. Removing a started entry also asks for confirmation and leaves its exported files on disk. A missing input can offer **Relocate missing archive…**.

**File → Reload archive** reloads an active manual reduction after confirmation. **Advanced → On-off data reduction** can reinitialize an active manual observation in the other mode after confirmation, or set the default for new archives from the workspace. Use these when you need to reprocess the original archive. To switch between already open reductions, use **Back to workspace**.

When SSDDR starts with no input archives and there is saved history, **Recent workspaces** offers **Resume selected workspace**, **New empty workspace** and **Remove from history**. Restoration recovers entry metadata and completed paths for FITS products whose files can be verified. Open those products in [RT4SV++](#rt4sv) to inspect the saved spectra. Keep the application open while working on scan decisions, drafts or model review details. Those live in memory. Quitting with unfinished reductions prompts for confirmation.
