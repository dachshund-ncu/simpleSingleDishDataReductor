import json
from pathlib import Path
from types import SimpleNamespace

from simpleSingleDishDataReductor.data.batch import AutomationOptions
from simpleSingleDishDataReductor.data.workspace import Lifecycle, Workspace
from simpleSingleDishDataReductor.data.workspace_history import WorkspaceHistory, WorkspaceRecord, workspace_settings


def test_restore_observations_and_products(tmp_path):
    output = tmp_path / "output"
    workspace = Workspace(output, calibrate=False)
    archives = [tmp_path / f"{index}.tar.bz2" for index in range(4)]
    for archive in archives[1:]:
        archive.touch()
    entries, _ = workspace.add(archives, on_off=True, bbcs=(4, 1))
    missing, completed, deleted, interrupted = entries
    workspace.set_archive_calibration(missing, True)
    for entry in entries[1:]:
        entry.session = SimpleNamespace(selection=SimpleNamespace(bbcs=(1, 4)), revised_polarizations=set())
        entry.fits_path = output / f"{entry.archive.stem}.fits"
        output.mkdir(exist_ok=True)
        entry.fits_path.touch()
        workspace.record_product(entry, entry.fits_path)
    deleted.fits_path.unlink()
    interrupted.session.revised_polarizations.add("LHC")
    interrupted.fits_destination = output / "pending.fits"
    options = AutomationOptions(bbcs=(2, 1), batch_size=12, force_overwrite=True)
    history = WorkspaceHistory(tmp_path / "workspaces.json")
    record = history.save(WorkspaceRecord.new(), workspace_settings(workspace, True, options))
    # An obsolete device value in schema 1 must not discard the other settings.
    old_record = history.load()[0]
    old_record.settings["automation"]["device"] = "cuda:1"
    old_record.settings["automation"]["policy"]["old_optional_policy"] = 1
    restored, mode, restored_options = old_record.restore(tmp_path)
    assert record.id == history.load()[0].id
    assert (restored.output_directory, restored.default_calibrate, mode, restored_options) == (
        output, False, True, options,
    )
    restored_missing, done, lost, stopped = restored.entries.values()
    assert all(entry.session is None for entry in restored.entries.values())
    assert restored_missing.archive_missing and restored_missing.calibrate
    assert done.bbcs == (1, 4)
    assert done.status is Lifecycle.COMPLETED and done.fits_path == completed.fits_path
    assert lost.status is stopped.status is Lifecycle.NOT_STARTED
    assert stopped.fits_destination == interrupted.fits_destination
    assert lost.historical_exports == {deleted.fits_path}
    assert restored.product_owner(deleted.fits_path) is None
    assert restored.product_owner(interrupted.fits_path) == stopped.id
    relocated = tmp_path / "relocated.tar.bz2"
    relocated.touch()
    restored.relocate(restored_missing, relocated)
    assert restored_missing.can_start and restored_missing.archive == relocated
    assert restored.reset(done) and done.status is Lifecycle.NOT_STARTED
    assert completed.fits_path.is_file()


def test_recent_limit_resume_and_removal(tmp_path):
    history = WorkspaceHistory(tmp_path / "workspaces.json")
    archive = tmp_path / "archive.tar.bz2"
    archive.touch()
    workspace = Workspace(tmp_path)
    workspace.add([archive], on_off=False, bbcs=(3, 2))
    settings = workspace_settings(workspace, False, None)
    records = [history.save(WorkspaceRecord.new(), settings) for _ in range(22)]
    assert [record.id for record in history.load()] == [record.id for record in records[:1:-1]]
    resumed = history.save(records[5], settings)
    current = history.load()
    assert len(current) == 20 and current[0].id == records[5].id
    assert resumed.created == records[5].created
    assert sum(record.id == resumed.id for record in current) == 1
    history.remove(resumed.id)
    assert len(history.load()) == 19 and archive.is_file()


def test_recent_workspace_does_not_reclaim_replaced_fits(tmp_path):
    workspace = Workspace(tmp_path)
    (entry,), _ = workspace.add([tmp_path / "first.tar.bz2"], on_off=False, bbcs=(3, 2))
    output = tmp_path / "shared.fits"
    output.write_bytes(b"old product")
    entry.fits_path = output
    workspace.record_product(entry, output)
    history = WorkspaceHistory(tmp_path / "workspaces.json")
    record = history.save(WorkspaceRecord.new(), workspace_settings(workspace, False, None))
    output.unlink()
    missing, _, _ = record.restore(tmp_path)
    history.save(record, workspace_settings(missing, False, None))
    replacement = tmp_path / "new.fits"
    replacement.write_bytes(b"replacement")
    replacement.replace(output)

    restored, _, _ = history.load()[0].restore(tmp_path)
    previous, = restored.entries.values()
    assert previous.status is Lifecycle.NOT_STARTED
    assert restored.product_owner(output) is None
    assert not restored.fits_products(previous)


def test_malformed_and_partially_invalid_history(tmp_path):
    history = WorkspaceHistory(tmp_path / "workspaces.json")
    history.path.write_text("{", encoding="utf-8")
    assert history.load() == []
    history.path.write_text('{"version": 2, "workspaces": []}', encoding="utf-8")
    assert history.load() == []
    valid = WorkspaceRecord.new()
    archive = str(tmp_path / "missing.tar.bz2")
    valid.settings = {
        "output_directory": "relative",
        "automation": {"policy": {"scan_order": "bad"}},
        "observations": [
            None, {"archive": 9}, {"archive": archive, "bbcs": [0, 2], "on_off": 1},
            {"archive": archive}, {"archive": "relative.tar.bz2"},
        ],
    }
    history.path.write_text(json.dumps({
        "version": 1, "workspaces": [None, {"id": 7}, valid.json_record(), valid.json_record()],
    }), encoding="utf-8")
    record, = history.load()
    workspace, mode, automation = record.restore(tmp_path)
    entry, = workspace.entries.values()
    assert entry.archive == Path(archive) and entry.bbcs == (3, 2)
    assert workspace.output_directory == tmp_path and not mode and automation is None


def test_invalid_numbers_in_old_rows_do_not_prevent_saving(tmp_path):
    history = WorkspaceHistory(tmp_path / "workspaces.json")
    record = WorkspaceRecord.new()
    record.settings = {"observations": [], "unknown": [float("nan"), float("inf")]}
    history.path.write_text(json.dumps({
        "version": 1, "workspaces": [record.json_record()],
    }).replace("Infinity", "1e1000"), encoding="utf-8")
    history.save(WorkspaceRecord.new(), workspace_settings(Workspace(tmp_path), False, None))
    assert len(history.load()) == 2
