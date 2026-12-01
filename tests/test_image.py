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

    def test_artifacts_digest_mismatch_before_publication(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            disk=p/"disk.img"
            with disk.open("wb") as stream:
                stream.truncate(4*1024*1024)
            dest=p/"results"
            with self.assertRaisesRegex(image.ImageError,"digest mismatch"):
                image.read_report(disk,N,artifact_names=["RESULT.TXT"],artifact_dir=dest,
                                  expected_image_sha256="0"*64)
            self.assertFalse(dest.exists())

    def test_reconnect_budget_validation(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            efi=p/"helper.efi";efi.write_bytes(b"MZhelper")
            for attempts in (0,9,1801,True,1.5):
                with self.assertRaises(image.ImageError):
                    image.create_image(efi,p/"disk.img",N,eject_efi=efi,target_serial="012345abcdef",
                                       session_id=N,session_step=1,session_count=2,runner_efi=efi,
                                       reconnect_attempts=attempts)
            self.assertFalse((p/"disk.img").exists())

    def test_eject_pair_requires_explicit_identity(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            efi = p / "x.efi"
            efi.write_bytes(b"MZ" + bytes(32))
            for opts in ({"eject_efi": efi}, {"target_serial": "0"*12},
                         {"eject_efi": efi, "target_serial": "A"*12},
                         {"eject_efi": efi, "target_serial": "0"*12+"\n"}):
                with self.assertRaises(image.ImageError):
                    image.create_image(efi, p / "disk.img", N, **opts)
            self.assertFalse((p / "disk.img").exists())

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_FAT") == "1", "mtools integration")
    def test_real_eject_payload_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            efi = p / "probe.efi"
            helper = p / "eject.efi"
            efi.write_bytes(b"MZ" + bytes(range(128)))
            helper.write_bytes(b"MZ" + bytes(range(255)))
            serial = "012345abcdef"
            result = image.create_image(efi, p / "disk.img", N,
                                        eject_efi=helper, target_serial=serial)
            self.assertEqual(result["target_serial"], serial)
            image._tool(["mcopy", "-i", "disk.img", "::/EJECT.EFI", "out.efi"], p)
            image._tool(["mcopy", "-i", "disk.img", "::/TARGET.TXT", "out.txt"], p)
            self.assertEqual((p / "out.efi").read_bytes(), helper.read_bytes())
            self.assertEqual((p / "out.txt").read_bytes(), serial.encode("ascii")+b"\n")
            # No automatic execution path is created.
            for path in ("::/STARTUP.NSH", "::/EFI/BOOT/BOOTX64.EFI"):
                with self.assertRaises(image.ImageError):
                    image._tool(["mcopy", "-i", "disk.img", path, "unexpected"], p)

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_FAT") == "1", "mtools integration")
    def test_real_fat_roundtrip(self):
        self.assertIsNotNone(shutil.which("mformat"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            efi = p / "file (test).efi"
            efi.write_bytes(b"MZ" + bytes(range(256)))
            disk = p / "disk (test).img"
            result = image.create_image(efi, disk, N, size_mib=4)
            self.assertEqual(result["bytes"], 4*1024*1024)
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
