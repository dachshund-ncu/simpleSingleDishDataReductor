"""Versioned application preferences stored independently of observations."""

import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from PyQt6.QtCore import QByteArray, QSettings

from ..directories import LegacyMigration, app_directories, legacy_directories

logger = logging.getLogger(__name__)
DEFAULT_BBCS = (3, 2)
DEFAULT_THEME = "dark"
THEMES = ("light", "dark")
SCHEMA_KEY = "schemaVersion"
SCHEMA_VERSION = 1
BBC_KEYS = ("BBC/LHC", "BBC/RHC")
THEME_KEY = "Appearance/theme"
GEOMETRY_KEY = "Appearance/windowGeometry"
CALIBRATION_UPDATES_KEY = "Calibration/automaticTableUpdates"


def _bbc(value):
    if type(value) in (str, int) and str(value) in ("1", "2", "3", "4"):
        return int(value)
    return None


def _theme(value):
    return value if isinstance(value, str) and value in THEMES else None


def _geometry(value):
    return value if isinstance(value, QByteArray) and not value.isEmpty() else None


def _boolean(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        return {"true": True, "false": False}.get(value.casefold())
    return None


VALIDATORS = dict.fromkeys(BBC_KEYS, _bbc)
VALIDATORS.update({THEME_KEY: _theme, GEOMETRY_KEY: _geometry, CALIBRATION_UPDATES_KEY: _boolean})


def _open_settings(path):
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setAtomicSyncRequired(True)
    settings.sync()
    return settings


class BbcPreferences:
    def __init__(self, path=None):
        if path is None:
            self.path = app_directories().user_config_path / "preferences.ini"
            LegacyMigration(legacy_directories().user_config_path / self.path.name, self.path).run()
        else:
            self.path = Path(path)
        self.settings = _open_settings(self.path)
        self._writable = True
        # QSettings parses ordinary INI sections lazily, even after sync().
        self.settings.allKeys()
        status = self.settings.status()
        version = self.settings.value(SCHEMA_KEY)
        if str(version).isascii() and str(version).isdecimal():
            try:
                self._writable = int(version) <= SCHEMA_VERSION
            except ValueError:
                # An excessively long numeric marker cannot be a supported schema.
                self._writable = False
        if status == QSettings.Status.FormatError or self._invalid_encoding():
            if self._writable:
                self._writable = self._recover()
        elif status != QSettings.Status.NoError:
            self._writable = False
            logger.warning("Could not read preferences from %s", self.path)
        elif self._writable and self.path.exists() and str(version) != str(SCHEMA_VERSION):
            # Schema 0 used the same keys without a version. Retain unknown keys.
            self.settings.setValue(SCHEMA_KEY, SCHEMA_VERSION)
            self._writable = self._sync(SCHEMA_KEY)

    def _invalid_encoding(self):
        try:
            self.path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return True
        except OSError:
            pass  # QSettings handles missing or inaccessible files.
        return False

    def _value(self, key):
        return VALIDATORS[key](self.settings.value(key))

    def load(self):
        return tuple(self._value(key) or default for key, default in zip(BBC_KEYS, DEFAULT_BBCS))

    def save(self, polarization, bbc):
        if polarization not in ("LHC", "RHC") or type(bbc) is not int or _bbc(bbc) is None:
            raise ValueError("Invalid BBC preference")
        return self._save(f"BBC/{polarization}", bbc)

    def load_theme(self):
        return self._value(THEME_KEY) or DEFAULT_THEME

    def save_theme(self, theme):
        if _theme(theme) is None:
            raise ValueError("Invalid appearance theme")
        return self._save(THEME_KEY, theme)

    def load_calibration_updates(self) -> bool:
        return self._value(CALIBRATION_UPDATES_KEY) is not False

    def save_calibration_updates(self, enabled: bool) -> bool:
        if type(enabled) is not bool:
            raise ValueError("Invalid automatic calibration table update preference")
        return self._save(CALIBRATION_UPDATES_KEY, enabled)

    def load_window_geometry(self) -> QByteArray:
        return self._value(GEOMETRY_KEY) or QByteArray()

    def save_window_geometry(self, geometry: QByteArray) -> bool:
        if _geometry(geometry) is None:
            return False
        return self._save(GEOMETRY_KEY, geometry)

    def _recover(self):
        try:
            original = self.path.read_bytes()
            with NamedTemporaryFile(dir=self.path.parent, prefix=f"{self.path.name}.corrupt-", delete=False) as backup:
                backup.write(original)
                backup.flush()
                os.fsync(backup.fileno())
            logger.warning("Backed up damaged preferences to %s", backup.name)
            with TemporaryDirectory(dir=self.path.parent) as directory:
                staged_path = Path(directory) / self.path.name
                staged = _open_settings(staged_path)
                staged.setValue(SCHEMA_KEY, SCHEMA_VERSION)
                for key in VALIDATORS:
                    value = self._value(key)
                    if value is not None:
                        staged.setValue(key, value)
                staged.sync()
                if staged.status() != QSettings.Status.NoError:
                    raise OSError("Could not stage recovered preferences")
                os.replace(staged_path, self.path)
            self.settings = _open_settings(self.path)
            return self.settings.status() == QSettings.Status.NoError
        except OSError:
            logger.warning("Could not recover preferences from %s", self.path, exc_info=True)
            return False

    def _sync(self, key):
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            logger.warning("Could not save %s to %s", key, self.path)
            return False
        return True

    def _save(self, key, value):
        if not self._writable:
            return False
        self.settings.setValue(SCHEMA_KEY, SCHEMA_VERSION)
        self.settings.setValue(key, value)
        return self._sync(key)
