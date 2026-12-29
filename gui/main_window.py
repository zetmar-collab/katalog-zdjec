from pathlib import Path

from PyQt5.QtCore import QSettings, Qt
from PyQt5.QtWidgets import (
    QAction, QActionGroup, QApplication, QComboBox, QFileDialog, QHBoxLayout, QInputDialog,
    QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSplitter,
    QStatusBar, QVBoxLayout, QWidget,
)

from core.actions import (
    delete_photos, empty_trash, last_operation, move_photos, trash_count, undo_last,
)
from core.database import (
    add_tags, all_cameras, get_all_months, get_all_weeks, get_photo_by_path,
    get_photos_by_month, get_photos_by_week, get_photos_by_year, get_tags, init_db,
    remove_tag, search_photos, set_favorite, update_rotation,
)
from core.events import group_events
from core.gps import open_on_map
from core.importer import copy_files, find_catalog_duplicates, find_media, split_duplicates
from core.organizer import plan_organize
from core.scanner import SUPPORTED_EXTENSIONS, scan_catalog
from gui.filter_bar import FilterBar
from gui.folder_tree import FolderTree, week_label
from gui.image_viewer import ImageViewer
from gui.import_dialog import ImportDialog
from gui.organize_dialog import OrganizeDialog
from gui.tasks import Task
from gui.themes import apply_dark_theme, apply_light_theme
from gui.thumbnail_grid import ThumbnailGrid

DB_NAME = ".photo_catalog.db"
MONTHS = ["Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec", "Lipiec",
          "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień"]


class MainWindow(QMainWindow):
    def __init__(self, settings=None, prompt=True):
        super().__init__()
        self.setWindowTitle("Katalog Zdjęć")
        self.resize(1200, 760)
        self._settings = settings or QSettings("PhotoCatalog", "PhotoCatalog")
        self.conn = None
        self._db_path = None
        self._root = None
        self._task = None
        self._view = None
        self._guarded = []  # elementy wyłączane na czas zadania w tle

        self._build_ui()
        self._build_menu()
        self._apply_theme(self._settings.value("theme", "light"))
        if prompt:
            self._restore_or_prompt()

    # ------------------------------------------------------------------ budowa

    def _build_ui(self):
        splitter = QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(4, 4, 4, 4)
        self._mode_combo = QComboBox()
        for label, mode in (("Tygodnie", 'weeks'), ("Miesiące", 'months'),
                            ("Wydarzenia", 'events')):
            self._mode_combo.addItem(label, mode)
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        left_layout.addWidget(self._mode_combo)
        self.tree = FolderTree()
        self.tree.group_selected.connect(self._on_group_selected)
        self.tree.group_delete_requested.connect(self.delete_key)
        left_layout.addWidget(self.tree)
        organize_btn = QPushButton("Porządkuj zdjęcia…")
        organize_btn.clicked.connect(lambda: self.organize())
        left_layout.addWidget(organize_btn)
        self._guarded.append(organize_btn)
        left.setMinimumWidth(200)
        left.setMaximumWidth(320)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 4, 0, 0)
        self._filter_bar = FilterBar()
        self._filter_bar.changed.connect(self.reload_view)
        self.search_edit = self._filter_bar.search_edit
        self.camera_combo = self._filter_bar.camera_combo
        right_layout.addWidget(self._filter_bar)

        sort_bar = QHBoxLayout()
        sort_bar.setContentsMargins(4, 0, 4, 0)
        sort_bar.addWidget(QLabel("Sortuj:"))
        self._sort_field = QComboBox()
        self._sort_field.addItem("Po dacie", "date_taken")
        self._sort_field.addItem("Po nazwie", "filename")
        self._sort_order = QComboBox()
        self._sort_order.addItem("Rosnąco ↑", True)
        self._sort_order.addItem("Malejąco ↓", False)
        for combo in (self._sort_field, self._sort_order):
            combo.currentIndexChanged.connect(self._on_sort_changed)
            sort_bar.addWidget(combo)
        sort_bar.addStretch()
        self._selection_label = QLabel()
        sort_bar.addWidget(self._selection_label)
        right_layout.addLayout(sort_bar)

        self.grid = ThumbnailGrid()
        self.grid.photo_selected.connect(self._open_viewer)
        self.grid.customContextMenuRequested.connect(self._show_photo_menu)
        self.grid.itemSelectionChanged.connect(self._on_selection_changed)
        right_layout.addWidget(self.grid)
        splitter.addWidget(right)
        splitter.setSizes([240, 960])

        status = QStatusBar()
        self.setStatusBar(status)
        self._status = QLabel("Gotowy")
        status.addWidget(self._status)
        self._progress = QProgressBar()
        self._progress.setMaximumWidth(200)
        self._cancel_btn = QPushButton("Anuluj")
        self._cancel_btn.clicked.connect(self.cancel_task)
        status.addPermanentWidget(self._progress)
        status.addPermanentWidget(self._cancel_btn)
        self._progress.hide()
        self._cancel_btn.hide()

    def _action(self, menu, text, handler, shortcut=None, guarded=True):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(shortcut)
        action.triggered.connect(lambda _checked=False: handler())
        menu.addAction(action)
        if guarded:
            self._guarded.append(action)
        return action

    def _build_menu(self):
        bar = self.menuBar()

        menu = bar.addMenu("Plik")
        self._action(menu, "Otwórz katalog…", self._choose_catalog, "Ctrl+O")
        self._action(menu, "Skanuj ponownie", self.rescan, "F5")
        menu.addSeparator()
        self._action(menu, "Importuj z urządzenia…", self._import_device, "Ctrl+I")
        self._action(menu, "Importuj wybrane pliki…", self._import_files, "Ctrl+Shift+I")
        self._action(menu, "Eksportuj zaznaczone…", self.export_selected, "Ctrl+E")
        menu.addSeparator()
        self._action(menu, "Zakończ", self.close, "Ctrl+Q", guarded=False)

        menu = bar.addMenu("Edycja")
        self._action(menu, "Cofnij ostatnią operację", self.undo, "Ctrl+Z")
        menu.addSeparator()
        open_action = self._action(menu, "Otwórz", self._open_selected, guarded=False)
        map_action = self._action(menu, "Pokaż na mapie", self._map_selected, guarded=False)
        photo_actions = [
            self._action(menu, "Dodaj / usuń z ulubionych", self.toggle_favorite, "Ctrl+D"),
            self._action(menu, "Dodaj tagi…", self.add_tags_to_selected, "Ctrl+T"),
            self._action(menu, "Usuń tag…", self.remove_tag_from_selected),
            self._action(menu, "Obróć w lewo", lambda: self.rotate_selected(-90), "Ctrl+L"),
            self._action(menu, "Obróć w prawo", lambda: self.rotate_selected(90), "Ctrl+R"),
            self._action(menu, "Eksportuj…", self.export_selected),
        ]
        delete_action = self._action(menu, "Usuń zdjęcia…", self.delete_selected, "Del")
        delete_action.setShortcutContext(Qt.WidgetShortcut)
        self.grid.addAction(delete_action)
        self._photo_actions = [open_action, map_action, *photo_actions, delete_action]
        menu.addSeparator()
        self._action(menu, "Opróżnij kosz katalogu…", self.empty_trash)

        menu = bar.addMenu("Narzędzia")
        self._action(menu, "Porządkuj zdjęcia…", self.organize)
        self._action(menu, "Znajdź duplikaty", self.find_duplicates)

        menu = bar.addMenu("Widok")
        group = QActionGroup(self)
        self._theme_actions = {}
        for theme, label in (('light', "Jasny interfejs"), ('dark', "Ciemny interfejs")):
            action = QAction(label, self, checkable=True)
            action.triggered.connect(lambda _checked, t=theme: self._set_theme(t))
            group.addAction(action)
            menu.addAction(action)
            self._theme_actions[theme] = action

        menu = bar.addMenu("Pomoc")
        self._action(menu, "O aplikacji", self._show_about, guarded=False)

    # ----------------------------------------------------------- okienka

    def _confirm(self, title, text):
        return QMessageBox.question(
            self, title, text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        ) == QMessageBox.Yes

    def _info(self, title, text):
        QMessageBox.information(self, title, text)

    def _warn(self, title, text):
        QMessageBox.warning(self, title, text)

    def _report_errors(self, errors, title="Nie wszystko się udało"):
        if errors:
            lines = [f"{e[0]}: {e[1]}" if isinstance(e, tuple) else str(e) for e in errors[:8]]
            if len(errors) > 8:
                lines.append(f"… i {len(errors) - 8} więcej")
            self._warn(title, "\n".join(lines))

    def _preview_moves(self, moves):
        return OrganizeDialog(moves, self._root, self).exec_() == OrganizeDialog.Accepted

    def _ask_duplicates(self, duplicates, new_count):
        """'skip', 'all' albo None (anulowano)."""
        box = QMessageBox(self)
        box.setWindowTitle("Wykryto duplikaty")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"<b>{len(duplicates)} plików ma identyczną zawartość jak pliki już "
                    f"w katalogu lub w tej paczce.</b><br>Nowych plików: {new_count}.")
        box.setDetailedText("\n".join(f"{f}\n    = {other}" for f, other in duplicates[:30]))
        skip = box.addButton("Pomiń duplikaty", QMessageBox.AcceptRole)
        everything = box.addButton("Importuj wszystkie", QMessageBox.ActionRole)
        box.addButton("Anuluj", QMessageBox.RejectRole)
        box.exec_()
        return {skip: 'skip', everything: 'all'}.get(box.clickedButton())

    # ------------------------------------------------------------ katalog

    def _apply_theme(self, theme):
        theme = 'dark' if theme == 'dark' else 'light'
        (apply_dark_theme if theme == 'dark' else apply_light_theme)(QApplication.instance())
        self._theme_actions[theme].setChecked(True)

    def _set_theme(self, theme):
        self._apply_theme(theme)
        self._settings.setValue("theme", theme)

    def _restore_or_prompt(self):
        last = self._settings.value("catalog_root", "")
        if not (last and Path(last).is_dir() and self.open_catalog(last)):
            self._choose_catalog()

    def _choose_catalog(self):
        folder = QFileDialog.getExistingDirectory(self, "Wybierz folder katalogu", str(Path.home()))
        if folder:
            self.open_catalog(folder)

    def open_catalog(self, directory):
        if self.busy:
            return False
        try:
            root = Path(directory).resolve()
            conn = init_db(str(root / DB_NAME))
        except Exception as e:
            self._warn("Nie można otworzyć katalogu",
                       f"{directory}\n\n{e}\n\nSprawdź uprawnienia do folderu i plik {DB_NAME}.")
            return False
        if self.conn:
            self.conn.close()
        self.conn, self._root, self._db_path = conn, root, str(root / DB_NAME)
        self._view = None
        self._filter_bar.reset()
        self.grid.set_photos([])
        self._settings.setValue("catalog_root", str(root))
        self.setWindowTitle(f"Katalog Zdjęć — {root}")
        self._refresh()
        self.rescan()
        return True

    # ------------------------------------------------------ zadania w tle

    @property
    def busy(self):
        return self._task is not None

    def _set_busy(self, busy):
        for element in self._guarded:
            element.setEnabled(not busy)
        self._progress.setVisible(busy)
        self._cancel_btn.setVisible(busy)

    def _run(self, label, function, on_done):
        if self.busy:
            return
        task = Task(self._db_path, function, self)
        task.progress.connect(
            lambda current, total, name: self._on_progress(label, current, total, name))
        task.finished.connect(lambda: self._task_finished(on_done))
        self._task = task
        self._status.setText(f"{label}…")
        self._progress.setRange(0, 0)
        self._set_busy(True)
        task.start()

    def _on_progress(self, label, current, total, name):
        self._progress.setRange(0, total)
        self._progress.setValue(current)
        self._status.setText(f"{label}: {name} ({current}/{total})")

    def _task_finished(self, on_done):
        task, self._task = self._task, None
        self._set_busy(False)
        if task.error is not None:
            self._status.setText(f"Błąd: {task.error}")
            self._warn("Błąd", task.error)
            self._refresh()
        else:
            on_done(task.result)
        task.deleteLater()

    def cancel_task(self):
        if self._task:
            self._task.finished.disconnect()
            self._task.requestInterruption()
            self._status.setText("Przerywanie…")

    def rescan(self):
        if not self._root:
            return
        root = self._root
        self._run("Skanowanie",
                  lambda conn, report, stop: scan_catalog(conn, root, report, stop),
                  self._scan_done)

    def _scan_done(self, result):
        self._refresh()
        self._status.setText(
            f"{'Skanowanie przerwane' if result.cancelled else 'Skanowanie zakończone'}: "
            f"nowe {result.added}, zmienione {result.updated}, usunięte wpisy {result.removed}")
        self._report_errors(result.errors, "Pliki pominięte podczas skanowania")

    # ----------------------------------------------------------- widok

    def _year_groups(self):
        mode = self._mode_combo.currentData()
        years = {}
        if mode == 'weeks':
            for year, week in get_all_weeks(self.conn):
                label, tooltip = week_label(year, week)
                years.setdefault((year, ('iso-year', year)), []).append(
                    (label, tooltip, ('week', year, week)))
        elif mode == 'months':
            for year, month in get_all_months(self.conn):
                years.setdefault((year, ('cal-year', year)), []).append(
                    (MONTHS[month - 1], f"{month:02d}.{year}", ('month', year, month)))
        else:
            for label, photos in group_events(search_photos(self.conn)):
                first, last = photos[0]['date_taken'][:10], photos[-1]['date_taken'][:10]
                year = int(first[:4])
                years.setdefault((year, ('cal-year', year)), []).append(
                    (f"{label}  ({len(photos)})", label, ('event', first, last)))
        return [(year, key, children) for (year, key), children in years.items()]

    def set_tree_mode(self, mode):
        self._mode_combo.setCurrentIndex(self._mode_combo.findData(mode))

    def _on_mode_changed(self):
        self._view = None
        self._refresh()

    def _on_group_selected(self, key):
        self._filter_bar.reset()
        self.show_key(key)

    def clear_filters(self):
        self._filter_bar.clear()

    def show_key(self, key):
        self._view = key
        self.reload_view()

    def photos_for(self, key):
        if not key or not self.conn:
            return []
        kind = key[0]
        if kind == 'week':
            return get_photos_by_week(self.conn, key[1], key[2])
        if kind == 'month':
            return get_photos_by_month(self.conn, key[1], key[2])
        if kind == 'iso-year':
            return get_photos_by_year(self.conn, key[1])
        if kind == 'cal-year':
            return search_photos(self.conn, date_from=f"{key[1]}-01-01",
                                 date_to=f"{key[1]}-12-31")
        if kind == 'event':
            return search_photos(self.conn, date_from=key[1], date_to=key[2])
        found = (get_photo_by_path(self.conn, path) for path in key[1])  # 'list'
        return [photo for photo in found if photo]

    def reload_view(self):
        if not self.conn:
            return
        filters = self._filter_bar.filters()
        if filters:
            photos = search_photos(self.conn, **filters)
        else:
            photos = self.photos_for(self._view)
        sortable = bool(filters) or not (self._view and self._view[0] == 'list')
        self.grid.set_photos(photos, sortable)
        self._on_selection_changed()

    def _refresh(self):
        if not self.conn:
            return
        self.tree.populate(self._year_groups())
        self._filter_bar.set_cameras(all_cameras(self.conn))
        self.reload_view()

    def _on_sort_changed(self):
        self.grid.set_sort(self._sort_field.currentData(), self._sort_order.currentData())

    def _on_selection_changed(self):
        selected = len(self.grid.selected_paths())
        total = len(self.grid.photos)
        self._selection_label.setText(f"Zdjęć: {total}" + (
            f", zaznaczone: {selected}" if selected else ""))

    def _show_photo_menu(self, pos):
        item = self.grid.itemAt(pos)
        if not item:
            return
        if not item.isSelected():
            self.grid.clearSelection()
            item.setSelected(True)
        menu = QMenu(self)
        menu.addActions(self._photo_actions)
        menu.exec_(self.grid.viewport().mapToGlobal(pos))

    def _open_viewer(self, path):
        paths = self.grid.get_all_paths()
        if not self.conn or path not in paths or self.busy:
            return
        ImageViewer(self.conn, paths, paths.index(path),
                    on_delete=lambda p: self.delete_paths([p]), parent=self).exec_()
        self._refresh()

    def _open_selected(self):
        selected = self.grid.selected_paths()
        if selected:
            self._open_viewer(selected[0])

    def _map_selected(self):
        for photo in self.grid.selected_photos():
            if photo.get('lat') is not None and photo.get('lon') is not None:
                open_on_map(photo['lat'], photo['lon'])
                return
        self._info("Brak lokalizacji", "Zaznaczone zdjęcie nie ma współrzędnych GPS.")

    # ------------------------------------------------------ operacje

    def delete_selected(self):
        self.delete_paths(self.grid.selected_paths())

    def delete_key(self, key):
        self.delete_paths([p['path'] for p in self.photos_for(key)])

    def delete_paths(self, paths):
        """Po potwierdzeniu przenosi pliki do kosza katalogu."""
        if self.busy or not paths:
            return False
        what = Path(paths[0]).name if len(paths) == 1 else f"plików: {len(paths)}"
        if not self._confirm("Usuwanie", f"Usunąć {what}?\n\nPliki trafią do kosza katalogu. "
                                         "Ctrl+Z je przywróci."):
            return False
        done, errors = delete_photos(self.conn, self._root, paths)
        self._refresh()
        self._status.setText(f"Usunięto plików: {done}")
        self._report_errors(errors)
        return not errors

    def undo(self):
        if self.busy or not self.conn:
            return
        last = last_operation(self.conn)
        if not last:
            self._info("Cofanie", "Nie ma czego cofać.")
            return
        _, kind, count = last
        name = "usunięcie" if kind == 'delete' else "przeniesienie"
        if not self._confirm("Cofanie", f"Cofnąć ostatnie {name} (plików: {count})?"):
            return
        _, done, errors = undo_last(self.conn, self._root)
        self._refresh()
        self._status.setText(f"Przywrócono plików: {done}")
        self._report_errors(errors)

    def empty_trash(self):
        if self.busy or not self._root:
            return
        count = trash_count(self._root)
        if not count:
            self._info("Kosz katalogu", "Kosz jest pusty.")
            return
        if not self._confirm("Kosz katalogu",
                             f"Przenieść {count} plików z kosza katalogu do Kosza systemowego?\n"
                             "Ctrl+Z już ich nie przywróci. Na dyskach sieciowych i niektórych "
                             "kartach Kosz systemowy może nie działać."):
            return
        try:
            empty_trash(self.conn, self._root)
        except Exception as e:
            self._warn("Kosz katalogu", f"Nie udało się opróżnić kosza:\n{e}")
            return
        self._status.setText("Kosz katalogu opróżniony")

    def organize(self):
        if self.busy or not self.conn:
            return
        moves = plan_organize(self.conn, self._root)
        if not moves:
            self._info("Porządkowanie", "Wszystkie pliki są już w folderach rok/tydzień.")
            return
        if self._preview_moves(moves):
            self._apply_moves(moves)

    def _apply_moves(self, moves):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            done, errors = move_photos(self.conn, self._root, moves)
        finally:
            QApplication.restoreOverrideCursor()
        if self._view and self._view[0] == 'list':
            self._view = None
        self._refresh()
        self._status.setText(f"Przeniesiono plików: {done} (Ctrl+Z cofa)")
        self._report_errors(errors)

    def rotate_selected(self, delta):
        if self.busy:
            return
        for photo in self.grid.selected_photos():
            update_rotation(self.conn, photo['path'], (photo.get('rotation') or 0) + delta)
        self.reload_view()

    def toggle_favorite(self):
        photos = self.grid.selected_photos()
        if self.busy or not photos:
            return
        set_favorite(self.conn, [p['path'] for p in photos],
                     not all(p.get('favorite') for p in photos))
        self.reload_view()

    def add_tags_to_selected(self, text=None):
        paths = self.grid.selected_paths()
        if self.busy or not paths:
            return
        if text is None:
            text, ok = QInputDialog.getText(self, "Dodaj tagi", "Tagi (po przecinku):")
            if not ok:
                return
        add_tags(self.conn, paths, text.split(','))
        self.reload_view()

    def remove_tag_from_selected(self):
        paths = self.grid.selected_paths()
        if self.busy or not paths:
            return
        tags = sorted({tag for path in paths for tag in get_tags(self.conn, path)})
        if not tags:
            self._info("Tagi", "Zaznaczone zdjęcia nie mają tagów.")
            return
        tag, ok = QInputDialog.getItem(self, "Usuń tag", "Tag:", tags, 0, False)
        if ok:
            remove_tag(self.conn, paths, tag)
            self.reload_view()

    def export_selected(self, target=None):
        paths = self.grid.selected_paths()
        if self.busy or not paths:
            return
        if target is None:
            target = QFileDialog.getExistingDirectory(self, "Eksportuj do", str(Path.home()))
            if not target:
                return
        self._run("Eksport",
                  lambda conn, report, stop: copy_files(paths, target, report, stop),
                  lambda result: self._export_done(result, target))

    def _export_done(self, result, target):
        copied, errors = result
        self._status.setText(f"Wyeksportowano plików: {len(copied)} → {target}")
        self._report_errors(errors)

    def find_duplicates(self):
        if not self.conn:
            return
        self._run("Szukanie duplikatów",
                  lambda conn, report, stop: find_catalog_duplicates(conn),
                  self._duplicates_done)

    def _duplicates_done(self, groups):
        if not groups:
            self._info("Duplikaty", "Nie znaleziono identycznych plików.")
            return
        self._filter_bar.reset()
        self.show_key(('list', [p['path'] for group in groups for p in group]))
        extra = [p['path'] for group in groups for p in group[1:]]
        self.grid.select_paths(extra)
        self._on_selection_changed()
        self._info("Duplikaty", f"Grup identycznych plików: {len(groups)}.\n"
                                f"Zaznaczono nadmiarowe kopie: {len(extra)}. "
                                "Sprawdź je i naciśnij Delete.")

    # ---------------------------------------------------------- import

    def _require_catalog(self):
        if self._root:
            return True
        self._info("Brak katalogu", "Najpierw otwórz lub wybierz folder katalogu.")
        return False

    def _import_device(self):
        if not self._require_catalog():
            return
        dialog = ImportDialog(self)
        if dialog.exec_() == ImportDialog.Accepted:
            self.import_from(dialog.source)

    def _import_files(self):
        if not self._require_catalog():
            return
        extensions = " ".join(f"*{e} *{e.upper()}" for e in sorted(SUPPORTED_EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Wybierz zdjęcia do importu", str(Path.home()), f"Zdjęcia i filmy ({extensions})")
        if paths:
            self.import_from([Path(p) for p in paths])

    def import_from(self, source):
        """source: folder albo lista plików."""
        if self.busy or not self._require_catalog():
            return

        def analyze(conn, report, stop):
            files = source if isinstance(source, list) else find_media(source)
            new, duplicates = split_duplicates(conn, files, stop)
            return new, duplicates, stop()

        self._run("Sprawdzanie źródła", analyze, self._import_analyzed)

    def _import_analyzed(self, result):
        new, duplicates, cancelled = result
        if cancelled:
            self._status.setText("Import przerwany")
            return
        files = list(new)
        if duplicates:
            choice = self._ask_duplicates(duplicates, len(new))
            if choice is None:
                self._status.setText("Import anulowany")
                return
            if choice == 'all':
                files += [f for f, _ in duplicates]
        if not files:
            self._status.setText("Brak nowych plików do zaimportowania")
            return
        root = self._root

        def copy(conn, report, stop):
            copied, errors = copy_files(files, root / "Import", report, stop)
            scan_catalog(conn, root)  # także po przerwaniu: baza ma znać skopiowane pliki
            return copied, errors

        self._run("Kopiowanie", copy, self._import_copied)

    def _import_copied(self, result):
        copied, errors = result
        self._refresh()
        moves = plan_organize(self.conn, self._root, only=copied)
        if moves:
            self._apply_moves(moves)  # porządkujemy wyłącznie nowe pliki
        self._status.setText(f"Zaimportowano plików: {len(copied)}")
        self._report_errors(errors)

    # -------------------------------------------------------------- reszta

    def _show_about(self):
        QMessageBox.about(
            self, "O aplikacji — Katalog Zdjęć",
            "<b>Katalog Zdjęć</b><br><br>"
            "Autor: <b>Marek Zettel</b><br>"
            "<a href='https://zetmar.net.pl'>https://zetmar.net.pl</a><br><br>"
            "Katalog zdjęć i filmów porządkowanych według daty wykonania.<br>"
            "Współrzędne GPS otwierane są w OpenStreetMap."
        )

    def closeEvent(self, event):
        if self._task:
            self._task.requestInterruption()
            self._task.wait()
            self._task = None
        if self.conn:
            self.conn.close()
            self.conn = None
        super().closeEvent(event)
