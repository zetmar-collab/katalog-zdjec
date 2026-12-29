import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QEvent, QPoint, QPointF, QSettings, Qt  # noqa: E402
from PyQt5.QtGui import QWheelEvent  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402

from gui.image_viewer import ImageViewer  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402
from tests.conftest import files_in, make_image  # noqa: E402


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


def wait(app, window):
    end = time.time() + 20
    while window.busy and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert not window.busy, 'zadanie w tle się nie skończyło'


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / 'katalog'
    make_image(folder / 'Slub' / 'a.jpg', '2023:06:15 10:00:00', camera='Canon')
    make_image(folder / 'Slub' / 'b.jpg', '2023:06:16 10:00:00', color='blue')
    make_image(folder / '2023' / 'c.jpg', '2023:09:01 10:00:00', color='green')
    (folder / '2023' / 'umowa.docx').write_text('x')
    return folder


@pytest.fixture
def window(app, tmp_path, root):
    settings = QSettings(str(tmp_path / 'ustawienia.ini'), QSettings.IniFormat)
    w = MainWindow(settings=settings, prompt=False)
    w.messages = []
    w.answer = True
    w._confirm = lambda title, text: (w.messages.append(text), w.answer)[1]
    w._info = w._warn = lambda title, text: w.messages.append(text)
    w._preview_moves = lambda moves: w.answer
    w._ask_duplicates = lambda duplicates, new_count: 'skip'
    assert w.open_catalog(str(root))
    wait(app, w)
    yield w
    wait(app, w)
    w.close()


def names(window):
    return [p['filename'] for p in window.grid.photos]


def show_all(window):
    window.show_key(('cal-year', 2023))


def select(window, *wanted):
    window.grid.select_paths([p['path'] for p in window.grid.photos if p['filename'] in wanted])


def test_delete_needs_confirmation_and_can_be_undone(window, root):
    show_all(window)
    select(window, 'a.jpg', 'b.jpg')
    window.answer = False
    window.delete_selected()
    assert (root / 'Slub' / 'a.jpg').exists() and window.messages

    window.answer = True
    window.delete_selected()
    assert names(window) == ['c.jpg']
    window.undo()
    assert names(window) == ['a.jpg', 'b.jpg', 'c.jpg']


def test_delete_year_keeps_foreign_files(window, root):
    window.delete_key(('iso-year', 2023))
    assert files_in(root) == ['2023/umowa.docx']


def test_organize_moves_only_after_accepting_preview(window, root):
    window.answer = False
    window.organize()
    assert (root / 'Slub' / 'a.jpg').exists()
    window.answer = True
    window.organize()
    assert '2023/W24/a.jpg' in files_in(root)


def test_import_copies_only_new_files_and_leaves_old_ones(app, window, root, tmp_path):
    card = tmp_path / 'karta'
    make_image(card / 'a.jpg', '2024:01:10 10:00:00', color='yellow')  # ta sama nazwa
    (card / 'kopia.jpg').write_bytes((root / 'Slub' / 'a.jpg').read_bytes())

    window.import_from(card)
    wait(app, window)

    assert files_in(root) == [
        '2023/c.jpg', '2023/umowa.docx', '2024/W02/a.jpg', 'Slub/a.jpg', 'Slub/b.jpg']


def test_tree_modes_and_filters(window):
    window.set_tree_mode('months')
    assert window.tree.labels() == [('2023', ['Czerwiec', 'Wrzesień'])]
    window.set_tree_mode('events')
    assert window.tree.labels() == [('2023', ['15.06.2023 – 16.06.2023  (2)', '01.09.2023  (1)'])]
    window.search_edit.setText('slub')
    assert names(window) == ['a.jpg', 'b.jpg']
    window.camera_combo.setCurrentText('Canon')
    assert names(window) == ['a.jpg']
    window.clear_filters()
    assert window.camera_combo.currentIndex() == 0


def test_bulk_rotate_favorite_and_tags(window):
    show_all(window)
    select(window, 'a.jpg', 'b.jpg')
    window.rotate_selected(90)
    window.toggle_favorite()
    window.add_tags_to_selected('lato, morze')
    photos = {p['filename']: p for p in window.grid.photos}
    assert [photos[n]['rotation'] for n in ('a.jpg', 'b.jpg', 'c.jpg')] == [90, 90, 0]
    assert photos['a.jpg']['favorite'] == 1
    window.search_edit.setText('morze')
    assert names(window) == ['a.jpg', 'b.jpg']


def test_export_and_duplicates(app, window, root, tmp_path):
    (root / 'd.jpg').write_bytes((root / 'Slub' / 'a.jpg').read_bytes())
    window.rescan()
    wait(app, window)
    window.find_duplicates()
    wait(app, window)
    assert sorted(names(window)) == ['a.jpg', 'd.jpg']
    assert len(window.grid.selected_paths()) == 1  # nadmiarowa kopia

    target = tmp_path / 'eksport'
    window.export_selected(target)
    wait(app, window)
    assert len(files_in(target)) == 1


def test_viewer_arrows_zoom_and_delete(window):
    show_all(window)
    viewer = ImageViewer(window.conn, window.grid.get_all_paths(), 0,
                         on_delete=lambda path: window.delete_paths([path]), parent=window)
    viewer.show()
    viewer.activateWindow()  # skróty działają tylko w aktywnym oknie
    assert QTest.qWaitForWindowActive(viewer)
    QTest.keyClick(viewer, Qt.Key_Right)
    assert viewer.windowTitle() == 'b.jpg'
    QTest.keyClick(viewer, Qt.Key_Left)
    assert viewer.windowTitle() == 'a.jpg'

    before = viewer.zoom
    wheel = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, 120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(viewer.scroll.viewport(), wheel)
    assert wheel.type() == QEvent.Wheel and viewer.zoom > before

    QTest.keyClick(viewer, Qt.Key_Delete)
    assert viewer.windowTitle() == 'b.jpg'
    viewer.close()


def test_broken_database_does_not_crash_or_get_remembered(window, root, tmp_path):
    bad = tmp_path / 'zly'
    bad.mkdir()
    (bad / '.photo_catalog.db').write_bytes(b'to nie jest baza' * 100)
    assert not window.open_catalog(str(bad))
    assert window._settings.value('catalog_root') == str(root)
    assert window.messages


def test_delete_key_on_grid(app, window, root):
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    show_all(window)
    select(window, 'a.jpg')
    window.grid.setFocus()
    QTest.keyClick(window.grid, Qt.Key_Delete)
    assert names(window) == ['b.jpg', 'c.jpg']
