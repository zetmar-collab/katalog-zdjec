import logging
import os
import sys

os.environ.setdefault('QT_LOGGING_RULES', 'qt.qpa.wayland=false')
logging.getLogger('exifread').setLevel(logging.CRITICAL)

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from gui.main_window import MainWindow


def _show_crash(kind, value, trace):
    """Bez tego PyQt5 zamyka aplikację przy każdym nieobsłużonym błędzie."""
    logging.getLogger(__name__).error('nieobsłużony błąd', exc_info=(kind, value, trace))
    if QApplication.instance():
        QMessageBox.critical(None, "Nieoczekiwany błąd", f"{kind.__name__}: {value}")


def main():
    sys.excepthook = _show_crash
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("Katalog Zdjęć")
    app.setOrganizationName("PhotoCatalog")

    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
