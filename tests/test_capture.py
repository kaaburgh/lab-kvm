from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zlib

from lab_kvm import capture as c
from lab_kvm.cli import main


LIST = """[AVFoundation indev @ 0x123] AVFoundation video devices:
[AVFoundation indev @ 0x123] [0] FaceTime HD Camera
[AVFoundation indev @ 0x123] [1] USB Video
[AVFoundation indev @ 0x123] AVFoundation audio devices:
[AVFoundation indev @ 0x123] [0] USB Audio
"""


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def fixture():
    # A real minimal 1x1 RGB PNG, not merely a signature.
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


def fake_success(args, timeout):
    Path(args[-1]).write_bytes(fixture())
    return subprocess.CompletedProcess(args, 0, "", "")


class CaptureTests(unittest.TestCase):
    def test_device_listing_and_selection(self):
        ds = c.parse_devices(LIST)
        self.assertEqual(ds, [c.Device(0, "FaceTime HD Camera"), c.Device(1, "USB Video")])
        self.assertEqual(c.select_device(ds, "USB Video"), ds[1])
        for name in ("USB", "USB Audio", "missing"):
            with self.assertRaises(c.CaptureError):
                c.select_device(ds, name)
        duplicate = ds + [c.Device(2, "USB Video")]
        with self.assertRaises(c.CaptureError):
            c.select_device(duplicate, "USB Video")
        self.assertEqual(c.select_device(duplicate, "USB Video", 2), duplicate[2])
        with self.assertRaises(c.CaptureError):
            c.select_device(ds, "USB Video", 0)

    def test_no_marker(self):
        with self.assertRaises(c.CaptureError):
            c.parse_devices("Unknown input format: avfoundation")

    def test_nonzero_listing_is_normal(self):
        with patch.object(c, "_run", return_value=subprocess.CompletedProcess([], 1, "", LIST)):
            self.assertEqual(len(c.list_devices()), 2)

    def test_input_parameters(self):
        self.assertEqual(c.avfoundation_input(3, "1920x1080", 30)[-1], "3:none")
        for size in ("640:480", "9999x720", "0x720"):
            with self.assertRaises(c.CaptureError):
                c.dimensions(size)

    def test_png_validation(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.png"
            p.write_bytes(fixture())
            self.assertEqual(c.inspect_png(p).width, 1)
            for bad in (b"", fixture()[:-1], fixture() + b"x",
                        fixture()[:40] + bytes([fixture()[40] ^ 1]) + fixture()[41:]):
                p.write_bytes(bad)
                with self.assertRaises(c.CaptureError):
                    c.inspect_png(p)

    def test_publish_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "capture space (1).png"
            with patch.object(c, "_run", side_effect=fake_success) as run:
                self.assertEqual(c.capture_frame(["-f", "lavfi", "-i", "testsrc"], out, 2).width, 1)
                self.assertEqual(out.read_bytes(), fixture())
                with self.assertRaises(c.CaptureError):
                    c.capture_frame([], out, 2)
                self.assertEqual(run.call_count, 1)
            self.assertEqual(list(Path(td).iterdir()), [out])

    def test_output_race(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "frame.png"
            def race(args, timeout):
                out.write_bytes(b"other writer")
                return fake_success(args, timeout)
            with patch.object(c, "_run", side_effect=race), self.assertRaises(c.CaptureError):
                c.capture_frame([], out, 2)
            self.assertEqual(out.read_bytes(), b"other writer")
            self.assertEqual(list(Path(td).iterdir()), [out])

    def test_failure_does_not_publish(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "frame.png"
            for side_effect in (c.CaptureError("timeout"),
                                lambda args, timeout: subprocess.CompletedProcess(args, 1, "", "no signal"),
                                lambda args, timeout: subprocess.CompletedProcess(args, 0, "", "")):
                with patch.object(c, "_run", side_effect=side_effect), self.assertRaises(c.CaptureError):
                    c.capture_frame([], out, 2)
                self.assertEqual(list(Path(td).iterdir()), [])

    def test_subprocess_timeout(self):
        with patch.object(c.subprocess, "run", side_effect=subprocess.TimeoutExpired("ffmpeg", 1)):
            with self.assertRaisesRegex(c.CaptureError, "exceeded"):
                c._run(["ffmpeg"], 1)

    def test_cli_end_to_end_mock(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "frame.png"
            def fake(args, timeout):
                if "-list_devices" in args:
                    return subprocess.CompletedProcess(args, 1, "", LIST)
                self.assertIn("1:none", args)
                return fake_success(args, timeout)
            with patch.object(c, "_run", side_effect=fake), redirect_stdout(io.StringIO()) as stdout:
                rc = main(["screenshot", "--device", "USB Video", "--output", str(out)])
                self.assertEqual(rc, 0)
                data = json.loads(stdout.getvalue())
                self.assertEqual(data["signal"], "unverified")
                self.assertEqual(data["index"], 1)
            with patch.object(c, "list_devices", return_value=[]), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["screenshot", "--device", "USB Video",
                                       "--output", str(Path(td) / "absent.png")]), 1)

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_SYNTHETIC") == "1", "explicit synthetic test")
    def test_actual_ffmpeg_synthetic_frame(self):
        self.assertIsNotNone(shutil.which("ffmpeg"), "synthetic job must install FFmpeg")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "actual.png"
            frame = c.capture_frame(["-f", "lavfi", "-i", "testsrc=size=320x240:rate=1"], out, 10)
            self.assertEqual((frame.width, frame.height), (320, 240))
            self.assertGreater(frame.bytes, 100)
            self.assertEqual(c.inspect_png(out), frame)


if __name__ == "__main__":
    unittest.main()
