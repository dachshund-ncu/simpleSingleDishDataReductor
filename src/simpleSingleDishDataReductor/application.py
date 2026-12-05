"""Application identity from the installed distribution metadata."""

from importlib.metadata import PackageNotFoundError, metadata, version

PROJECT = "simpleSingleDishDataReductor"
APP_NAME = "Simple Single Dish Data Reductor"
DESKTOP_ID = "pl.umk.astro.ssddr"


def application_release():
    try:
        return version(PROJECT)
    except PackageNotFoundError:
        return "unknown"


def repository_url():
    try:
        urls = metadata(PROJECT).get_all("Project-URL", [])
    except PackageNotFoundError:
        return ""
    for entry in urls:
        label, _, url = entry.partition(",")
        if label == "Repository":
            return url.strip().rstrip("/")
    return ""
