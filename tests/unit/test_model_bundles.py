from dataclasses import replace
from hashlib import sha256
from importlib.resources import files
import json
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from simpleSingleDishDataReductor.data.automation import translate_probabilities
from simpleSingleDishDataReductor.headless import main
from simpleSingleDishDataReductor.ml import bundles
from simpleSingleDishDataReductor.ml.bundles import BundleError, BundleManager
from simpleSingleDishDataReductor.ml.segmentation import preprocess


@pytest.fixture
def candidate(tmp_path):
    resource = files("simpleSingleDishDataReductor.ml").joinpath("factory")
    directory = tmp_path / "candidate"
    directory.mkdir()
    for entry in resource.iterdir():
        (directory / entry.name).write_bytes(entry.read_bytes())
    change_manifest(directory, lambda manifest: manifest.update(model_version="2.0.0"))
    return directory


def change_manifest(directory, edit):
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    edit(manifest)
    path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("stage,classes", [("scan", 4), ("final", 3)])
@pytest.mark.parametrize("length", [2048, 4096])
def test_factory_models_and_batching(tmp_path, stage, classes, length):
    manager = BundleManager(tmp_path)
    bundle = manager.load()
    model = getattr(bundle, stage)
    assert bundle is manager.load()
    assert model.identity.bundle_version == bundle.identity.version == "0.1.0"
    assert model.session.get_providers() == ["CPUExecutionProvider"]
    spectra = np.vstack([np.zeros(length), np.random.default_rng(42).normal(size=(2, length))])
    calls = []
    actual = model.predict(spectra, batch_size=2, checkpoint=lambda: calls.append(True))
    assert len(calls) == 2
    assert actual.shape == (3, length, classes)
    assert model.class_ids == (0, 2, 1, 3)[:classes]
    labels = translate_probabilities(actual, spectra.shape, model.class_ids)
    np.testing.assert_allclose(actual, model.predict(spectra, batch_size=1), rtol=2e-5, atol=1e-6)
    np.testing.assert_array_equal(labels, np.take(model.class_ids, model.logits(preprocess(spectra)).argmax(axis=1)))
    # Force each semantic class to win independently of model predictions.
    raw = np.eye(classes)[None, ...]
    np.testing.assert_array_equal(translate_probabilities(raw, (1, classes)), [model.class_ids])
    assert model.identity.sha256 == sha256(files("simpleSingleDishDataReductor.ml").joinpath(
        "factory", model.identity.filename).read_bytes()).hexdigest()


def test_preprocess_float64_quartiles_floor_and_clipping():
    length = 2048
    even = np.tile([0., 1., 2., 7.], length // 4)
    floor = np.linspace(0., 1.5e-8, length)
    floor[-2:] = [80., -100.]
    narrow = np.linspace(0., 6e-8, length)
    high_offset = 100_000_000 + np.arange(length) * .001
    raw = np.stack((even, floor, narrow, high_offset, np.full(length, 7.)))
    before = raw.copy()
    actual = preprocess(raw)
    assert actual.dtype == np.float32 and actual.flags.c_contiguous
    np.testing.assert_array_equal(actual[0, 0, :4], ((np.array([0., 1., 2., 7.]) - 1.5) / 2.5).astype(np.float32))
    np.testing.assert_array_equal(actual[1, 0, -2:], [64., -64.])
    assert abs(actual[1, 0, 0]) < 1e-8
    np.testing.assert_array_equal(actual[2:, 0, 0], [-1., -1., 0.])
    np.testing.assert_array_equal(preprocess(even), actual[:1])
    np.testing.assert_array_equal(preprocess(raw[:, None, :]), actual)
    np.testing.assert_array_equal(raw, before)


@pytest.mark.parametrize("spectra,message", [
    (np.zeros(13), "length 13"),
    (np.zeros((0, 2048)), "nonempty"),
    (np.zeros((1, 2, 2048)), "one series"),
    (np.full(2048, 1e80), "float32 range"),
    (np.full(2048, np.nan), "finite"),
    (np.full(2048, np.inf), "finite"),
    (np.full(2048, 1 + 1j), "real numbers"),
    (np.full(2048, "1"), "real numbers"),
])
def test_invalid_preprocessing_inputs(spectra, message):
    with pytest.raises(ValueError, match=message):
        preprocess(spectra)


def test_missing_runtime_has_actionable_error(tmp_path, monkeypatch):
    bundles._load_sessions.cache_clear()
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    with pytest.raises(BundleError, match="Reinstall SSDDR"):
        BundleManager(tmp_path).load()


@pytest.mark.parametrize("damage,error", [
    ("missing", "missing final_scan_annotator.onnx"),
    ("checksum", "SHA-256 checksum mismatch"),
    ("graph", "Could not initialize or smoke-test"),
    ("schema", "manifest schema"),
    ("compatibility", "inference_compatibility_version"),
    ("class", "class mapping"),
    ("tensor", "tensor contract"),
    ("swapped", "dynamic float32 tensors"),
    ("length", "supported lengths"),
    ("preprocessing", "preprocessing for the final model"),
])
def test_failed_replacement_preserves_active(tmp_path, candidate, damage, error):
    manager = BundleManager(tmp_path / "data")
    active = manager.install(candidate)
    state = manager.state.read_bytes()
    path = candidate / "final_scan_annotator.onnx"
    if damage == "missing":
        path.unlink()
    elif damage in ("checksum", "graph", "swapped"):
        payload = ((candidate / "scan_annotator.onnx").read_bytes() if damage == "swapped" else b"corrupted")
        path.write_bytes(payload)
        if damage != "checksum":
            change_manifest(candidate, lambda m: m["models"]["final"].update(sha256=sha256(payload).hexdigest()))
    else:
        def edit(manifest):
            final = manifest["models"]["final"]
            if damage == "schema":
                manifest["schema_version"] = 2
            elif damage == "compatibility":
                manifest["inference_compatibility_version"] = 2
            elif damage == "class":
                final["class_index"]["1"] = "unknown"
            elif damage == "tensor":
                final["input"]["name"] = "other"
            elif damage == "length":
                final["supported_lengths"] = [2050]
            else:
                final["preprocessing"]["version"] = 2

        change_manifest(candidate, edit)
    with pytest.raises(BundleError, match=error):
        manager.install(candidate)
    assert manager.state.read_bytes() == state
    assert BundleManager(manager.directory).load().identity == active


def test_directory_zip_rollback_and_factory(tmp_path, candidate, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(bundles.platformdirs, "user_data_dir", lambda _: tmp_path / "data")
    manager = BundleManager()
    factory = manager.load()
    (candidate / "inference.py").write_text("raise AssertionError('Do not execute bundle scripts')\n", encoding="utf-8")
    assert main(["models", "install", str(candidate)]) == 0
    installed = manager.load()
    assert installed.identity.version == "2.0.0"
    assert manager.status().previous == factory.identity
    change_manifest(candidate, lambda manifest: manifest.update(model_version="3.0"))
    archive = tmp_path / "model.zip"
    with ZipFile(archive, "w") as zipped:
        for path in candidate.iterdir():
            zipped.write(path, path.name)
        zipped.writestr("../outside", b"ignored")
    assert main(["models", "install", str(archive)]) == 0
    assert manager.load().identity.version == "3.0"
    assert not (tmp_path / "outside").exists()
    assert main(["models", "rollback"]) == 0
    assert manager.load().identity == installed.identity
    assert main(["models", "restore-factory"]) == 0
    assert manager.load().identity == factory.identity
    assert manager.status().previous == installed.identity
    assert main(["models", "status"]) == 0
    assert "Factory model bundle" in capsys.readouterr().out
    assert main(["models", "rollback"]) == 0
    assert manager.load().identity == installed.identity


def test_original_export_manifest_and_corrupt_factory(tmp_path, candidate, monkeypatch):
    def original_export(manifest):
        manifest.pop("inference_compatibility_version")
        for model in manifest["models"].values():
            model["preprocessing"].pop("version")

    change_manifest(candidate, original_export)
    manager = BundleManager(tmp_path / "data")
    assert manager.install(candidate).inference_compatibility_version == 1
    root = tmp_path / "resources"
    factory = root / "factory"
    factory.mkdir(parents=True)
    (factory / "manifest.json").write_bytes((candidate / "manifest.json").read_bytes())
    monkeypatch.setattr(bundles, "files", lambda _: root)
    manager = BundleManager(tmp_path / "fresh")
    with pytest.raises(BundleError, match="missing scan_annotator.onnx"):
        manager.load()
    (factory / "scan_annotator.onnx").write_bytes(b"corrupted")
    (factory / "final_scan_annotator.onnx").write_bytes((candidate / "final_scan_annotator.onnx").read_bytes())
    with pytest.raises(BundleError, match="SHA-256 checksum mismatch"):
        manager.load()


def test_compatible_four_class_final_model(tmp_path, candidate):
    payload = (candidate / "scan_annotator.onnx").read_bytes()
    (candidate / "final_scan_annotator.onnx").write_bytes(payload)

    def four_classes(manifest):
        final = manifest["models"]["final"]
        final["sha256"] = sha256(payload).hexdigest()
        final["class_index"]["3"] = "edge"
        final["output"]["shape"][1] = 4

    change_manifest(candidate, four_classes)
    manager = BundleManager(tmp_path / "data")
    manager.install(candidate)
    model = manager.load().final
    assert model.class_ids == (0, 2, 1, 3)
    assert model.predict(np.zeros((1, 2048))).shape == (1, 2048, 4)


@pytest.mark.parametrize("output", [
    np.zeros((1, 4, 2048), dtype=np.float32),
    np.zeros((1, 3, 2048), dtype=np.float64),
    np.full((1, 3, 2048), np.nan, dtype=np.float32),
])
def test_prediction_rejects_malformed_runtime_output(tmp_path, output):
    model = BundleManager(tmp_path).load().final
    invalid = replace(model, session=SimpleNamespace(run=lambda *_: [output]))
    with pytest.raises(ValueError, match="finite float32 logits"):
        invalid.predict(np.zeros((1, 2048)))


def test_factory_restore_recovers_an_unreadable_override(tmp_path, candidate):
    manager = BundleManager(tmp_path / "data")
    manager.install(candidate)
    manager.state.write_bytes(b"corrupt deployment")
    with pytest.raises(BundleError, match="Restore factory models"):
        manager.load()
    restored = manager.restore_factory()
    assert restored == manager.load().identity
    assert manager.status().factory


def test_failed_atomic_publication_preserves_both_slots(tmp_path, candidate, monkeypatch):
    manager = BundleManager(tmp_path / "data")
    manager.install(candidate)
    active = manager.status()
    change_manifest(candidate, lambda manifest: manifest.update(model_version="3.0"))

    def failed_replace(*_):
        raise PermissionError("could not publish staged bundle")

    monkeypatch.setattr(bundles.os, "replace", failed_replace)
    with pytest.raises(PermissionError, match="could not publish"):
        manager.install(candidate)
    assert manager.status() == active
    assert list(manager.directory.glob("*.zip")) == [manager.state]


def test_rollback_retains_factory_snapshot_across_an_application_update(tmp_path, candidate, monkeypatch):
    manager = BundleManager(tmp_path / "data")
    original = manager.load()
    manager.install(candidate)
    root = tmp_path / "updated"
    new_factory = root / "factory"
    new_factory.mkdir(parents=True)
    for path in candidate.iterdir():
        (new_factory / path.name).write_bytes(path.read_bytes())
    change_manifest(new_factory, lambda manifest: manifest.update(model_version="4.0"))
    monkeypatch.setattr(bundles, "files", lambda _: root)

    assert manager.rollback() == original.identity
    assert manager.load().identity == original.identity
    assert manager.restore_factory().version == "4.0"
