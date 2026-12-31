"""Versioned metadata for recent GUI workspaces."""

import json
import logging
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from ..directories import app_directories
from .automation import DecisionConfig
from .batch import AutomationOptions
from .session import DEFAULT_BBCS
from .workspace import Lifecycle, Workspace, file_identity

logger = logging.getLogger(__name__)
VERSION = 1
HISTORY_LIMIT = 20


def _now():
    return datetime.now(timezone.utc)


def _path(value):
    if isinstance(value, str) and "\x00" not in value:
        try:
            os.fsencode(value)
        except UnicodeError:
            return None
        path = Path(value)
        if path.is_absolute():
            return path
    return None


def _json_float(value):
    number = float(value)
    return number if isfinite(number) else None


def _is_file(path):
    try:
        return path is not None and path.is_file()
    except OSError:
        return False


def _bool(value, default):
    return value if type(value) is bool else default


def _bbcs(value, defaults):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return defaults
    return tuple(bbc if type(bbc) is int and 1 <= bbc <= 4 else default
                 for bbc, default in zip(value, defaults))


def _automation(value):
    if not isinstance(value, dict):
        return None
    try:
        policy = value["policy"]
        if not isinstance(policy, dict):
            return None
        defaults = asdict(DecisionConfig())
        settings = {}
        for key, default in defaults.items():
            setting = policy.get(key, default)
            if type(default) in (bool, int) and type(setting) is not type(default):
                return None
            if type(default) is float and type(setting) not in (int, float):
                return None
            if default is None and setting is not None and type(setting) not in (int, float):
                return None
            settings[key] = setting
        batch_size = value["batch_size"]
        if type(batch_size) is not int:
            return None
        return AutomationOptions(
            _bbcs(value["bbcs"], DEFAULT_BBCS), batch_size, DecisionConfig(**settings),
            _bool(value.get("allow_grid_mismatch"), False),
            _bool(value.get("inherit_calibration"), False),
            _bool(value.get("force_overwrite"), False), value.get("mode"),
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


@dataclass
class WorkspaceRecord:
    id: UUID
    created: datetime
    last_used: datetime
    settings: dict

    @classmethod
    def new(cls):
        now = _now()
        return cls(uuid4(), now, now, {})

    @classmethod
    def read(cls, value):
        try:
            identifier = UUID(value["id"])
            created = datetime.fromisoformat(value["created"])
            used = datetime.fromisoformat(value["last_used"])
            settings = value["settings"]
            if created.utcoffset() is None or used.utcoffset() is None or not isinstance(settings, dict):
                return None
            if not isinstance(settings.get("observations"), list):
                return None
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            return None
        return cls(identifier, created, used, settings)

    def json_record(self):
        return dict(id=str(self.id), created=self.created.isoformat(),
                    last_used=self.last_used.isoformat(), settings=self.settings)

    def restore(self, output_directory, *, calibrate=True, on_off=None, bbcs=DEFAULT_BBCS):
        settings = self.settings
        workspace = Workspace(_path(settings.get("output_directory")) or output_directory,
                              calibrate=_bool(settings.get("calibrate"), calibrate))
        default_mode = None if settings.get("auto_mode") is True else _bool(settings.get("on_off"), on_off)
        if "auto_mode" not in settings and default_mode is False:
            default_mode = None
        for row in settings["observations"]:
            if not isinstance(row, dict) or (archive := _path(row.get("archive"))) is None:
                continue
            added, _ = workspace.add(
                [archive], on_off=_bool(row.get("on_off"), default_mode), bbcs=_bbcs(row.get("bbcs"), bbcs),
            )
            if not added:
                continue
            entry = added[0]
            # v1 false was also the historical default. Preserve published geometry
            # without claiming a manual decision. New records distinguish explicit FS.
            if row.get("auto_mode") is True or ("auto_mode" not in row and not entry.on_off and not row.get("fits_path")):
                entry.on_off = None
            entry.mode_override = row.get("mode_override") is True
            info = row.get("mode_info")
            if isinstance(info, dict) and isinstance(info.get("label"), str):
                entry.saved_mode = info
            effective = _bool(row.get("calibrate"), workspace.default_calibrate)
            override = _bool(row.get("calibration_override"), None)
            entry.calibrate = effective
            if override is None and effective != workspace.default_calibrate:
                override = effective
            entry.calibration_override = override
            entry.fits_destination = _path(row.get("fits_destination"))
            product = _path(row.get("fits_path"))
            paths = row.get("fits_products")
            if not isinstance(paths, list):
                paths = []
            identities = row.get("fits_product_identities")
            if not isinstance(identities, dict):
                identities = {}
            historical = {_path(value) for value in paths} - {None, product}
            for path in [product, *sorted(historical)]:
                if path is None or path.suffix.lower() != ".fits":
                    continue
                recorded = identities.get(str(path))
                try:
                    if workspace.product_owner(path) is not None or workspace.is_input_archive(path):
                        continue
                    if _is_file(path):
                        identity = file_identity(path.stat())
                        if recorded is not None and list(identity) != recorded:
                            if entry.fits_destination == path:
                                entry.fits_destination = None
                            continue
                        workspace.record_product(entry, path, identity=identity)
                        if path == product and row.get("status") == Lifecycle.COMPLETED.name:
                            entry.fits_path = path.resolve()
                            continue
                    elif (isinstance(recorded, list) and len(recorded) == 5
                          and all(type(value) is int for value in recorded)):
                        workspace.record_product(entry, path, identity=tuple(recorded))
                    path = path.resolve()
                except (OSError, RuntimeError):
                    pass
                entry.historical_exports.add(path)
        # Re-register only existing products. Missing ones remain visible as historical paths.
        return workspace, default_mode, _automation(settings.get("automation"))


def workspace_settings(workspace, on_off, automation):
    def observation(entry):
        products = sorted(workspace.fits_products(entry))
        return {
            "auto_mode": entry.on_off is None, "mode_override": entry.mode_override, "mode_info": entry.mode_info,
            "archive": str(entry.archive), "on_off": entry.on_off, "bbcs": list(entry.bbcs),
            "calibrate": entry.calibrate, "calibration_override": entry.calibration_override,
            "status": entry.status.name,
            "fits_path": str(entry.fits_path) if entry.fits_path is not None else None,
            "fits_destination": str(entry.fits_destination) if entry.fits_destination is not None else None,
            "fits_products": [str(path) for path in products],
            "fits_product_identities": {
                str(path): list(identity) for path in products
                if (identity := workspace.product_identity(entry, path)) is not None
            },
        }

    return {
        "output_directory": str(workspace.output_directory), "calibrate": workspace.default_calibrate,
        "on_off": on_off, "auto_mode": on_off is None, "automation": asdict(automation) if automation is not None else None,
        "observations": [observation(entry) for entry in workspace.entries.values()],
    }


class WorkspaceHistory:
    def __init__(self, path=None):
        self.path = app_directories().user_config_path / "workspaces-v1.json" if path is None else Path(path)

    def load(self):
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"),
                                  parse_float=_json_float, parse_constant=lambda _: None)
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError):
            logger.warning("Could not read recent workspaces from %s", self.path, exc_info=True)
            return []
        if not isinstance(document, dict):
            return []
        version = document.get("version")
        if type(version) is not int or version != VERSION:
            return []
        rows = document.get("workspaces")
        if not isinstance(rows, list):
            return []
        records = [record for row in rows if (record := WorkspaceRecord.read(row)) is not None]
        return self._recent(records)

    @staticmethod
    def _recent(records):
        unique = {}
        for record in sorted(records, key=lambda record: record.last_used, reverse=True):
            unique.setdefault(record.id, record)
        return list(unique.values())[:HISTORY_LIMIT]

    def save(self, record, settings):
        updated = WorkspaceRecord(record.id, record.created, _now(), settings)
        self._write(self._recent([updated, *(row for row in self.load() if row.id != record.id)]))
        return updated

    def remove(self, identifier):
        self._write([record for record in self.load() if record.id != identifier])

    def _write(self, records):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                    prefix=".workspaces-", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"version": VERSION, "workspaces": [record.json_record() for record in records]},
                          stream, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
