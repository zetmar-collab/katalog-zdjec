from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

from gui.images import rotated

THUMB_SIZE = 150


class ThumbnailGrid(QListWidget):
    photo_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.setGridSize(QSize(THUMB_SIZE + 20, THUMB_SIZE + 30))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.itemActivated.connect(lambda item: self.photo_selected.emit(item.data(Qt.UserRole)))
        self.photos = []
        self._sort_field = 'date_taken'   # 'date_taken' | 'filename'
        self._sort_asc = True
        self._sortable = True

    def set_photos(self, photos, sortable=True):
        """`sortable=False` zachowuje kolejność (np. grupy duplikatów)."""
        selected = set(self.selected_paths())
        self.photos = list(photos)
        self._sortable = sortable
        self._rebuild()
        self.select_paths(selected)

    def set_sort(self, field, ascending):
        self._sort_field = field
        self._sort_asc = ascending
        self.set_photos(self.photos, self._sortable)

    def _rebuild(self):
        if self._sortable:
            self.photos.sort(key=lambda p: (p.get(self._sort_field) or '').casefold(),
                             reverse=not self._sort_asc)
        self.clear()
        for photo in self.photos:
            marks = ('★ ' if photo.get('favorite') else '') + (
                '▶ ' if photo.get('media_type') == 'video' else '')
            item = QListWidgetItem(marks + photo['filename'])
            if photo.get('thumbnail_blob'):
                pixmap = QPixmap()
                pixmap.loadFromData(photo['thumbnail_blob'])
                item.setIcon(QIcon(rotated(pixmap, int(photo.get('rotation') or 0))))
            item.setData(Qt.UserRole, photo['path'])
            item.setToolTip(f"{photo['filename']}\n{photo.get('date_taken') or ''}\n{photo['path']}")
            self.addItem(item)

    def get_all_paths(self):
        return [p['path'] for p in self.photos]

    def selected_paths(self):
        return [self.item(i).data(Qt.UserRole) for i in range(self.count())
                if self.item(i).isSelected()]

    def selected_photos(self):
        selected = set(self.selected_paths())
        return [p for p in self.photos if p['path'] in selected]

    def select_paths(self, paths):
        wanted = set(paths)
        for i in range(self.count()):
            item = self.item(i)
            item.setSelected(item.data(Qt.UserRole) in wanted)
