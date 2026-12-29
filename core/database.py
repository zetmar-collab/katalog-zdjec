"""Baza katalogu. Na dysku ścieżki są względne wobec folderu katalogu,
dzięki czemu skopiowany lub przeniesiony katalog wskazuje na własne pliki."""
import shutil
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

_COLUMNS = {
    'rotation': 'INTEGER DEFAULT 0',
    'size': 'INTEGER',
    'mtime': 'REAL',
    'content_hash': 'TEXT',
    'favorite': 'INTEGER DEFAULT 0',
    'camera': 'TEXT',
    'media_type': "TEXT DEFAULT 'image'",
}

_UPSERT_FIELDS = ('filename', 'date_taken', 'week', 'year', 'lat', 'lon',
                  'thumbnail_blob', 'size', 'mtime', 'camera', 'media_type')


class CatalogConnection(sqlite3.Connection):
    root = None  # folder katalogu; None dla bazy w pamięci


def connect(db_path):
    """Otwiera istniejącą bazę (bez tworzenia schematu) — np. w wątku roboczym."""
    conn = sqlite3.connect(db_path, timeout=30, factory=CatalogConnection)
    conn.row_factory = sqlite3.Row
    conn.create_function('fold', 1, lambda s: (s or '').casefold())
    if str(db_path) != ':memory:':
        conn.root = Path(db_path).resolve().parent
    return conn


def init_db(db_path):
    conn = connect(db_path)
    try:
        _create_schema(conn, db_path)
    except Exception:
        conn.close()
        raise
    return conn


def _create_schema(conn, db_path):
    existed = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='photos'").fetchone()
    version = conn.execute('PRAGMA user_version').fetchone()[0]
    migrate = bool(existed) and version < SCHEMA_VERSION and conn.root is not None
    if migrate:
        backup = Path(f'{db_path}.bak')
        if not backup.exists():
            shutil.copy2(db_path, backup)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT UNIQUE NOT NULL,
            filename TEXT NOT NULL,
            date_taken TEXT,
            week INTEGER,
            year INTEGER,
            lat REAL,
            lon REAL,
            thumbnail_blob BLOB
        )
    """)
    present = {row['name'] for row in conn.execute('PRAGMA table_info(photos)')}
    for name, ddl in _COLUMNS.items():
        if name not in present:
            conn.execute(f'ALTER TABLE photos ADD COLUMN {name} {ddl}')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_year_week ON photos(year, week)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_size ON photos(size)')
    conn.execute("""
        CREATE TABLE IF NOT EXISTS photo_tags (
            photo_id INTEGER NOT NULL, tag TEXT NOT NULL, PRIMARY KEY (photo_id, tag))
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP)
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS operation_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT, op_id INTEGER NOT NULL,
            src TEXT NOT NULL, dst TEXT NOT NULL, data TEXT)
    """)
    if migrate:
        _make_paths_relative(conn)
    conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
    conn.commit()


def _make_paths_relative(conn):
    rows = conn.execute('SELECT id, path FROM photos ORDER BY id').fetchall()
    taken = set()
    for row in rows:
        path = Path(row['path'])
        relative = to_db(conn, path) if path.is_absolute() else row['path']
        if Path(relative).is_absolute():
            # Katalog został przeniesiony: szukamy tego samego pliku w nowym miejscu.
            relative = None
            for start in range(1, len(path.parts)):
                candidate = conn.root.joinpath(*path.parts[start:])
                if candidate.is_file():
                    relative = to_db(conn, candidate)
                    break
        if relative is None or relative in taken:
            conn.execute('DELETE FROM photos WHERE id=?', (row['id'],))
        else:
            taken.add(relative)
            conn.execute('UPDATE photos SET path=? WHERE id=?', (relative, row['id']))


def to_db(conn, path):
    if conn.root is not None:
        try:
            return Path(path).relative_to(conn.root).as_posix()
        except ValueError:
            pass
    return str(path)


def from_db(conn, value):
    if conn.root is not None and not Path(value).is_absolute():
        return str(conn.root / value)
    return value


def _photos(conn, where='1', params=(), order='date_taken, filename'):
    cursor = conn.execute(f'SELECT * FROM photos WHERE {where} ORDER BY {order}', params)
    result = []
    for row in cursor.fetchall():
        photo = dict(row)
        photo['path'] = from_db(conn, photo['path'])
        result.append(photo)
    return result


def upsert_photo(conn, photo_dict, commit=True):
    values = {name: photo_dict.get(name) for name in _UPSERT_FIELDS}
    values['path'] = to_db(conn, photo_dict['path'])
    values['media_type'] = values['media_type'] or 'image'
    columns = ('path',) + _UPSERT_FIELDS
    updates = ', '.join(f'{c}=excluded.{c}' for c in _UPSERT_FIELDS)
    conn.execute(
        f"INSERT INTO photos ({', '.join(columns)}) "
        f"VALUES ({', '.join(':' + c for c in columns)}) "
        f'ON CONFLICT(path) DO UPDATE SET {updates}, content_hash=NULL',
        values)
    if commit:
        conn.commit()


def get_photos_by_week(conn, year, week):
    return _photos(conn, 'year=? AND week=?', (year, week))


def get_photos_by_year(conn, year):
    return _photos(conn, 'year=?', (year,))


def get_photos_by_month(conn, year, month):
    return _photos(conn, 'substr(date_taken, 1, 7)=?', (f'{year:04d}-{month:02d}',))


def get_all_weeks(conn):
    cursor = conn.execute(
        'SELECT DISTINCT year, week FROM photos '
        'WHERE year IS NOT NULL AND week IS NOT NULL ORDER BY year, week')
    return [(row['year'], row['week']) for row in cursor.fetchall()]


def get_all_months(conn):
    cursor = conn.execute(
        'SELECT DISTINCT substr(date_taken, 1, 7) AS m FROM photos '
        'WHERE date_taken IS NOT NULL ORDER BY m')
    return [(int(row['m'][:4]), int(row['m'][5:7])) for row in cursor.fetchall()]


def get_photo_by_path(conn, path):
    found = _photos(conn, 'path=?', (to_db(conn, path),))
    return found[0] if found else None


def delete_photo(conn, path, commit=True):
    key = to_db(conn, path)
    conn.execute('DELETE FROM photo_tags WHERE photo_id IN '
                 '(SELECT id FROM photos WHERE path=?)', (key,))
    conn.execute('DELETE FROM photos WHERE path=?', (key,))
    if commit:
        conn.commit()


def update_rotation(conn, path, rotation):
    conn.execute('UPDATE photos SET rotation=? WHERE path=?',
                 (int(rotation) % 360, to_db(conn, path)))
    conn.commit()


def set_favorite(conn, paths, favorite):
    conn.executemany('UPDATE photos SET favorite=? WHERE path=?',
                     [(int(bool(favorite)), to_db(conn, p)) for p in paths])
    conn.commit()


def _clean_tags(tags):
    return sorted({t.strip().casefold() for t in tags if t.strip()})


def add_tags(conn, paths, tags):
    for path in paths:
        for tag in _clean_tags(tags):
            conn.execute(
                'INSERT OR IGNORE INTO photo_tags (photo_id, tag) '
                'SELECT id, ? FROM photos WHERE path=?', (tag, to_db(conn, path)))
    conn.commit()


def remove_tag(conn, paths, tag):
    for path in paths:
        conn.execute(
            'DELETE FROM photo_tags WHERE tag=? AND photo_id IN '
            '(SELECT id FROM photos WHERE path=?)', (tag.strip().casefold(), to_db(conn, path)))
    conn.commit()


def get_tags(conn, path):
    cursor = conn.execute(
        'SELECT tag FROM photo_tags JOIN photos ON photos.id = photo_id '
        'WHERE path=? ORDER BY tag', (to_db(conn, path),))
    return [row['tag'] for row in cursor.fetchall()]


def all_cameras(conn):
    cursor = conn.execute(
        "SELECT DISTINCT camera FROM photos WHERE camera IS NOT NULL AND camera <> '' "
        'ORDER BY camera')
    return [row['camera'] for row in cursor.fetchall()]


def search_photos(conn, text=None, date_from=None, date_to=None, camera=None,
                  has_gps=None, favorite=None, media_type=None):
    """Zdjęcia spełniające wszystkie podane warunki. Daty w formacie RRRR-MM-DD."""
    where, params = ['1'], []
    if text and text.strip():
        needle = text.strip().casefold()
        where.append('(instr(fold(path), ?) OR EXISTS (SELECT 1 FROM photo_tags '
                     'WHERE photo_id = photos.id AND instr(tag, ?)))')
        params += [needle, needle]
    if date_from:
        where.append('substr(date_taken, 1, 10) >= ?')
        params.append(date_from)
    if date_to:
        where.append('substr(date_taken, 1, 10) <= ?')
        params.append(date_to)
    if camera:
        where.append('camera = ?')
        params.append(camera)
    if has_gps is not None:
        where.append('lat IS NOT NULL AND lon IS NOT NULL' if has_gps
                     else '(lat IS NULL OR lon IS NULL)')
    if favorite is not None:
        where.append('COALESCE(favorite, 0) = ?')
        params.append(int(favorite))
    if media_type:
        where.append('media_type = ?')
        params.append(media_type)
    return _photos(conn, ' AND '.join(where), params)
