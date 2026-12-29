from pathlib import Path

from PyQt5.QtCore import QEvent, Qt, QUrl
from PyQt5.QtGui import QDesktopServices, QKeySequence
from PyQt5.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QShortcut, QSplitter,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.database import get_photo_by_path, get_tags, set_favorite, update_rotation
from core.gps import open_on_map
from core.scanner import load_image, make_thumbnail, read_exif
from gui.images import pil_to_pixmap, rotated

ZOOM_STEP = 1.15


class ImageViewer(QDialog):
    def __init__(self, conn, paths, index=0, on_delete=None, parent=None):
        """on_delete(ścieżka) usuwa plik i zwraca True, gdy się udało."""
        super().__init__(parent)
        self.resize(1000, 700)
        self._conn = conn
        self._paths = list(paths)
        self._index = index
        self._on_delete = on_delete
        self._photo = {}
        self._pixmap = None
        self._manual_zoom = None  # None = dopasuj do okna
        self.zoom = 1.0
        self._build_ui()
        self._load()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)

        self._image = QLabel()
        self._image.setAlignment(Qt.AlignCenter)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self._image)
        self.scroll.setWidgetResizable(True)
        self.scroll.viewport().installEventFilter(self)
        splitter.addWidget(self.scroll)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.addWidget(QLabel("Dane EXIF"))
        self._exif = QTreeWidget()
        self._exif.setHeaderLabels(["Tag", "Wartość"])
        self._exif.setColumnWidth(0, 150)
        side_layout.addWidget(self._exif)
        self._play_btn = QPushButton("▶ Odtwórz film")
        self._play_btn.clicked.connect(self._play)
        side_layout.addWidget(self._play_btn)
        self._map_btn = QPushButton("🗺 Pokaż na mapie")
        self._map_btn.clicked.connect(self._show_on_map)
        side_layout.addWidget(self._map_btn)
        side.setMinimumWidth(250)
        side.setMaximumWidth(350)
        splitter.addWidget(side)
        splitter.setSizes([650, 350])
        layout.addWidget(splitter)

        nav = QHBoxLayout()
        self._prev_btn = self._button(nav, "◀ Poprzednie", lambda: self._go(-1))
        nav.addStretch()
        self._button(nav, "↺ Obróć lewo", lambda: self._rotate(-90))
        self._button(nav, "↻ Obróć prawo", lambda: self._rotate(90))
        self._favorite_btn = self._button(nav, "☆ Ulubione", self._toggle_favorite)
        self._button(nav, "Dopasuj", self._fit)
        nav.addStretch()
        self._button(nav, "🗑 Usuń…", self._delete)
        nav.addStretch()
        self._next_btn = self._button(nav, "Następne ▶", lambda: self._go(1))
        layout.addLayout(nav)

        for key, handler in (
                (Qt.Key_Left, lambda: self._go(-1)), (Qt.Key_Right, lambda: self._go(1)),
                (Qt.Key_Delete, self._delete), (Qt.Key_F, self._toggle_favorite),
                (Qt.Key_Plus, lambda: self._zoom_by(ZOOM_STEP)),
                (Qt.Key_Minus, lambda: self._zoom_by(1 / ZOOM_STEP)), (Qt.Key_0, self._fit)):
            QShortcut(QKeySequence(key), self, handler)

    def _button(self, layout, text, handler):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: handler())
        layout.addWidget(button)
        return button

    @property
    def _path(self):
        return self._paths[self._index]

    def _load(self):
        path = self._path
        self._photo = get_photo_by_path(self._conn, path) or {
            'path': path, 'filename': Path(path).name}
        video = self._photo.get('media_type') == 'video'
        if video:
            blob = make_thumbnail(path, (640, 360))
            self._pixmap = None
            if blob:
                from PyQt5.QtGui import QPixmap
                self._pixmap = QPixmap()
                self._pixmap.loadFromData(blob)
        else:
            img = load_image(path)
            self._pixmap = pil_to_pixmap(img) if img else None
        self._manual_zoom = None
        self._play_btn.setVisible(video)
        self.setWindowTitle(self._photo['filename'])
        self._favorite_btn.setText(
            "★ Ulubione" if self._photo.get('favorite') else "☆ Ulubione")
        self._prev_btn.setEnabled(self._index > 0)
        self._next_btn.setEnabled(self._index < len(self._paths) - 1)
        self._load_exif()
        self._render()

    def _render(self):
        if self._pixmap is None:
            self._image.setText("Nie można załadować zdjęcia")
            return
        pixmap = rotated(self._pixmap, int(self._photo.get('rotation') or 0))
        if self._manual_zoom is None:
            view = self.scroll.viewport().size()
            self.zoom = min(1.0, view.width() / pixmap.width(), view.height() / pixmap.height())
        else:
            self.zoom = self._manual_zoom
        size = pixmap.size() * self.zoom
        self._image.setPixmap(pixmap.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _zoom_by(self, factor):
        if self._pixmap is None:
            return
        self._manual_zoom = min(8.0, max(0.05, self.zoom * factor))
        self._render()

    def _fit(self):
        self._manual_zoom = None
        self._render()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and event.angleDelta().y():
            self._zoom_by(ZOOM_STEP if event.angleDelta().y() > 0 else 1 / ZOOM_STEP)
            return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._paths and self._manual_zoom is None:
            self._render()

    def _go(self, step):
        target = self._index + step
        if 0 <= target < len(self._paths):
            self._index = target
            self._load()

    def _rotate(self, delta):
        rotation = (int(self._photo.get('rotation') or 0) + delta) % 360
        update_rotation(self._conn, self._path, rotation)
        self._photo['rotation'] = rotation
        self._load_exif()
        self._render()

    def _toggle_favorite(self):
        favorite = not self._photo.get('favorite')
        set_favorite(self._conn, [self._path], favorite)
        self._photo['favorite'] = int(favorite)
        self._favorite_btn.setText("★ Ulubione" if favorite else "☆ Ulubione")

    def _load_exif(self):
        self._exif.clear()
        path, photo = self._path, self._photo
        try:
            data = read_exif(path)
        except OSError:
            data = {'exif': {}}
        lat, lon = photo.get('lat'), photo.get('lon')
        basic = [
            ('Nazwa pliku', photo.get('filename')),
            ('Data wykonania', photo.get('date_taken')),
            ('Aparat', photo.get('camera')),
            ('Tagi', ', '.join(get_tags(self._conn, path))),
            ('Obrót', f"{photo.get('rotation') or 0}°"),
            ('Szerokość geogr.', f"{lat:.6f}" if lat is not None else ''),
            ('Długość geogr.', f"{lon:.6f}" if lon is not None else ''),
        ]
        for tag, value in basic:
            if value:
                QTreeWidgetItem(self._exif, [tag, str(value)])
        for tag, value in sorted(data['exif'].items()):
            value = str(value)
            QTreeWidgetItem(self._exif, [str(tag), value[:100] + '…' if len(value) > 100 else value])
        self._map_btn.setEnabled(lat is not None and lon is not None)

    def _show_on_map(self):
        open_on_map(self._photo['lat'], self._photo['lon'])

    def _play(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._path))

    def _delete(self):
        if not self._on_delete or not self._on_delete(self._path):
            return
        self._paths.pop(self._index)
        if not self._paths:
            self.accept()
            return
        self._index = min(self._index, len(self._paths) - 1)
        self._load()
