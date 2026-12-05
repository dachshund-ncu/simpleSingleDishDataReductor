"""Validate and atomically publish downloaded and local calibration tables."""

import configparser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from time import monotonic
from uuid import uuid4

import numpy as np
import requests

from ..directories import LegacyMigration, app_directories, legacy_directories
from .caltabClass import caltab, frequency_bounds

logger = logging.getLogger(__name__)
TIMEOUT = (5, 10)
MAX_BYTES = 2 * 1024 * 1024
POL_FILES = ("CALTAB_L1", "CALTAB_R1")
CACHE_VERSION = 1
CHECK_INTERVAL = timedelta(days=1)
RETRY_INTERVAL = timedelta(hours=1)
_HTTP_VALIDATORS = (("ETag", "If-None-Match"), ("Last-Modified", "If-Modified-Since"))
# Serialize recovery checks and publication across cache instances in this process.
_PUBLICATION_LOCK = RLock()
_CACHE_ERRORS = (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError)


def download_table(url, *, get=None):
    """Return bounded response bytes using a Requests-compatible GET callable."""
    raw, _ = _fetch_table(url, get)
    return raw


def _validator(value):
    return value if isinstance(value, str) and value.isascii() and value.isprintable() and value == value.strip() else ""


def _fetch_table(url, get, previous=None):
    get = requests.get if get is None else get
    options = dict(timeout=TIMEOUT, stream=True)
    validators = previous.get("http_validators") if previous else None
    if isinstance(validators, dict):
        headers = {request: value for response, request in _HTTP_VALIDATORS
                   if (value := _validator(validators.get(response)))}
        if headers:
            options["headers"] = headers
    deadline = monotonic() + 30
    try:
        with get(url, **options) as response:
            response.raise_for_status()
            received = {key: value for key, _ in _HTTP_VALIDATORS
                        if (value := _validator(response.headers.get(key)))}
            if response.status_code == 304 and "headers" in options:
                return previous["text"].encode("utf-8"), {**validators, **received}
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}")
            content = bytearray()
            # A one-byte read lets the deadline detect a body trickling in just
            # fast enough to avoid the socket's idle timeout.
            for chunk in response.iter_content(chunk_size=1):
                content.extend(chunk)
                if len(content) > MAX_BYTES or monotonic() > deadline:
                    raise ValueError("Calibration transfer exceeded size or time limit")
            if "Content-Length" in response.headers and not response.headers.get("Content-Encoding"):
                if int(response.headers["Content-Length"]) != len(content):
                    raise ValueError("Incomplete HTTP response")
    except requests.HTTPError as exc:
        raise ValueError(f"HTTP failure at {url}: {exc}") from exc
    except requests.RequestException as exc:
        raise ValueError(f"Network or transfer failure at {url}: {exc}") from exc
    return bytes(content), received


def _entry(label, bounds, contents, urls=(None, None)):
    return {
        "label": label,
        "bounds_ghz": list(bounds),
        "tables": [
            {"name": name, "url": url, "sha256": sha256(raw).hexdigest(),
             "text": raw.decode("utf-8")}
            for name, url, raw in zip(POL_FILES, urls, contents, strict=True)
        ],
    }


def _validate_bands(bands):
    ordered = sorted(frequency_bounds(bounds) for bounds in bands)
    if not ordered:
        raise ValueError("Calibration dataset contains no complete table pairs")
    if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
        raise ValueError("Calibration frequency bands overlap")


def _parse_dataset(dataset, *, populate_coverage=False):
    if (type(dataset["version"]) is not int or dataset["version"] != CACHE_VERSION
            or not isinstance(dataset["generation"], str)):
        raise ValueError("Unsupported calibration cache metadata")
    entries = dataset["bands"]
    _validate_bands(entry["bounds_ghz"] for entry in entries)
    if len({entry["label"] for entry in entries}) != len(entries):
        raise ValueError("Duplicate calibration band labels")
    tables = []
    for entry in entries:
        members = entry["tables"]
        if [member["name"] for member in members] != list(POL_FILES):
            raise ValueError(f"{entry['label']}: incomplete LHC/RHC pair")
        for member in members:
            if not isinstance(member["text"], str) or not isinstance(member["url"], (str, type(None))):
                raise ValueError(f"{entry['label']} {member['name']}: invalid table metadata")
            local_path = member.get("local_path")
            if local_path is not None and (not isinstance(local_path, str) or member["url"] is not None):
                raise ValueError(f"{entry['label']} {member['name']}: invalid local provenance")
            if sha256(member["text"].encode("utf-8")).hexdigest() != member["sha256"]:
                raise ValueError(f"{entry['label']} {member['name']}: checksum mismatch")
        table = caltab.from_text(entry["label"], entry["bounds_ghz"], members,
                                 dataset["generation"])
        for lhc, member in zip((True, False), members):
            epochs, _ = table.samples(lhc)
            coverage = [float(epochs[0]), float(epochs[-1])]
            if populate_coverage:
                member["coverage_mjd"] = coverage
            elif member["coverage_mjd"] != coverage:
                raise ValueError(f"{entry['label']} {member['name']}: incorrect coverage metadata")
        tables.append(table)
    return tuple(tables)


class CalibrationCache:
    def __init__(self, directory=None, sources=None, *, get=None, clock=None):
        self.directory = (app_directories().user_data_path / "caltabs" if directory is None else Path(directory))
        self.sources = Path(sources) if sources is not None else Path(__file__).parents[1] / "caltabPaths.ini"
        self.path = self.directory / f"dataset-v{CACHE_VERSION}.json"
        self._migration = (LegacyMigration(legacy_directories().user_config_path / "caltabs", self.path)
                           if directory is None else None)
        self.get = get
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @staticmethod
    def _stage_legacy(source, staged):
        legacy = CalibrationCache(source)
        _, dataset = legacy._load_snapshot(recover=False)
        if dataset is None:
            raise ValueError("No valid legacy calibration snapshot or table pairs")
        # Preserve snapshot provenance, including the paths of local imports.
        staged.write_text(json.dumps(dataset, allow_nan=False), encoding="utf-8")

    def _publish(self, dataset, *, migrate=False, replace_invalid=None):
        temporary = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory,
                                    prefix=".dataset-", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(dataset, stream, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            with _PUBLICATION_LOCK:
                if replace_invalid is not None:
                    if self.path.read_bytes() != replace_invalid:
                        return False
                    os.replace(temporary, self.path)
                elif migrate:
                    try:
                        os.link(temporary, self.path)
                    except FileExistsError:
                        return False
                else:
                    os.replace(temporary, self.path)
            return True
        except OSError as exc:
            raise OSError(f"Could not publish calibration cache at {self.path}: {exc}") from exc
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove calibration staging file %s", temporary, exc_info=True)

    def _read(self):
        dataset = json.loads(self.path.read_text(encoding="utf-8"))
        return _parse_dataset(dataset), dataset

    def load(self):
        """Read a complete snapshot, falling back to usable legacy pairs."""
        tables, _ = self._load_snapshot(recover=True)
        return tables

    def _load_snapshot(self, *, recover):
        if self._migration is not None:
            self._migration.run(self._stage_legacy)
        original = None
        try:
            original = self.path.read_bytes()
            dataset = json.loads(original.decode("utf-8"))
            return _parse_dataset(dataset), dataset
        except FileNotFoundError:
            pass
        except _CACHE_ERRORS:
            logger.warning("Invalid or incomplete calibration cache %s", self.path, exc_info=True)
        if original is not None:
            try:
                dataset = json.loads(original.decode("utf-8"))
                tables = _parse_dataset(dataset, populate_coverage=True)
            except _CACHE_ERRORS:
                pass
            else:
                return (self._publish_recovery(dataset, tables, original, legacy=False)
                        if recover else (tables, dataset))

        entries = []
        try:
            directories = sorted(self.directory.iterdir())
        except FileNotFoundError:
            return (), None
        except OSError:
            logger.warning("Could not inspect legacy cache %s", self.directory, exc_info=True)
            return (), None
        for directory in directories:
            if directory.name.startswith(".") or not directory.is_dir():
                continue
            try:
                entry = _entry(directory.name, np.loadtxt(directory / "freq_ranges"),
                               [(directory / name).read_bytes() for name in POL_FILES])
                _parse_dataset(self._dataset([entry]), populate_coverage=True)
                entries.append(entry)
            except (OSError, ValueError, TypeError):
                logger.warning("Invalid or incomplete legacy calibration pair %s", directory, exc_info=True)
        if not entries:
            return (), None
        dataset = self._dataset(entries)
        try:
            tables = _parse_dataset(dataset, populate_coverage=True)
        except ValueError:
            logger.warning("Invalid legacy calibration bands in %s", self.directory, exc_info=True)
            return (), None
        return (self._publish_recovery(dataset, tables, original, legacy=True)
                if recover else (tables, dataset))

    def _publish_recovery(self, dataset, tables, original, *, legacy):
        try:
            if self._publish(dataset, migrate=True, replace_invalid=original):
                return tables, dataset
            return self._read()
        except _CACHE_ERRORS:
            logger.warning("Using recovered calibration without publication", exc_info=True)
        if legacy:
            for table in tables:
                table.generation = None
        return tables, dataset

    @staticmethod
    def _dataset(entries, downloaded_at=None):
        return {"version": CACHE_VERSION, "generation": uuid4().hex,
                "downloaded_at_utc": downloaded_at, "bands": entries}

    def _configured_bands(self):
        config = configparser.ConfigParser(interpolation=None)
        try:
            with self.sources.open(encoding="utf-8") as stream:
                config.read_file(stream)
            bands = [
                (label, (section.getfloat("minFreq"), section.getfloat("maxFreq")),
                 (section["lhcCaltab"], section["rhcCaltab"]))
                for label in config.sections() for section in (config[label],)
            ]
            _validate_bands(bounds for _, bounds, _ in bands)
            if any(not url.startswith(("https://", "http://")) for _, _, urls in bands for url in urls):
                raise ValueError("Calibration sources must use HTTP or HTTPS")
        except (OSError, ValueError, KeyError, TypeError, configparser.Error) as exc:
            raise ValueError(f"Invalid calibration source configuration {self.sources}: {exc}") from exc
        return bands

    def prepare_import(self, directory):
        """Read configured local pairs and return their validated coverage for preview."""
        directory = Path(directory).resolve(strict=True)
        if not directory.is_dir():
            raise ValueError(f"Expected a calibration directory: {directory}")
        entries = []
        for label, bounds, _ in self._configured_bands():
            band_dir = directory if directory.name == label else directory / label
            paths = [band_dir / name for name in POL_FILES]
            if not band_dir.exists():
                continue
            if not all(path.is_file() for path in paths):
                raise ValueError(f"{label}: expected a complete LHC/RHC pair ({', '.join(POL_FILES)})")
            contents = []
            for path in paths:
                with path.open("rb") as stream:
                    raw = stream.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise ValueError(f"Calibration table exceeds size limit: {path}")
                contents.append(raw)
            entry = _entry(label, bounds, contents)
            for member, path in zip(entry["tables"], paths, strict=True):
                member["local_path"] = str(path)
            entries.append(entry)
        if not entries:
            raise ValueError(f"No configured calibration band directories found in {directory}")
        dataset = self._dataset(entries)
        _parse_dataset(dataset, populate_coverage=True)
        return dataset

    def publish_import(self, prepared):
        """Merge the confirmed pairs with the latest usable snapshot and publish atomically."""
        _parse_dataset(prepared)
        imported_at = self.clock().isoformat()
        with _PUBLICATION_LOCK:
            _, current = self._load_snapshot(recover=False)
            entries = {entry["label"]: entry for entry in current["bands"]} if current else {}
            for entry in prepared["bands"]:
                entries[entry["label"]] = dict(entry, imported_at_utc=imported_at)
            downloaded_at = current.get("downloaded_at_utc") if current else None
            dataset = self._dataset(list(entries.values()), downloaded_at)
            dataset["imported_at_utc"] = imported_at
            if current and "checked_at_utc" in current:
                dataset["checked_at_utc"] = current["checked_at_utc"]
            tables = _parse_dataset(dataset, populate_coverage=True)
            self._publish(dataset)
        return tables

    @staticmethod
    def _timestamp(dataset, key):
        value = dataset.get(key)
        if isinstance(value, str):
            try:
                timestamp = datetime.fromisoformat(value)
                if timestamp.utcoffset() is not None:
                    return timestamp.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                pass
        return None

    def freshness(self):
        """Return the last successful remote check and latest table update, if known."""
        _, dataset = self._load_snapshot(recover=False)
        if dataset is None:
            return None, None
        downloaded = self._timestamp(dataset, "downloaded_at_utc")
        imported = self._timestamp(dataset, "imported_at_utc")
        checked = self._timestamp(dataset, "checked_at_utc") or downloaded
        return checked, max((date for date in (downloaded, imported) if date is not None), default=None)

    def refresh_if_due(self):
        """Check when due and return the interval until the next check."""
        _, current = self._load_snapshot(recover=False)
        if current is not None:
            checked = self._timestamp(current, "checked_at_utc") or self._timestamp(current, "downloaded_at_utc")
            if checked is not None:
                elapsed = self.clock() - checked
                if timedelta(0) <= elapsed < CHECK_INTERVAL:
                    return CHECK_INTERVAL - elapsed
        self._refresh(current)
        return CHECK_INTERVAL

    @staticmethod
    def _table_identity(dataset):
        return {
            entry["label"]: (tuple(entry["bounds_ghz"]), tuple(member["sha256"] for member in entry["tables"]))
            for entry in dataset["bands"]
        }

    def refresh(self):
        """Explicitly download all configured pairs regardless of the check schedule."""
        return self._refresh(None)

    def _refresh(self, current):
        cached = {}
        if current is not None:
            cached = {(band["label"], member["name"], member["url"]): member
                      for band in current["bands"] for member in band["tables"]}
        entries = []
        for label, bounds, urls in self._configured_bands():
            contents, validators = [], []
            for name, url in zip(POL_FILES, urls, strict=True):
                try:
                    raw, headers = _fetch_table(url, self.get, cached.get((label, name, url)))
                except ValueError as exc:
                    raise ValueError(f"{label} {name} ({url}): {exc}") from exc
                contents.append(raw)
                validators.append(headers)
            try:
                entry = _entry(label, bounds, contents, urls)
            except UnicodeError as exc:
                raise ValueError(f"Calibration parsing failed for {label} ({', '.join(urls)}): {exc}") from exc
            for member, headers in zip(entry["tables"], validators, strict=True):
                if headers:
                    member["http_validators"] = headers
            entries.append(entry)

        with _PUBLICATION_LOCK:
            _, latest = self._load_snapshot(recover=False)
            now = self.clock().isoformat()
            dataset = self._dataset(entries, now)
            if latest is not None and self._table_identity(dataset) == self._table_identity(latest):
                dataset["generation"] = latest["generation"]
                previous_update = latest.get("downloaded_at_utc")
                if previous_update is not None:
                    dataset["downloaded_at_utc"] = previous_update
                if "imported_at_utc" in latest:
                    dataset["imported_at_utc"] = latest["imported_at_utc"]
            dataset["checked_at_utc"] = now
            tables = _parse_dataset(dataset, populate_coverage=True)
            self._publish(dataset)
        return tables
