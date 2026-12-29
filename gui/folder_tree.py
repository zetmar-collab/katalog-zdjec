from datetime import date

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QMenu, QTreeWidget, QTreeWidgetItem


def week_label(year, week):
    monday = date.fromisocalendar(year, week, 1)
    sunday = date.fromisocalendar(year, week, 7)
    if monday.year != sunday.year:
        date_range = f"{monday.strftime('%d.%m.%y')} – {sunday.strftime('%d.%m.%y')}"
        label = f"Tydzień {week:02d}   {date_range}  ⚑"
        tooltip = (
            f"Tydzień na przełomie roku:\n"
            f"{monday.strftime('%d.%m.%Y')} (pon) – {sunday.strftime('%d.%m.%Y')} (nd)"
        )
    else:
        date_range = f"{monday.strftime('%d.%m')} – {sunday.strftime('%d.%m')}"
        label = f"Tydzień {week:02d}   {date_range}"
        tooltip = f"{monday.strftime('%d.%m.%Y')} (pon) – {sunday.strftime('%d.%m.%Y')} (nd)"
    return label, tooltip


class FolderTree(QTreeWidget):
    group_selected = pyqtSignal(object)          # klucz grupy, np. ('week', 2023, 24)
    group_delete_requested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabel("Katalog")
        self.itemClicked.connect(self._emit_selected)
        self.itemActivated.connect(self._emit_selected)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def populate(self, years):
        """years: [(rok, klucz_roku, [(etykieta, podpowiedź, klucz)])]"""
        self.clear()
        for year, year_key, children in years:
            year_item = QTreeWidgetItem(self, [str(year)])
            year_item.setData(0, Qt.UserRole, year_key)
            for label, tooltip, key in children:
                item = QTreeWidgetItem(year_item, [label])
                item.setToolTip(0, tooltip)
                item.setData(0, Qt.UserRole, key)
        self.expandAll()

    def labels(self):
        result = []
        for i in range(self.topLevelItemCount()):
            year = self.topLevelItem(i)
            result.append((year.text(0), [year.child(j).text(0) for j in range(year.childCount())]))
        return result

    def _emit_selected(self, item, _column=0):
        self.group_selected.emit(item.data(0, Qt.UserRole))

    def _show_context_menu(self, pos):
        item = self.itemAt(pos)
        if not item:
            return
        key = item.data(0, Qt.UserRole)
        name = item.text(0).split('   ')[0]
        menu = QMenu(self)
        action = menu.addAction(f"Usuń zdjęcia: {name}…")
        action.triggered.connect(lambda: self.group_delete_requested.emit(key))
        menu.exec_(self.viewport().mapToGlobal(pos))
