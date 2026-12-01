"""Application-wide BBC preferences stored independently of observations."""

import logging
from pathlib import Path

import platformdirs
from PyQt6.QtCore import QSettings

logger = logging.getLogger(__name__)
DEFAULT_BBCS = (3, 2)


class BbcPreferences:
    def __init__(self, path=None):
        if path is None:
            path = Path(platformdirs.user_config_dir("ssddr")) / "preferences.ini"
        self.settings = QSettings(str(path), QSettings.Format.IniFormat)
        self.settings.sync()

    def load(self):
        if self.settings.status() != QSettings.Status.NoError:
            logger.warning("Could not read BBC preferences from %s", self.settings.fileName())
            return DEFAULT_BBCS
        selections = []
        for pol, default in zip(("LHC", "RHC"), DEFAULT_BBCS):
            value = self.settings.value(f"BBC/{pol}", str(default))
            if str(value) not in ("1", "2", "3", "4"):
                logger.warning("Invalid %s BBC preference %r in %s", pol, value, self.settings.fileName())
                value = default
            selections.append(int(value))
        return tuple(selections)

    def save(self, polarization, bbc):
        if polarization not in ("LHC", "RHC") or type(bbc) is not int or not 1 <= bbc <= 4:
            raise ValueError("Invalid BBC preference")
        repairing = self.settings.status() == QSettings.Status.FormatError
        if repairing:
            # Drop partially parsed values from a damaged file on explicit save.
            self.settings.clear()
        self.settings.setValue(f"BBC/{polarization}", bbc)
        self.settings.sync()
        if repairing:
            self.settings = QSettings(self.settings.fileName(), QSettings.Format.IniFormat)
            self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            logger.warning("Could not save BBC preferences to %s", self.settings.fileName())
            return False
        return True
