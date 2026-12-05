from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from shutil import copyfile
import sys
from threading import Barrier
from zipfile import ZipFile

import pytest
from PyQt6.QtCore import QByteArray

from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
from simpleSingleDishDataReductor.data.calibration_cache import CalibrationCache
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.workspace import Workspace
from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory, WorkspaceRecord, workspace_settings
from simpleSingleDishDataReductor.directories import LegacyMigration, app_directories, legacy_directories, temporary_cache
from simpleSingleDishDataReductor.headless import main
from simpleSingleDishDataReductor.ml.bundles import BundleManager
from simpleSingleDishDataReductor.ml.repository import ModelRepository, latest_compatible_release


pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Uses Linux XDG directory conventions")


def test_platformdirs_defaults_and_xdg_overrides(tmp_path, monkeypatch):
    paths = app_directories()
    assert paths.user_config_path == tmp_path / "config/NCU/ssddr"
    assert paths.user_data_path == tmp_path / "data/NCU/ssddr"
    assert paths.user_cache_path == tmp_path / "cache/NCU/ssddr"
    with temporary_cache("check-") as directory:
        assert paths.user_cache_path in Path(directory).parents
    assert list(paths.user_cache_path.iterdir()) == []

    monkeypatch.setenv("HOME", str(tmp_path))
    for kind in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.delenv(f"XDG_{kind}_HOME")
    assert paths.user_config_path == tmp_path / ".config/NCU/ssddr"
    assert paths.user_data_path == tmp_path / ".local/share/NCU/ssddr"
    assert paths.user_cache_path == tmp_path / ".cache/NCU/ssddr"


def test_preferences_and_recent_workspace_migrate_once(tmp_path):
    old = legacy_directories().user_config_path
    preferences = BbcPreferences(old / "preferences.ini")
    geometry = QByteArray(b"window geometry")
    assert preferences.save("LHC", 4) and preferences.save("RHC", 1)
    assert preferences.save_theme("light") and preferences.save_window_geometry(geometry)
    assert preferences.save_calibration_updates(False)
    preferences.settings.setValue("Unknown/option", "keep")
    preferences.settings.sync()
    original = preferences.path.read_bytes()

    workspace = Workspace(tmp_path)
    archive = tmp_path / "observation.tar.bz2"
    archive.write_bytes(b"observation")
    workspace.add([archive], on_off=False, bbcs=(4, 1))
    old_history = WorkspaceHistory(old / "workspaces-v1.json")
    record = old_history.save(WorkspaceRecord.new(), workspace_settings(workspace, False, None))
    history = WorkspaceHistory()
    assert history.path.read_bytes() == old_history.path.read_bytes()
    assert history.load()[0].id == record.id
    assert history.load()[0].settings["observations"][0]["archive"] == str(archive)

    new = BbcPreferences()
    assert new.path.read_bytes() == original
    assert new.load() == (4, 1)
    assert new.load_theme() == "light"
    assert new.load_window_geometry() == geometry
    assert not new.load_calibration_updates()
    assert new.settings.value("Unknown/option") == "keep"
    assert new.save_theme("dark")
    assert BbcPreferences().load_theme() == "dark"
    history.remove(record.id)
    assert WorkspaceHistory().load() == []
    assert old_history.load()[0].id == record.id
    assert preferences.path.read_bytes() == original and archive.read_bytes() == b"observation"


def test_partial_migration_keeps_new_preferences_and_preserves_calibration(tmp_path):
    legacy = legacy_directories()
    old = BbcPreferences(legacy.user_config_path / "preferences.ini")
    assert old.save("LHC", 1)
    new = BbcPreferences(app_directories().user_config_path / "preferences.ini")
    assert new.save("LHC", 4)
    assert BbcPreferences().load() == (4, 2)
    assert old.load() == (1, 2)

    sources = tmp_path / "sources.ini"
    sources.write_text("[band]\nminFreq=5\nmaxFreq=8\nlhcCaltab=https://example.test/left\n"
                       "rhcCaltab=https://example.test/right\n")
    local = tmp_path / "band"
    local.mkdir()
    for name in ("CALTAB_L1", "CALTAB_R1"):
        (local / name).write_text("1 2\n3 4\n")
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)
    old_cache = CalibrationCache(legacy.user_config_path / "caltabs", sources, clock=lambda: now)
    prepared = old_cache.prepare_import(local)
    old_cache.publish_import(prepared)
    original = json.loads(old_cache.path.read_bytes())
    original["checked_at_utc"] = now.isoformat()
    old_cache.path.write_text(json.dumps(original))

    def offline(*args, **kwargs):
        pytest.fail("Migration must keep the last successful check and use local calibration")

    cache = CalibrationCache(sources=sources, get=offline, clock=lambda: now)
    tables = cache.load()
    assert cache.directory == app_directories().user_data_path / "caltabs"
    assert json.loads(cache.path.read_bytes()) == original
    assert cache.refresh_if_due().total_seconds() == 86400
    assert dataContainter(None)._calibration_service().path == cache.path
    assert tables[0].generation == original["generation"]
    assert json.loads(old_cache.path.read_bytes()) == original


def test_raw_calibration_pairs_migrate_without_changing_legacy_files():
    legacy = legacy_directories().user_config_path / "caltabs"
    band = legacy / "band"
    band.mkdir(parents=True)
    (band / "freq_ranges").write_text("5 8\n")
    for name in ("CALTAB_L1", "CALTAB_R1"):
        (band / name).write_text("1 2\n3 4\n")
    cache = CalibrationCache()
    table, = cache.load()
    assert table.coefficient(50002, True) == 3
    assert cache.path.exists() and not (legacy / cache.path.name).exists()
    assert CalibrationCache().load()[0].generation == table.generation


def test_installed_remote_model_and_rollback_migrate_to_shared_cli_state(publish_model, model_http, capsys):
    published = publish_model()
    url = "https://models.example/catalog"
    model_http.responses[url] = json.dumps(published.catalog).encode()
    model_http.responses[published.metadata["archive"]["url"]] = published.archive
    repository = ModelRepository(url=url, get=model_http.get)
    legacy = BundleManager(legacy_directories().user_data_path / "models")
    release = latest_compatible_release(repository.fetch())
    repository.install(release, legacy)
    original = legacy.state.read_bytes()
    status = legacy.status()

    assert main(["models", "status"]) == 0
    assert f"Previous bundle · {status.previous.version}" in capsys.readouterr().out
    current = BundleManager()
    assert current.directory == app_directories().user_data_path / "models"
    assert current.state.read_bytes() == original
    assert current.status() == status
    assert current.load().identity.manifest_sha256 == published.manifest_sha256
    assert main(["models", "rollback"]) == 0
    assert BundleManager().status().active == status.previous
    assert BundleManager().status().previous == status.active
    assert legacy.state.read_bytes() == original


def test_conflicting_model_state_remains_selected(publish_model, tmp_path):
    legacy = BundleManager(legacy_directories().user_data_path / "models")
    new = BundleManager(app_directories().user_data_path / "models")
    archive = tmp_path / "models.zip"
    archive.write_bytes(publish_model().archive)
    legacy.install(archive)
    new.directory.mkdir(parents=True)
    new._publish({}, {})
    assert BundleManager().status().factory
    assert not legacy.status().factory


def test_damaged_rollback_does_not_discard_valid_active_models(publish_model, tmp_path):
    legacy = BundleManager(legacy_directories().user_data_path / "models")
    archive = tmp_path / "models.zip"
    archive.write_bytes(publish_model().archive)
    identity = legacy.install(archive)
    active, previous = legacy._slots()
    previous["scan_annotator.onnx"] = b"damaged graph"
    legacy._publish(active, previous)
    original = legacy.state.read_bytes()

    current = BundleManager()
    assert current.load().identity == identity
    assert current.status().previous is None
    assert legacy.state.read_bytes() == original
    with ZipFile(current.state) as migrated:
        assert all(name.startswith("active/") for name in migrated.namelist())


def test_migration_retries_incomplete_staging_and_serializes_startup(tmp_path):
    source, destination = tmp_path / "legacy", tmp_path / "new/data"
    source.write_bytes(b"persistent data")
    migration = LegacyMigration(source, destination)

    def interrupted(source, staged):
        staged.write_bytes(b"partial")
        raise OSError("interrupted")

    migration.run(interrupted)
    assert not destination.exists()
    assert migration.pending()
    barrier = Barrier(2)
    calls = []

    def startup():
        barrier.wait()

        def copy(source, staged):
            calls.append(source)
            copyfile(source, staged)

        LegacyMigration(source, destination).run(copy)
        return destination.read_bytes()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.submit(startup), pool.submit(startup)
        assert first.result() == second.result() == b"persistent data"
    assert calls == [source] and not migration.pending()
    assert source.read_bytes() == destination.read_bytes()
