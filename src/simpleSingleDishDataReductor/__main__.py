"""Entry point for the interactive spectral reduction application."""

import argparse
import logging
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def main() -> None:
    try:
        release = version("simpleSingleDishDataReductor")
    except PackageNotFoundError:
        release = "unknown"
    parser = argparse.ArgumentParser(
        description=f"Data reduction tool for 32-m NCU RT spectral data. Version {release}."
    )
    parser.add_argument("-n", "--nocal", action="store_true", help="disable automatic calibration by default")
    parser.add_argument("-f", "--onoff", action="store_true", help="do an on-off reduction instead of a frequency-switch")
    parser.add_argument("archives", nargs="*", metavar="archive", help=".tar.bz2 observation archives")
    args = parser.parse_args()

    from PyQt6.QtWidgets import QApplication
    from .UI.mainWindowWidget import mainWindowWidget

    logging.basicConfig(level=logging.INFO)
    app = QApplication.instance() or QApplication(sys.argv)
    _window = mainWindowWidget(
        software_path=str(Path(__file__).parent),
        target_filenames=args.archives,
        is_on_off=args.onoff,
        calibrate=not args.nocal,
    )
    app.exec()


if __name__ == "__main__":
    main()
