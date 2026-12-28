"""Resolve source requirements separately from permission to publish the outputs."""
import json
from hashlib import sha256
from pathlib import Path
import tarfile
import tomllib

from collect import digest, encode, key
from sources import archive, checkout, fetch, git, tree

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
APP_PATHS = ["src", "packaging", "scripts", "LICENSE", "AGENTS.md", "README.md",
             "THIRD_PARTY_NOTICES.md", "pyproject.toml", "uv.lock", ".python-version", ".github/workflows"]


def resolve(project, revision):
    files = tree(project, revision, APP_PATHS)
    version = tomllib.loads(files["pyproject.toml"][0].decode())["project"]["version"]
    packages = tomllib.loads(files["uv.lock"][0].decode())["package"]
    locked = {(key(p["name"]), p["version"]): p for p in packages}
    if ("simplesingledishdatareductor", version) not in locked:
        raise ValueError("Lock and project version disagree")
    return version, files, locked


def prepare(revision, out, cache, policy):
    version, files, locked = resolve(PROJECT, revision)
    prefix = f"ssddr-{version}"
    out.mkdir(parents=True, exist_ok=True)
    manifest = dict(version=version, revision=revision, timestamp=int(git(PROJECT, "show", "-s", "--format=%ct", revision)),
                    sources={}, errors=[], lock_sha256=sha256(files["uv.lock"][0]).hexdigest())
    sources = manifest["sources"]
    groups = {"third-party": {}, "application": {}, "runtime": {}}
    for path, data in files.items():
        groups["application"][f"{prefix}/{path}"] = data
    for name, paths in policy["git"].items():
        [package] = [p for (n, _), p in locked.items() if n == name]
        url = package["source"]["git"]
        repo, commit = checkout(cache, url)
        selection = tree(repo, commit, paths)
        group = "application" if name == "barycorrpy" else "third-party"
        folder = f"{name}-{commit}"
        groups[group].update({f"{folder}/{k}": v for k, v in selection.items()})
        sources[name] = dict(origin=url, group=group, folder=folder, revision=commit,
                             files={k: sha256(v[0]).hexdigest() for k, v in selection.items()})
    downloads = dict(policy["sources"])
    for name in policy["sdists"]:
        [package] = [p for (n, _), p in locked.items() if n == name]
        sdist = package.get("sdist")
        if not sdist:
            manifest["errors"].append(f"Missing locked source for {name}")
            continue
        downloads[sdist["url"].split("/")[-1]] = dict(group="pypi", url=sdist["url"],
                                                       sha256=sdist["hash"].removeprefix("sha256:"))
    for name, spec in sorted(downloads.items()):
        group = "runtime" if spec["group"] == "gcc" else "third-party"
        path = fetch(cache, spec["url"], spec["sha256"])
        sources[name] = dict(**spec, archive=group)
        groups[group][name] = (path, False)
        if name.startswith("fitsio-"):
            with tarfile.open(path) as tar:
                [cfitsio] = [m for m in tar if "/cfitsio-" in m.name and m.name.endswith(".tar.gz")]
                sources[name]["embedded"] = {cfitsio.name: sha256(tar.extractfile(cfitsio).read()).hexdigest()}
    # Keep permission-sensitive files available locally at their exact build paths.
    held = {n: groups["application"].pop(n) for n in list(groups["application"])
            if n.endswith((".onnx", "/hip2.dat", "/deathstardeleter.svg", "/logo-umk-en.png"))}
    for path, data in held.items():
        group = "models" if path.endswith(".onnx") else "resources"
        groups.setdefault(group, {})[path] = data
    manifest["resources"] = {n: sha256(v[0]).hexdigest() for n, v in held.items()}
    manifest["archives"] = {}
    for group, entries in groups.items():
        suffix = group if group in ("models", "resources") else f"{group}-sources"
        dest = out / f"{prefix}-{suffix}.tar.gz"
        archive(dest, entries)
        if dest.stat().st_size >= 2**31:
            raise ValueError(f"Split {dest.name} below the GitHub asset limit")
        manifest["archives"][group] = dict(name=dest.name, sha256=digest(dest), files=len(entries))
    (out / f"{prefix}-source-manifest.json").write_bytes(encode(manifest))
    return manifest


if __name__ == "__main__":
    import sys
    prepare(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), json.loads((HERE / "policy.json").read_bytes()))
