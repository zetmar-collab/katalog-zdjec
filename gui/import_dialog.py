"""Wybór źródła importu. Samym importem zajmuje się okno główne."""
import sys
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout,
)

from core.devices import find_removable_devices


class ImportDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Importuj zdjęcia z urządzenia")
        self.resize(560, 360)
        self.source = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Wykryte urządzenia:"))
        self._list = QListWidget()
        self._list.itemActivated.connect(lambda _: self._accept_selected())
        self._list.currentItemChanged.connect(self._update_buttons)
        layout.addWidget(self._list)

        if sys.platform == 'win32':
            hint = QLabel("Telefon podłączony kablem (tryb MTP) nie ma litery dysku. "
                          "Skopiuj najpierw zdjęcia na komputer i wskaż ten folder.")
            hint.setWordWrap(True)
            layout.addWidget(hint)

        row = QHBoxLayout()
        refresh = QPushButton("Odśwież")
        refresh.clicked.connect(self._refresh)
        browse = QPushButton("Wskaż folder ręcznie…")
        browse.clicked.connect(self._browse)
        self._import_btn = QPushButton("Importuj")
        self._import_btn.clicked.connect(self._accept_selected)
        close = QPushButton("Anuluj")
        close.clicked.connect(self.reject)
        row.addWidget(refresh)
        row.addWidget(browse)
        row.addStretch()
        row.addWidget(self._import_btn)
        row.addWidget(close)
        layout.addLayout(row)
        self._refresh()

    def _refresh(self):
        self._list.clear()
        devices = find_removable_devices()
        for device in devices:
            item = QListWidgetItem(f"{device['name']}  [{device['type']}]\n  {device['path']}")
            item.setData(Qt.UserRole, device['path'])
            self._list.addItem(item)
        if not devices:
            item = QListWidgetItem("Nie wykryto żadnych urządzeń")
            item.setFlags(Qt.NoItemFlags)
            self._list.addItem(item)
        self._update_buttons()

    def _update_buttons(self, *_):
        item = self._list.currentItem()
        self._import_btn.setEnabled(bool(item and item.data(Qt.UserRole)))

    def _accept_selected(self):
        item = self._list.currentItem()
        if item and item.data(Qt.UserRole):
            self.source = Path(item.data(Qt.UserRole))
            self.accept()

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Wybierz folder źródłowy", str(Path.home()))
        if folder:
            self.source = Path(folder)
            self.accept()
