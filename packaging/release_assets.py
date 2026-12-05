"""Read the application version and validate the installer set for an Actions run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
LINUX_RUNNER = "ubuntu-24.04"
TARGETS = {
    "ubuntu22.04": (LINUX_RUNNER, "linux", "ssddr-{version}-ubuntu22.04-amd64.deb"),
    "ubuntu24.04": (LINUX_RUNNER, "linux", "ssddr-{version}-ubuntu24.04-amd64.deb"),
    "ubuntu26.04": (LINUX_RUNNER, "linux", "ssddr-{version}-ubuntu26.04-amd64.deb"),
    "fedora44": (LINUX_RUNNER, "linux", "ssddr-{version}-1.fc44.x86_64.rpm"),
    "fedora45": (LINUX_RUNNER, "linux", "ssddr-{version}-1.fc45.x86_64.rpm"),
    "windows-x86_64": ("windows-2025", "windows", "ssddr-{version}-windows-x86_64-setup.exe"),
    "macos-arm64": ("macos-15", "macos", "ssddr-{version}-macos-arm64.dmg"),
    "macos-x86_64": ("macos-15-intel", "macos", "ssddr-{version}-macos-x86_64.dmg"),
}


def read_version():
    with (ROOT / "pyproject.toml").open("rb") as project:
        version = tomllib.load(project)["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", version):
        raise ValueError(f"Expected a two- or three-part numeric project version, got {version!r}")
    return version


def installer_name(target, version):
    return TARGETS[target][2].format(version=version)


def generate_checksums(directory, output, version):
    expected = {installer_name(target, version) for target in TARGETS}
    actual = {entry.name for entry in directory.iterdir()}
    if expected != actual:
        raise ValueError(f"Missing installers: {sorted(expected - actual)}. "
                         f"Unexpected files: {sorted(actual - expected)}.")
    lines = []
    for name in sorted(expected):
        path = directory / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Expected a nonempty regular file: {path}")
        with path.open("rb") as package:
            lines.append(f"{hashlib.file_digest(package, 'sha256').hexdigest()}  {name}\n")
    output.write_bytes("".join(lines).encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version")
    name = commands.add_parser("name")
    name.add_argument("target", choices=TARGETS)
    commands.add_parser("ci")
    sums = commands.add_parser("checksums")
    sums.add_argument("installers", type=Path)
    sums.add_argument("output", type=Path)
    args = parser.parse_args()
    version = read_version()

    if args.command == "ci":
        if os.getenv("GITHUB_REF_TYPE") == "tag":
            tag = os.environ["GITHUB_REF_NAME"]
            if tag not in (version, f"v{version}"):
                parser.error(f"Tag {tag!r} does not match pyproject.toml version {version}")
        matrix = [
            {"target": target, "runner": runner, "platform": system,
             "installer": installer_name(target, version)}
            for target, (runner, system, _) in TARGETS.items()
        ]
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"version={version}", file=output)
            print(f"matrix={json.dumps({'include': matrix})}", file=output)
    elif args.command == "version":
        print(version)
    elif args.command == "name":
        print(installer_name(args.target, version))
    else:
        generate_checksums(args.installers, args.output, version)


if __name__ == "__main__":
    main()
