"""One-shot capture: explicit source, finite wait, no partial published file."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import zlib


class CaptureError(RuntimeError):
    """Capture could not be completed safely."""


@dataclass(frozen=True)
class Device:
    index: int
    name: str


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    bytes: int


_DEVICE = re.compile(r"^\s*(?:\[[^\]\r\n]+\]\s*)?\[(\d+)\]\s+(.+?)\s*$")
_SIZE = re.compile(r"([1-9]\d{0,3})x([1-9]\d{0,3})")
_PNG = b"\x89PNG\r\n\x1a\n"
_MAX_PNG = 64 * 1024 * 1024


def parse_devices(stderr: str) -> list[Device]:
    """Only parse AVFoundation's video section, not microphones."""
    video = False
    seen_video = False
    devices = []
    for line in stderr.splitlines():
        if "AVFoundation video devices:" in line:
            video = seen_video = True
        elif "AVFoundation audio devices:" in line:
            video = False
        elif video and (match := _DEVICE.fullmatch(line)):
            devices.append(Device(int(match[1]), match[2]))
    if not seen_video:
        raise CaptureError("FFmpeg did not list AVFoundation video devices: " + stderr[-1200:])
    if len({d.index for d in devices}) != len(devices):
        raise CaptureError("Duplicate AVFoundation device indices")
    return devices


def select_device(devices: list[Device], name: str, index: int | None = None) -> Device:
    matches = [d for d in devices if d.name == name and (index is None or d.index == index)]
    if len(matches) != 1:
        raise CaptureError("Capture device selection is missing or ambiguous; run devices and check exact name/index")
    return matches[0]


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    if not 0 < timeout <= 120:
        raise CaptureError("Timeout must be greater than zero and at most 120 seconds")
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise CaptureError(f"FFmpeg exceeded {timeout:.2f} seconds") from exc
    except OSError as exc:
        raise CaptureError(f"Could not start FFmpeg: {exc}") from exc


def list_devices(timeout: float = 10, ffmpeg: str = "ffmpeg") -> list[Device]:
    # AVFoundation deliberately exits nonzero after listing; parse the explicit marker.
    proc = _run([ffmpeg, "-hide_banner", "-nostdin", "-f", "avfoundation",
                 "-list_devices", "true", "-i", ""], timeout)
    return parse_devices(proc.stderr)


def dimensions(size: str) -> tuple[int, int]:
    m = _SIZE.fullmatch(size)
    if not m or max(int(m[1]), int(m[2])) > 4096:
        raise CaptureError("Size must be WIDTHxHEIGHT, each in 1..4096")
    return int(m[1]), int(m[2])


def avfoundation_input(index: int, size: str, fps: int) -> list[str]:
    dimensions(size)
    if index < 0 or not 1 <= fps <= 120:
        raise CaptureError("Invalid capture device index or frame rate")
    return ["-f", "avfoundation", "-framerate", str(fps), "-video_size", size,
            "-i", f"{index}:none"]


def inspect_png(path: Path) -> Frame:
    """Check PNG framing, chunk CRCs, dimensions and a terminal IEND.

    Not a general-purpose PNG decoder; valid framing does not prove a real HDMI signal.
    """
    size = path.stat().st_size
    if not 0 < size <= _MAX_PNG:
        raise CaptureError("PNG is empty or too large")
    with path.open("rb") as f:
        if f.read(8) != _PNG:
            raise CaptureError("FFmpeg did not produce PNG")
        width = height = 0
        saw_data = False
        first = True
        while True:
            header = f.read(8)
            if len(header) != 8:
                raise CaptureError("Truncated PNG")
            n, kind = struct.unpack(">I4s", header)
            if n > size - f.tell() - 4:
                raise CaptureError("Invalid PNG chunk length")
            data = f.read(n)
            crc = f.read(4)
            if len(data) != n or len(crc) != 4 or zlib.crc32(kind + data) != int.from_bytes(crc, "big"):
                raise CaptureError("PNG chunk CRC mismatch")
            if first:
                if kind != b"IHDR" or n != 13:
                    raise CaptureError("PNG missing IHDR")
                width, height = struct.unpack(">II", data[:8])
                if not 1 <= width <= 4096 or not 1 <= height <= 4096:
                    raise CaptureError("Invalid PNG dimensions")
                first = False
            elif kind == b"IDAT":
                saw_data = True
            elif kind == b"IEND":
                if n or not saw_data or f.read(1):
                    raise CaptureError("Invalid PNG termination")
                return Frame(width, height, size)


def capture_frame(input_args: list[str], output: Path, timeout: float,
                  ffmpeg: str = "ffmpeg") -> Frame:
    """Internal primitive; callers construct trusted FFmpeg input arguments."""
    output = Path(output)
    if output.suffix.lower() != ".png":
        raise CaptureError("Output must have a .png suffix")
    if os.path.lexists(output):
        raise CaptureError(f"Refusing to overwrite {output}")
    tmp = None
    try:
        # Keep the temporary file on the same filesystem for atomic publication.
        with tempfile.NamedTemporaryFile(prefix=".lab-kvm-", suffix=".png",
                                         dir=output.parent, delete=False) as f:
            tmp = Path(f.name)
        proc = _run([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                     *input_args, "-map", "0:v:0", "-frames:v", "1", "-an",
                     "-c:v", "png", "-threads", "1", "-f", "image2", "-update", "1",
                     str(tmp)], timeout)
        if proc.returncode:
            raise CaptureError(f"FFmpeg failed ({proc.returncode}): {proc.stderr[-1600:]}")
        frame = inspect_png(tmp)
        # link() fails if another writer created the output while FFmpeg ran.
        os.link(tmp, output)
        return frame
    except OSError as exc:
        raise CaptureError(f"Could not save capture: {exc}") from exc
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def screenshot(name: str, output: Path, *, index: int | None = None,
               size: str = "1920x1080", fps: int = 30,
               timeout: float = 15, ffmpeg: str = "ffmpeg") -> dict:
    dimensions(size)
    if not 1 <= fps <= 120 or not 0 < timeout <= 120:
        raise CaptureError("Invalid frame rate or timeout")
    if os.path.lexists(output):
        raise CaptureError(f"Refusing to overwrite {output}")
    start = time.monotonic()
    device = select_device(list_devices(min(timeout, 10), ffmpeg), name, index)
    remaining = timeout - (time.monotonic() - start)
    if remaining <= 0:
        raise CaptureError("Capture deadline elapsed during discovery")
    frame = capture_frame(avfoundation_input(device.index, size, fps), output, remaining, ffmpeg)
    return {"device": device.name, "index": device.index, "path": str(output),
            "width": frame.width, "height": frame.height, "bytes": frame.bytes,
            "elapsed_ms": round((time.monotonic() - start) * 1000),
            "signal": "unverified"}
