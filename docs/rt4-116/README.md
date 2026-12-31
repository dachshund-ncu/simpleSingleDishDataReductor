# RT4-116 · Manual reduction on G30.398

The targets below are simulated device-pixel budgets, including half of a 1920 × 1080 display and a short window. Each scale ran in a separate process on Linux. No physical monitor, window manager or live move between monitors was tested. Areas are in logical pixels squared. Compare within each row. The screenshots are application captures at 150% unless marked otherwise.

## Desktop geometry

At `bd7c643` the left controls and the 11-row scan information panel imposed minimum heights. The window could not shrink below 559 × 559 in the initial scan view. At 911 × 512 the detail plot had only 52 logical pixels of height including axes. The two graphical selection tools had no shared numerical editor.

The new layout gives the scan plots the first row and scrolls the auxiliary panels below them when space is limited. The pair stays above the tools. At very low heights the decisions scroll with the tools. The sidebar reserves 220 pixels for editing. This costs a few percent of detail area on wide screens. The minimum scan width here is 542 logical pixels. Below that width the window exceeds the target. During RHC summary the navigation bar can still require 656 pixels.

Qt ran offscreen with `QT_SCALE_FACTOR` set to 1, 1.25 and 1.5. The requested viewport is the target divided by the reported device pixel ratio. The next columns give actual Qt client sizes. Areas use the aligned scene rectangle of the detail plot (`pZoom`, axes included) mapped to the window and clipped to the requested area and the local plot viewport. Controls and editor occupy a separate column. The GUI test also hit-tests the visible view box, decisions and focused input using `childAt`. The table measures the first pair before editing.

| Target | Scale | Requested | Qt before | Qt after | Visible before | Visible after |
|---|---|---|---|---|---:|---:|
| 2560 × 1440 | 100% | 2560 × 1440 | 2560 × 1440 | 2560 × 1440 | 503616 | 493368 |
| 1920 × 1080 | 100% | 1920 × 1080 | 1920 × 1080 | 1920 × 1080 | 264864 | 257388 |
| 1366 × 768 | 100% | 1366 × 768 | 1366 × 768 | 1366 × 768 | 95555 | 94848 |
| 1280 × 720 | 100% | 1280 × 720 | 1280 × 720 | 1280 × 720 | 76608 | 221480 |
| 960 × 1080 | 100% | 960 × 1080 | 960 × 1080 | 960 × 1080 | 111072 | 149160 |
| 960 × 500 | 100% | 960 × 500 | 960 × 559 | 960 × 500 | 21632 | 105600 |
| 2560 × 1440 | 125% | 2048 × 1152 | 2048 × 1152 | 2048 × 1152 | 306516 | 298767 |
| 1920 × 1080 | 125% | 1536 × 864 | 1536 × 864 | 1536 × 864 | 140785 | 135790 |
| 1366 × 768 | 125% | 1093 × 614 | 1093 × 614 | 1093 × 614 | 39600 | 164151 |
| 1280 × 720 | 125% | 1024 × 576 | 1024 × 576 | 1024 × 576 | 27694 | 138284 |
| 960 × 1080 | 125% | 768 × 864 | 768 × 864 | 768 × 864 | 46435 | 105768 |
| 960 × 500 | 125% | 768 × 400 | 768 × 559 | 768 × 400 | 13052 | 55692 |
| 2560 × 1440 | 150% | 1707 × 960 | 1707 × 960 | 1707 × 960 | 193536 | 187264 |
| 1920 × 1080 | 150% | 1280 × 720 | 1280 × 720 | 1280 × 720 | 76608 | 221480 |
| 1366 × 768 | 150% | 911 × 512 | 911 × 559 | 911 × 512 | 20072 | 100815 |
| 1280 × 720 | 150% | 853 × 480 | 853 × 559 | 853 × 480 | 17472 | 84056 |
| 960 × 1080 | 150% | 640 × 720 | 640 × 720 | 640 × 720 | 15498 | 76840 |
| 960 × 500 | 150% | 640 × 333 | 640 × 559 | 640 × 333 | 6396 | 32640 |

## Visual comparison

| Device target | Before | After |
|---|---|---|
| 1366 × 768 | [Before](laptop-before.png) | [After](laptop-after.png) |
| 960 × 500 | [Before](short-before.png) | [After](short-after.png) |

![Two numerical intervals and the corresponding four boundaries](editor.png)

## Verification

- With the bundled G30.398 RAW, applied order 10 to 120–670 and 2850–3720 on the first pair, added it, discarded the next pair and finished each polarization in K. The original run supplied coordinates to the scan widget. The new run entered them through the numerical editor. Both reported 1422/4096 samples and 12.1% extrapolation. Both final arrays and the exported FITS matched byte for byte.
- `tests/integration/test_workspace_gui.py::test_compact_interval_editor` covers both themes, clicks, drag rejection, editable markers, endpoints 1 and 4096, row deletion, focus, Tab, Escape, Enter, incomplete input, removal, refitting, warnings and final velocity edits. The final velocity endpoints at indices 100 and 1100 map to those inclusive indices before the existing fit conversion to an exclusive upper index.
- Local regression on Python 3.12 passed 477 tests. One Windows version check requires PowerShell 7 and was skipped. The guide built in both languages and both editions. Physical DPI changes and native Windows and macOS interaction remain manual checks.
