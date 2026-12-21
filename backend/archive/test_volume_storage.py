"""Volume storage tolerates filesystems without flock (Wasmer Edge ENOSYS)."""

import errno
import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase

from config import storage as volume_storage
from config.storage import VolumeFileSystemStorage


class VolumeFileSystemStorageTests(TestCase):
    def test_save_succeeds_when_lock_raises_enosys(self):
        def raising_lock(fd, operation):
            raise OSError(errno.ENOSYS, "Function not implemented")

        original = volume_storage._real_lock
        volume_storage._real_lock = raising_lock
        self.addCleanup(setattr, volume_storage, "_real_lock", original)
        with tempfile.TemporaryDirectory() as tmp:
            storage = VolumeFileSystemStorage(location=tmp)
            name = storage.save("probe.txt", ContentFile(b"hello"))
            self.assertTrue(storage.exists(name))
            with storage.open(name) as handle:
                self.assertEqual(handle.read(), b"hello")

    def test_lock_errors_other_than_enosys_propagate(self):
        def raising_lock(fd, operation):
            raise OSError(errno.EACCES, "Permission denied")

        original = volume_storage._real_lock
        volume_storage._real_lock = raising_lock
        self.addCleanup(setattr, volume_storage, "_real_lock", original)
        with tempfile.TemporaryDirectory() as tmp:
            storage = VolumeFileSystemStorage(location=tmp)
            with self.assertRaises(OSError):
                storage.save("probe.txt", ContentFile(b"hello"))
