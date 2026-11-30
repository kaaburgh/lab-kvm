import os
from pathlib import Path
import shutil
import tempfile
import unittest

from lab_kvm import image

N = "0123456789abcdef" * 2


class ReportTests(unittest.TestCase):
    def test_strict_nonce_and_report(self):
        image.verify_report(image.expected_report(N), N)
        for bad in ("", "A"*32, "0"*31, "0"*32+"\n", "../evil"):
            with self.assertRaises(image.ImageError):
                image.validate_nonce(bad)
        for bad in (b"", image.expected_report("0"*32), image.expected_report(N)+b"x",
                    image.expected_report(N).replace(b"ok", b"error")):
            with self.assertRaises(image.ImageError):
                image.verify_report(bad, N)

    def test_reject_bad_inputs_without_mtools(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            efi = p / "x.efi"
            efi.write_bytes(b"not PE")
            with self.assertRaises(image.ImageError):
                image.create_image(efi, p / "disk.img", N)
            (p / "existing.img").write_bytes(b"keep")
            with self.assertRaises(image.ImageError):
                image.create_image(efi, p / "existing.img", N)
            self.assertEqual((p / "existing.img").read_bytes(), b"keep")
            link = p / "link.efi"
            link.symlink_to(efi)
            with self.assertRaises(OSError):
                image.create_image(link, p / "disk.img", N)

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_FAT") == "1", "mtools integration")
    def test_real_fat_roundtrip(self):
        self.assertIsNotNone(shutil.which("mformat"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            efi = p / "file (test).efi"
            efi.write_bytes(b"MZ" + bytes(range(256)))
            disk = p / "disk (test).img"
            result = image.create_image(efi, disk, N)
            self.assertEqual(result["bytes"], disk.stat().st_size)
            with self.assertRaises(image.ImageError):
                image.read_report(disk, N) # no fabricated report
            # Copy to controlled name for mtools; simulate a report for parser testing.
            disk.rename(p / "disk.img")
            (p / "report.txt").write_bytes(image.expected_report(N))
            image._tool(["mcopy", "-i", "disk.img", "report.txt", "::/REPORT.TXT"], p)
            self.assertEqual(image.read_report(p / "disk.img", N)["status"], "ok")
            with self.assertRaises(image.ImageError):
                image.read_report(p / "disk.img", "0"*32)


if __name__ == "__main__":
    unittest.main()
