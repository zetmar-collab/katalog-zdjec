"""Wyszukiwarka i filtry działające na całym katalogu."""
from PyQt5.QtCore import QDate, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QHBoxLayout, QLineEdit, QPushButton, QWidget,
)


class FilterBar(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Szukaj: nazwa, folder lub tag…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.changed)
        layout.addWidget(self.search_edit, 1)

        self.camera_combo = QComboBox()
        self.camera_combo.addItem("Każdy aparat", None)
        self.type_combo = QComboBox()
        for label, value in (("Zdjęcia i filmy", None), ("Zdjęcia", 'image'), ("Filmy", 'video')):
            self.type_combo.addItem(label, value)
        self.gps_combo = QComboBox()
        for label, value in (("GPS: dowolnie", None), ("Z GPS", True), ("Bez GPS", False)):
            self.gps_combo.addItem(label, value)
        for combo in (self.camera_combo, self.type_combo, self.gps_combo):
            combo.currentIndexChanged.connect(self.changed)
            layout.addWidget(combo)

        self.favorite_check = QCheckBox("★ Ulubione")
        self.favorite_check.toggled.connect(self.changed)
        layout.addWidget(self.favorite_check)

        self.date_check = QCheckBox("Daty")
        self.date_from = QDateEdit(QDate.currentDate().addYears(-1))
        self.date_to = QDateEdit(QDate.currentDate())
        layout.addWidget(self.date_check)
        for edit in (self.date_from, self.date_to):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat('dd.MM.yyyy')
            edit.setEnabled(False)
            edit.dateChanged.connect(self.changed)
            layout.addWidget(edit)
        self.date_check.toggled.connect(self.date_from.setEnabled)
        self.date_check.toggled.connect(self.date_to.setEnabled)
        self.date_check.toggled.connect(self.changed)

        clear = QPushButton("Wyczyść")
        clear.clicked.connect(self.clear)
        layout.addWidget(clear)

    def filters(self):
        """Argumenty dla search_photos; pusty słownik, gdy nic nie filtrujemy."""
        values = {
            'text': self.search_edit.text().strip() or None,
            'camera': self.camera_combo.currentData(),
            'media_type': self.type_combo.currentData(),
            'has_gps': self.gps_combo.currentData(),
            'favorite': True if self.favorite_check.isChecked() else None,
        }
        if self.date_check.isChecked():
            values['date_from'] = self.date_from.date().toString('yyyy-MM-dd')
            values['date_to'] = self.date_to.date().toString('yyyy-MM-dd')
        return {k: v for k, v in values.items() if v is not None}

    def set_cameras(self, cameras):
        current = self.camera_combo.currentData()
        self.camera_combo.blockSignals(True)
        self.camera_combo.clear()
        self.camera_combo.addItem("Każdy aparat", None)
        for camera in cameras:
            self.camera_combo.addItem(camera, camera)
        self.camera_combo.setCurrentIndex(max(0, self.camera_combo.findData(current)))
        self.camera_combo.blockSignals(False)

    def reset(self):
        """Czyści filtry bez wysyłania sygnału."""
        self.blockSignals(True)
        self.search_edit.clear()
        for combo in (self.camera_combo, self.type_combo, self.gps_combo):
            combo.setCurrentIndex(0)
        self.favorite_check.setChecked(False)
        self.date_check.setChecked(False)
        self.blockSignals(False)

    def clear(self):
        self.reset()
        self.changed.emit()
