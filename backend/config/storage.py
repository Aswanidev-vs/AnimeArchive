"""Filesystem storage that tolerates volumes without `flock`.

Wasmer Edge volumes are S3-backed and their VFS returns ENOSYS for
`flock(2)`. Django's `FileSystemStorage._save` locks the freshly created
file before writing chunks, so every local save (uploads, thumbnails,
covers) failed there with `OSError: [Errno 52] Function not implemented`
while Docker/local disks (which implement flock) worked fine.

Locking is advisory protection against concurrent writers racing the
same path; losing it on a volume that cannot provide it is safe for this
archive (stored names are unique per upload), so ENOSYS from lock/unlock
is swallowed and every other error still propagates.
"""

import errno

from django.core.files import locks
from django.core.files.storage import FileSystemStorage

_real_lock = locks.lock
_real_unlock = locks.unlock


def _tolerant_lock(fd, operation):
    try:
        _real_lock(fd, operation)
    except OSError as exc:
        if exc.errno != errno.ENOSYS:
            raise


def _tolerant_unlock(fd):
    try:
        _real_unlock(fd)
    except OSError as exc:
        if exc.errno != errno.ENOSYS:
            raise


# Patched at import: FileSystemStorage resolves locks.lock/unlock through
# the module at call time, so this covers every storage instance.
locks.lock = _tolerant_lock
locks.unlock = _tolerant_unlock


class VolumeFileSystemStorage(FileSystemStorage):
    """FileSystemStorage for volumes that may not implement flock."""

    pass
