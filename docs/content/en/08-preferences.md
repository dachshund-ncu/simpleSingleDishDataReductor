# Preferences, updates and model bundles {#preferences}

## Appearance and default BBCs {#appearance}

Choose **Appearance → Light** or **Appearance → Dark**. Dark is the first-launch default. Theme changes preserve the active reduction and plot ranges. SSDDR remembers the chosen theme and window geometry.

In an active scan view, choosing a slot in **Advanced → BBC for LHC** or **BBC for RHC** also saves that polarization’s default for newly added observations. Existing workspace entries retain their own selection. The defaults with a fresh configuration are LHC **BBC 3** and RHC **BBC 4**. The BBC menus and **Appearance** are the user-facing preference controls for these settings.

![Appearance preference with Dark checked](../../screenshots/appearance-preference.png)

## Application updates {#app-updates}

SSDDR checks for stable application releases at startup when due. SSDDR spaces automatic checks at least 24 hours apart and records the last successful check. To check now, use **Help → Check for application updates…**. When a newer application release is available, **Updates** appears near the top right. Click the main button for the official release page, or the arrow to choose an update from the menu. If the browser does not open, use **Copy link**. Install the update through your usual package or checkout workflow. Model notices use the same menu and open **Model bundles**.

![Feedback from a live application update check that could not connect](../../screenshots/application-update-feedback.png)

![The expanded Updates menu with a newer SSDDR release and the installed and available versions](../../screenshots/updates-available.png)

## Model bundles {#model-bundles}

Open **Advanced → Model bundles…** to see the active model bundle and its source.

- Select **Check for updates** to look for compatible stable bundles. When available, choose **Download and install…**, review the offered version and confirm. SSDDR validates the downloaded bundle before activating it.
- To install offline, choose **Install folder…** or **Install ZIP…** and confirm. The bundle root must contain `manifest.json`, `scan_annotator.onnx`, and `final_scan_annotator.onnx` from a compatible export.
- **Roll back** returns to the previous model bundle when available. **Restore factory** selects the models shipped with SSDDR. Both ask for confirmation. Use the bundle identity in reduction review when recording which model was used.

![Model bundle management with the factory bundle active](../../screenshots/model-bundle-management.png)

For local model management from a terminal, use `ssddr --headless models --help` for `status`, `install`, `rollback` and `restore-factory`.

## Calibration table maintenance {#table-updates}

Under **Advanced → Calibration update settings**, **Automatically check for calibration table updates** controls background refreshes. The menu shows the latest successful check and update times when available. Checks run at startup when due, daily while the GUI stays open and hourly after failures. These background checks update the table cache on disk. They do not change a factor already applied to a reduction. The preference is independent of an archive’s **Auto calibration** setting.

![Calibration update settings in a fresh profile](../../screenshots/calibration-update-preference.png)

## User data locations {#user-directories}

SSDDR shares settings, calibration tables and model files between its GUI, CLI and standalone builds. `preferences.ini` and recent workspace metadata are in the configuration folder. The calibration store `caltabs/` and model store `models/` are under persistent data.

| System | Configuration and data | Cache |
| --- | --- | --- |
| Linux | Configuration under `~/.config/NCU/ssddr/`, data under `~/.local/share/NCU/ssddr/` | `~/.cache/NCU/ssddr/` |
| macOS | `~/Library/Application Support/NCU/ssddr/` | `~/Library/Caches/NCU/ssddr/` |
| Windows | `%LOCALAPPDATA%\NCU\ssddr\` | `%LOCALAPPDATA%\NCU\ssddr\Cache\` |

Linux honors XDG directory overrides. The Astropy cache, observation archives and FITS products have separate locations.
