"""Offline FAT image construction and strict UEFI report verification.

Never use these functions on an image currently exported to a physical target.
The firmware ownership protocol must enforce this.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile

IMAGE_SIZES_MIB = (4, 8, 16, 32, 64)
SUPPORTED_IMAGE_SIZES = tuple(n * 1024 * 1024 for n in IMAGE_SIZES_MIB)
IMAGE_SIZE = max(SUPPORTED_IMAGE_SIZES) # legacy default and upper bound
NONCE_RE = re.compile(r"[0-9a-f]{32}")
SERIAL_RE = re.compile(r"[0-9a-f]{12}")
REPORT_PREFIX = b"LABKVM-PROBE/1\nnonce="
MAX_EFI = 16 * 1024 * 1024


class ImageError(RuntimeError):
    pass


def validate_nonce(nonce: str) -> str:
    if NONCE_RE.fullmatch(nonce) is None:
        raise ImageError("Nonce must be exactly 32 lowercase hex digits")
    return nonce


def expected_report(nonce: str) -> bytes:
    return REPORT_PREFIX + validate_nonce(nonce).encode("ascii") + b"\nstatus=ok\n"


def verify_report(data: bytes, nonce: str) -> None:
    if data != expected_report(nonce):
        raise ImageError("Report missing, malformed, stale, or mismatched nonce")


def _tool(args: list[str], cwd: Path) -> None:
    # cwd and relative filenames are private and controlled; avoid interpreting
    # operator filenames as mtools options, image offsets or drive specifiers.
    env = dict(os.environ, MTOOLSRC="/dev/null", LC_ALL="C")
    try:
        p = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ImageError(f"{args[0]} could not complete: {exc}") from exc
    if p.returncode:
        raise ImageError(f"{args[0]} failed: {p.stderr[-1200:].decode(errors='replace')}")


def _regular(path: Path, limit: int, exact_size: int | None = None) -> bytes:
    # No symlinks, device nodes or named pipes; bounded snapshot of local input.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        meta = os.fstat(f.fileno())
        if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= limit:
            raise ImageError("Expected bounded regular file")
        if exact_size is not None and meta.st_size != exact_size:
            raise ImageError("Unexpected image size")
        data = f.read(limit + 1)
        if len(data) != meta.st_size:
            raise ImageError("Input changed while reading")
        after = os.fstat(f.fileno())
        if (after.st_mtime_ns, after.st_ctime_ns, after.st_size) != (
                meta.st_mtime_ns, meta.st_ctime_ns, meta.st_size):
            raise ImageError("Input changed while reading")
        return data


def create_image(efi: Path, output: Path, nonce: str | None = None, *,
                 eject_efi: Path | None = None, target_serial: str | None = None, size_mib: int = 64,
                 session_id: str | None = None, session_step: int | None = None,
                 session_count: int | None = None, runner_efi: Path | None = None) -> dict:
    """Create a fresh disposable image, with no automatic EFI execution."""
    if type(size_mib) is not int or size_mib not in IMAGE_SIZES_MIB:
        raise ImageError("Image size must be 4, 8, 16, 32 or 64 MiB")
    size = size_mib * 1024 * 1024
    nonce = validate_nonce(nonce) if nonce is not None else secrets.token_hex(16)
    if (eject_efi is None) != (target_serial is None):
        raise ImageError("Eject helper and explicit target serial must be supplied together")
    if target_serial is not None and SERIAL_RE.fullmatch(target_serial) is None:
        raise ImageError("Target serial must be exactly 12 lowercase hex digits")
    session = any(x is not None for x in (session_id, session_step, session_count, runner_efi))
    if session:
        if (session_id is None or NONCE_RE.fullmatch(session_id) is None or
                type(session_step) is not int or type(session_count) is not int or
                not 1 <= session_step <= session_count <= 20 or eject_efi is None or
                (runner_efi is not None) != (session_step == 1)):
            raise ImageError("Session requires 32-hex ID, step/count 1–20, eject/target, runner only on step 1")
    output = Path(output)
    if os.path.lexists(output):
        raise ImageError("Refusing to overwrite existing image")
    program = _regular(Path(efi), MAX_EFI)
    if not program.startswith(b"MZ"):
        raise ImageError("Input lacks a PE/COFF executable signature")
    payloads = {"PROBE.EFI": program, "NONCE.TXT": nonce.encode("ascii") + b"\n"}
    if eject_efi is not None:
        helper = _regular(Path(eject_efi), MAX_EFI)
        if not helper.startswith(b"MZ"):
            raise ImageError("Eject helper lacks a PE/COFF executable signature")
        payloads["EJECT.EFI"] = helper
        payloads["TARGET.TXT"] = target_serial.encode("ascii") + b"\n"
    if session:
        payloads["SESSION.TXT"] = f"LABKVM-SESSION/1\nid={session_id}\nstep={session_step:02d}/{session_count:02d}\n".encode("ascii")
        if runner_efi is not None:
            runner = _regular(Path(runner_efi), MAX_EFI)
            if not runner.startswith(b"MZ"):
                raise ImageError("Runner lacks a PE/COFF executable signature")
            payloads["RUN.EFI"] = runner
    with tempfile.TemporaryDirectory(prefix=".labkvm-image-", dir=output.parent) as td:
        d = Path(td)
        img = d / "disk.img"
        with img.open("wb") as f:
            f.truncate(size)
        for name, data in payloads.items():
            (d / name).write_bytes(data)
        _tool(["mformat", "-i", "disk.img", "-v", "LABKVM", "::"], d)
        _tool(["mcopy", "-i", "disk.img", *payloads, "::/"], d)
        # Round-trip verify every actual payload, including the target marker.
        for name, data in payloads.items():
            _tool(["mcopy", "-i", "disk.img", "::/" + name, "roundtrip-" + name], d)
            if (d / ("roundtrip-" + name)).read_bytes() != data:
                raise ImageError("FAT round-trip mismatch")
        with img.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
            os.fsync(f.fileno())
        os.link(img, output)  # atomic, refuses concurrent overwrite
    result = {"path": str(output), "nonce": nonce, "bytes": size, "sha256": digest,
              "efi_sha256": hashlib.sha256(program).hexdigest()}
    if eject_efi is not None:
        result.update(eject_sha256=hashlib.sha256(payloads["EJECT.EFI"]).hexdigest(),
                      target_serial=target_serial)
    if session:
        result.update(session_id=session_id, session_step=session_step, session_count=session_count)
    return result


def read_report(image: Path, nonce: str) -> dict:
    """Verify an offline image returned by a *confirmed* storage handoff."""
    nonce = validate_nonce(nonce)
    snapshot = _regular(Path(image), IMAGE_SIZE)
    if len(snapshot) not in SUPPORTED_IMAGE_SIZES:
        raise ImageError("Unsupported returned image size")
    with tempfile.TemporaryDirectory(prefix="labkvm-read-") as td:
        d = Path(td)
        (d / "disk.img").write_bytes(snapshot)
        _tool(["mcopy", "-i", "disk.img", "::/NONCE.TXT", "nonce.txt"], d)
        _tool(["mcopy", "-i", "disk.img", "::/REPORT.TXT", "report.txt"], d)
        if _regular(d / "nonce.txt", 33) != nonce.encode("ascii") + b"\n":
            raise ImageError("Image nonce mismatch")
        report = _regular(d / "report.txt", 128)
        verify_report(report, nonce)
    return {"nonce": nonce, "status": "ok", "report_sha256": hashlib.sha256(report).hexdigest(),
            "image_sha256": hashlib.sha256(snapshot).hexdigest(),
            "ownership": "not-verified-by-offline-tool"}
