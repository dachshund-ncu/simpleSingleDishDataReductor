# SSDDR user guides

The [English chapters](content/en/) and [Polish chapters](content/pl/) each build into an academic edition and a S255-chan edition. Each pair uses one set of instructional chapters. Edit the Markdown here and rebuild the standalone HTML and PDF in `build/`.

## Install the build tools

From the repository root, create a documentation environment with Python 3.11 or newer.

```sh
python -m venv docs/.venv
source docs/.venv/bin/activate
python -m pip install -r docs/requirements.txt
```

In Windows PowerShell, activate with `docs\.venv\Scripts\Activate.ps1`. WeasyPrint needs native Pango libraries for PDF output. Follow the [WeasyPrint installation guide](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#installation) for the operating system. For matching print layout between machines, use the same WeasyPrint version and install Noto Serif, Noto Sans and DejaVu Sans Mono. The fonts include the Polish characters used in the guide.

For HTML only, install just the first two packages in `requirements.txt` and use `--html-only`.

```sh
python -m pip install Markdown==3.10.3 Jinja2==3.1.6
python docs/build.py --all --html-only
```

Building after installation works offline. HTML embeds its styles and PNGs. PDF uses the same HTML and embeds local fonts. Differences in system fonts or rendering libraries can affect pagination.

## Edit and translate chapters

- Edit the numbered Markdown files in `content/en/` and `content/pl/`. The builder reads them in filename order. A file starts with one `#` chapter title. Use `##` for sections. The table of contents picks up the chapter and its immediate sections.
- Give headings stable IDs such as `## Baseline fitting {#baseline}`. Keep the same chapter filenames and IDs in both languages. Refer to a heading with `[label](#baseline)` and to a figure with `[label](#fig-baseline-region-selection)`. Keep GUI labels, command names and flags in English in the Polish chapters.
- Add a screenshot on its own Markdown line, with a localized caption in the brackets. The builder assigns figure numbers in reading order. To update a capture, replace the file at the referenced path. See the [screenshot inventory](screenshots/README.md) for states, filenames and purposes. A missing file gets a labeled placeholder in all variants.

```markdown
![Paired channel bounds for a baseline fit](../../screenshots/baseline-region-selection.png)
```

## Edit commentary and sprites

Each commentary file in `commentary/en/` or `commentary/pl/` contains three metadata lines, a blank line and ordinary Markdown. `Section` is the heading ID without `#`. Moving it changes where the block appears. Blocks at the same heading appear at the end of that section in filename order. Valid types are `tip`, `explanation`, `warning` and `troubleshooting`.

```markdown
Section: baseline
Sprite: explaining.png
Type: explanation

Start with a low polynomial order and inspect the line-free residual.
```

To add or remove a block, add or delete its Markdown file. To change the image, select a filename from the [sprite inventory](mascot_assets/README.md) or replace that PNG in `mascot_assets/sprites/`. If a sprite is missing, the callout still displays its text. Preserve the maintainer’s original sheet `mascot_assets/s255_chan.png`. Keep any essential instructions in the chapters so both editions contain them.

## Customize presentation and build

Edit `styles/academic.css` for the academic theme and `styles/s255.css` for the illustrated theme. `styles/guide.css` defines common typography, figure flow and print pagination. `templates/` defines the document, figures and callouts. Use the existing institutional attribution. Check the [branding attribution and redistribution terms](../src/simpleSingleDishDataReductor/UI/branding/README.md) before publishing branded assets or captures.

```sh
python docs/build.py --lang en --theme academic
python docs/build.py --lang pl --theme academic
python docs/build.py --lang en --theme s255
python docs/build.py --lang pl --theme s255
python docs/build.py --all
```

The outputs are `docs/build/ssddr-guide-<lang>-<theme>.html` and `.pdf`. Open the HTML directly in a browser. For a print check, review the TOC links, figure captions, table breaks, Polish letters and page numbers in both PDF themes. Replace the provisional screenshots as the interface evolves. Keep the sources and assets in Git, with the build directory and documentation environment excluded.
