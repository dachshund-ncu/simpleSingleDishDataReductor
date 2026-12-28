"""Recheck existing GitHub Actions installers on disposable native runners."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def check(path, expected):
    with path.open('rb') as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected digest for {path}")


def windows(work, installer):
    app = work / "installed"
    run(installer, "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES", f"/DIR={app}")
    try:
        wheel = work / "qt.whl"
        urllib.request.urlretrieve(
            "https://files.pythonhosted.org/packages/fa/f1/70e83c23bf897c7f5025aa100482f482038ef70232dc27b407659d941fbf/"
            "pyqt6_qt6-6.11.1-py3-none-win_amd64.whl", wheel)
        check(wheel, "7486c80512e823f2d3087e67f854f0556b345f4368040a853c8dc4d30fd3fe69")
        base = app / "_internal"
        with zipfile.ZipFile(wheel) as archive:
            for path in (base / "PyQt6/Qt6").rglob("*.dll"):
                if path.name.startswith("Qt6") or "plugins" in path.parts:
                    path.write_bytes(archive.read(path.relative_to(base).as_posix()))
                    print(path)
        run(sys.executable, "packaging/verify_frozen.py", app / "ssddr.exe")
    finally:
        run(next(app.glob("unins*.exe")), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES")


def macos(work, image):
    mount = work / "volume"
    app = work / "SSDDR.app"
    run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
    try:
        run("ditto", mount / app.name, app)
    finally:
        run("hdiutil", "detach", mount)
    run("codesign", "--verify", "--deep", "--strict", app)
    framework = app / "Contents/Frameworks/PyQt6/Qt6/lib/QtSvg.framework"
    binary = framework / "Versions/A/QtSvg"
    # Change a load command while preserving the original Qt ABI.
    run("install_name_tool", "-add_rpath", "@loader_path/ssddr-replacement-test", binary)
    run("otool", "-l", binary)
    run("codesign", "--force", "--sign", "-", framework)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    run(sys.executable, "packaging/verify_frozen.py", app / "Contents/MacOS/ssddr")


if __name__ == "__main__":
    item = json.loads(Path(__file__).with_name("replay.json").read_text())[sys.argv[1]]
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        installer = work / Path(item["name"]).name
        with installer.open("wb") as stream:
            run("gh", "api", f"repos/{{owner}}/{{repo}}/actions/artifacts/{int(item['id'])}/zip", stdout=stream)
        os.environ.pop("GH_TOKEN", None)
        check(installer, item["digest"].removeprefix("sha256:"))
        (windows if sys.platform == "win32" else macos)(work, installer)
