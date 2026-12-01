from pathlib import Path
from types import SimpleNamespace

import pytest

from simpleSingleDishDataReductor.data.exports import publish
from simpleSingleDishDataReductor.data.workspace import Lifecycle, Stage, Workspace


def test_registration_load_failure_retry_and_independent_configuration(tmp_path):
    workspace = Workspace(tmp_path)
    archive = tmp_path / "source.tar.bz2"
    alias = tmp_path / "alias.tar.bz2"
    alias.symlink_to(archive)
    added, duplicates = workspace.add(
        [archive, alias, tmp_path / "second.tar.bz2"], on_off=False, calibrate=False, bbcs=(3, 2),
    )
    first, second = added
    assert duplicates == [alias]
    assert first.id != second.id
    assert first.archive == archive.resolve()
    assert first.filename == archive.name
    assert all(entry.session is None and entry.status is Lifecycle.NOT_STARTED for entry in added)
    assert first.source == second.source == ""
    calls = []

    def loader(path, on_off, calibrate, bbcs):
        calls.append((path, on_off, calibrate, bbcs))
        if len(calls) == 1:
            raise OSError("Unusable archive")
        return SimpleNamespace(
            obs=SimpleNamespace(scans=[SimpleNamespace(sourcename="Same astronomical source")]),
            selection=SimpleNamespace(bbcs=bbcs, polarization="RHC"),
        )

    with pytest.raises(OSError, match="Unusable"):
        first.initialize(loader)
    assert first.load_error == "Unusable archive"
    assert first.status is Lifecycle.NOT_STARTED
    assert first.initialize(loader, on_off=True, calibrate=True)
    assert not first.initialize(loader)
    assert second.initialize(loader)
    assert len(calls) == 3
    assert calls[1][1:] == (True, True, (3, 2))
    assert calls[2][1:] == (False, False, (3, 2))
    assert first.source == second.source
    assert first.session is not second.session
    assert first.status is Lifecycle.IN_PROGRESS
    assert first.stage_label == "RHC · Scan selection"
    first.session.selection.bbcs = (1, 4)
    assert second.bbcs == (3, 2)

    original = first.session

    def broken(*args):
        raise ValueError("Invalid mode")

    with pytest.raises(ValueError, match="Invalid mode"):
        first.initialize(broken, on_off=False, reload=True)
    assert first.session is original
    assert first.on_off
    workspace.remove(first)
    assert list(workspace.entries.values()) == [second]


def test_fits_completion_requires_publication_and_keeps_named_product(tmp_path):
    workspace = Workspace(tmp_path)
    [entry], _ = workspace.add([tmp_path / "data.tar.bz2"], on_off=False, calibrate=False, bbcs=(3, 2))
    destination = tmp_path / "chosen.fits"
    calls = []

    def finalize(pol, *, export, destination, overwrite):
        calls.append((pol, export, destination, overwrite))
        return publish(destination, lambda path: path.write_bytes(b"completed FITS"), overwrite=overwrite)

    entry.initialize(lambda *args: SimpleNamespace(clearStack=finalize, revision_polarization=None, revised_polarizations=set()))
    entry.stage = Stage.SUMMARY
    destination.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        entry.publish_fits(destination, overwrite=False)
    assert entry.status is Lifecycle.IN_PROGRESS
    assert entry.stage is Stage.SUMMARY
    assert entry.export_error
    assert entry.fits_path is None
    assert destination.read_bytes() == b"existing"
    assert entry.publish_fits(destination, overwrite=True) == destination
    workspace.record_product(entry, destination)
    assert entry.status is Lifecycle.COMPLETED
    assert entry.stage is Stage.FINAL
    assert entry.export_error is None
    assert calls == [("RHC", True, destination, False), ("RHC", True, destination, True)]
    assert destination.read_bytes() == b"completed FITS"
    workspace.remove(entry)
    assert workspace.product_owner(Path(destination)) == entry.id
    assert destination.exists()
