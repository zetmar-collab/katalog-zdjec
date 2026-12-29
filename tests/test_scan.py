import io
import struct
from datetime import datetime

import pytest
from PIL import Image

from tests.conftest import make_image
from core.database import add_tags, get_photo_by_path, get_tags, search_photos
from core.scanner import make_thumbnail, read_exif, scan_catalog


def test_second_scan_skips_unchanged_files(catalog):
    root, conn = catalog
    make_image(root / 'a.jpg')
    first = scan_catalog(conn, root)
    second = scan_catalog(conn, root)
    assert (first.added, second.added, second.updated, second.unchanged) == (1, 0, 0, 1)


def test_scan_removes_entries_of_vanished_files(catalog):
    root, conn = catalog
    photo = make_image(root / 'a.jpg')
    scan_catalog(conn, root)
    photo.unlink()
    assert scan_catalog(conn, root).removed == 1
    assert search_photos(conn) == []


def test_cancelled_scan_removes_nothing(catalog):
    root, conn = catalog
    photo = make_image(root / 'a.jpg')
    scan_catalog(conn, root)
    photo.unlink()
    make_image(root / 'b.jpg')
    result = scan_catalog(conn, root, should_stop=lambda: True)
    assert result.cancelled and result.removed == 0
    assert len(search_photos(conn)) == 1


def test_one_vanishing_file_does_not_stop_scan(catalog):
    root, conn = catalog
    make_image(root / 'a.jpg')
    make_image(root / 'b.jpg')

    def delete_the_other(current, total, name):
        if current == 1:
            (root / ('b.jpg' if name == 'a.jpg' else 'a.jpg')).unlink()

    result = scan_catalog(conn, root, progress=delete_the_other)
    assert result.added == 1 and len(result.errors) == 1


def test_hidden_folders_are_ignored(catalog):
    root, conn = catalog
    make_image(root / '.kosz' / '1' / 'a.jpg')
    assert scan_catalog(conn, root).added == 0


def test_thumbnail_follows_exif_orientation(tmp_path):
    photo = make_image(tmp_path / 'p.jpg', orientation=6, size=(400, 200))
    assert Image.open(io.BytesIO(make_thumbnail(photo))).size == (75, 150)


def test_tiff_date_is_read_from_exif(tmp_path):
    photo = make_image(tmp_path / 't.tif', '2001:02:03 04:05:06')
    assert read_exif(photo)['date_taken'] == datetime(2001, 2, 3, 4, 5, 6)


def test_heic_is_read(tmp_path):
    photo = make_image(tmp_path / 'i.heic', '2022:05:06 07:08:09', size=(64, 64))
    assert read_exif(photo)['date_taken'] == datetime(2022, 5, 6, 7, 8, 9)
    assert make_thumbnail(photo)


def test_video_date_comes_from_container(catalog):
    root, conn = catalog
    created = datetime(2021, 8, 15, 12, 0, 0)
    seconds = int(created.timestamp()) + 2082844800
    mvhd = struct.pack('>I4sB3xI', 20, b'mvhd', 0, seconds)
    moov = struct.pack('>I4s', 8 + len(mvhd), b'moov') + mvhd
    video = root / 'film.MP4'
    video.write_bytes(struct.pack('>I4s4s', 12, b'ftyp', b'isom') + moov)

    scan_catalog(conn, root)

    photo = get_photo_by_path(conn, str(video))
    assert photo['media_type'] == 'video'
    assert photo['date_taken'] == '2021-08-15 12:00:00'
    assert photo['thumbnail_blob']


def test_old_manual_rotation_is_dropped_when_exif_now_rotates(catalog):
    root, conn = catalog
    photo = make_image(root / 'p.jpg', orientation=6)
    conn.execute("INSERT INTO photos (path, filename, rotation) VALUES ('p.jpg', 'p.jpg', 90)")
    conn.commit()
    scan_catalog(conn, root)
    assert get_photo_by_path(conn, str(photo))['rotation'] == 0


def test_case_only_rename_keeps_one_entry_with_its_tags(catalog):
    root, conn = catalog
    make_image(root / 'img.jpg')
    if not (root / 'IMG.JPG').exists():
        pytest.skip('system plików rozróżnia wielkość liter')
    scan_catalog(conn, root)
    add_tags(conn, [str(root / 'img.jpg')], ['lato'])
    (root / 'img.jpg').rename(root / 'IMG.jpg')
    scan_catalog(conn, root)
    photos = search_photos(conn)
    assert [p['filename'] for p in photos] == ['IMG.jpg']
    assert get_tags(conn, photos[0]['path']) == ['lato']
