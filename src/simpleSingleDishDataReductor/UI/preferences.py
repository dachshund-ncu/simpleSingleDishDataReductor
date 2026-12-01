"""Application preferences stored independently of observations."""

import logging
from pathlib import Path

import platformdirs
from PyQt6.QtCore import QByteArray, QSettings

logger = logging.getLogger(__name__)
DEFAULT_BBCS = (3, 2)
DEFAULT_THEME = "dark"
THEMES = ("light", "dark")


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
        return self._save(f"BBC/{polarization}", bbc)

    def load_theme(self):
        if self.settings.status() != QSettings.Status.NoError:
            return DEFAULT_THEME
        value = self.settings.value("Appearance/theme", DEFAULT_THEME)
        return value if value in THEMES else DEFAULT_THEME

    def save_theme(self, theme):
        if theme not in THEMES:
            raise ValueError("Invalid appearance theme")
        return self._save("Appearance/theme", theme)

    def load_window_geometry(self) -> QByteArray:
        if self.settings.status() == QSettings.Status.NoError:
            geometry = self.settings.value("Appearance/windowGeometry")
            if isinstance(geometry, QByteArray):
                return geometry
        return QByteArray()

    def save_window_geometry(self, geometry: QByteArray) -> bool:
        return self._save("Appearance/windowGeometry", geometry)

    def _save(self, key, value):
        repairing = self.settings.status() == QSettings.Status.FormatError
        if repairing:
            # Drop partially parsed values from a damaged file on explicit save.
            self.settings.clear()
        self.settings.setValue(key, value)
        self.settings.sync()
        if repairing:
            self.settings = QSettings(self.settings.fileName(), QSettings.Format.IniFormat)
            self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            logger.warning("Could not save %s to %s", key, self.settings.fileName())
            return False
        return True
