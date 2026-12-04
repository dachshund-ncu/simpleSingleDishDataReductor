from importlib.metadata import distribution, packages_distributions
from pathlib import Path
import sys
import sysconfig

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

spec_dir = Path(SPECPATH)
root = spec_dir.parents[1]
package = "simpleSingleDishDataReductor"
src = root / "src" / package

datas = copy_metadata(package)
for pattern in ("*.ini", "UI/styles/*.qss", "UI/icons/**/*.svg", "UI/branding/*",
                "UI/help/*.html", "ml/factory/*"):
    datas.extend((str(path), str(Path(package) / path.parent.relative_to(src)))
                 for path in src.glob(pattern) if path.is_file())
datas += collect_data_files("barycorrpy", includes=["data/hip2.dat"])
datas += collect_data_files("astroquery", includes=["CITATION", "simbad/data/*.json"])

a = Analysis(
    [str(spec_dir / "entry.py")],
    pathex=[str(root / "src")],
    datas=datas,
    hookspath=[str(spec_dir / "hooks")],
    excludes=["torch", "tensorflow", "IPython", "jupyter", "notebook", "pytest", "_pytest",
              "py", "pluggy", "iniconfig",
              "tkinter", "matplotlib", "setuptools", "numpy.tests", "scipy.tests",
              "pandas.tests", "onnxruntime.datasets", "onnxruntime.transformers",
              "onnxruntime.quantization"],
)

# Keep wheel libraries private and let RPM resolve Fedora's system libraries.
a.exclude_system_libraries()
platform_plugins = {"libqxcb.so", "libqwayland.so", "libqoffscreen.so", "libqminimal.so"}
unused_plugins = {"libqgtk3.so", "libqtiff.so"}
a.binaries = [
    entry for entry in a.binaries
    if ("/plugins/platforms/" not in entry[0] or Path(entry[0]).name in platform_plugins)
    and Path(entry[0]).name not in unused_plugins
]

# Collect notices from wheels represented in the bundle, including Qt and SIP,
# which share PyQt6's import namespace.
owners = packages_distributions()
modules = {name.split(".")[0] for name, *_ in a.pure}
modules |= {path.split("/")[0].split(".")[0] for path, *_ in a.binaries + a.datas}
projects = {project for module in modules for project in owners.get(module, ())}
projects.update(("PyQt6", "PyQt6-Qt6", "PyQt6-sip"))
notices = [
    ("licenses/SSDDR/LICENSE", str(root / "LICENSE"), "DATA"),
    ("licenses/SSDDR/Lucide-LICENSE", str(src / "UI/icons/lucide/LICENSE"), "DATA"),
    ("licenses/SSDDR/Font-Awesome-CC-BY-4.0", str(root / "packaging/linux/Font-Awesome-CC-BY-4.0"), "DATA"),
]
for directory in ("UI/branding", "ml/factory"):
    notices.extend((f"licenses/SSDDR/{Path(directory).name}/{path.name}", str(path), "DATA")
                   for path in (src / directory).glob("*.md"))
    notices.extend((f"licenses/SSDDR/{Path(directory).name}/{path.name}", str(path), "DATA")
                   for path in (src / directory).glob("LICENSE*"))
for project in sorted(projects):
    dist = distribution(project)
    project = dist.metadata["Name"]
    for path in dist.files or ():
        is_notice = path.name.upper().startswith(
            ("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTYNOTICES", "AUTHORS")
        ) or any(part.lower() == "licenses" for part in path.parts[:-1])
        if ".." not in path.parts and not path.is_absolute() and is_notice:
            source = dist.locate_file(path)
            if source.is_file():
                notices.append((f"licenses/{project}/{path}", str(source), "DATA"))

# CPython's stdlib retains its full license in managed Python and system builds.
python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
if not python_license.is_file():
    python_license = Path(sys.base_prefix) / "LICENSE"
notices.append(("licenses/CPython/LICENSE", str(python_license), "DATA"))

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ssddr", console=True,
          strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, notices, strip=False, upx=False, name="ssddr")
