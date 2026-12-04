import pytest
from PyQt6.QtCore import QByteArray, QSettings

from simpleSingleDishDataReductor.UI.preferences import BbcPreferences, SCHEMA_KEY, SCHEMA_VERSION


def test_defaults_and_independent_persistence(tmp_path):
    path = tmp_path / "nested" / "preferences.ini"
    first = BbcPreferences(path)
    assert first.load() == (3, 2)
    assert not path.exists()
    assert first.save("RHC", 4)
    second = BbcPreferences(path)
    assert second.load() == (3, 4)
    assert second.save("LHC", 1)
    assert BbcPreferences(path).load() == (1, 4)


@pytest.mark.parametrize("value", ["5", "0", "true", "1.5", "invalid"])
def test_invalid_preference_falls_back_independently(tmp_path, value):
    path = tmp_path / "preferences.ini"
    path.write_text(f"[BBC]\nLHC={value}\nRHC=1\n")
    preferences = BbcPreferences(path)
    assert preferences.load() == (3, 1)
    with pytest.raises(ValueError):
        preferences.save("LHC", 0)


def test_corrupt_preferences_are_backed_up_before_recovering_valid_settings(tmp_path):
    path = tmp_path / "preferences.ini"
    original = b"[BBC]\nLHC=4\nRHC=bad\n[Appearance]\ntheme=light\n[broken\n"
    path.write_bytes(original)
    preferences = BbcPreferences(path)
    assert preferences.load() == (4, 2)
    assert preferences.load_theme() == "light"
    backup, = tmp_path.glob("preferences.ini.corrupt-*")
    assert backup.read_bytes() == original
    recovered = path.read_bytes()
    assert BbcPreferences(path).load() == (4, 2)
    assert path.read_bytes() == recovered
    assert list(tmp_path.glob("preferences.ini.corrupt-*")) == [backup]
    assert preferences.save("RHC", 1)
    assert BbcPreferences(path).load() == (4, 1)



def test_theme_defaults_and_bbc_preferences_share_one_file(tmp_path):
    path = tmp_path / "preferences.ini"
    path.write_text("[Appearance]\ntheme=invalid\n[BBC]\nLHC=1\nRHC=4\n")
    preferences = BbcPreferences(path)
    assert preferences.load_theme() == "dark"
    assert preferences.save_theme("light")
    preferences = BbcPreferences(path)
    assert preferences.load_theme() == "light"
    assert preferences.load() == (1, 4)
    assert preferences.save("LHC", 2)
    assert preferences.save_theme("dark")
    assert BbcPreferences(path).load_theme() == "dark"
    assert BbcPreferences(path).load() == (2, 4)
    with pytest.raises(ValueError):
        preferences.save_theme("invalid")


@pytest.mark.parametrize("release", ["bbc-only", "with-appearance", "with-geometry"])
def test_unversioned_preferences_migrate_once(tmp_path, release):
    path = tmp_path / "preferences.ini"
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setValue("BBC/LHC", 4)
    settings.setValue("BBC/RHC", 1)
    settings.setValue("Obsolete/key", "kept")
    if release != "bbc-only":
        settings.setValue("Appearance/theme", "light")
    geometry = QByteArray(b"geometry") if release == "with-geometry" else QByteArray()
    if geometry:
        settings.setValue("Appearance/windowGeometry", geometry)
    settings.sync()

    migrated = BbcPreferences(path)
    assert migrated.load() == (4, 1)
    assert migrated.load_theme() == ("dark" if release == "bbc-only" else "light")
    assert migrated.load_window_geometry() == geometry
    assert migrated.settings.value("Obsolete/key") == "kept"
    assert migrated.settings.value(SCHEMA_KEY, type=int) == SCHEMA_VERSION
    saved = path.read_bytes()
    modified = path.stat().st_mtime_ns
    assert BbcPreferences(path).load() == (4, 1)
    assert path.read_bytes() == saved and path.stat().st_mtime_ns == modified


def test_incompatible_types_and_missing_keys_are_independent(tmp_path):
    path = tmp_path / "preferences.ini"
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setValue(SCHEMA_KEY, ["invalid", "version"])
    settings.setValue("BBC/LHC", ["4", "1"])
    settings.setValue("Appearance/theme", "light")
    settings.setValue("Appearance/windowGeometry", 123)
    settings.sync()

    preferences = BbcPreferences(path)
    assert preferences.load() == (3, 2)
    assert preferences.load_theme() == "light"
    assert preferences.load_window_geometry().isEmpty()
    assert preferences.settings.value(SCHEMA_KEY, type=int) == SCHEMA_VERSION


def test_newer_schema_is_read_only(tmp_path):
    path = tmp_path / "preferences.ini"
    original = f"[General]\n{SCHEMA_KEY}={SCHEMA_VERSION + 1}\n[BBC]\nLHC=4\n"
    path.write_text(original)
    preferences = BbcPreferences(path)
    assert preferences.load() == (4, 2)
    assert not preferences.save("LHC", 1)
    assert path.read_text() == original


def test_recovery_failure_preserves_corrupted_file(tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.UI import preferences as module

    path = tmp_path / "preferences.ini"
    original = b"[BBC]\nLHC=4\n[broken\n"
    path.write_bytes(original)

    def fail(source, destination):
        assert destination == path
        backup, = tmp_path.glob("preferences.ini.corrupt-*")
        assert backup.read_bytes() == original
        raise OSError("replacement failed")

    monkeypatch.setattr(module.os, "replace", fail)
    preferences = BbcPreferences(path)
    assert preferences.load() == (4, 2)
    assert not preferences.save("RHC", 1)
    assert path.read_bytes() == original


def test_packaged_legacy_release_metadata_requires_no_migration(tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.UI import preferences as module

    monkeypatch.setattr(module.platformdirs, "user_config_dir", lambda _: str(tmp_path))
    legacy = tmp_path / "config.json"
    legacy.write_text('{\n  "version": 1.14\n}')
    preferences = BbcPreferences()
    assert preferences.load() == (3, 2)
    assert preferences.load_theme() == "dark"
    assert preferences.load_window_geometry().isEmpty()
    assert not preferences.path.exists()
    assert legacy.read_text() == '{\n  "version": 1.14\n}'


@pytest.mark.parametrize("damage", [b"line without an assignment\n", b"RHC=\xff\n"])
def test_damage_inside_lazily_parsed_section_is_backed_up(tmp_path, damage):
    path = tmp_path / "preferences.ini"
    original = b"[BBC]\nLHC=4\n" + damage
    path.write_bytes(original)

    assert BbcPreferences(path).load() == (4, 2)
    backup, = tmp_path.glob("preferences.ini.corrupt-*")
    assert backup.read_bytes() == original
    assert BbcPreferences(path).load() == (4, 2)
    assert list(tmp_path.glob("preferences.ini.corrupt-*")) == [backup]


def test_calibration_update_preference_defaults_and_persists(tmp_path):
    path = tmp_path / "preferences.ini"
    path.write_text("[Calibration]\nautomaticTableUpdates=invalid\n")
    preferences = BbcPreferences(path)
    assert preferences.load_calibration_updates()
    assert preferences.save_calibration_updates(False)
    assert not BbcPreferences(path).load_calibration_updates()
    assert preferences.save_calibration_updates(True)
    assert BbcPreferences(path).load_calibration_updates()
