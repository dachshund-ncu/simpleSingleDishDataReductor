"""Validate and atomically deploy paired spectral models from local artifacts."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Lock
from zipfile import BadZipFile, ZipFile
import zlib

from filelock import FileLock
import numpy as np
import platformdirs

from ..data.review import ModelIdentity
from .segmentation import CPU_PROVIDER, PREPROCESSING_V1, SUPPORTED_LENGTHS, SegmentationModel, preprocess


MODEL_FILES = {"scan": "scan_annotator.onnx", "final": "final_scan_annotator.onnx"}
MODEL_CLASSES = {"continuum": 0, "rfi": 1, "emission": 2, "edge": 3}
EXPORT_CLASSES_V1 = {"scan": ("continuum", "emission", "rfi", "edge"),
                     "final": ("continuum", "emission", "rfi")}
MANIFEST = "manifest.json"
MAX_MANIFEST = 1024 * 1024
MAX_MODEL = 64 * 1024 * 1024
RESOURCE_LIMITS = {MANIFEST: MAX_MANIFEST, **dict.fromkeys(MODEL_FILES.values(), MAX_MODEL),
                   "LICENSE.txt": MAX_MANIFEST, "ATTRIBUTION.md": MAX_MANIFEST}
_session_lock = Lock()


class BundleError(ValueError):
    """A model bundle could not be read, validated or activated."""


@dataclass(frozen=True)
class BundleIdentity:
    version: str
    schema_version: int
    inference_compatibility_version: int
    manifest_sha256: str

    def describe(self):
        return (f"Version {self.version} · schema {self.schema_version} · "
                f"inference compatibility {self.inference_compatibility_version}\n"
                f"Manifest SHA-256 {self.manifest_sha256}")


@dataclass(frozen=True)
class BundleStatus:
    active: BundleIdentity
    factory: bool
    previous: BundleIdentity | None


@dataclass(frozen=True)
class ModelBundle:
    identity: BundleIdentity
    scan: SegmentationModel
    final: SegmentationModel


@dataclass(frozen=True)
class _ModelSpec:
    stage: str
    filename: str
    sha256: str
    lengths: tuple[int, ...]
    class_ids: tuple[int, ...]


def _schema_version(value):
    return type(value) is int and value == 1


def _parse_manifest(payload):
    try:
        manifest = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise BundleError(f"Invalid {MANIFEST}: {exc}") from exc
    if not isinstance(manifest, dict) or not _schema_version(manifest.get("schema_version")):
        raise BundleError("Unsupported model manifest schema; expected schema_version 1.")
    # The original schema 1 exporter predates the explicit compatibility fields.
    legacy = "inference_compatibility_version" not in manifest
    if not legacy and not _schema_version(manifest["inference_compatibility_version"]):
        raise BundleError("Unsupported inference_compatibility_version; expected 1.")
    version = manifest.get("model_version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}", version):
        raise BundleError("The manifest must declare a model_version.")
    models = manifest.get("models")
    if not isinstance(models, dict) or models.keys() != MODEL_FILES.keys():
        raise BundleError("The manifest must describe both the scan and final models.")

    specs = []
    for stage, filename in MODEL_FILES.items():
        spec = models[stage]
        if not isinstance(spec, dict) or spec.get("file") != filename:
            raise BundleError(f"The {stage} model must use the file {filename}.")
        checksum = spec.get("sha256")
        if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
            raise BundleError(f"The {stage} model requires a lowercase SHA-256 digest.")
        lengths = spec.get("supported_lengths")
        if (not isinstance(lengths, list) or not lengths or
                any(type(length) is not int or length not in SUPPORTED_LENGTHS for length in lengths)
                or len(set(lengths)) != len(lengths)):
            raise BundleError(f"The {stage} model must declare supported lengths from {SUPPORTED_LENGTHS}.")
        class_index = spec.get("class_index")
        count = len(class_index) if isinstance(class_index, dict) else 0
        if count not in (3, 4) or class_index.keys() != {str(index) for index in range(count)}:
            raise BundleError(f"The {stage} model requires three or four indexed classes.")
        labels = tuple(class_index[str(index)] for index in range(count))
        required = MODEL_CLASSES if count == 4 else ("continuum", "emission", "rfi")
        if (not all(isinstance(label, str) for label in labels) or set(labels) != set(required)
                or (legacy and labels != EXPORT_CLASSES_V1[stage]) or (stage == "scan" and count != 4)):
            raise BundleError(f"Unsupported class mapping for the {stage} model.")
        input_spec = {"name": "spectrum", "dtype": "float32", "shape": ["batch", 1, "channels"]}
        output_spec = {"name": "logits", "dtype": "float32", "shape": ["batch", count, "channels"],
                       "kind": "unnormalized logits"}
        if spec.get("input") != input_spec or spec.get("output") != output_spec:
            raise BundleError(f"Incompatible tensor contract for the {stage} model.")
        preprocessing = spec.get("preprocessing")
        expected = PREPROCESSING_V1 if legacy else dict(PREPROCESSING_V1, version=1)
        if (preprocessing != expected or preprocessing["pytorch_required"] is not False or
                (not legacy and not _schema_version(preprocessing["version"]))):
            raise BundleError(f"Unsupported preprocessing for the {stage} model; expected version 1.")
        specs.append(_ModelSpec(stage, filename, checksum, tuple(lengths),
                                tuple(MODEL_CLASSES[label] for label in labels)))

    identity = BundleIdentity(version, 1, 1, sha256(payload).hexdigest())
    return identity, tuple(specs)


def _read_directory(resource):
    contents = {}
    for name, limit in RESOURCE_LIMITS.items():
        try:
            with resource.joinpath(name).open("rb") as stream:
                contents[name] = stream.read(limit + 1)
        except FileNotFoundError:
            continue
        if len(contents[name]) > limit:
            raise BundleError(f"Model bundle file {name} exceeds {limit} bytes.")
    return contents


def _read_zip(archive, prefix=""):
    contents = {}
    for entry in archive.infolist():
        name = entry.filename.removeprefix(prefix)
        if not entry.filename.startswith(prefix) or name not in RESOURCE_LIMITS:
            continue
        if name in contents or entry.file_size > RESOURCE_LIMITS[name]:
            raise BundleError(f"Invalid or duplicate model bundle file {entry.filename}.")
        with archive.open(entry) as stream:
            contents[name] = stream.read()
    return contents


def _required(contents, name):
    try:
        return contents[name]
    except KeyError as exc:
        raise BundleError(f"Model bundle is missing {name}.") from exc


def _validate(contents):
    identity, specs = _parse_manifest(_required(contents, MANIFEST))
    payloads = tuple(_required(contents, spec.filename) for spec in specs)
    for spec, payload in zip(specs, payloads, strict=True):
        if sha256(payload).hexdigest() != spec.sha256:
            raise BundleError(f"SHA-256 checksum mismatch for {spec.filename}.")
    with _session_lock:
        return _load_sessions(identity, specs, payloads)


@lru_cache(maxsize=2)
def _load_sessions(bundle, specs, payloads):
    try:
        import onnxruntime as ort
    except (ImportError, OSError) as exc:
        raise BundleError("ONNX Runtime could not be imported. Reinstall SSDDR with its runtime dependencies.") from exc

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    models = []
    for spec, payload in zip(specs, payloads, strict=True):
        try:
            session = ort.InferenceSession(payload, sess_options=options, providers=[CPU_PROVIDER])
            inputs, outputs = session.get_inputs(), session.get_outputs()
            if (session.get_providers() != [CPU_PROVIDER] or
                    [(node.name, node.type, node.shape) for node in inputs] !=
                    [("spectrum", "tensor(float)", ["batch", 1, "channels"])] or
                    [(node.name, node.type, node.shape) for node in outputs] !=
                    [("logits", "tensor(float)", ["batch", len(spec.class_ids), "channels"])]):
                raise BundleError("Graph inputs or outputs do not match the manifest's dynamic float32 tensors.")
            identity = ModelIdentity(spec.stage, spec.filename, spec.sha256, "cpu",
                                     f"ONNX Runtime {ort.__version__}", bundle.version, bundle.manifest_sha256)
            model = SegmentationModel(session, identity, spec.lengths, spec.class_ids)
            for length in spec.lengths:
                spectra = np.stack((np.zeros(length), np.linspace(-1., 1., length)))
                normalized = preprocess(spectra, spec.lengths)
                model.logits(normalized)
                model.logits(normalized[:1])
        except Exception as exc:
            # ONNX Runtime exceptions vary across graph-loading and inference failures.
            raise BundleError(f"Could not initialize or smoke-test {spec.filename} with CPU ONNX Runtime: {exc}") from exc
        models.append(model)
    return ModelBundle(bundle, *models)


class BundleManager:
    """Install from a directory or root-layout ZIP. The active and prior slots publish together."""

    def __init__(self, directory=None):
        self.directory = (Path(platformdirs.user_data_dir("ssddr")) / "models"
                          if directory is None else Path(directory))
        self.state = self.directory / "bundles-v1.zip"

    def _factory(self):
        try:
            return _read_directory(files(__package__).joinpath("factory"))
        except OSError as exc:
            raise BundleError(f"Could not read the packaged factory models. Reinstall SSDDR. {exc}") from exc

    def _slots(self, *, previous=True):
        try:
            with ZipFile(self.state) as archive:
                active = _read_zip(archive, "active/")
                return active, _read_zip(archive, "previous/") if previous else {}
        except FileNotFoundError:
            return {}, {}
        except (OSError, ValueError, BadZipFile, RuntimeError, zlib.error) as exc:
            raise BundleError(f"Could not read installed models at {self.state}. Restore factory models. {exc}") from exc

    def status(self):
        active, previous = self._slots()
        identity, _ = _parse_manifest(_required(active or self._factory(), MANIFEST))
        prior = None
        if previous:
            try:
                prior, _ = _parse_manifest(_required(previous, MANIFEST))
            except BundleError:
                # The active selection can still be displayed if its rollback metadata is damaged.
                pass
        return BundleStatus(identity, not active, prior)

    def load(self):
        """Resolve the active pair once so an operation can retain this snapshot."""
        active, _ = self._slots(previous=False)
        try:
            return _validate(active or self._factory())
        except BundleError as exc:
            remedy = "Restore factory models or install a valid bundle." if active else "Check the SSDDR installation."
            raise BundleError(f"{exc} {remedy}") from exc

    def _publish(self, active, previous):
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.directory, suffix=".zip", delete=False) as target:
                temporary = Path(target.name)
            with ZipFile(temporary, "w") as archive:
                for slot, contents in (("active", active), ("previous", previous)):
                    for name, data in contents.items():
                        archive.writestr(f"{slot}/{name}", data)
            os.replace(temporary, self.state)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _transaction(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        return FileLock(self.directory / "bundles.lock", timeout=10)

    def install(self, source):
        """Validate a local artifact and activate both models in one publication."""
        source = Path(source)
        try:
            if source.is_dir():
                candidate = _read_directory(source)
            elif source.suffix.lower() == ".zip":
                with ZipFile(source) as archive:
                    candidate = _read_zip(archive)
            else:
                raise BundleError("Choose a model bundle directory or a .zip file.")
        except (OSError, BadZipFile, RuntimeError, zlib.error) as exc:
            raise BundleError(f"Could not read model bundle {source}: {exc}") from exc
        model = _validate(candidate)
        with self._transaction():
            active, _ = self._slots(previous=False)
            if candidate != active:
                self._publish(candidate, active or self._factory())
        return model.identity

    def restore_factory(self):
        """Activate the factory pair and keep the former active override for rollback."""
        factory = _validate(self._factory())
        with self._transaction():
            try:
                active, _ = self._slots(previous=False)
            except BundleError:
                # An unreadable deployment file cannot supply a rollback snapshot.
                self._publish({}, {})
            else:
                if active:
                    self._publish({}, active)
        return factory.identity

    def rollback(self):
        """Validate and swap the previous and active slots."""
        with self._transaction():
            active, previous = self._slots()
            if not previous:
                raise BundleError("No previous model bundle is available.")
            model = _validate(previous)
            factory = self._factory()
            self._publish({} if previous == factory else previous, active or factory)
        return model.identity
