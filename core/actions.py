"""Operacje na plikach: usuwanie do kosza katalogu, przenoszenie i cofanie.

Każdy plik jest zapisywany w dzienniku zaraz po operacji, więc przerwanie
w połowie nie rozjeżdża bazy z dyskiem."""
import json
import shutil
from pathlib import Path

from core.database import add_tags, delete_photo, from_db, get_photo_by_path, get_tags, to_db
from core.scanner import make_thumbnail

TRASH_DIR = '.kosz'


def unique_path(dst, taken=()):
    """Wolna nazwa: plik.jpg, plik_1.jpg, plik_2.jpg… Niczego nie nadpisujemy."""
    dst = Path(dst)
    candidate = dst
    counter = 1
    while candidate.exists() or candidate in taken:
        candidate = dst.with_name(f'{dst.stem}_{counter}{dst.suffix}')
        counter += 1
    return candidate


def _move_file(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(src), str(dst))
    except Exception:
        # Między dyskami move = kopia + usunięcie; nie zostawiamy połówek.
        if src.exists() and dst.exists():
            dst.unlink()
        raise


def _remove_empty_dirs(folder, root):
    folder, root = Path(folder), Path(root)
    while folder != root and root in folder.parents:
        try:
            folder.rmdir()  # działa tylko dla pustego folderu
        except OSError:
            break
        folder = folder.parent


def _new_operation(conn, kind):
    return conn.execute('INSERT INTO operations (kind) VALUES (?)', (kind,)).lastrowid


def _log_item(conn, op_id, src, dst, data=None):
    conn.execute('INSERT INTO operation_items (op_id, src, dst, data) VALUES (?, ?, ?, ?)',
                 (op_id, to_db(conn, src), to_db(conn, dst), data))


def _finish_operation(conn, op_id):
    conn.execute('DELETE FROM operations WHERE id=? AND NOT EXISTS '
                 '(SELECT 1 FROM operation_items WHERE op_id=?)', (op_id, op_id))
    conn.commit()


def delete_photos(conn, root, paths):
    """Przenosi pliki do kosza katalogu. Zwraca (liczba, [błędy])."""
    root = Path(root).resolve()
    op_id = _new_operation(conn, 'delete')
    done, errors = 0, []
    for path in map(Path, paths):
        row = get_photo_by_path(conn, path)
        try:
            if path.exists():
                relative = path.relative_to(root)
                target = unique_path(root / TRASH_DIR / str(op_id) / relative)
                _move_file(path, target)
                if row:
                    row.pop('thumbnail_blob', None)
                    row['tags'] = get_tags(conn, path)
                _log_item(conn, op_id, path, target, json.dumps(row) if row else None)
                _remove_empty_dirs(path.parent, root)
                done += 1
            delete_photo(conn, path, commit=False)
            conn.commit()
        except Exception as e:
            errors.append(f'{path.name}: {e}')
    _finish_operation(conn, op_id)
    return done, errors


def _repoint(conn, old, new):
    """Zmienia ścieżkę wpisu; usuwa widmo, które zajmowało ścieżkę docelową."""
    delete_photo(conn, new, commit=False)
    conn.execute('UPDATE photos SET path=?, filename=? WHERE path=?',
                 (to_db(conn, new), Path(new).name, to_db(conn, old)))


def move_photos(conn, root, moves):
    """Wykonuje listę (skąd, dokąd). Zwraca (liczba, [błędy])."""
    op_id = _new_operation(conn, 'move')
    done, errors = 0, []
    for src, dst in moves:
        src = Path(src)
        try:
            dst = unique_path(dst)
            _move_file(src, dst)
            _repoint(conn, src, dst)
            _log_item(conn, op_id, src, dst)
            conn.commit()
            done += 1
        except Exception as e:
            errors.append(f'{src.name}: {e}')
    _finish_operation(conn, op_id)
    return done, errors


def last_operation(conn):
    """(id, rodzaj, liczba plików) ostatniej operacji albo None."""
    row = conn.execute(
        'SELECT o.id, o.kind, COUNT(i.id) AS n FROM operations o '
        'JOIN operation_items i ON i.op_id = o.id GROUP BY o.id ORDER BY o.id DESC LIMIT 1'
    ).fetchone()
    return (row['id'], row['kind'], row['n']) if row else None


def _restore_row(conn, data, path):
    row = json.loads(data)
    tags = row.pop('tags', [])
    row.pop('id', None)
    row['path'] = to_db(conn, path)
    row['filename'] = Path(path).name
    row['thumbnail_blob'] = make_thumbnail(path)
    delete_photo(conn, path, commit=False)
    conn.execute(f"INSERT INTO photos ({', '.join(row)}) "
                 f"VALUES ({', '.join(':' + c for c in row)})", row)
    add_tags(conn, [path], tags)


def undo_last(conn, root):
    """Cofa ostatnią operację. Zwraca (rodzaj, liczba, [błędy]) albo None."""
    last = last_operation(conn)
    if not last:
        return None
    op_id, kind, _ = last
    root = Path(root).resolve()
    done, errors = 0, []
    items = conn.execute('SELECT * FROM operation_items WHERE op_id=? ORDER BY id DESC',
                         (op_id,)).fetchall()
    for item in items:
        current = Path(from_db(conn, item['dst']))
        original = Path(from_db(conn, item['src']))
        if not current.exists():
            # Nie da się już cofnąć — usuwamy z dziennika, by nie blokować starszych operacji.
            conn.execute('DELETE FROM operation_items WHERE id=?', (item['id'],))
            conn.commit()
            errors.append(f'{original.name}: pliku już nie ma')
            continue
        try:
            original = unique_path(original)
            _move_file(current, original)
            if kind == 'move':
                _repoint(conn, current, original)
            elif item['data']:
                _restore_row(conn, item['data'], original)
            conn.execute('DELETE FROM operation_items WHERE id=?', (item['id'],))
            conn.commit()
            _remove_empty_dirs(current.parent, root)
            done += 1
        except Exception as e:
            errors.append(f'{current.name}: {e}')
    _finish_operation(conn, op_id)
    return kind, done, errors


def trash_count(root):
    return sum(1 for p in (Path(root) / TRASH_DIR).rglob('*') if p.is_file())


def empty_trash(conn, root, send=None):
    """Przenosi kosz katalogu do systemowego Kosza."""
    folder = Path(root).resolve() / TRASH_DIR
    if folder.exists():
        if send is None:
            from send2trash import send2trash as send
        send(str(folder))
    conn.execute("DELETE FROM operation_items WHERE op_id IN "
                 "(SELECT id FROM operations WHERE kind='delete')")
    conn.execute("DELETE FROM operations WHERE kind='delete'")
    conn.commit()
