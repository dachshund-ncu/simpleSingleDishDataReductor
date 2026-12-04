"""Qt adapter for the headless calibration cache."""

import logging

from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)


class CalibrationUpdate(QThread):
    completed = pyqtSignal(object, str)

    def __init__(self, cache, parent, *, prepared_import=None, automatic=False):
        super().__init__(parent)
        self.cache = cache
        self.prepared_import = prepared_import
        self.automatic = automatic
        self.next_check = None

    def run(self):
        try:
            if self.automatic:
                self.next_check = self.cache.refresh_if_due()
                return
            tables = (self.cache.refresh() if self.prepared_import is None
                      else self.cache.publish_import(self.prepared_import))
        except Exception as exc:
            logger.exception("Could not update calibration tables")
            if not self.automatic:
                self.completed.emit(None, str(exc))
        else:
            self.completed.emit(tables, "")
