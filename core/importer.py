"""Import i eksport plików oraz wykrywanie duplikatów po zawartości."""
import hashlib
import os
import shutil
from pathlib import Path

from core.actions import unique_path
from core.database import from_db, search_photos, to_db
from core.scanner import find_media

__all__ = ['find_media', 'file_hash', 'split_duplicates', 'copy_files', 'find_catalog_duplicates']


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _catalog_hash(conn, path):
    """Skrót pliku z katalogu, liczony raz i zapamiętywany."""
    key = to_db(conn, path)
    row = conn.execute('SELECT content_hash FROM photos WHERE path=?', (key,)).fetchone()
    if row and row['content_hash']:
        return row['content_hash']
    digest = file_hash(path)
    conn.execute('UPDATE photos SET content_hash=? WHERE path=?', (digest, key))
    return digest


def split_duplicates(conn, files, should_stop=None):
    """Dzieli pliki na (nowe, [(plik, istniejący_odpowiednik)])."""
    new, duplicates, seen = [], [], {}
    for file in map(Path, files):
        if should_stop and should_stop():
            break
        try:
            size = file.stat().st_size
            digest = file_hash(file)
        except OSError:
            new.append(file)  # błąd odczytu zgłosi kopiowanie
            continue
        match = seen.get(digest)
        if match is None:
            for row in conn.execute('SELECT path FROM photos WHERE size=?', (size,)).fetchall():
                existing = from_db(conn, row['path'])
                if os.path.isfile(existing) and _catalog_hash(conn, existing) == digest:
                    match = Path(existing)
                    break
        if match is None:
            seen[digest] = file
            new.append(file)
        else:
            duplicates.append((file, match))
    conn.commit()
    return new, duplicates


def copy_files(files, dest, progress=None, should_stop=None):
    """Kopiuje pliki do `dest` bez nadpisywania. Zwraca (skopiowane, [błędy])."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    files = [Path(f) for f in files]
    copied, errors = [], []
    for i, src in enumerate(files):
        if should_stop and should_stop():
            break
        partial = dest / f'.{src.name}.part'
        try:
            shutil.copy2(str(src), str(partial))
            target = unique_path(dest / src.name)
            os.rename(partial, target)
            copied.append(target)
        except Exception as e:
            errors.append(f'{src.name}: {e}')
            if partial.exists():
                partial.unlink()
        if progress:
            progress(i + 1, len(files), src.name)
    return copied, errors


def find_catalog_duplicates(conn):
    """Grupy zdjęć o identycznej zawartości."""
    by_size = {}
    for photo in search_photos(conn):
        if photo['size'] is not None:
            by_size.setdefault(photo['size'], []).append(photo)
    by_hash = {}
    for group in by_size.values():
        if len(group) < 2:
            continue
        for photo in group:
            if os.path.isfile(photo['path']):
                by_hash.setdefault(_catalog_hash(conn, photo['path']), []).append(photo)
    conn.commit()
    return [sorted(g, key=lambda p: p['path']) for g in by_hash.values() if len(g) > 1]
