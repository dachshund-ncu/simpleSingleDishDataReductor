import json
import os
from pathlib import Path
import sys

from simpleSingleDishDataReductor.__main__ import main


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
