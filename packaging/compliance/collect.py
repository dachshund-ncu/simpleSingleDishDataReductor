"""Read the installed payload before a native verifier discards its staging area."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re
import shutil


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def key(name):
    return re.sub("[-_.]+", "-", name).lower()


def native(path):
    with path.open("rb") as stream:
        magic = stream.read(4)
    if magic.startswith(b"MZ"):
        return "PE"
    if magic == b"\x7fELF":
        return "ELF"
    if magic.hex() in ("cffaedfe", "cafebabe", "feedfacf", "cafebabf"):
        return "Mach-O"


def owner(name):
    part = name.lower().split("/")[0].split(".")[0]
    if re.match(r"(api-ms-|ucrtbase|vcruntime|msvcp)", Path(name).name.lower()):
        return "microsoft-runtime"
    if name.startswith("PyQt6/Qt6/"):
        return "pyqt6-qt6"
    if name.startswith("PyQt6/sip."):
        return "pyqt6-sip"
    if "/" not in name and name.endswith(".pyd") and not name.startswith("_cffi_backend"):
        return "cpython"
    if part in ("lib-dynload", "python3", "python312", "libpython3", "sqlite3", "libffi-8",
                "libssl-3-x64", "libcrypto-3-x64"):
        return "cpython"
    return {"erfa": "pyerfa", "yaml": "pyyaml", "_cffi_backend": "cffi"}.get(part, key(part))


def collect(root, target, out, installer):
    if target.startswith("macos"):
        base = root / "SSDDR.app/Contents"
        resources, code = base / "Resources", base / "Frameworks"
    else:
        base = root if target.startswith("windows") else root / "opt/ssddr"
        resources = code = base / "_internal"
    licenses = root / "usr/share/licenses/ssddr" if target.startswith("fedora") else resources / "licenses"
    info = json.loads((licenses / "bundle-inventory.json").read_bytes())
    output = out / target
    output.mkdir(parents=True, exist_ok=True)
    files = {}
    for path in sorted(licenses.rglob("*")):
        if path.is_file() and not path.is_symlink():
            name = path.relative_to(licenses).as_posix()
            if not path.stat().st_size:
                raise ValueError(f"Empty notice: {name}")
            files[name] = digest(path)
            dest = output / "licenses" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
    binaries, assets = {}, {}
    for path in sorted(base.rglob("*")):
        if path.is_symlink() or not path.is_file() or licenses in path.parents:
            continue
        rel = path.relative_to(root).as_posix()
        name = path.relative_to(code).as_posix() if code in path.parents else path.name
        if fmt := native(path):
            binaries[rel] = dict(format=fmt, sha256=digest(path), owner=owner(name), name=name)
            if fmt == "PE" and path.suffix.lower() == ".dll":
                data = path.read_bytes()
                marker = "ProductVersion".encode("utf-16le")
                if marker in data:
                    raw = data.split(marker, 1)[1][:120].decode("utf-16le", errors="ignore")
                    match = re.match(r"[0-9]+(?:\.[0-9]+)+", raw.lstrip("\0"))
                    if match:
                        binaries[rel]["product_version"] = match[0]
            if fmt == "Mach-O":
                from wheels import macho_text
                binaries[rel]["text"] = macho_text(path.read_bytes(), info["architecture"])
        elif path.name.startswith("unins") and path.suffix == ".dat":
            continue  # Generated uninstaller state includes installation-specific paths.
        elif path.suffix.lower() in (".onnx", ".svg", ".png", ".icns", ".dat", ".ini", ".yaml", ".jpg",
                                      ".json", ".fits", ".ico", ".bz2") or "astropy_iers_data" in rel:
            assets[rel] = digest(path)
    if not binaries:
        raise ValueError("No native files discovered")
    normalized = {x["name"].replace("__dot__", ".").lower() for x in binaries.values()}
    missing = [s for s in info["native_paths"] if s.replace("\\", "/").lower() not in normalized]
    info.update(target=target, installer=installer.name, installer_sha256=digest(installer),
                notice_hashes=files, binaries=binaries, assets=assets, unmatched=missing)
    (output / "inventory.json").write_bytes(encode(info))
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("target")
    parser.add_argument("output", type=Path)
    parser.add_argument("installer", type=Path)
    a = parser.parse_args()
    collect(a.root, a.target, a.output, a.installer)
