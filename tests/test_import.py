import shutil

from tests.conftest import files_in, make_image
from core.devices import find_removable_devices
from core.events import group_events
from core.importer import copy_files, find_catalog_duplicates, find_media, split_duplicates
from core.scanner import scan_catalog


def test_same_name_different_content_is_not_a_duplicate(tmp_path, catalog):
    root, conn = catalog
    make_image(root / 'IMG_0001.jpg', color='red')
    scan_catalog(conn, root)
    other = make_image(tmp_path / 'karta' / 'IMG_0001.jpg', color='blue')
    renamed = tmp_path / 'karta' / 'kopia.jpg'
    shutil.copy2(root / 'IMG_0001.jpg', renamed)

    new, duplicates = split_duplicates(conn, [other, renamed])

    assert new == [other]
    assert [f for f, _ in duplicates] == [renamed]


def test_identical_files_within_one_batch_are_imported_once(tmp_path, catalog):
    root, conn = catalog
    a = make_image(tmp_path / 'k' / 'a.jpg')
    b = tmp_path / 'k' / 'b.jpg'
    shutil.copy2(a, b)
    new, duplicates = split_duplicates(conn, [a, b])
    assert (len(new), len(duplicates)) == (1, 1)


def test_copy_does_not_overwrite_and_survives_bad_file(tmp_path):
    a = make_image(tmp_path / 'src' / 'a.jpg')
    dest = tmp_path / 'dest'
    make_image(dest / 'a.jpg', color='blue')
    copied, errors = copy_files([tmp_path / 'brak.jpg', a], dest)
    assert [p.name for p in copied] == ['a_1.jpg'] and len(errors) == 1
    assert files_in(dest) == ['a.jpg', 'a_1.jpg']


def test_find_media_and_catalog_duplicates(catalog):
    root, conn = catalog
    make_image(root / 'a.jpg')
    shutil.copy2(root / 'a.jpg', root / 'b.jpg')
    (root / 'c.txt').write_text('x')
    scan_catalog(conn, root)
    assert [p.name for p in find_media(root)] == ['a.jpg', 'b.jpg']
    groups = find_catalog_duplicates(conn)
    assert [[p['filename'] for p in g] for g in groups] == [['a.jpg', 'b.jpg']]


def test_events_split_on_long_gap():
    photos = [{'date_taken': d} for d in (
        '2023-06-01 10:00:00', '2023-06-01 22:00:00', '2023-06-02 09:00:00', '2023-06-10 09:00:00')]
    events = group_events(photos, gap_hours=24)
    assert [(label, len(items)) for label, items in events] == [
        ('01.06.2023 – 02.06.2023', 3), ('10.06.2023', 1)]


def test_windows_lists_removable_drives_and_camera_cards():
    drives = {'C:\\': 3, 'E:\\': 2, 'F:\\': 3}
    found = find_removable_devices(
        platform='win32', drives=lambda: drives.items(),
        is_dir=lambda p: str(p).startswith('F:'))
    assert [d['path'] for d in found] == ['E:\\', 'F:\\']
