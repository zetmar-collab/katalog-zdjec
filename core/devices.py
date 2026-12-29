"""Wykrywanie kart SD, pamięci USB i aparatów."""
import glob
import os
import string
import sys

_REMOVABLE = 2
_FIXED = 3


def _windows_drives():
    import ctypes
    kernel32 = ctypes.windll.kernel32
    mask = kernel32.GetLogicalDrives()
    for index, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << index):
            root = f'{letter}:\\'
            yield root, kernel32.GetDriveTypeW(root)


def _device(path, kind, name=None):
    return {'name': name or os.path.basename(path.rstrip('/\\')) or path,
            'path': path, 'type': kind}


def find_removable_devices(platform=None, drives=None, is_dir=os.path.isdir):
    platform = platform or sys.platform
    if platform == 'win32':
        system = os.environ.get('SystemDrive', 'C:').upper()
        found = []
        for root, kind in (drives or _windows_drives)():
            if root.upper().startswith(system):
                continue
            # Część czytników kart zgłasza się jako dysk stały — wtedy szukamy DCIM.
            if kind == _REMOVABLE or (kind == _FIXED and is_dir(root + 'DCIM')):
                found.append(_device(root, 'USB / Karta SD', root))
        return found

    if platform == 'darwin':
        patterns = ['/Volumes/*']
    else:
        patterns = ['/media/*', '/media/*/*', '/run/media/*/*']
    found = [_device(path, 'USB / Karta SD')
             for pattern in patterns for path in sorted(glob.glob(pattern))
             if os.path.ismount(path)]

    for prefix, kind in (('mtp:', 'MTP (telefon / aparat)'), ('gphoto2:', 'PTP (aparat)')):
        for path in glob.glob(f'/run/user/*/gvfs/{prefix}*'):
            if is_dir(path):
                label = os.path.basename(path).replace(prefix, '').replace('%2C', ',')
                found.append(_device(path, kind, label))
    return found
