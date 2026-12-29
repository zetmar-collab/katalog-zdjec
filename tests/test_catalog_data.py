import shutil
import sqlite3

from tests.conftest import make_image
from core.database import (
    add_tags, all_cameras, get_all_months, get_photo_by_path, get_tags, init_db, remove_tag,
    search_photos, set_favorite, update_rotation,
)
from core.scanner import scan_catalog


def names(photos):
    return sorted(p['filename'] for p in photos)


def test_paths_are_stored_relative_to_catalog(catalog):
    root, conn = catalog
    photo = make_image(root / 'a' / 'x.jpg')
    scan_catalog(conn, root)
    assert conn.execute('SELECT path FROM photos').fetchone()[0] == 'a/x.jpg'
    assert get_photo_by_path(conn, str(photo))['path'] == str(photo)


def test_copied_catalog_points_at_its_own_files(tmp_path, catalog):
    root, conn = catalog
    make_image(root / 'x.jpg')
    scan_catalog(conn, root)
    conn.close()
    copy = tmp_path / 'kopia'
    shutil.copytree(root, copy)
    other = init_db(str(copy / '.photo_catalog.db'))
    assert [p['path'] for p in search_photos(other)] == [str(copy / 'x.jpg')]


def test_old_database_with_absolute_paths_is_migrated(tmp_path):
    root = tmp_path / 'nowe'
    make_image(root / '2023' / 'x.jpg')
    db = root / '.photo_catalog.db'
    old = sqlite3.connect(db)
    old.execute('CREATE TABLE photos (id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, '
                'filename TEXT NOT NULL, date_taken TEXT, week INTEGER, year INTEGER, '
                'lat REAL, lon REAL, thumbnail_blob BLOB, rotation INTEGER DEFAULT 0)')
    old.execute("INSERT INTO photos (path, filename, rotation) VALUES (?, 'x.jpg', 90)",
                (str(tmp_path / 'stare' / '2023' / 'x.jpg'),))
    old.execute("INSERT INTO photos (path, filename) VALUES (?, 'brak.jpg')",
                (str(tmp_path / 'stare' / 'brak.jpg'),))
    old.commit()
    old.close()

    conn = init_db(str(db))

    rows = conn.execute('SELECT path, rotation FROM photos').fetchall()
    assert [tuple(r) for r in rows] == [('2023/x.jpg', 90)]
    assert (root / '.photo_catalog.db.bak').exists()


def test_tags_favorites_and_search(catalog):
    root, conn = catalog
    a = str(make_image(root / 'morze.jpg', '2023:07:01 10:00:00', camera='Canon'))
    b = str(make_image(root / 'gory.jpg', '2024:01:05 10:00:00', camera='Nikon'))
    scan_catalog(conn, root)

    add_tags(conn, [a, b], ['rodzina', ' Wakacje '])
    remove_tag(conn, [b], 'wakacje')
    set_favorite(conn, [b], True)

    assert get_tags(conn, a) == ['rodzina', 'wakacje']
    assert names(search_photos(conn, text='WAKAC')) == ['morze.jpg']
    assert names(search_photos(conn, text='gor')) == ['gory.jpg']
    assert names(search_photos(conn, favorite=True)) == ['gory.jpg']
    assert names(search_photos(conn, camera='Canon')) == ['morze.jpg']
    assert names(search_photos(conn, date_from='2024-01-01', date_to='2024-12-31')) == ['gory.jpg']
    assert names(search_photos(conn, date_to='2023-07-01')) == ['morze.jpg']
    assert all_cameras(conn) == ['Canon', 'Nikon']
    assert get_all_months(conn) == [(2023, 7), (2024, 1)]


def test_rescan_keeps_rotation_favorite_and_tags(catalog):
    root, conn = catalog
    a = str(make_image(root / 'a.jpg'))
    scan_catalog(conn, root)
    update_rotation(conn, a, 90)
    set_favorite(conn, [a], True)
    add_tags(conn, [a], ['x'])
    make_image(root / 'a.jpg', size=(80, 80))
    scan_catalog(conn, root)
    photo = get_photo_by_path(conn, a)
    assert (photo['rotation'], photo['favorite'], get_tags(conn, a)) == (90, 1, ['x'])
