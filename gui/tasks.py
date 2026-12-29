"""Zadanie w tle z własnym połączeniem do bazy."""
import logging

from PyQt5.QtCore import QThread, pyqtSignal

from core.database import connect

log = logging.getLogger(__name__)


class Task(QThread):
    """Uruchamia function(conn, report, should_stop). Wynik czytamy po `finished`."""
    progress = pyqtSignal(int, int, str)

    def __init__(self, db_path, function, parent=None):
        super().__init__(parent)
        self._db_path = db_path
        self._function = function
        self.result = None
        self.error = None

    def run(self):
        try:
            conn = connect(self._db_path)
            try:
                self.result = self._function(conn, self.progress.emit, self.isInterruptionRequested)
                conn.commit()
            finally:
                conn.close()
        except Exception as e:
            log.exception('zadanie w tle')
            self.error = str(e)
