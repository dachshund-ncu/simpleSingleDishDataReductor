import json
import os
from pathlib import Path
import sys

from simpleSingleDishDataReductor.__main__ import main


def check_windows_runtime():
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_module = kernel32.GetModuleHandleW
    get_module.argtypes = [wintypes.LPCWSTR]
    get_module.restype = wintypes.HMODULE
    get_path = kernel32.GetModuleFileNameW
    get_path.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    get_path.restype = wintypes.DWORD

    bundle = Path(sys._MEIPASS).resolve()
    # The bootloader searches _internal and PyQt6 registers Qt6/bin for the process.
    runtime_dirs = (bundle, bundle / "PyQt6" / "Qt6" / "bin")
    buffer = ctypes.create_unicode_buffer(32768)
    # ONNX Runtime imports four of these. QtGui also imports msvcp140_2.dll.
    for name in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        module = get_module(name)
        if not module:
            raise RuntimeError(f"Required Windows runtime DLL was not loaded: {name}")
        length = get_path(module, buffer, len(buffer))
        if not 0 < length < len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        path = Path(buffer.value).resolve()
        if path.parent not in runtime_dirs or path.name.casefold() != name:
            raise RuntimeError(f"Windows loaded {name} outside the application runtime directories: {path}")
        print(f"Windows runtime loaded from bundle: {path.relative_to(bundle)}")


def check_supplied_fits():
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace

    import numpy as np
    from astropy.io import fits

    from simpleSingleDishDataReductor.data.dataClass import dataContainter

    session = dataContainter(None, load_calibration=False)
    session.obs = SimpleNamespace(mjd=60000., scans=[SimpleNamespace(
        sourcename="external", isotime="2023-02-25T00:00:00",
        rah=6, ram=8, ras=3, decd="-0", decm=2, decs=9, AZ=13., EL=23.,
        rest=[6668.518, 6668.518], vlsr=[0., 0.], tsys=[None, None],
    )])
    session.freqTab = np.array([[6668.], [6668.]])
    session.velTab = np.array([[0.], [0.]])
    session.bbcs_used = [1, 2]
    session.finalLHC, session.finalRHC = np.array([-0.], dtype=np.float32), np.array([4.])
    session.saved_calibration = {"LHC": (1., None), "RHC": (2., None)}
    with TemporaryDirectory() as directory:
        destination = session.saveReducedDataToFits(destination=Path(directory) / "supplied.fits")
        with fits.open(destination) as hdus:
            row = hdus[1]
            if (row.header["NAXIS2"] != 1 or row.header["CALCOEF1"] != 1. or row.header["CALCOEF2"] != 2.
                    or not np.signbit(row.data["Pol 1"][0]) or row.data["Pol 2"][0] != 4.):
                raise RuntimeError("The frozen supplied FITS path changed the declared samples or calibration")

    session.finalFitRes = np.array([0.1, 0.2, 0.7])
    session.calibrate(coefficient=3.)
    session.finalFitRes = np.array([3., 6., 12.])
    np.testing.assert_array_equal(session.uncalibrate(), [1., 2., 4.])
    print("Supplied FITS and inverse calibration verified")


def smoke_test():
    from importlib.metadata import distribution
    from importlib.resources import files
    from importlib.util import find_spec

    from astropy.utils.iers import IERS_B, IERS_B_FILE
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    from simpleSingleDishDataReductor.directories import app_directories
    from simpleSingleDishDataReductor.ml.bundles import BundleManager
    from simpleSingleDishDataReductor.UI.appearance import branding_pixmap

    salsa = distribution("ncu-salsa-rt4")
    source = json.loads(salsa.read_text("direct_url.json") or "{}")
    revision = source.get("vcs_info", {}).get("commit_id")
    if not revision:
        raise RuntimeError("The frozen SALSA distribution is missing its Git revision")
    print(f"SALSA {salsa.version} at {revision}")
    check_supplied_fits()

    resources = files("simpleSingleDishDataReductor")
    for relative in ("caltabPaths.ini", "modelPaths.ini", "UI/help/reduction.html"):
        if not resources.joinpath(*relative.split("/")).read_bytes():
            raise RuntimeError(f"Missing packaged resource {relative}")
    if not len(IERS_B.open(IERS_B_FILE)):
        raise RuntimeError("Bundled IERS B table is empty")
    if find_spec("astropy.visualization") is not None:
        raise RuntimeError("The frozen build includes Astropy's optional visualization package")
    directories = app_directories()
    for path in (directories.user_config_path, directories.user_data_path, directories.user_cache_path):
        slug = path.parent if sys.platform == "win32" and path.name == "Cache" else path
        if slug.parts[-2:] != ("NCU", "ssddr") or Path(sys._MEIPASS) in path.parents:
            raise RuntimeError(f"Unexpected user directory: {path}")
        print(f"User directory: {path}")
    if sys.platform == "linux":
        for kind, path in (("CONFIG", directories.user_config_path), ("DATA", directories.user_data_path),
                           ("CACHE", directories.user_cache_path)):
            if path != Path(os.environ[f"XDG_{kind}_HOME"]) / "NCU" / "ssddr":
                raise RuntimeError(f"XDG directory override was ignored for {path}")
    # BundleManager.load validates both factory graphs and runs their CPU inference checks.
    manager = BundleManager()
    if manager.status().source != "factory":
        raise RuntimeError("Expected the factory model bundle in the smoke-test profile")
    manager.load()
    app = QApplication([sys.argv[0]])
    expected_platform = os.environ.get("QT_QPA_PLATFORM")
    if expected_platform and app.platformName() != expected_platform:
        raise RuntimeError(f"Expected Qt platform {expected_platform}, got {app.platformName()}")
    if sys.platform == "win32":
        # Exercise the private OpenBLAS libraries from both numerical wheels.
        import numpy as np
        from scipy import linalg

        matrix = [[3., 1.], [1., 2.]]
        for solve in (np.linalg.solve, linalg.solve):
            np.testing.assert_allclose(solve(matrix, [7., 4.]), [2., 1.])
        check_windows_runtime()

    def check_window():
        windows = [window for window in app.topLevelWidgets() if window.isVisible()]
        if not windows or app.windowIcon().pixmap(32, 32).isNull() or branding_pixmap().isNull():
            print("Application window, icon or NCU branding failed to load", file=sys.stderr)
            raise SystemExit(1)
        print(f"Application GUI and branding loaded using {app.platformName()}")
        app.quit()

    del sys.argv[1:]
    QTimer.singleShot(0, check_window)
    main()


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and sys.argv[1:] == ["--packaging-smoke-test"]:
        smoke_test()
    else:
        main()
