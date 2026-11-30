from pathlib import Path
import os
import tempfile
import unittest
from lab_kvm import backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.a=self.root/"read-a.bin"
        self.b=self.root/"read-b.bin"
        for p in (self.a,self.b):
            with p.open("wb") as f:
                f.write(b"\xe9")
                f.truncate(4*1024*1024)
            p.chmod(0o600)
    def test_equal_distinct(self):
        r=backup.verify(self.a,self.b,4)
        self.assertTrue(r["matching_distinct_files"])
        self.assertFalse(r["device_identity_verified"])
        self.assertFalse(r["restore_verified"])
        self.assertEqual(len(r["sha256"]),64)
    def test_size_and_digest(self):
        with self.assertRaises(backup.BackupError):backup.verify(self.a,self.b,8)
        with self.b.open("r+b") as f:
            f.seek(9);f.write(b"x")
        with self.assertRaisesRegex(backup.BackupError,"mismatch"):backup.verify(self.a,self.b,4)
    def test_alias_and_symlink(self):
        self.b.unlink();os.link(self.a,self.b)
        with self.assertRaisesRegex(backup.BackupError,"alias"):backup.verify(self.a,self.b,4)
        self.b.unlink();self.b.symlink_to(self.a)
        with self.assertRaises(OSError):backup.verify(self.a,self.b,4)
    def test_permissions_and_blank(self):
        self.b.chmod(0o644)
        with self.assertRaisesRegex(backup.BackupError,"private"):backup.verify(self.a,self.b,4)
        self.b.chmod(0o600)
        with self.b.open("wb") as f:f.truncate(4*1024*1024)
        with self.assertRaisesRegex(backup.BackupError,"Blank"):backup.verify(self.a,self.b,4)
