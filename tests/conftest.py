from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
import socket
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
import requests
from astropy.utils import data, iers


@pytest.fixture(autouse=True)
def user_directories(tmp_path, monkeypatch):
    for kind in ("CONFIG", "DATA", "CACHE"):
        monkeypatch.setenv(f"XDG_{kind}_HOME", str(tmp_path / kind.lower()))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail on network access, including calls outside Astropy."""
    def blocked(*args, **kwargs):
        pytest.fail("Tests must use local data. Network access was attempted.")

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    with data.conf.set_temp("allow_internet", False), iers.conf.set_temp("auto_download", False):
        yield


@pytest.fixture
def publish_model():
    """Build the training catalog's wire format with the SSDDR factory graphs."""
    factory = files("simpleSingleDishDataReductor.ml").joinpath("factory")

    def publish(version="0.11.0", *, edit=None, models=None, entries=()):
        manifest = json.loads(factory.joinpath("manifest.json").read_bytes())
        # Published schema 1 exports can use the original manifest version and preprocessing fields.
        manifest.pop("inference_compatibility_version")
        for model in manifest["models"].values():
            model["preprocessing"].pop("version")
        payloads = {model["file"]: factory.joinpath(model["file"]).read_bytes()
                    for model in manifest["models"].values()}
        payloads.update(models or {})
        for model in manifest["models"].values():
            model["sha256"] = sha256(payloads[model["file"]]).hexdigest()
        if edit is not None:
            edit(manifest)
        manifest_bytes = json.dumps(manifest).encode()
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", manifest_bytes)
            archive.writestr("inference.py", b"raise AssertionError('Do not execute archive scripts')")
            archive.writestr("reports/scan/metrics.json", b"{}")
            for name, payload in (*payloads.items(), *entries):
                archive.writestr(name, payload)
        archive = buffer.getvalue()
        metadata = {
            "schema_version": 1,
            "model_bundle_version": version,
            "inference_compatibility_version": 1,
            "created_at_utc": "2026-12-03T21:24:35.018124Z",
            "published_at_utc": "2026-12-03T21:26:19.697333Z",
            "training_git_revision": "1c0c8ba2710a712d9649d2049876548567cd66b6",
            "description": "Updated scan and final models.",
            "models": {stage: {key: model[key] for key in ("file", "sha256")}
                       for stage, model in manifest["models"].items()},
            "archive": {
                "filename": f"spectral_models_{version}.zip",
                "size_bytes": len(archive),
                "sha256": sha256(archive).hexdigest(),
                "url": "https://models.example/bundle",
            },
        }
        catalog = {"schema_version": 1, "latest_stable_version": version, "releases": [metadata]}
        return SimpleNamespace(metadata=metadata, catalog=catalog, archive=archive,
                               manifest_sha256=sha256(manifest_bytes).hexdigest())

    return publish


@pytest.fixture
def model_http():
    class Response:
        def __init__(self, content, status=200, headers=None):
            self.content = content
            self.status_code = status
            self.headers = headers or {}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(str(self.status_code))

        def iter_content(self, chunk_size):
            for offset in range(0, len(self.content), chunk_size):
                yield self.content[offset:offset + chunk_size]

    responses, calls = {}, []

    def get(url, **options):
        calls.append((url, options))
        value = responses[url]
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value()
        return Response(value) if isinstance(value, bytes) else value

    return SimpleNamespace(get=get, calls=calls, responses=responses, response=Response)
