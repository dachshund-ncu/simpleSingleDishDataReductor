from datetime import datetime, timezone
import io
from pathlib import Path
import sys

import pytest
from PyQt6.QtCore import QByteArray

from simpleSingleDishDataReductor.UI.preferences import BbcPreferences
from simpleSingleDishDataReductor.data.calibration_cache import CHECK_INTERVAL, CalibrationCache
from simpleSingleDishDataReductor.data.dataClass import dataContainter
from simpleSingleDishDataReductor.data.workspace import Workspace
from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory, WorkspaceRecord, workspace_settings
from simpleSingleDishDataReductor.directories import app_directories, temporary_cache
from simpleSingleDishDataReductor.headless import main
from simpleSingleDishDataReductor.ml.bundles import BundleManager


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


@pytest.fixture
def calibration_http(monkeypatch, model_http):
    for _, _, urls in CalibrationCache()._configured_bands():
        model_http.responses[urls[0]] = b"1 2\n3 4\n"
        model_http.responses[urls[1]] = b"1 3\n3 5\n"
    monkeypatch.setattr("simpleSingleDishDataReductor.data.calibration_cache.requests.get", model_http.get)
    return model_http


def assert_default_stores(capsys):
    preferences = BbcPreferences()
    assert preferences.load() == (3, 2)
    assert preferences.load_theme() == "dark"
    assert preferences.load_window_geometry().isEmpty()
    assert preferences.load_calibration_updates()
    assert WorkspaceHistory().load() == []
    assert CalibrationCache().load() == ()
    assert main(["models", "status"]) == 0
    assert "Factory model bundle" in capsys.readouterr().out
    paths = app_directories()
    assert not paths.user_config_path.exists()
    assert not paths.user_data_path.exists()


@pytest.fixture
def saved_stores(tmp_path, publish_model, calibration_http):
    def save(config, model_directory, calibration_directory):
        preferences = BbcPreferences(config / "preferences.ini")
        assert preferences.save("LHC", 4)
        assert preferences.save("RHC", 1)
        assert preferences.save_theme("light")
        assert preferences.save_window_geometry(QByteArray(b"window geometry"))
        assert preferences.save_calibration_updates(False)

        workspace = Workspace(tmp_path)
        archive = tmp_path / "observation.tar.bz2"
        archive.touch()
        workspace.add([archive], on_off=False, bbcs=(4, 1))
        history = WorkspaceHistory(config / "workspaces-v1.json")
        record = history.save(WorkspaceRecord.new(), workspace_settings(workspace, False, None))

        models = BundleManager(model_directory)
        artifact = tmp_path / "models.zip"
        artifact.write_bytes(publish_model().archive)
        models.install(artifact)

        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        cache = CalibrationCache(calibration_directory, clock=lambda: now)
        tables = cache.refresh()
        calibration_http.calls.clear()
        return record, models.status(), tables, now

    return save


def file_states(*roots):
    return {path: (path.stat().st_mtime_ns, path.read_bytes())
            for root in roots for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("valid", [True, False], ids=["valid", "corrupt"])
def test_legacy_directories_are_ignored(tmp_path, monkeypatch, saved_stores, calibration_http, capsys, valid):
    config, data, cache = (tmp_path / kind / "ssddr" for kind in ("config", "data", "cache"))
    if valid:
        saved_stores(config, data / "models", config / "caltabs")
    else:
        files = {
            config / "preferences.ini": b"[BBC]\nLHC=4\nRHC=\xff\n[broken\n",
            config / "workspaces-v1.json": b"{",
            config / "caltabs/dataset-v1.json": b"{",
            data / "models/bundles-v1.zip": b"not a zip file",
        }
        for path, contents in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "existing").touch()
    before = file_states(config, data, cache)

    def guard(operation):
        def checked(path, *args, **kwargs):
            if isinstance(path, (str, Path)):
                candidate = Path(path)
                assert not any(candidate.is_relative_to(root) for root in (config, data, cache)), candidate
            return operation(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as checks:
        checks.setattr(Path, "stat", guard(Path.stat))
        checks.setattr(io, "open", guard(io.open))
        assert_default_stores(capsys)
        assert BundleManager().load().identity == BundleManager().status().active
        with temporary_cache("check-") as directory:
            assert Path(directory).parent == app_directories().user_cache_path

    assert not calibration_http.calls
    assert file_states(config, data, cache) == before


def test_clean_initialization_downloads_calibration_to_ncu_data(calibration_http, capsys):
    assert_default_stores(capsys)

    reducer = dataContainter(None)
    assert not reducer.caltabsLoaded
    assert reducer.download_caltabs()
    cache = CalibrationCache()
    assert cache.path == app_directories().user_data_path / "caltabs/dataset-v1.json"
    assert cache.path.is_file()
    assert [(table.coefficient(50002, True), table.coefficient(50002, False))
            for table in dataContainter(None).caltabs] == [(3, 4)] * len(reducer.caltabs)
    assert len(calibration_http.calls) == 2 * len(reducer.caltabs) > 0


def test_valid_ncu_resources_survive_opening(saved_stores, calibration_http, capsys):
    paths = app_directories()
    config, data = paths.user_config_path, paths.user_data_path
    record, status, tables, now = saved_stores(config, data / "models", data / "caltabs")
    before = file_states(config, data)

    preferences = BbcPreferences()
    assert preferences.load() == (4, 1)
    assert preferences.load_theme() == "light"
    assert preferences.load_window_geometry() == QByteArray(b"window geometry")
    assert not preferences.load_calibration_updates()
    assert WorkspaceHistory().load() == [record]

    cache = CalibrationCache(clock=lambda: now)
    assert cache.refresh_if_due() == CHECK_INTERVAL
    assert [table.generation for table in dataContainter(None).caltabs] == [table.generation for table in tables]
    assert not calibration_http.calls

    models = BundleManager()
    assert models.status() == status
    assert models.load().identity == status.active
    assert main(["models", "status"]) == 0
    output = capsys.readouterr().out
    assert status.active.describe() in output
    assert f"Previous bundle · {status.previous.version}" in output
    assert file_states(config, data) == before
