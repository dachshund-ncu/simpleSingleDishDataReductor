#!/usr/bin/env python3
"""Build standalone SSDDR guides from the Markdown chapters."""

import argparse
import base64
import re
import sys
from collections import defaultdict
from functools import cache
from pathlib import Path
from xml.etree import ElementTree as ET

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markdown import Markdown
from markdown.treeprocessors import Treeprocessor

DOCS = Path(__file__).resolve().parent
LANGUAGES = {
    "en": {
        "title": "SSDDR user guide",
        "subtitle": "Spectral reduction for the NCU 32-m radio telescope",
        "institution": "Nicolaus Copernicus University · Institute of Astronomy",
        "contents": "Contents",
        "figure": "Figure",
        "missing": "Screenshot pending",
        "top": "Back to contents",
        "callouts": {
            "tip": "Tip", "explanation": "Explanation",
            "warning": "Warning", "troubleshooting": "Troubleshooting",
        },
    },
    "pl": {
        "title": "Podręcznik użytkownika SSDDR",
        "subtitle": "Redukcja widm z 32-metrowego radioteleskopu UMK",
        "institution": "Uniwersytet Mikołaja Kopernika · Instytut Astronomii",
        "contents": "Spis treści",
        "figure": "Rysunek",
        "missing": "Oczekuje na zrzut ekranu",
        "top": "Wróć do spisu treści",
        "callouts": {
            "tip": "Wskazówka", "explanation": "Wyjaśnienie",
            "warning": "Ostrzeżenie", "troubleshooting": "Rozwiązywanie problemów",
        },
    },
}
THEMES = ("academic", "s255")
PNG_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\.png")


@cache
def png_url(path):
    if not path.is_file():
        print(f"Optional PNG missing: {path.relative_to(DOCS)}", file=sys.stderr)
        return None
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def png_name(name):
    if not PNG_NAME.fullmatch(name):
        raise ValueError(f"Expected a lowercase PNG filename, got {name!r}")
    return name


def read_commentary(lang, labels):
    sections = defaultdict(list)
    for path in sorted((DOCS / "commentary" / lang).glob("*.md")):
        markdown = Markdown(extensions=["meta"])
        body = markdown.convert(path.read_text(encoding="utf-8"))
        try:
            section, = markdown.Meta["section"]
            sprite, = markdown.Meta["sprite"]
            kind, = markdown.Meta["type"]
            label = labels["callouts"][kind]
        except (KeyError, ValueError) as error:
            raise ValueError(f"{path.name}: expected one section, sprite and valid type") from error
        image = png_url(DOCS / "mascot_assets" / "sprites" / png_name(sprite))
        sections[section].append(dict(body=body, image=image, kind=kind, label=label))
    return sections


class GuideElements(Treeprocessor):
    """Turn standalone Markdown images into figures and add section commentary."""

    def __init__(self, markdown, templates, labels, commentary):
        super().__init__(markdown)
        self.templates = templates
        self.labels = labels
        self.commentary = commentary
        self.figure_count = 0
        self.ids = {"contents"}
        self.references = set()

    def add_fragment(self, root, template, **values):
        html = self.templates.get_template(template).render(**values)
        node = ET.SubElement(root, "p")
        node.text = self.md.htmlStash.store(html)

    def add_id(self, anchor):
        if anchor in self.ids:
            raise ValueError(f"Duplicate document anchor: {anchor}")
        self.ids.add(anchor)

    def run(self, root):
        section = None
        for node in list(root):
            root.remove(node)

            if node.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                self.finish_section(root, section)
                section = node.attrib["id"]
                self.add_id(section)
                root.append(node)
                continue

            for link in node.iter("a"):
                href = link.get("href", "")
                if href.startswith("#"):
                    self.references.add(href[1:])

            image = node[0] if node.tag == "p" and len(node) == 1 else None
            if (image is None or image.tag != "img" or (node.text or "").strip()
                    or (image.tail or "").strip()):
                if node.find(".//img") is not None:
                    raise ValueError("Put screenshot images on a Markdown line of their own")
                root.append(node)
                continue

            path = Path(image.attrib["src"])
            if path.parent.as_posix() != "../../screenshots":
                raise ValueError(f"Use ../../screenshots/filename.png for figures: {path}")
            name = png_name(path.name)
            anchor = f"fig-{path.stem}"
            self.add_id(anchor)
            self.figure_count += 1
            self.add_fragment(
                root, "figure.html", anchor=anchor, name=name,
                image=png_url(DOCS / "screenshots" / name),
                caption=image.attrib["alt"], number=self.figure_count, labels=self.labels,
            )

        self.finish_section(root, section)
        return root

    def finish_section(self, root, section):
        for comment in self.commentary.pop(section, []):
            self.add_fragment(root, "callout.html", **comment)


def build_html(lang, theme):
    labels = LANGUAGES[lang]
    templates = Environment(
        loader=FileSystemLoader(DOCS / "templates"),
        autoescape=select_autoescape(("html",)),
        undefined=StrictUndefined,
    )
    commentary = read_commentary(lang, labels) if theme == "s255" else {}
    markdown = Markdown(extensions=["attr_list", "fenced_code", "tables", "toc"])
    elements = GuideElements(markdown, templates, labels, commentary)
    # Run after Markdown has assigned heading IDs and generated the TOC.
    markdown.treeprocessors.register(elements, "guide_elements", 1)

    sources = sorted((DOCS / "content" / lang).glob("*.md"))
    if not sources:
        raise ValueError(f"No Markdown chapters for {lang}")
    chapters = []
    for path in sources:
        markdown.reset()
        body = markdown.convert(path.read_text(encoding="utf-8"))
        if len(markdown.toc_tokens) != 1 or markdown.toc_tokens[0]["level"] != 1:
            raise ValueError(f"{path.name}: each chapter must start with one level-one heading")
        chapters.append(dict(body=body, heading=markdown.toc_tokens[0]))

    if commentary:
        raise ValueError(f"Unknown commentary section(s): {', '.join(commentary)}")
    if missing := elements.references - elements.ids:
        raise ValueError(f"Unknown cross-reference(s): {', '.join(sorted(missing))}")

    styles = [(DOCS / "styles" / name).read_text(encoding="utf-8")
              for name in ("guide.css", f"{theme}.css")]
    return templates.get_template("guide.html").render(
        lang=lang, labels=labels, chapters=chapters, styles=styles,
    )


def pdf_renderer():
    # Keep PDF dependencies optional for HTML-only builds.
    try:
        from weasyprint import HTML
        from weasyprint.urls import URLFetcher
    except (ImportError, OSError) as error:
        raise ValueError("PDF rendering requires WeasyPrint and its native libraries. "
                         "See docs/README.md or use --html-only.") from error
    fetcher = URLFetcher(allowed_protocols=("data",), fail_on_errors=True)
    return lambda html, path: HTML(string=html, url_fetcher=fetcher).write_pdf(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=LANGUAGES)
    parser.add_argument("--theme", choices=THEMES)
    parser.add_argument("--all", action="store_true", help="build both themes in both languages")
    parser.add_argument("--html-only", action="store_true", help="skip PDF rendering")
    args = parser.parse_args()
    if (args.all and (args.lang or args.theme)) or (not args.all and not (args.lang and args.theme)):
        parser.error("choose either --all or both --lang and --theme")

    languages = LANGUAGES if args.all else (args.lang,)
    themes = THEMES if args.all else (args.theme,)
    output = DOCS / "build"
    try:
        render_pdf = None if args.html_only else pdf_renderer()
        output.mkdir(exist_ok=True)
        for lang in languages:
            for theme in themes:
                html = build_html(lang, theme)
                stem = f"ssddr-guide-{lang}-{theme}"
                path = output / f"{stem}.html"
                path.write_text(html, encoding="utf-8")
                print(path.relative_to(DOCS.parent))
                if render_pdf:
                    path = output / f"{stem}.pdf"
                    render_pdf(html, path)
                    print(path.relative_to(DOCS.parent))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Documentation build failed: {error}\n")


if __name__ == "__main__":
    main()
