"""Compare selected wheel payloads with the actual installed native files."""
from hashlib import sha256
import struct
import zipfile

from sources import fetch


def macho_text(data, architecture):
    """Match __TEXT,__text across ad-hoc signing and install name changes."""
    if data[:4] == bytes.fromhex("cafebabe"):
        count, = struct.unpack_from(">I", data, 4)
        cpu = {"arm64": 0x100000C, "x86_64": 0x1000007}[architecture]
        for i in range(count):
            kind, _, start, size, _ = struct.unpack_from(">5I", data, 8 + 20 * i)
            if kind == cpu:
                return macho_text(data[start:start+size], architecture)
        return None
    if data[:4] != bytes.fromhex("cffaedfe"):
        return None
    pos = 32
    commands, = struct.unpack_from("<I", data, 16)
    for _ in range(commands):
        cmd, size = struct.unpack_from("<II", data, pos)
        if cmd == 0x19:
            sections, = struct.unpack_from("<I", data, pos + 64)
            for i in range(sections):
                name, segment, _, length, offset = struct.unpack_from("<16s16sQQI", data, pos + 72 + 80*i)
                if name.rstrip(b"\0") == b"__text" and segment.rstrip(b"\0") == b"__TEXT":
                    if length and offset + length <= len(data):
                        return sha256(data[offset:offset+length]).hexdigest()
        pos += size
    return None


def select(wheels, info):
    arch = info["architecture"].lower()
    platform = {"darwin": "macosx", "linux": "manylinux", "win32": "win_"}[info["platform"]]
    abi = "cp" + "".join(info["python"].split(".")[:2])
    candidates = []
    for wheel in wheels:
        url = wheel["url"]
        if platform not in url or (arch not in url and "universal2" not in url):
            continue
        if any(s in url for s in (f"-{abi}-{abi}-", "-abi3-", "-py3-none-")):
            candidates.append(wheel)
    # Prefer Accelerate builds when both generations of macOS wheels exist.
    return sorted(candidates, key=lambda w: "macosx_14_" in w["url"], reverse=True)


def compare(info, locked, cache, packages):
    issues = []
    for name in packages:
        if name not in info["components"]:
            continue
        version = info["components"][name]["version"]
        wheels = select(locked[name, version]["wheels"], info)
        pending = [row for row in info["binaries"].values() if row["owner"] == name or row["name"].startswith(name + ".libs/") or
                   (name == "pyqt6-qt6" and row["name"].startswith("PyQt6/Qt6/"))]
        for wheel in wheels:
            if not pending:
                break
            with zipfile.ZipFile(fetch(cache, wheel["url"], wheel["hash"].removeprefix("sha256:"))) as z:
                index = {n.lower(): n for n in z.namelist()}
                for row in pending.copy():
                    member = index.get(row["name"].lower().replace("__dot__", "."))
                    if not member:
                        continue
                    data = z.read(member)
                    if sha256(data).hexdigest() == row["sha256"]:
                        method = "SHA-256"
                    elif row.get("text") and row["text"] == macho_text(data, info["architecture"]):
                        method = "Mach-O __text only"
                    else:
                        continue
                    row["wheel"] = dict(method=method, url=wheel["url"], hash=wheel["hash"], member=member)
                    pending.remove(row)
        for row in pending:
            issues.append(("REVIEW_REQUIRED", f"Check wheel provenance for {row['name']}"))
    return issues


def compare_runtime(info, cache, spec):
    """Match the managed Python payload including app-local runtimes."""
    import tarfile
    from pathlib import Path

    pending = {row["name"].lower().split("/")[-1]: row for row in info["binaries"].values()
               if row["owner"] == "cpython" or (row["owner"] == "microsoft-runtime" and "/" not in row["name"])}
    with tarfile.open(fetch(cache, spec["url"], spec["sha256"])) as tar:
        for member in tar:
            name = Path(member.name).name.lower()
            if name not in pending or not member.isfile():
                continue
            row = pending[name]
            data = tar.extractfile(member).read()
            if sha256(data).hexdigest() == row["sha256"]:
                method = "SHA-256"
            elif row.get("text") and row["text"] == macho_text(data, info["architecture"]):
                method = "Mach-O __text only"
            else:
                continue
            row["runtime"] = dict(**spec, member=member.name, method=method)
            del pending[name]
    return sorted(pending)
