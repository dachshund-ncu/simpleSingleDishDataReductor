"""Qt adapter for the headless calibration refresh."""

import logging

from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)


class CalibrationUpdate(QThread):
    completed = pyqtSignal(object, str)

    def __init__(self, cache, parent):
        super().__init__(parent)
        self.cache = cache

    def run(self):
        try:
            tables = self.cache.refresh()
        except Exception as exc:
            logger.exception("Could not refresh calibration tables")
            self.completed.emit(None, str(exc))
        else:
            self.completed.emit(tables, "")
