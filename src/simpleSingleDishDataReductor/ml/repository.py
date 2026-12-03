"""Discover and download published model bundles using the training catalog."""

from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urljoin, urlsplit

import requests

from .bundles import INFERENCE_COMPATIBILITY_VERSION, MAX_ARCHIVE_BYTES, MODEL_FILES, RemoteBundle


TIMEOUT = (3, 5)
MAX_CATALOG_BYTES = 1024 * 1024
_NUMBER = r"(?:0|[1-9][0-9]*)"
_PRERELEASE = rf"(?:{_NUMBER}|[0-9]*[A-Za-z-][A-Za-z0-9-]*)"
_SEMVER = re.compile(
    rf"{_NUMBER}\.{_NUMBER}\.{_NUMBER}"
    rf"(?:-{_PRERELEASE}(?:\.{_PRERELEASE})*)?"
    r"(?:\+[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)?"
)
_UTC_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                            r"(?:\.[0-9]+)?(?:Z|\+00:00)")


class RepositoryError(ValueError):
    """The repository, release metadata or archive could not be used."""


def version_order(version):
    """Return a sortable SemVer key. Build metadata has no effect on precedence."""
    if not isinstance(version, str) or not _SEMVER.fullmatch(version):
        raise RepositoryError("Expected a semantic model bundle version.")
    core, _, prerelease = version.partition("+")[0].partition("-")
    numbers = tuple((len(part), part) for part in core.split("."))
    identifiers = tuple((0, len(part), part) if part.isdigit() else (1, 0, part)
                        for part in prerelease.split(".")) if prerelease else ()
    return numbers, not prerelease, identifiers


@dataclass(frozen=True)
class Release:
    version: str
    inference_compatibility: int
    models: tuple[tuple[str, str], ...]
    archive_url: str
    archive_size: int
    archive_sha256: str
    created_at: datetime
    published_at: datetime
    description: str

    @property
    def compatible(self):
        return (self.inference_compatibility == INFERENCE_COMPATIBILITY_VERSION
                and tuple(name for name, _ in self.models) == tuple(MODEL_FILES.values())
                and self.archive_size <= MAX_ARCHIVE_BYTES)

    @property
    def stable(self):
        return version_order(self.version)[1]

    def is_newer_than(self, active_version):
        # Older locally installed manifests may omit the semantic version's patch number.
        if re.fullmatch(rf"{_NUMBER}\.{_NUMBER}", active_version):
            active_version += ".0"
        return version_order(self.version) > version_order(active_version)


def _https_url(value):
    if isinstance(value, str) and not re.search(r"[\s\\\x00-\x1f\x7f]", value):
        try:
            parts = urlsplit(value)
            if parts.scheme == "https" and parts.hostname and parts.port != 0 and parts.username is None:
                return value
        except ValueError:
            pass
    raise RepositoryError("Expected an absolute HTTPS URL without embedded credentials.")


def _timestamp(value, field):
    if isinstance(value, str) and _UTC_TIMESTAMP.fullmatch(value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    raise RepositoryError(f"{field} must be a UTC timestamp.")


def _checksum(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", value):
        raise RepositoryError(f"{field} must be a SHA-256 checksum.")
    return value.lower()


def _parse_release(entry):
    if not isinstance(entry, dict) or type(entry.get("schema_version")) is not int or entry["schema_version"] != 1:
        raise RepositoryError("Unsupported release metadata schema. Expected schema_version 1.")
    version = entry.get("model_bundle_version")
    version_order(version)
    compatibility = entry.get("inference_compatibility_version")
    if type(compatibility) is not int or compatibility < 1:
        raise RepositoryError("inference_compatibility_version must be a positive integer.")
    created = _timestamp(entry.get("created_at_utc"), "created_at_utc")
    published = _timestamp(entry.get("published_at_utc"), "published_at_utc")
    revision = entry.get("training_git_revision")
    if ("training_git_revision" not in entry or
            revision is not None and (not isinstance(revision, str)
                                      or not re.fullmatch(r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", revision))):
        raise RepositoryError("training_git_revision must be a full Git commit hash or null.")
    description = entry.get("description", "")
    if not isinstance(description, str):
        raise RepositoryError("Release description must be text.")

    archive = entry.get("archive")
    filename = archive.get("filename") if isinstance(archive, dict) else None
    if not isinstance(filename, str) or not re.fullmatch(r"[^/\\:\x00-\x1f\x7f]+\.zip", filename):
        raise RepositoryError("Expected a ZIP basename in archive.filename.")
    size = archive.get("size_bytes")
    if type(size) is not int or size < 1:
        raise RepositoryError("archive.size_bytes must be a positive integer.")
    checksum = _checksum(archive.get("sha256"), "archive.sha256")
    url = _https_url(archive.get("url"))

    models = entry.get("models")
    if not isinstance(models, dict) or models.keys() != MODEL_FILES.keys():
        raise RepositoryError("Release metadata must identify both the scan and final models.")
    identities = []
    for stage in MODEL_FILES:
        model = models[stage]
        name = model.get("file") if isinstance(model, dict) else None
        if (not isinstance(name, str) or not re.fullmatch(r"[^\\:\x00-\x1f\x7f]+\.onnx", name)
                or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
                or PurePosixPath(name).as_posix() != name):
            raise RepositoryError(f"Invalid ONNX filename for the {stage} model.")
        identities.append((name, _checksum(model.get("sha256"), f"models.{stage}.sha256")))
    return Release(version, compatibility, tuple(identities), url, size, checksum, created, published, description)


def parse_catalog(payload):
    try:
        document = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise RepositoryError(f"Invalid release catalog JSON. {exc}") from exc
    if (not isinstance(document, dict) or type(document.get("schema_version")) is not int
            or document["schema_version"] != 1):
        raise RepositoryError("Unsupported release catalog schema. Expected schema_version 1.")
    if not isinstance(document.get("releases"), list):
        raise RepositoryError("Catalog releases must be a list.")
    releases = tuple(_parse_release(entry) for entry in document["releases"])
    versions = [release.version for release in releases]
    if len(versions) != len(set(versions)):
        raise RepositoryError("Catalog contains duplicate model bundle versions.")
    if versions != sorted(versions, key=lambda version: (version_order(version), version), reverse=True):
        raise RepositoryError("Catalog releases must be sorted by descending semantic version.")
    latest = next((release.version for release in releases if release.stable), None)
    if "latest_stable_version" not in document or document["latest_stable_version"] != latest:
        raise RepositoryError("Catalog latest_stable_version does not match the releases.")
    return releases


def latest_compatible_release(releases):
    """Select the highest stable version this SSDDR can validate."""
    return max((release for release in releases if release.compatible and release.stable),
               key=lambda release: version_order(release.version), default=None)


class ModelRepository:
    def __init__(self, *, url=None, get=None):
        self.url = url
        self.get = requests.get if get is None else get

    def _catalog_url(self):
        if self.url is not None:
            return _https_url(self.url)
        config = ConfigParser(interpolation=None)
        try:
            with files("simpleSingleDishDataReductor").joinpath("modelPaths.ini").open(encoding="utf-8") as stream:
                config.read_file(stream)
            return _https_url(config["MODEL_REPOSITORY"]["catalog"])
        except (OSError, KeyError, ConfigError, ValueError) as exc:
            raise RepositoryError(f"Invalid model repository configuration. Reinstall SSDDR. {exc}") from exc

    def _transfer(self, url, target, *, limit, deadline, chunk_size, expected_size=None, report=None):
        size = 0
        digest = sha256()
        try:
            for _ in range(6):
                with self.get(url, timeout=TIMEOUT, stream=True, allow_redirects=False) as response:
                    if monotonic() > deadline:
                        raise RepositoryError("The transfer exceeded its time limit.")
                    if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                        url = _https_url(urljoin(url, response.headers["Location"]))
                        continue
                    response.raise_for_status()
                    if response.status_code != 200:
                        raise RepositoryError(f"The server returned HTTP {response.status_code}.")
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if monotonic() > deadline:
                            raise RepositoryError("The transfer exceeded its time limit.")
                        size += len(chunk)
                        if size > limit:
                            raise RepositoryError("Archive size exceeds the catalog value." if expected_size else
                                                  "The release catalog exceeds the size limit.")
                        target.write(chunk)
                        digest.update(chunk)
                        if report is not None:
                            report(size, expected_size)
                    if expected_size is not None and size != expected_size:
                        raise RepositoryError(f"Archive size mismatch. Expected {expected_size} bytes, received {size}.")
                    return digest.hexdigest()
        except requests.Timeout as exc:
            raise RepositoryError("The model repository timed out. Check your connection and try again.") from exc
        except requests.RequestException as exc:
            raise RepositoryError(f"Could not reach or read the model repository. Check your connection and try again. "
                                  f"{exc}") from exc
        raise RepositoryError("The model repository redirected too many times.")

    def fetch(self):
        """Fetch current metadata. Catalog data is kept separately from installed models."""
        target = BytesIO()
        self._transfer(self._catalog_url(), target, limit=MAX_CATALOG_BYTES,
                       deadline=monotonic() + 15, chunk_size=1)
        return parse_catalog(target.getvalue())

    def install(self, release, manager, *, progress=None):
        """Stage a confirmed release, verify transport integrity, and hand it to BundleManager."""
        if not release.compatible or not release.stable:
            raise RepositoryError("Choose a compatible stable model release.")
        active = manager.status().active
        if not release.is_newer_than(active.version):
            raise RepositoryError("The selected release is no longer newer than the active bundle. Check for updates.")

        def report(message, received=0, total=0):
            if progress is not None:
                progress(message, received, total)

        with TemporaryDirectory(prefix="ssddr-model-") as directory:
            path = Path(directory) / "bundle.zip"
            message = f"Downloading version {release.version}…"
            report(message, 0, release.archive_size)
            with path.open("wb") as target:
                actual = self._transfer(_https_url(release.archive_url), target, limit=release.archive_size,
                                        deadline=monotonic() + 120, chunk_size=64 * 1024,
                                        expected_size=release.archive_size,
                                        report=lambda received, total: report(message, received, total))
            report("Verifying archive SHA-256…")
            if actual != release.archive_sha256:
                raise RepositoryError("Archive SHA-256 mismatch. Check for updates and try the download again.")
            return manager.install(path, remote=RemoteBundle(release.version, release.models, active), progress=report)
