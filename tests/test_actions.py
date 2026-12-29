import shutil

from tests.conftest import files_in, make_image
from core.actions import delete_photos, empty_trash, move_photos, trash_count, undo_last
from core.database import add_tags, get_tags, search_photos
from core.organizer import plan_organize
from core.scanner import scan_catalog


def test_delete_goes_to_trash_and_can_be_undone(catalog):
    root, conn = catalog
    a = str(make_image(root / '2023' / 'W24' / 'a.jpg'))
    scan_catalog(conn, root)
    add_tags(conn, [a], ['x'])

    done, errors = delete_photos(conn, root, [a])

    assert (done, errors, files_in(root), search_photos(conn)) == (1, [], [], [])
    assert trash_count(root) == 1
    undo_last(conn, root)
    assert files_in(root) == ['2023/W24/a.jpg']
    assert get_tags(conn, a) == ['x']


def test_delete_leaves_other_files_and_only_removes_empty_folders(catalog):
    root, conn = catalog
    a = str(make_image(root / '2023' / 'W24' / 'a.jpg'))
    (root / '2023' / 'umowa.docx').write_text('x')
    scan_catalog(conn, root)
    delete_photos(conn, root, [a])
    assert files_in(root) == ['2023/umowa.docx']
    assert not (root / '2023' / 'W24').exists()


def test_failed_delete_keeps_database_entry(catalog, monkeypatch):
    root, conn = catalog
    a = str(make_image(root / 'a.jpg'))
    scan_catalog(conn, root)

    def refuse(*args):
        raise PermissionError('zablokowany')

    monkeypatch.setattr(shutil, 'move', refuse)
    done, errors = delete_photos(conn, root, [a])
    assert done == 0 and len(errors) == 1
    assert len(search_photos(conn)) == 1


def test_empty_trash_uses_system_recycle_bin(catalog):
    root, conn = catalog
    a = str(make_image(root / 'a.jpg'))
    scan_catalog(conn, root)
    delete_photos(conn, root, [a])
    sent = []

    def fake_recycle(path):
        sent.append(path)
        shutil.rmtree(path)

    empty_trash(conn, root, send=fake_recycle)
    assert len(sent) == 1 and trash_count(root) == 0
    assert undo_last(conn, root) is None


def test_organize_plan_changes_nothing_until_executed(catalog):
    root, conn = catalog
    make_image(root / 'Wakacje' / 'a.jpg', '2023:06:15 10:00:00')
    scan_catalog(conn, root)
    plan = plan_organize(conn, root)
    assert files_in(root) == ['Wakacje/a.jpg']

    move_photos(conn, root, plan)
    result = scan_catalog(conn, root)

    assert files_in(root) == ['2023/W24/a.jpg']
    assert (result.added, result.removed, len(search_photos(conn))) == (0, 0, 1)
    assert plan_organize(conn, root) == []
    undo_last(conn, root)
    assert files_in(root) == ['Wakacje/a.jpg']


def test_organize_can_be_limited_to_new_files(catalog):
    root, conn = catalog
    make_image(root / 'Slub' / 'a.jpg', '2023:06:15 10:00:00')
    new = str(make_image(root / 'Import' / 'b.jpg', '2024:01:10 10:00:00'))
    scan_catalog(conn, root)
    move_photos(conn, root, plan_organize(conn, root, only=[new]))
    assert files_in(root) == ['2024/W02/b.jpg', 'Slub/a.jpg']


def test_organize_never_overwrites(catalog):
    root, conn = catalog
    make_image(root / 'x' / 'same.jpg', '2023:03:06 12:00:00', color='red')
    make_image(root / 'y' / 'same.jpg', '2023:03:06 12:00:00', color='blue')
    scan_catalog(conn, root)
    move_photos(conn, root, plan_organize(conn, root))
    assert files_in(root) == ['2023/W10/same.jpg', '2023/W10/same_1.jpg']


def test_move_replaces_stale_entry_at_destination(catalog):
    root, conn = catalog
    old = make_image(root / '2023' / 'W24' / 'a.jpg', '2023:06:15 10:00:00')
    scan_catalog(conn, root)
    old.unlink()
    new = make_image(root / 'Import' / 'a.jpg', '2023:06:15 10:00:00')
    conn.execute("INSERT INTO photos (path, filename, year, week) VALUES ('Import/a.jpg','a.jpg',2023,24)")
    conn.commit()
    done, errors = move_photos(conn, root, [(str(new), str(old))])
    assert (done, errors) == (1, [])
    assert [p['path'] for p in search_photos(conn)] == [str(old)]


def test_undo_skips_files_removed_from_trash_by_hand(catalog):
    root, conn = catalog
    a = str(make_image(root / 'a.jpg', color='red'))
    b = str(make_image(root / 'b.jpg', color='blue'))
    scan_catalog(conn, root)
    delete_photos(conn, root, [a])
    delete_photos(conn, root, [b])
    shutil.rmtree(root / '.kosz' / '2')

    _, done, errors = undo_last(conn, root)
    assert done == 0 and len(errors) == 1
    undo_last(conn, root)
    assert files_in(root) == ['a.jpg']
