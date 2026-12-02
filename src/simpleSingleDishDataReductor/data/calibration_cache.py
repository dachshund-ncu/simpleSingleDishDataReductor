"""Download and atomically publish complete calibration datasets."""

import configparser
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from time import monotonic
from uuid import uuid4

import numpy as np
import platformdirs
import requests

from .caltabClass import caltab, frequency_bounds

logger = logging.getLogger(__name__)
TIMEOUT = (5, 10)
MAX_BYTES = 2 * 1024 * 1024
POL_FILES = ("CALTAB_L1", "CALTAB_R1")
CACHE_VERSION = 1
# Serialize recovery checks and publication across cache instances in this process.
_PUBLICATION_LOCK = Lock()
_CACHE_ERRORS = (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError)


def download_table(url, *, get=None):
    """Return bounded response bytes using a Requests-compatible GET callable."""
    get = requests.get if get is None else get
    deadline = monotonic() + 30
    try:
        with get(url, timeout=TIMEOUT, stream=True) as response:
            response.raise_for_status()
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
    return bytes(content)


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
    def __init__(self, directory=None, sources=None, *, get=None):
        self.directory = (Path(platformdirs.user_config_dir("ssddr")) / "caltabs"
                          if directory is None else Path(directory))
        self.sources = Path(sources) if sources is not None else Path(__file__).parents[1] / "caltabPaths.ini"
        self.path = self.directory / f"dataset-v{CACHE_VERSION}.json"
        self.get = get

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
        return _parse_dataset(json.loads(self.path.read_text(encoding="utf-8")))

    def load(self):
        """Read a complete snapshot, falling back to usable legacy pairs."""
        original = None
        try:
            original = self.path.read_bytes()
            return _parse_dataset(json.loads(original.decode("utf-8")))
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
                return self._publish_recovery(dataset, tables, original, legacy=False)

        entries = []
        try:
            directories = sorted(self.directory.iterdir())
        except FileNotFoundError:
            return ()
        except OSError:
            logger.warning("Could not inspect legacy cache %s", self.directory, exc_info=True)
            return ()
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
            return ()
        dataset = self._dataset(entries)
        try:
            tables = _parse_dataset(dataset, populate_coverage=True)
        except ValueError:
            logger.warning("Invalid legacy calibration bands in %s", self.directory, exc_info=True)
            return ()
        return self._publish_recovery(dataset, tables, original, legacy=True)

    def _publish_recovery(self, dataset, tables, original, *, legacy):
        try:
            if self._publish(dataset, migrate=True, replace_invalid=original):
                return tables
            return self._read()
        except _CACHE_ERRORS:
            logger.warning("Using recovered calibration without publication", exc_info=True)
        if legacy:
            for table in tables:
                table.generation = None
        return tables

    @staticmethod
    def _dataset(entries, downloaded_at=None):
        return {"version": CACHE_VERSION, "generation": uuid4().hex,
                "downloaded_at_utc": downloaded_at, "bands": entries}

    def refresh(self):
        """Validate all configured pairs before the last successful publisher wins."""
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
        entries = []
        for label, bounds, urls in bands:
            contents = []
            for name, url in zip(POL_FILES, urls):
                try:
                    contents.append(download_table(url, get=self.get))
                except ValueError as exc:
                    raise ValueError(f"{label} {name} ({url}): {exc}") from exc
            try:
                entries.append(_entry(label, bounds, contents, urls))
            except UnicodeError as exc:
                raise ValueError(f"Calibration parsing failed for {label} ({', '.join(urls)}): {exc}") from exc
        dataset = self._dataset(entries, datetime.now(timezone.utc).isoformat())
        tables = _parse_dataset(dataset, populate_coverage=True)
        self._publish(dataset)
        return tables
