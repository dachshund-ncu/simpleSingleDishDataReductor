# Phase 4 GUI modernization and NCU visual identity

## 1. Executive summary

The reducer now has a shared NCU visual identity with RT4SV++, packaged light
and dark stylesheets, and an Appearance menu that switches the existing
interface in place. The GUI restores the theme from the same preferences file
as the BBC selections. Plot styling is applied to individual PyQtGraph
items. The reduction core and the FITS and JSON export code were untouched.

## 2. Initial repository and test baseline

The working tree was clean at `4451012` and the package version was 1.16.
The baseline was 98 unit tests and eight integration tests passing, for a
total of 106. There were no skips or failures. The observations emitted
54 warnings from autocorrelation processing in the existing reader.

The GUI used a dark main-window QSS string and separate rules for buttons,
toolbars, labels, separators, panels, spin boxes and dialogs. Its GUI
also included fixed sidebar dimensions, absolute dialog geometry, a named
font without a packaged font asset, white action SVGs loaded by file path,
and curve and symbol colors defined in each plot module. Importing the scan
figures enabled PyQtGraph antialiasing process-wide. The About and shortcuts
windows used the same text-widget wrapper as extended observation information.

The audit and Phase 3 and 3.1 reports were reviewed alongside the Phase 1
correctness report in Git history.

## 3. RT4SV++ visual reference

The local RT4SV++ checkout at `d9a81eb` was inspected and left read-only.
The reference uses the NCU mark at the right of the menu bar, with compact
insets and the text **NCU | Institute of Astronomy**. It has a common
Material QSS layer and per-theme files, a persistent Dark Mode action, dark
by default, and explicit plot recoloring. Its light theme uses warm surfaces
and a plum accent. Its dark theme uses charcoal surfaces, softer outlines
and brighter accents. Its Qt resources bundle the mark, themed SVGs and QSS.
Button roles, compact toolbar controls and dialog surfaces are defined in
the QSS. QCustomPlot spectra use contrast-adjusted pairs of the same hues
across themes.

The reducer borrows the mark, placement and text, theme default, surface and
control colors, and several contrast-adjusted spectrum color pairs. Its menu
structure, sidebar actions, scan layout, diagnostic series, plot roles,
dialogs and icon rendering are adapted to the reducer's existing workflow
and to PyQt6 and PyQtGraph. It retains its satellite-dish application icon
and Font Awesome actions.

## 4. Branding implementation

The top-right menu-bar mark uses the unmodified RT4SV++ PNG with its original
aspect ratio and transparent background. That checkout provides one
university mark. Both themes use it with a theme-sensitive adjacent label.
The loader renders the original at the menu bar's device pixel ratio.
The branding tooltip and About dialog report the installed package version
through `importlib.metadata`. The packaged branding directory includes
source attribution and the reference licensing notice.

## 5. Stylesheet centralization

`UI/styles/light.qss` and `UI/styles/dark.qss` each define the full reducer
theme. The 13 inline stylesheet definitions and the separate Python base
stylesheet were replaced by one application-level stylesheet call. Buttons,
menus, toolbars, labels, panel surfaces, text inputs, scrollbars, status
bars and tooltips share the themes. Spin controls use their native Qt
indicators and inherit the palette. Qt dynamic properties style active or
hot BBCs and distinguish primary and destructive controls.

## 6. Theme-management architecture

`UI/appearance.py` loads QSS from package resources, sets the Qt application
palette, and provides helpers for branding and semantic style changes. The
main window applies the theme at startup and updates its existing plots and
bound icons when the user selects an Appearance action. Auxiliary dialogs
are owned by the main window and inherit the application theme. No view is
rebuilt during switching.

## 7. Persistent preferences

`UI/preferences.py` uses QSettings with the existing platform-specific
`ssddr/preferences.ini`. The new `Appearance/theme` setting accepts
`light` or `dark`. Invalid or missing values fall back to dark. The one-based
BBC keys and their independent LHC 3 and RHC 2 fallbacks retain their behavior.

## 8. Widgets and layout

A compact archive opener replaces the empty pre-observation plots.
Sidebars use layout-driven widths. Idle sidebar buttons have transparent
backgrounds in both themes, with visual feedback for active modes, hover,
press and focus. Button icons use 20 logical pixels and toolbar icons use 26.
The active polarization and BBC appear above the scan and editing controls. Observation
diagnostics and BBC temperatures use consistent labels and alignment.
The final editor retains the applied coefficient and units on the spectrum
axis and labels its calibration plot in Jy/K. Fit order and manual
calibration open labeled, modeless dialogs. The coverage prompt has a
warning icon and grid differences have a colored, wrapping inline banner.

## 9. PyQtGraph

`UI/plot_style.py` defines theme-specific semantic colors.
`templateFigurePG` keeps the plot canvas transparent so the panel surface shows through.
It styles axes, ticks, grid lines, legends, curve pens, point brushes, cursors
and dashed selection markers on the existing items. The stack legend distinguishes the current residual and
the stack mean. Accepted, rejected and unclassified scan diagnostics retain
green, red and blue families. LHC is red, RHC green, I neutral and V blue.
Curve antialiasing is set per curve. The scan figures disclose the existing
channel numbering, and final spectra retain their original units and grids.
Manual zoom ranges remain stable. Auto-ranging remains active on plots that
already use it and can adjust padding when their geometry changes.

## 10. Icons and graphical resources

The shared resource loader reads the existing SVGs through
`importlib.resources`. Neutral glyphs gain a dark ink color for light mode.
The calibration cancel icon retains its red role with a lighter shade in
dark mode. Qt renders the SVG at the requested size and device pixel ratio.
The NCU mark is the original PNG and is accessed through the same resource
mechanism. The software needs no asset download or RT4SV++ checkout.

## 11. High-DPI and desktop compatibility

Linux Qt offscreen rendering was exercised at 100%, 125%, 150% and 200%
in both themes. The 100% captures use a 1280 × 780 logical window. The
higher scaling runs used 900 × 650 logical pixels and reported their
expected device pixel ratios. Layouts, the SVG icon engine and logo scaling
use Qt6 sizing. Normal launches use the configured Qt platform with no
forced DPI setting. These were offscreen simulations. Interactive Wayland,
X11, Windows, macOS and mixed-DPI monitor changes remain unverified.

## 12. Visual verification

The bundled `g30p398_20160517.tar.bz2` frequency-switch observation was
used with cached astronomy data and isolated output and config paths.
The stack preview was populated using the existing threshold operation.
A grid mismatch was simulated by shifting the RHC systemic velocity in
memory. The coverage example uses a deliberately empty calibration cache.

| View | Evidence |
| --- | --- |
| Startup | [Dark startup](docs/screenshots/dark-startup.png) |
| Scan, diagnostics and stack preview | [Baseline](docs/screenshots/before-scan.png) · [Light](docs/screenshots/light-scan.png) · [Dark](docs/screenshots/dark-scan.png) |
| Final editing | [Baseline](docs/screenshots/before-edit.png) · [Dark](docs/screenshots/dark-edit.png) |
| Completed polarizations | [Light completed view](docs/screenshots/light-completed.png) |
| Calibration and warnings | [Both themes](docs/screenshots/calibration-and-warnings.png) |

Both themes were rendered for all listed views. The retained files are a
representative subset. The scan and editing views were checked for
clipping and overlap. The warning text, button icons, axis titles and
legend labels were checked for contrast at normal and scaled sizes.

## 13. Scientific workflow preservation

The offscreen archive workflow now runs from both initial themes and
switches during accepted scan selection, applied table calibration, edited
manual-calibrated spectra and the completed mismatch view. It checks active
view and manual zoom, pending markers, fit bounds and order, scan decisions,
residuals, selected and saved BBCs, velocity grids, working and completed
spectra and available, applied and saved calibration provenance. Real Qt
key events exercise the existing fit-order shortcut in the scan and editing
views. Existing archive, numerical, calibration refresh, failure recovery
and session-isolation tests still exercise the established paths.

The summary navigation regression exercises **Return to scan edit** and
verifies that Add and Discard stay in scan selection. RHC can return to
LHC from either its scan view or its summary. When RHC has scan decisions
or an open summary, canceling the prompt preserves its work. Confirming
clears the RHC stack and editable spectrum, starts a fresh LHC stack and
unlocks the LHC BBC menu. The previous LHC spectrum and saved BBC survive a
change to the selected BBC. Confirming a revised LHC summary updates the
saved result, and the final FITS uses the new LHC BBC and the RHC BBC.

## 14. Test and build results

Verification used Linux x86-64, CPython 3.12.13, Qt and PyQt 6.11.0,
PyQtGraph 0.14.0, uv 0.11.7 and Git LFS 3.7.1. The checks used a writable
populated uv cache, an isolated Git LFS configuration and cached IERS B
and DE430 references. The default uv cache was read-only under the sandbox.
Tests remained offline.

| Check | Result |
| --- | --- |
| Locked sync and lock check | Passed |
| Unit suite | 99 passed |
| Integration suite | 12 passed |
| Full suite | 111 passed |
| Legacy numerical comparison | 2 passed, 10 deselected |
| Focused synthetic session isolation | 9 passed |
| Focused overlapping observational reductions | 2 passed, 10 deselected |
| Ruff 0.15.10 and patch whitespace check | Passed |
| Source distribution, wheel, installed resources and both help entry points | Passed |

There were no final failures or skips. The full and integration runs emitted
66 existing autocorrelation warnings from the locked reader. The count rose
from 54 because the polarization workflow now runs from both initial themes
and an additional case exercises returning from RHC to LHC. An intermediate combined run exposed deferred Qt destruction in the
new appearance tests. Explicitly disposing of the test window while the
application is live resolved the teardown error in the reruns.

## 15. Packaging and CI compatibility

The version, upstream pin, dependencies, lockfile, Python requirements and
Git LFS configuration are unchanged. Hatchling bundles both QSS files, the
university mark and attribution, existing SVGs and the calibration INI in
the wheel and source distribution. Linux CI retains its Python 3.11 and
3.12 matrix, lock validation, fast tests and wheel checks. Resource assertions
check both stylesheets, the NCU asset and representative action icons instead
of relying on a fixed icon count.

## 16. Remaining GUI limitations

The calibration panel can be empty when automated tables are disabled or
unavailable. The operator can still calibrate manually. Native file dialogs
are styled by the desktop and their presentation was outside the offscreen
checks. The scan plot layout is intentionally compact and side by side.
Very small logical desktops and larger system font settings need further
interactive assessment. Cross-monitor logo sharpness and native integration
remain unverified.

## 17. Recommendations for Phase 5

Validate the desktop presentation on Wayland and X11 with real fractional
scaling and larger system fonts. Include OS-managed file dialogs, screen
changes and keyboard navigation. Capture the resulting usable minimum
window dimensions. Use independent instrument references for scientific
interoperability checks and preserve the explicit session and export
contracts for subsequent reduction tooling.

## 18. Phase 4.1 auxiliary views

**Observation properties** uses a two-column table with grouped rows for
observation identity and timing, coordinates, telescope pointing and BBC
rest frequencies. The table preserves the original displayed values, units
and precision. Values are read-only and available for copying by keyboard
or button. Long values wrap as the dialog resizes and are also available
through cell tooltips.

**About** uses the packaged NCU mark and institutional label, reports the
version from installed package metadata, and identifies the telescope and
both observing modes. It preserves Michał Durjasz's credit and links to the
existing contact address, repository and MIT license.

**Reduction help** loads a packaged HTML guide into a selectable, scrollable
Qt text browser. A section picker provides direct access to the workflow,
calibration, export, shortcut table and troubleshooting. The guide
distinguishes scan editing from polarization summary operations and
explains the spectral grid warning and export conditions.

The table and About layout draw on the corresponding RT4SV++ views.
Both Qt themes use the existing application palette and centralized QSS.
The full regression suite passed with 113 tests and 66 existing
autocorrelation warnings from the locked reader. The observational
workflow now opens all three dialogs during theme changes and checks that
the active session, spectra, fit settings, stack, calibration and zoom
remain intact. The auxiliary view tests also check metadata formatting,
read-only cells, clipboard copy, long-value wrapping, version, branding,
help navigation and theme changes while the dialogs are open.

Locked offline sync, lock validation, Ruff 0.15.10 and patch whitespace
checks passed. An offline uv 0.11.7 build from a temporary source copy
produced both archives. The source distribution contains the help,
branding and themes. From outside the checkout, the installed wheel
loaded all three views in both themes and passed both CLI help checks.

The screenshots use the bundled `g30p398_20160517.tar.bz2` observation
with cached IERS B and DE430 data. The six linked captures were inspected
on Linux x86-64 with Qt and PyQt 6.11.0 using the offscreen platform at
100% scaling. Additional captures at 125% scaling were inspected offscreen.
Interactive desktop rendering was outside these checks.

| View | Light | Dark |
| --- | --- | --- |
| Observation properties | [Light capture](docs/screenshots/phase41-light-observation-properties.png) | [Dark capture](docs/screenshots/phase41-dark-observation-properties.png) |
| About | [Light capture](docs/screenshots/phase41-light-about.png) | [Dark capture](docs/screenshots/phase41-dark-about.png) |
| Reduction help | [Light capture](docs/screenshots/phase41-light-help.png) | [Dark capture](docs/screenshots/phase41-dark-help.png) |
