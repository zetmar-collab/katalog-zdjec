import os
import sys

import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


def make_image(path, date=None, orientation=None, size=(40, 20), color='red', camera=None):
    """Zapisuje prawdziwy obraz testowy z opcjonalnymi danymi EXIF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new('RGB', size, color)
    exif = Image.Exif()
    if date:
        exif[306] = date
    if orientation:
        exif[274] = orientation
    if camera:
        exif[272] = camera
    if date or orientation or camera:
        img.save(path, exif=exif.tobytes())
    else:
        img.save(path)
    return path


@pytest.fixture
def catalog(tmp_path):
    from core.database import init_db
    root = tmp_path / 'katalog'
    root.mkdir()
    conn = init_db(str(root / '.photo_catalog.db'))
    yield root, conn
    conn.close()


def files_in(root):
    """Pliki w katalogu, bez bazy i kosza."""
    return sorted(
        p.relative_to(root).as_posix() for p in root.rglob('*')
        if p.is_file() and not any(part.startswith('.') for part in p.relative_to(root).parts)
    )
