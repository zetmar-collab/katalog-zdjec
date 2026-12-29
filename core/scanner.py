import io
import logging
import os
import struct
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from core.database import delete_photo, from_db, to_db, upsert_photo
from core.gps import parse_gps_dms

try:
    import exifread
    HAS_EXIFREAD = True
except ImportError:
    HAS_EXIFREAD = False

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HAS_HEIF = True
except ImportError:
    HAS_HEIF = False

log = logging.getLogger(__name__)

# Standardowe formaty obsługiwane przez Pillow
PILLOW_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.heic', '.heif'}

# Formaty RAW (wymagają exifread do metadanych, embedded JPEG do miniatur)
RAW_EXTENSIONS = {
    '.cr2', '.cr3',   # Canon
    '.nef', '.nrw',   # Nikon
    '.arw', '.srf', '.sr2',  # Sony
    '.orf',           # Olympus
    '.rw2',           # Panasonic
    '.dng',           # Adobe DNG (universal)
    '.raf',           # Fujifilm
    '.pef', '.ptx',   # Pentax
    '.srw',           # Samsung
    '.3fr',           # Hasselblad
    '.mrw',           # Minolta
    '.erf',           # Epson
    '.kdc', '.dcr',   # Kodak
    '.x3f',           # Sigma
    '.rwl',           # Leica
    '.mef',           # Mamiya
}

VIDEO_EXTENSIONS = {'.mp4', '.mov', '.m4v', '.avi'}

SUPPORTED_EXTENSIONS = PILLOW_EXTENSIONS | RAW_EXTENSIONS | VIDEO_EXTENSIONS

_EXIF_IFD = 0x8769
_GPS_IFD = 0x8825
_DATE_TAGS = (36867, 36868, 306)  # DateTimeOriginal, DateTimeDigitized, DateTime
_MAC_EPOCH_OFFSET = 2082844800    # sekundy między 1904 a 1970 (MP4/MOV)


def media_type(path):
    return 'video' if Path(path).suffix.lower() in VIDEO_EXTENSIONS else 'image'


def find_media(root):
    """Wszystkie obsługiwane pliki pod `root`; foldery ukryte (np. kosz) pomijane."""
    found = []
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [d for d in subfolders if not d.startswith('.')]
        for name in names:
            if not name.startswith('.') and Path(name).suffix.lower() in SUPPORTED_EXTENSIONS:
                found.append(Path(folder) / name)
    return sorted(found)


# ---------------------------------------------------------------------------
# Metadane
# ---------------------------------------------------------------------------

def _parse_exif_date(date_str):
    for fmt in ('%Y:%m:%d %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(date_str.strip().rstrip('\x00'), fmt)
        except (ValueError, AttributeError):
            continue
    return None


def _camera_name(make, model):
    make = str(make or '').strip().rstrip('\x00')
    model = str(model or '').strip().rstrip('\x00')
    if not model:
        return make or None
    if make and not model.casefold().startswith(make.split()[0].casefold()):
        return f'{make} {model}'
    return model


def _read_exif_pillow(path, result):
    with Image.open(path) as img:
        exif = img.getexif()
        tags = dict(exif)
        tags.update(exif.get_ifd(_EXIF_IFD))
        gps = exif.get_ifd(_GPS_IFD)
    names = Image.ExifTags.TAGS
    result['exif'] = {
        str(names.get(k, k)): str(v) for k, v in tags.items()
        if k not in (_EXIF_IFD, _GPS_IFD) and not isinstance(v, bytes)
    }
    for tag in _DATE_TAGS:
        dt = _parse_exif_date(tags.get(tag))
        if dt:
            result['date_taken'] = dt
            break
    if gps:
        result['lat'], result['lon'] = parse_gps_dms(gps)
    result['camera'] = _camera_name(tags.get(271), tags.get(272))
    result['orientation'] = tags.get(274, 1)


def _exifread_decimal(tag_values, ref):
    """Konwertuje DMS z exifread na dziesiętne stopnie."""
    try:
        d, m, s = (float(Fraction(str(v))) for v in tag_values[:3])
        decimal = d + m / 60 + s / 3600
        if str(ref).strip().upper() in ('S', 'W'):
            decimal = -decimal
        return decimal
    except Exception:
        return None


def _exifread_tags(path):
    if not HAS_EXIFREAD:
        return {}
    with open(path, 'rb') as f:
        return exifread.process_file(f, details=False, strict=False)


def _read_exif_raw(path, result):
    tags = _exifread_tags(path)
    for tag_name in ('EXIF DateTimeOriginal', 'EXIF DateTimeDigitized', 'Image DateTime'):
        if tag_name in tags:
            dt = _parse_exif_date(str(tags[tag_name]))
            if dt:
                result['date_taken'] = dt
                break
    lat, lat_ref = tags.get('GPS GPSLatitude'), tags.get('GPS GPSLatitudeRef')
    lon, lon_ref = tags.get('GPS GPSLongitude'), tags.get('GPS GPSLongitudeRef')
    if lat and lat_ref and lon and lon_ref:
        result['lat'] = _exifread_decimal(lat.values, lat_ref)
        result['lon'] = _exifread_decimal(lon.values, lon_ref)
    result['camera'] = _camera_name(tags.get('Image Make'), tags.get('Image Model'))
    orientation = tags.get('Image Orientation')
    if orientation is not None and orientation.values:
        result['orientation'] = orientation.values[0]
    result['exif'] = {
        k: str(v) for k, v in tags.items()
        if not k.startswith(('Thumbnail', 'JPEGThumbnail'))
    }


def _video_date(path):
    """Data nagrania z atomu moov/mvhd (MP4, MOV); None gdy brak."""
    with open(path, 'rb') as f:
        end = os.fstat(f.fileno()).st_size
        while f.tell() + 8 <= end:
            start = f.tell()
            size, kind = struct.unpack('>I4s', f.read(8))
            if size == 1:
                size = struct.unpack('>Q', f.read(8))[0]
            elif size == 0:
                size = end - start
            if kind == b'moov':
                end = start + size
                continue  # wchodzimy do środka
            if kind == b'mvhd':
                version = f.read(4)[0]
                seconds = struct.unpack('>Q' if version == 1 else '>I',
                                        f.read(8 if version == 1 else 4))[0]
                if seconds <= _MAC_EPOCH_OFFSET:
                    return None
                return datetime.fromtimestamp(seconds - _MAC_EPOCH_OFFSET)
            if size < 8:
                return None
            f.seek(start + size)
    return None


def read_exif(path):
    path = Path(path)
    result = {'date_taken': None, 'lat': None, 'lon': None, 'exif': {},
              'camera': None, 'orientation': 1}
    try:
        if path.suffix.lower() in VIDEO_EXTENSIONS:
            result['date_taken'] = _video_date(path)
        elif path.suffix.lower() in RAW_EXTENSIONS:
            _read_exif_raw(path, result)
        else:
            _read_exif_pillow(path, result)
    except Exception as e:  # uszkodzone metadane nie mogą blokować katalogowania
        log.debug('metadane %s: %s', path, e)

    if result['date_taken'] is None:
        result['date_taken'] = datetime.fromtimestamp(os.path.getmtime(path))
    return result


# ---------------------------------------------------------------------------
# Obrazy i miniatury
# ---------------------------------------------------------------------------

def _embedded_jpeg(path):
    """Największy osadzony podgląd JPEG z pliku RAW (pierwsze 20 MB)."""
    with open(path, 'rb') as f:
        data = f.read(20 * 1024 * 1024)
    best = b''
    start = 0
    while True:
        pos = data.find(b'\xff\xd8\xff', start)
        if pos == -1:
            break
        end = data.find(b'\xff\xd9', pos)
        if end != -1 and end + 2 - pos > len(best):
            best = data[pos:end + 2]
        start = pos + 3
    return best if len(best) >= 5000 else None


_ORIENTATION_TRANSPOSE = {
    2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def load_image(path, max_size=None):
    """Obraz RGB ustawiony zgodnie z orientacją EXIF albo None."""
    path = Path(path)
    try:
        if path.suffix.lower() in RAW_EXTENSIONS:
            blob = _embedded_jpeg(path)
            if blob:
                img = Image.open(io.BytesIO(blob))
                if img.getexif().get(274):
                    img = ImageOps.exif_transpose(img)
                else:
                    tag = _exifread_tags(path).get('Image Orientation')
                    method = _ORIENTATION_TRANSPOSE.get(tag.values[0]) if tag else None
                    if method is not None:
                        img = img.transpose(method)
                if max_size:
                    img.thumbnail(max_size, Image.Resampling.LANCZOS)
                return img.convert('RGB')
        with Image.open(path) as img:
            if max_size:
                img.draft('RGB', (max_size[0] * 2, max_size[1] * 2))
            img = ImageOps.exif_transpose(img)
            if max_size:
                img.thumbnail(max_size, Image.Resampling.LANCZOS)
            return img.convert('RGB')
    except Exception as e:
        log.debug('nie można odczytać obrazu %s: %s', path, e)
        return None


def _video_placeholder(size):
    w, h = size
    img = Image.new('RGB', size, (40, 40, 48))
    ImageDraw.Draw(img).polygon(
        [(w * 0.38, h * 0.3), (w * 0.38, h * 0.7), (w * 0.72, h * 0.5)], fill=(235, 235, 235))
    return img


def make_thumbnail(path, size=(150, 150)):
    if media_type(path) == 'video':
        img = _video_placeholder(size)
    else:
        img = load_image(path, size)
    if img is None:
        return None
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=70)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Skanowanie
# ---------------------------------------------------------------------------

@dataclass
class ScanResult:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    errors: list = field(default_factory=list)  # [(nazwa, opis)]
    cancelled: bool = False


def date_to_year_week(dt):
    iso = dt.isocalendar()
    return iso[0], iso[1]


def _scan_file(conn, path, stat, known):
    exif = read_exif(path)
    dt = exif['date_taken']
    year, week = date_to_year_week(dt)
    upsert_photo(conn, {
        'path': str(path),
        'filename': path.name,
        'date_taken': dt.strftime('%Y-%m-%d %H:%M:%S'),
        'year': year,
        'week': week,
        'lat': exif['lat'],
        'lon': exif['lon'],
        'thumbnail_blob': make_thumbnail(path),
        'size': stat.st_size,
        'mtime': stat.st_mtime,
        'camera': exif['camera'],
        'media_type': media_type(path),
    }, commit=False)
    # Wpisy sprzed obsługi orientacji: ręczny obrót korygował ten sam błąd.
    if known is not None and known['size'] is None and exif['orientation'] in (3, 6, 8):
        conn.execute('UPDATE photos SET rotation=0 WHERE path=?', (to_db(conn, path),))


def _follow_case_renames(conn, files, known):
    """Windows nie rozróżnia wielkości liter: bez tego zmiana `a.jpg` → `A.jpg`
    dałaby dwa wpisy wskazujące ten sam plik."""
    folded = {stored.casefold(): stored for stored in known}
    for path in files:
        key = to_db(conn, path)
        old = folded.get(key.casefold())
        if key in known or old is None:
            continue
        old_path = from_db(conn, old)
        if os.path.exists(old_path) and os.path.samefile(old_path, path):
            conn.execute('UPDATE photos SET path=?, filename=? WHERE path=?',
                         (key, path.name, old))
            known[key] = known.pop(old)


def scan_catalog(conn, root, progress=None, should_stop=None):
    """Aktualizuje bazę: czyta tylko pliki nowe i zmienione, usuwa wpisy-widma."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f'Folder katalogu jest niedostępny: {root}')

    result = ScanResult()
    known = {row['path']: row for row in conn.execute('SELECT path, size, mtime FROM photos')}
    files = find_media(root)
    _follow_case_renames(conn, files, known)

    for i, path in enumerate(files):
        if should_stop and should_stop():
            result.cancelled = True
            break
        if progress:
            progress(i + 1, len(files), path.name)
        try:
            stat = path.stat()
            row = known.get(to_db(conn, path))
            if row is not None and row['size'] == stat.st_size and row['mtime'] == stat.st_mtime:
                result.unchanged += 1
                continue
            _scan_file(conn, path, stat, row)
            if row is None:
                result.added += 1
            else:
                result.updated += 1
        except Exception as e:
            result.errors.append((path.name, str(e)))
        if (i + 1) % 50 == 0:
            conn.commit()

    if not result.cancelled:
        for stored in known:
            path = from_db(conn, stored)
            if not os.path.isfile(path):
                delete_photo(conn, path, commit=False)
                result.removed += 1
    conn.commit()
    return result
