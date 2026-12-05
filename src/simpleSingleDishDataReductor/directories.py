"""User storage shared by the GUI and the headless commands."""

import logging
import os
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from filelock import FileLock
from platformdirs import PlatformDirs

APP_SLUG = "ssddr"
ORGANIZATION = "NCU"
logger = logging.getLogger(__name__)


def app_directories():
    return PlatformDirs(os.path.join(ORGANIZATION, APP_SLUG), appauthor=False)


def legacy_directories():
    return PlatformDirs(APP_SLUG)


def temporary_cache(prefix):
    directory = app_directories().user_cache_path
    directory.mkdir(parents=True, exist_ok=True)
    return TemporaryDirectory(dir=directory, prefix=prefix)


class LegacyMigration:
    """Publish one legacy resource without clobbering an existing destination."""

    def __init__(self, source, destination):
        self.source = source
        self.destination = destination
        self.marker = destination.with_name(f".{destination.name}.ncu-migrated")

    def pending(self):
        return self.source.exists() and not self.marker.exists()

    def run(self, stage=copyfile):
        try:
            if not self.pending():
                return
            destination = self.destination
            destination.parent.mkdir(parents=True, exist_ok=True)
            # Keep the lock file and marker independent of ordinary store writes.
            with FileLock(f"{self.marker}.lock"):
                if not self.pending():
                    return
                if not os.path.lexists(destination):
                    with TemporaryDirectory(dir=destination.parent, prefix=".ncu-migration-") as directory:
                        staged = Path(directory) / destination.name
                        stage(self.source, staged)
                        with staged.open("rb+") as stream:
                            os.fsync(stream.fileno())
                        try:
                            os.link(staged, destination)
                        except FileExistsError:
                            pass  # A newer writer already published this resource.
                self.marker.touch()
        except (OSError, ValueError, RecursionError):
            logger.warning("Could not migrate %s to %s", self.source, self.destination, exc_info=True)
