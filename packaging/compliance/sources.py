"""Build source archives from immutable Git objects and digest-pinned downloads."""
import gzip
from hashlib import sha256
import io
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen

from collect import digest


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def archive(path, entries):
    """entries maps archive paths to (bytes or Path, executable)."""
    with path.open("wb") as raw, gzip.GzipFile("", "wb", 1, raw, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as tar:
            for name, (payload, executable) in sorted(entries.items()):
                if name.startswith("/") or ".." in Path(name).parts:
                    raise ValueError(name)
                header = tarfile.TarInfo(name)
                header.mode = 0o755 if executable else 0o644
                if isinstance(payload, bytes):
                    header.size = len(payload)
                    stream = io.BytesIO(payload)
                else:
                    header.size = payload.stat().st_size
                    stream = payload.open("rb")
                with stream:
                    tar.addfile(header, stream)


def tree(repo, revision, paths):
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Full Git revision required")
    files = {}
    listing = git(repo, "ls-tree", "-rz", revision, "--", *paths)
    for row in listing.split(b"\0")[:-1]:
        meta, name = row.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError(f"Unsupported source entry {name}")
        blob = git(repo, "cat-file", "blob", oid)
        if blob.startswith(b"version https://git-lfs.github.com/spec/"):
            expected = re.search(rb"oid sha256:([a-f0-9]{64})", blob)[1].decode()
            if not (repo / name).is_file():
                git(repo, "lfs", "fetch", "origin", revision)
                blob = subprocess.check_output(["git", "-C", repo, "lfs", "smudge", name], input=blob)
            else:
                blob = (repo / name).read_bytes()
            if sha256(blob).hexdigest() != expected:
                raise ValueError(f"Hydrate the matching LFS object for {name}")
        files[name] = (blob, mode == "100755")
    if not files:
        raise ValueError(f"Empty source selection for {revision}")
    return files


def fetch(cache, url, expected):
    if not re.fullmatch("[a-f0-9]{64}", expected) or not url.startswith("https://"):
        raise ValueError(f"Missing SHA-256 or HTTPS URL for {url}")
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / expected
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            stage = Path(tmp) / "download"
            with urlopen(url, timeout=120) as response, stage.open("wb") as stream:
                shutil.copyfileobj(response, stream)
            if digest(stage) != expected:
                raise ValueError(f"Source digest mismatch for {url}")
            stage.replace(path)
    if digest(path) != expected:
        raise ValueError(f"Source cache corrupted: {path}")
    return path


def checkout(cache, source):
    url, revision = source.split("#")
    url = url.split("?")[0]
    if not re.fullmatch(r"https://github.com/[\w.-]+/[\w.-]+", url) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError(source)
    repo = cache / revision
    if not repo.exists():
        repo.mkdir(parents=True)
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", url)
    if not (repo / ".git/HEAD").exists():
        raise ValueError("Invalid source checkout")
    if subprocess.call(["git", "-C", repo, "cat-file", "-e", revision], stderr=subprocess.DEVNULL):
        git(repo, "fetch", "--depth=1", url, revision)
    return repo, revision
