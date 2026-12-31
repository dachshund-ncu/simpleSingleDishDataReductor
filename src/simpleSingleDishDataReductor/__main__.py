"""Entry point for the interactive spectral reduction application."""

import argparse
import logging
import sys
from pathlib import Path

from .application import APP_NAME, DESKTOP_ID, application_release


def main() -> None:
    if sys.argv[1:2] == ["--headless"]:
        from .headless import main as headless_main

        raise SystemExit(headless_main(sys.argv[2:]))

    release = application_release()
    parser = argparse.ArgumentParser(
        description=f"Data reduction tool for 32-m NCU RT spectral data. Version {release}."
    )
    parser.add_argument("--version", action="version", version=release)
    parser.add_argument("--headless", action="help", help="run headless commands (use --headless --help)")
    parser.add_argument("-n", "--nocal", action="store_true", help="disable automatic calibration by default")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("-f", "--onoff", dest="mode", action="store_const", const="on-off")
    modes.add_argument("--mode", choices=("auto", "frequency-switch", "on-off"), default="auto")
    parser.add_argument("archives", nargs="*", metavar="archive", help=".tar.bz2 observation archives")
    args = parser.parse_args()

    from .data.mode import MODES
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from .UI.icons import application_icon
    from .UI.mainWindowWidget import mainWindowWidget
    from .data.workspace_history import WorkspaceHistory

    logging.basicConfig(level=logging.INFO)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setWindowIcon(application_icon())
    if sys.platform == "linux":
        app.setApplicationName(DESKTOP_ID)
        app.setDesktopFileName("ssddr" if getattr(sys, "frozen", False) else DESKTOP_ID)
        app.setApplicationDisplayName(APP_NAME)
    _window = mainWindowWidget(
        software_path=str(Path(__file__).parent),
        target_filenames=args.archives,
        is_on_off=MODES[args.mode or "auto"],
        calibrate=not args.nocal,
        history=WorkspaceHistory(),
    )
    QTimer.singleShot(0, _window.start_calibration_updates)
    QTimer.singleShot(0, _window.check_model_updates)
    QTimer.singleShot(0, _window.check_application_updates)
    app.exec()


if __name__ == "__main__":
    main()
