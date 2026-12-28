from importlib.metadata import distribution, packages_distributions
import json
import os
from pathlib import Path
import platform
import ssl
import sys
import sysconfig
import zlib

from PyInstaller.config import CONF
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

spec_dir = Path(SPECPATH)
root = spec_dir.parents[1]
package = "simpleSingleDishDataReductor"
src = root / "src" / package

datas = copy_metadata(package) + copy_metadata("ncu-salsa-rt4")
for pattern in ("*.ini", "UI/styles/*.qss", "UI/icons/**/*.svg", "UI/branding/*",
                "UI/help/*.html", "ml/factory/*"):
    datas.extend((str(path), str(Path(package) / path.parent.relative_to(src)))
                 for path in src.glob(pattern) if path.is_file())
# SALSA reads its transition registry at runtime for RAW input and FITS export.
registry = collect_data_files("ncu_salsa_rt4", includes=["configs/transitions.yaml"])
if len(registry) != 1:
    raise SystemExit("Expected the installed SALSA transition registry (configs/transitions.yaml)")
datas += registry
datas += collect_data_files("barycorrpy", includes=["data/hip2.dat"])
datas += collect_data_files("astroquery", includes=["CITATION", "simbad/data/*.json"])
datas.append((str(root / "README.md"), "documentation"))

a = Analysis(
    [str(spec_dir / "entry.py")],
    pathex=[str(root / "src")],
    datas=datas,
    hookspath=[str(spec_dir / "hooks")],
    runtime_hooks=[str(spec_dir / "hooks" / "pyi_rth_windows_stdio.py")] if sys.platform == "win32" else [],
    # Astropy WCS has an optional plotting import. On Windows, DLL discovery
    # imports analyzed packages, including wcsaxes unless visualization is excluded.
    excludes=["astropy.visualization",
              "torch", "tensorflow", "IPython", "jupyter", "notebook", "pytest", "_pytest",
              "py", "pluggy", "iniconfig",
              "tkinter", "matplotlib", "setuptools", "numpy.tests", "scipy.tests",
              "pandas.tests", "onnxruntime.datasets", "onnxruntime.transformers",
              "onnxruntime.quantization"],
)

if sys.platform == "win32":
    # Avoid inheriting OpenSSL from unrelated software on the runner PATH.
    for index, (dest, source, kind) in enumerate(a.binaries):
        if dest.lower() in ("libssl-3-x64.dll", "libcrypto-3-x64.dll"):
            managed = Path(sys.base_prefix) / "DLLs" / dest
            if not managed.is_file():
                raise SystemExit(f"Missing managed Python dependency: {dest}")
            a.binaries[index] = (dest, str(managed), kind)

if sys.platform == "linux":
    # Keep wheel libraries private and let the native package resolve system libraries.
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
    ("licenses/THIRD_PARTY_NOTICES.md", str(root / "THIRD_PARTY_NOTICES.md"), "DATA"),
    ("licenses/SSDDR/LICENSE", str(root / "LICENSE"), "DATA"),
    ("licenses/SSDDR/Lucide-LICENSE", str(src / "UI/icons/lucide/LICENSE"), "DATA"),
    ("licenses/SSDDR/Font-Awesome-CC-BY-4.0", str(root / "packaging/linux/Font-Awesome-CC-BY-4.0"), "DATA"),
    ("licenses/SSDDR/CC-BY-4.0", str(root / "packaging/licenses/CC-BY-4.0"), "DATA"),
]
for directory in ("UI/branding", "ml/factory"):
    notices.extend((f"licenses/SSDDR/{Path(directory).name}/{path.name}", str(path), "DATA")
                   for path in (src / directory).glob("*.md"))
    notices.extend((f"licenses/SSDDR/{Path(directory).name}/{path.name}", str(path), "DATA")
                   for path in (src / directory).glob("LICENSE*"))
distributions = {}
for project in sorted(projects, key=str.casefold):
    dist = distribution(project)
    project = dist.metadata["Name"]
    if project == package:
        continue
    paths = []
    for path in dist.files or ():
        name = path.name.upper()
        is_notice = name.startswith(
            ("LICENSE", "LICENCE", "COPYING", "NOTICE", "THIRDPARTYNOTICES", "COPYRIGHT", "AUTHORS")
        ) or name.endswith(("_LICENSE", "_LICENCE", "_LICENSE.MD", "_LICENSE.TXT")) or name.startswith(
            "CC-BY LICENSE"
        ) or any(part.lower() == "licenses" for part in path.parts[:-1])
        if ".." not in path.parts and not path.is_absolute() and is_notice:
            source = dist.locate_file(path)
            if source.is_file():
                paths.append(f"{project}/{path}")
                notices.append((f"licenses/{paths[-1]}", str(source), "DATA"))
    distributions[project] = {"version": dist.version, "notices": sorted(paths)}

# These embedded components are absent from their wheel's notice files (or,
# for the bootloader and runtime hooks, are not discovered as imports).
supplements = {
    "barycorrpy": ("PINT",),
    "cryptography": ("OpenSSL-3.5",),
    "fitsio": ("CFITSIO-4.6.4",),
    "flatbuffers": ("flatbuffers-25.12.19",),
    "PyYAML": ("libyaml-0.2.5",),
    "webencodings": ("webencodings-0.5.1",),
    "PyInstaller": ("PyInstaller-6.21.0",),
}
binary_paths = sorted(path for path, *_ in a.binaries)
if any(Path(path).name == "QtPdf" or Path(path).name.startswith(("libQt6Pdf", "Qt6Pdf"))
       for path in binary_paths):
    supplements["PyQt6-Qt6"] = ("Qt-PDF-6.11.0",)
if any(Path(path).name == "libicuuc.so.73" for path in binary_paths):
    supplements["PyQt6-Qt6"] = supplements.get("PyQt6-Qt6", ()) + ("ICU-73.2",)
if any(Path(path).name.startswith("libquadmath") for path in binary_paths):
    notices.append(("licenses/GCC/LGPL-2.1", str(root / "packaging/licenses/LGPL-2.1"), "DATA"))
if any(Path(path).name.endswith(".so.1.0.6") and Path(path).name.startswith("libbz2")
       for path in binary_paths):
    supplements["fitsio"] += ("bzip2-1.0.6",)
hooks = "pyinstaller-hooks-contrib"
if any(Path(source).parent.parent.name == "_pyinstaller_hooks_contrib" for _, source, _ in a.scripts):
    supplements[hooks] = ("PyInstaller-hooks-contrib-2026.10",)

for project, filenames in supplements.items():
    if project not in distributions:
        if project not in ("PyInstaller", hooks):
            continue
        distributions[project] = {"version": distribution(project).version, "notices": []}
    for filename in filenames:
        path = f"{project}/{filename}"
        notices.append((f"licenses/{path}", str(root / "packaging/licenses" / filename), "DATA"))
        distributions[project]["notices"].append(path)

# Managed Python stores the license in the standard library or at its root.
python_license = next(
    (directory / name for directory in (Path(sysconfig.get_path("stdlib")), Path(sys.base_prefix))
     for name in ("LICENSE.txt", "LICENSE") if (directory / name).is_file()),
    None,
)
if python_license is None:
    raise SystemExit("Could not locate the bundled CPython runtime license")
notices.append(("licenses/CPython/LICENSE", str(python_license), "DATA"))
if ssl.OPENSSL_VERSION.startswith("OpenSSL 3.5."):
    notices.append(("licenses/CPython/OpenSSL-3.5", str(root / "packaging/licenses/OpenSSL-3.5"), "DATA"))
if zlib.ZLIB_RUNTIME_VERSION == "1.3.2":
    notices.append(("licenses/CPython/zlib-1.3.2", str(root / "packaging/licenses/zlib-1.3.2"), "DATA"))

inventory = Path(CONF["workpath"]) / "bundle-inventory.json"
managed_build = Path(sys.base_prefix) / "BUILD"
inventory.write_text(json.dumps({
    "ssddr": distribution(package).version,
    "python": platform.python_version(),
    "python_build": managed_build.read_text(encoding="utf-8").strip() if managed_build.is_file() else None,
    "python_openssl": ssl.OPENSSL_VERSION,
    "python_zlib": zlib.ZLIB_RUNTIME_VERSION,
    "platform": sys.platform,
    "architecture": os.environ.get("SSDDR_TARGET_ARCH", platform.machine()),
    "distributions": distributions,
    "native_paths": binary_paths,
}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
notices.append(("licenses/bundle-inventory.json", str(inventory), "DATA"))

pyz = PYZ(a.pure)
exe_options = {}
if sys.platform == "win32":
    icon_dir = Path(os.environ["SSDDR_ICON_DIR"])
    exe_options.update(icon=str(icon_dir / "ssddr.ico"), version=str(icon_dir / "version.txt"),
                       hide_console="hide-early")
elif sys.platform == "darwin":
    exe_options["target_arch"] = os.environ["SSDDR_TARGET_ARCH"]

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ssddr", console=True,
          strip=False, upx=False, **exe_options)
coll = COLLECT(exe, a.binaries, a.datas, notices, strip=False, upx=False, name="ssddr")
if sys.platform == "darwin":
    BUNDLE(coll, name="SSDDR.app", icon=str(Path(os.environ["SSDDR_ICON_DIR"]) / "ssddr.icns"),
           bundle_identifier="pl.umk.astro.ssddr", version=distribution(package).version,
           info_plist={"CFBundleName": "SSDDR", "CFBundleVersion": distribution(package).version,
                       "LSBackgroundOnly": False, "NSHighResolutionCapable": True,
                       "LSMinimumSystemVersion": "15.0"})
