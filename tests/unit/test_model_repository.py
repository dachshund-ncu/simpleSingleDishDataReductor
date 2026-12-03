from copy import deepcopy
from dataclasses import replace
from io import BytesIO
import json
from stat import S_IFLNK
from zipfile import ZipFile, ZipInfo

import numpy as np
import pytest
import requests

from simpleSingleDishDataReductor.ml import bundles
from simpleSingleDishDataReductor.ml.bundles import BundleError, BundleManager
from simpleSingleDishDataReductor.ml.repository import (
    TIMEOUT,
    ModelRepository,
    RepositoryError,
    latest_compatible_release,
    parse_catalog,
    version_order,
)


CATALOG = "https://models.example/catalog"


def test_parse_catalog_and_filter_stable_compatible_releases(publish_model):
    published = publish_model()

    def entry(version, compatibility=1):
        item = deepcopy(published.metadata)
        item.update(model_bundle_version=version, inference_compatibility_version=compatibility)
        return item

    different_layout = entry("1.0.0")
    different_layout["models"]["scan"]["file"] = "models/scan_annotator.onnx"
    document = {
        "schema_version": 1,
        "latest_stable_version": "2.0.0",
        "releases": [entry("2.0.0", 2), different_layout, entry("0.12.0-rc.2"), entry("0.12.0-dev.1"),
                     published.metadata, entry("0.9.0")],
    }
    releases = parse_catalog(json.dumps(document))
    release = latest_compatible_release(releases)
    assert release == releases[4]
    assert release.version == "0.11.0"
    assert release.description == published.metadata["description"]
    assert release.created_at.isoformat() == "2026-12-03T21:24:35.018124+00:00"
    assert release.published_at.isoformat() == "2026-12-03T21:26:19.697333+00:00"
    assert release.is_newer_than("0.9.0")
    assert release.is_newer_than("0.9")
    assert not release.is_newer_than("0.11.0+build.8")
    assert not release.is_newer_than("1.0.0")
    assert latest_compatible_release(releases[:4]) is None
    assert parse_catalog(b'{"schema_version":1,"latest_stable_version":null,"releases":[]}') == ()


def test_semantic_ordering():
    versions = ["0.9.0", "0.11.0-dev", "0.11.0-rc.2", "0.11.0-rc.10", "0.11.0", "1.0.0"]
    assert sorted(reversed(versions), key=version_order) == versions
    assert version_order("1.0.0+ci.2") == version_order("1.0.0+ci.1")
    for invalid in ("v1.0.0", "1.1", "1.0.01", "1.0.0-01", "1.0.0+"):
        with pytest.raises(RepositoryError, match="semantic"):
            version_order(invalid)


@pytest.mark.parametrize(("damage", "error"), [
    (lambda doc: doc.update(schema_version=True), "catalog schema"),
    (lambda doc: doc.update(schema_version=2), "catalog schema"),
    (lambda doc: doc.update(releases={}), "must be a list"),
    (lambda doc: doc.update(latest_stable_version=None), "latest_stable_version"),
    (lambda doc: doc["releases"].append(doc["releases"][0]), "duplicate"),
    (lambda doc: doc["releases"][0].update(schema_version=2), "release metadata schema"),
    (lambda doc: doc["releases"][0].update(published_at_utc="2026-12-03"), "UTC timestamp"),
    (lambda doc: doc["releases"][0].update(inference_compatibility_version=True), "positive integer"),
    (lambda doc: doc["releases"][0]["archive"].update(sha256="invalid"), "SHA-256"),
    (lambda doc: doc["releases"][0]["archive"].update(url="https://user@models.example/zip"), "HTTPS"),
    (lambda doc: doc["releases"][0]["archive"].update(filename="../bundle.zip"), "ZIP basename"),
    (lambda doc: doc["releases"][0]["models"].pop("final"), "scan and final"),
])
def test_bad_catalog(publish_model, damage, error):
    document = publish_model().catalog
    damage(document)
    with pytest.raises(RepositoryError, match=error):
        parse_catalog(json.dumps(document))


def test_catalog_http_retrieval(publish_model, model_http):
    model_http.responses.update({CATALOG: model_http.response(b"", 302, {"Location": "/current"}),
                                 "https://models.example/current": json.dumps(publish_model().catalog).encode()})
    repository = ModelRepository(url=CATALOG, get=model_http.get)
    assert latest_compatible_release(repository.fetch()).version == "0.11.0"
    assert model_http.calls == [(url, {"timeout": TIMEOUT, "stream": True, "allow_redirects": False})
                                for url in (CATALOG, "https://models.example/current")]
    model_http.responses[CATALOG] = model_http.response(b"", 302, {"Location": "http://models.example/current"})
    with pytest.raises(RepositoryError, match="HTTPS"):
        repository.fetch()


@pytest.mark.parametrize(("failure", "message"), [
    (requests.Timeout(), "timed out"),
    (requests.ConnectionError("offline"), "Check your connection"),
    (b"<html>not a catalog</html>", "Invalid release catalog JSON"),
])
def test_catalog_failure(model_http, failure, message):
    model_http.responses[CATALOG] = failure
    with pytest.raises(RepositoryError, match=message):
        ModelRepository(url=CATALOG, get=model_http.get).fetch()


@pytest.fixture
def remote_install(tmp_path, model_http, publish_model):
    manager = BundleManager(tmp_path / "models")

    def install(published=None, *, alter_release=lambda release: release, progress=None):
        published = publish_model() if published is None else published
        (release,) = parse_catalog(json.dumps(published.catalog))
        release = alter_release(release)
        model_http.responses[release.archive_url] = published.archive
        return ModelRepository(get=model_http.get).install(release, manager, progress=progress)

    return manager, install


def test_install_release_version_rollback_restore_and_snapshot(remote_install, publish_model):
    manager, install = remote_install
    factory = manager.load()
    spectrum = np.linspace(-1, 1, 2048)[None, :]
    scores = factory.scan.predict(spectrum)
    published = publish_model()
    updates = []
    installed = install(published, progress=lambda *stage: updates.append(stage))
    assert updates[0] == ("Downloading version 0.11.0…", 0, len(published.archive))
    assert ("Downloading version 0.11.0…", len(published.archive), len(published.archive)) in updates
    assert [message for message, _, total in updates if not total] == [
        "Verifying archive SHA-256…", "Checking ZIP safety…",
        "Validating manifest, preprocessing and model checksums…",
        "Initializing and testing both ONNX models…", "Activating the validated model pair…",
    ]
    assert installed.version == "0.11.0"
    assert installed.manifest_sha256 == published.manifest_sha256
    assert manager.status().source == "remote"
    assert manager.load().scan.identity.bundle_version == "0.11.0"
    assert manager.load().final.identity.bundle_version == "0.11.0"
    assert factory.scan.identity.bundle_version == "0.1.0"
    np.testing.assert_array_equal(factory.scan.predict(spectrum), scores)
    with ZipFile(manager.state) as state:
        assert "active/inference.py" not in state.namelist()
    assert manager.rollback() == factory.identity
    assert manager.status().source == "factory"
    assert manager.rollback() == installed
    assert manager.status().source == "remote"
    assert manager.restore_factory() == factory.identity
    assert manager.status().previous == installed
    assert manager.status().source == "factory"


@pytest.mark.parametrize(("change", "error"), [
    (lambda release: replace(release, archive_sha256="0" * 64), "SHA-256 mismatch"),
    (lambda release: replace(release, archive_size=release.archive_size - 1), "size exceeds"),
    (lambda release: replace(release, archive_size=release.archive_size + 1), "size mismatch"),
    (lambda release: replace(release, models=((release.models[0][0], "0" * 64), release.models[1])),
     "checksums in the ZIP differ"),
])
def test_failed_download_or_manifest_mismatch_preserves_both_slots(remote_install, publish_model, model_http, change,
                                                                  error):
    manager, install = remote_install
    install()
    original_state = manager.state.read_bytes()
    with pytest.raises((BundleError, RepositoryError), match=error):
        install(publish_model("0.12.0"), alter_release=change)
    assert manager.state.read_bytes() == original_state
    assert len(model_http.calls) == 2


@pytest.mark.parametrize("filename", ["../outside", "/absolute", "C:/file", "nested\\file", "Manifest.JSON"])
def test_remote_rejects_unsafe_zip_entry(remote_install, publish_model, filename):
    manager, install = remote_install
    with pytest.raises(BundleError, match="Unsafe ZIP entry path|Duplicate ZIP entry"):
        install(publish_model(entries=[(filename, b"ignored")]))
    assert manager.status().factory


def test_remote_rejects_zip_links_and_excessive_expansion(remote_install, publish_model, monkeypatch):
    manager, install = remote_install
    symlink = ZipInfo("reports/link")
    symlink.create_system = 3
    symlink.external_attr = (S_IFLNK | 0o777) << 16
    with pytest.raises(BundleError, match="unsafe ZIP entry"):
        install(publish_model(entries=[(symlink, b"../manifest.json")]))
    published = publish_model(entries=[("reports/oversize", b"x" * 200_000)])
    with ZipFile(BytesIO(published.archive)) as archive:
        monkeypatch.setattr(bundles, "_MAX_ZIP_CONTENTS", sum(entry.file_size for entry in archive.infolist()) - 1)
    with pytest.raises(BundleError, match="uncompressed size limit"):
        install(published)
    assert manager.status().factory


def test_rejected_inference_and_preprocessing_preserve_rollback_and_clean_staging(
        remote_install, publish_model, tmp_path, monkeypatch):
    from simpleSingleDishDataReductor.ml import repository

    manager, install = remote_install
    directory = tmp_path / "downloads"
    directory.mkdir()
    with monkeypatch.context() as scoped:
        temporary = repository.TemporaryDirectory
        scoped.setattr(repository, "TemporaryDirectory", lambda **kwargs: temporary(dir=directory, **kwargs))
        active = install()
        state = manager.status()
        with pytest.raises(BundleError, match="initialize or smoke-test"):
            install(publish_model("0.12.0", models={"final_scan_annotator.onnx": b"broken ONNX"}))
        assert not list(directory.iterdir())

        def edit(manifest):
            manifest["models"]["final"]["preprocessing"]["center"] = "unsupported"

        with pytest.raises(BundleError, match="Unsupported preprocessing"):
            install(publish_model("0.12.0", edit=edit))
        assert not list(directory.iterdir())
    assert manager.status() == state
    assert manager.load().identity == active


def test_concurrent_activation_rejects_stale_remote_download(remote_install, publish_model, model_http):
    manager, install = remote_install
    shipped = publish_model()
    install(shipped)
    candidate = publish_model("0.12.0")
    (release,) = parse_catalog(json.dumps(candidate.catalog))

    def download():
        manager.restore_factory()
        return model_http.response(candidate.archive)

    model_http.responses[release.archive_url] = download
    with pytest.raises(BundleError, match="changed during the download"):
        ModelRepository(get=model_http.get).install(release, manager)
    assert manager.status().factory
    assert manager.status().previous.version == "0.11.0"
