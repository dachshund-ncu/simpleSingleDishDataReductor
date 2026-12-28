"""SSDDR artwork credit shared by the desktop and release tools."""

ARTIST = "Oliwia Binkowska-Durjasz"
PORTFOLIO = "https://www.behance.net/gallery/246442747/Bookfolio-Oliwia-Binkowska-Durjasz"
HEADING = "Logo and visual identity"
CREDIT = "The SSDDR logo and application icon were designed by"
COPYRIGHT = f"Copyright © {ARTIST}. All rights reserved."
EXCLUSION = "The artwork is excluded from the MIT license covering SSDDR's original source code."


def attribution(*, markdown: bool) -> str:
    heading = f"### {HEADING}" if markdown else HEADING
    designer = f"[{ARTIST}]({PORTFOLIO})." if markdown else f"{ARTIST}.\n{PORTFOLIO}"
    return f"{heading}\n\n{CREDIT}\n{designer}\n\n{COPYRIGHT}\n\n{EXCLUSION}"
