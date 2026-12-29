from pathlib import Path

from core.actions import unique_path
from core.database import get_all_weeks, get_photos_by_week


def plan_organize(conn, root, only=None):
    """Lista (skąd, dokąd) układająca pliki w RRRR/Wnn. Niczego nie zmienia.

    `only` ogranicza plan do wskazanych plików (np. świeżo zaimportowanych)."""
    root = Path(root).resolve()
    wanted = None if only is None else {Path(p) for p in only}
    moves, taken = [], set()

    for year, week in get_all_weeks(conn):
        dest_dir = root / str(year) / f'W{week:02d}'
        for photo in get_photos_by_week(conn, year, week):
            src = Path(photo['path'])
            if wanted is not None and src not in wanted:
                continue
            if src.parent == dest_dir or not src.exists():
                continue
            dst = unique_path(dest_dir / src.name, taken)
            taken.add(dst)
            moves.append((str(src), str(dst)))

    return moves
