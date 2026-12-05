"""User storage shared by the GUI and the headless commands."""

import os
from tempfile import TemporaryDirectory

from platformdirs import PlatformDirs

APP_SLUG = "ssddr"
ORGANIZATION = "NCU"


def app_directories():
    return PlatformDirs(os.path.join(ORGANIZATION, APP_SLUG), appauthor=False)


def temporary_cache(prefix):
    directory = app_directories().user_cache_path
    directory.mkdir(parents=True, exist_ok=True)
    return TemporaryDirectory(dir=directory, prefix=prefix)
