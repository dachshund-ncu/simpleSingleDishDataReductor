"""SSDDR adapters must preserve the complete SALSA resolution."""

import pytest
from ncu_salsa_rt4.observing_mode import ModeDetection, ModeRequest, ModeSuggestion, resolve_observing_mode

from simpleSingleDishDataReductor.data.mode import MODES, resolve
from simpleSingleDishDataReductor.data.workspace_history import WorkspaceRecord


@pytest.mark.parametrize("request_mode", ModeRequest)
@pytest.mark.parametrize("suggestion", ModeSuggestion)
def test_mode_adapter(request_mode, suggestion):
    detection = ModeDetection(suggestion, "original evidence", 2, (), False)
    assert resolve(MODES[request_mode.value.replace("_", "-")], detection) == resolve_observing_mode(
        request_mode, detection,
    )


def test_legacy_history_does_not_infer_manual_fs(tmp_path):
    record = WorkspaceRecord.new()
    record.settings.update(on_off=False, observations=[
        dict(archive=str(tmp_path / "default.tar.bz2"), on_off=False),
        dict(archive=str(tmp_path / "manual.tar.bz2"), on_off=True),
        dict(archive=str(tmp_path / "saved.tar.bz2"), on_off=False, fits_path=str(tmp_path / "old.fits")),
    ])
    workspace, default, _ = record.restore(tmp_path)
    assert default is None
    assert [entry.on_off for entry in workspace.entries.values()] == [None, True, False]
    assert all(entry.mode_info is None for entry in workspace.entries.values())
