"""Exercise a frozen SSDDR executable from an isolated profile outside the checkout."""

import argparse
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import tomllib

from release_assets import ROOT, read_version


def write_diagnostic(text, stream):
    # Callers can supply legacy text streams. Keep unencodable characters visible.
    if encoding := getattr(stream, "encoding", None):
        text = text.encode(encoding, errors="backslashreplace").decode(encoding)
    stream.write(text)
    stream.flush()


def verify_licenses(directory):
    inventory = json.loads((directory / "bundle-inventory.json").read_text(encoding="utf-8"))
    if inventory["ssddr"] != read_version() or inventory["platform"] != sys.platform:
        raise RuntimeError("License inventory does not match the application version and platform")
    required = {
        "THIRD_PARTY_NOTICES.md", "CPython/LICENSE", "SSDDR/LICENSE", "SSDDR/Lucide-LICENSE",
        "SSDDR/Font-Awesome-CC-BY-4.0", "SSDDR/CC-BY-4.0",
        "SSDDR/branding/RT4SVPP-LICENSE.md", "SSDDR/factory/LICENSE.txt", "SSDDR/factory/ATTRIBUTION.md",
        "barycorrpy/PINT", "fitsio/CFITSIO-4.6.4",
    }
    projects = {name.lower().replace("_", "-"): entry for name, entry in inventory["distributions"].items()}
    for name in ("pyqt6", "pyqt6-qt6", "pyqt6-sip", "pyinstaller", "barycorrpy", "fitsio", "certifi",
                 "ncu-salsa-rt4", "numpy", "scipy", "pandas", "astropy", "astroquery", "pyqtgraph", "onnxruntime"):
        if not projects.get(name, {}).get("notices"):
            raise RuntimeError(f"No bundled notices recorded for {name}")
    for entry in projects.values():
        required.update(entry["notices"])
    if any(Path(path).name.startswith("libquadmath") for path in inventory["native_paths"]):
        required.add("GCC/LGPL-2.1")
    if any(Path(path).name == "QtPdf" or Path(path).name.startswith(("libQt6Pdf", "Qt6Pdf"))
           for path in inventory["native_paths"]):
        required.add("PyQt6-Qt6/Qt-PDF-6.11.0")
    for relative in sorted(required):
        path = directory / relative
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Missing bundled license resource: {path}")
    print("Bundled license resources verified")


def verify(executable, platform, astronomy, cache):
    with (ROOT / "uv.lock").open("rb") as stream:
        [salsa] = [item for item in tomllib.load(stream)["package"] if item["name"] == "ncu-salsa-rt4"]
    salsa_source = salsa["source"]["git"]
    salsa_revision = salsa_source.rsplit("#", 1)[1]
    salsa_version = salsa["version"]
    with tempfile.TemporaryDirectory(prefix="ssddr-smoke-") as directory:
        work = Path(directory)
        env = os.environ.copy()
        if sys.platform == "win32":
            # Windows os.environ normalizes keys, but its plain dict copy does not.
            env = {key.upper(): value for key, value in env.items()}
            root = env.get("SYSTEMROOT", "")
            system_root = PureWindowsPath(root)
            if not system_root.is_absolute() or os.pathsep in root:
                raise RuntimeError("The Windows smoke test requires an absolute SYSTEMROOT containing one directory.")
            env["PATH"] = os.pathsep.join((str(system_root / "System32"), str(system_root)))
        for key in ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                    "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "VIRTUAL_ENV"):
            env.pop(key, None)
        env.update(HOME=str(work), USERPROFILE=str(work), XDG_CONFIG_HOME=str(work / "config"),
                   XDG_DATA_HOME=str(work / "data"), XDG_CACHE_HOME=str(work / "cache"),
                   QT_QPA_PLATFORM=platform, PYTHONNOUSERSITE="1")
        if cache:
            shutil.copytree(cache / "astropy", work / "cache" / "astropy")
        (work / "cache" / "astropy").mkdir(parents=True, exist_ok=True)
        config = work / "config" / "astropy"
        config.mkdir(parents=True)

        def run(*arguments):
            result = subprocess.run([str(executable), *map(str, arguments)], cwd=work, env=env,
                                    capture_output=True, text=True, encoding="utf-8", errors="backslashreplace",
                                    timeout=180)
            write_diagnostic(result.stdout, sys.stdout)
            write_diagnostic(result.stderr, sys.stderr)
            return result

        models_status = ("--headless", "models", "status")
        for arguments, expected in (
            (("--version",), read_version()),
            (("--help",), "usage:"),
            (models_status, "Factory model bundle"),
            (("--packaging-smoke-test",), f"SALSA {salsa_version} at {salsa_revision}"),
        ):
            result = run(*arguments)
            result.check_returncode()
            if expected not in result.stdout or (arguments == ("--version",) and result.stdout.strip() != expected):
                raise RuntimeError(f"Expected {expected!r} from {arguments}")
            if arguments == models_status and " · schema " not in result.stdout:
                raise RuntimeError("The frozen model status did not emit its UTF-8 separator")
            if arguments == ("--packaging-smoke-test",):
                for check in ("Application GUI and branding loaded", "Supplied FITS and inverse calibration verified"):
                    if check not in result.stdout:
                        raise RuntimeError(f"The frozen application did not report {check!r}")

        if astronomy == "skip" and not cache:
            print("Observational smoke test requires IERS B and DE430. Use --astronomy prepare or set SSDDR_ASTROPY_CACHE.")
            return

        result = run("--headless", "prepare-astronomy")
        if astronomy == "if-available" and "Could not prepare astronomy data:" in result.stderr:
            print("IERS B or DE430 could not be downloaded. Skipping observational FITS smoke test.")
            return
        result.check_returncode()

        # Astropy consults the cache configured for this process. Disable internet
        # and IERS refresh for the observational reduction after populating it.
        (config / "astropy.cfg").write_text(
            "[utils.data]\nallow_internet = False\n[utils.iers.iers]\nauto_download = False\n", encoding="ascii"
        )
        archive = ROOT / "tests" / "sample_data" / "g30p398_20160517.tar.bz2"
        output = work / "reduction.fits"
        run("--headless", archive, output, "--bbcs", "3", "2", "--accept", "1",
            "--baseline", "100", "300", "--allow-grid-mismatch").check_returncode()
        with output.open("rb") as fits:
            if fits.read(9) != b"SIMPLE  =":
                raise RuntimeError("Offline reduction did not produce a FITS file")
        print("Representative FITS reduction passed")


def main():
    for stream in (sys.stdout, sys.stderr):
        if reconfigure := getattr(stream, "reconfigure", None):
            reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--qt-platform", default={"win32": "windows", "darwin": "cocoa"}.get(sys.platform, "offscreen"))
    parser.add_argument("--astronomy", choices=("skip", "if-available", "prepare"), default="skip")
    parser.add_argument("--licenses", type=Path, help="verify notices in this installed license directory")
    args = parser.parse_args()
    if args.licenses:
        verify_licenses(args.licenses)
    cache = os.getenv("SSDDR_ASTROPY_CACHE")
    verify(args.executable.absolute(), args.qt_platform, args.astronomy, Path(cache) if cache else None)


if __name__ == "__main__":
    main()
