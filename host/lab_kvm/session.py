"""Explicit, resumable only between verified steps, report-driven EFI session.

A single trusted controller/operator must own the physical target. The local
lock prevents competing clients of this directory, not other API consumers.
A write-ahead record permanently stops automatic replay after ambiguity.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time

from . import control, image, storage


class SessionError(RuntimeError):
    pass


def _require(ok, message):
    if not ok:
        raise SessionError(message)


def _sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _save(directory, state):
    fd, name = tempfile.mkstemp(prefix=".state-", dir=directory)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, sort_keys=True, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, directory / "state.json")
        _sync_dir(directory)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _locked(directory):
    directory = Path(directory)
    m = directory.lstat()
    _require(stat.S_ISDIR(m.st_mode) and m.st_uid == os.getuid() and not m.st_mode & 0o077,
             "Session directory must be a private, owned directory (0700), not a symlink")
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        _require(stat.S_ISREG(os.fstat(fd).st_mode), "Invalid session lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise SessionError("Session already in use") from exc
        yield directory
    finally:
        os.close(fd)


def _load(directory):
    raw = image._regular(directory / "state.json", 128 * 1024)
    try:
        s = json.loads(raw)
    except ValueError as exc:
        raise SessionError("Invalid local session record; do not reconstruct or replay") from exc
    _require(isinstance(s, dict) and s.get("version") == 1, "Unknown local session record")
    return s


def _digest(path, limit):
    return hashlib.sha256(image._regular(Path(path), limit)).hexdigest()


class Device:
    def __init__(self, url, ca, token_file, timeout=5, transfer_timeout=300):
        self.url = url
        self.ca = Path(ca)
        self.token_file = Path(token_file)
        self.timeout = timeout
        self.transfer_timeout = transfer_timeout

    def request(self, path, body=None):
        return control.request(self.url, self.ca, self.token_file, path, body, self.timeout)

    def upload(self, boot, generation, path):
        return storage.upload(self.url, self.ca, self.token_file, boot, generation, path, self.transfer_timeout)

    def download(self, boot, generation, path, size):
        return storage.download(self.url, self.ca, self.token_file, boot, generation, path,
                                self.transfer_timeout, expected_bytes=size)

    def binding(self):
        return {"url": self.url, "ca_sha256": _digest(self.ca, 1024 * 1024)}


def _status(device, state):
    _require(device.binding() == state["endpoint"], "Endpoint or certificate changed")
    x = device.request("/v1/status")
    _require(x.get("version") == 1 and x.get("serial") == state["serial"]
             and x.get("boot_id") == state["boot_id"], "Device identity or boot changed; stop")
    _require(x.get("connected") is True and x.get("armed") is False and x.get("ready") is True,
             "Device not connected and disarmed/idle; stop")
    for field in ("storage_generation", "media_generation"):
        _require(type(x.get(field)) is int and 0 <= x[field] <= storage.MAX_GENERATION,
                 "Invalid generation in status")
    _require(type(x.get("storage_bytes")) is int and x["storage_bytes"] in (0, *image.SUPPORTED_IMAGE_SIZES),
             "Unsupported storage size in status")
    _require(x.get("storage") not in ("quarantined", "failed", "disabled"), "Storage not usable; stop")
    return x


def _local_status(x, s):
    if s["completed"]:
        generation = s["first_generation"] + s["completed"] - 1
        _require(x["storage"] == "returned" and x["storage_generation"] == generation
                 and x["media_generation"] == generation
                 and x["storage_bytes"] == s["last_size"], "Previous generation is no longer returned")
    else:
        _require(x["storage"] in ("idle", "returned") and
                 x["storage_generation"] == s["baseline_storage"] and
                 x["media_generation"] == s["baseline_media"], "Initial storage state changed")


def _generation_status(x, p):
    _require(x["storage_generation"] == p["generation"] and x["storage_bytes"] == p["bytes"],
             "Unexpected storage generation or size")
    if x["storage"] in ("exported", "returned"):
        _require(x["media_generation"] == p["generation"], "Unexpected media generation")
    else:
        _require(x["media_generation"] == p["previous_media"], "Unexpected prior media generation")


def initialize(directory, device, *, serial, boot_id, count, first_generation,
               eject_efi, runner_efi, approved=False):
    _require(approved is True, "Explicit operator approval of selected target is required")
    _require(image.SERIAL_RE.fullmatch(serial) is not None, "Invalid selected serial")
    storage.identity(boot_id, first_generation)
    _require(type(count) is int and 1 <= count <= 20 and first_generation + count - 1 <= storage.MAX_GENERATION,
             "Invalid session count or generation range")
    helpers = {}
    for name, path in (("eject.efi", eject_efi), ("runner.efi", runner_efi)):
        payload = image._regular(Path(path), image.MAX_EFI)
        _require(payload.startswith(b"MZ"), "Invalid EFI helper")
        helpers[name] = payload
    s = {"version": 1, "session_id": secrets.token_hex(16), "serial": serial,
         "boot_id": boot_id, "endpoint": device.binding(), "count": count,
         "first_generation": first_generation, "completed": 0, "phase": "ready", "pending": None,
         "helper_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in helpers.items()}}
    x = _status(device, s)
    _require(x["storage"] in ("idle", "returned") and first_generation >
             max(x["storage_generation"], x["media_generation"]), "Initial storage not local or generation stale")
    s.update(baseline_storage=x["storage_generation"], baseline_media=x["media_generation"])
    directory = Path(directory)
    directory.mkdir(mode=0o700)  # exclusive; never reuse an old session directory
    with _locked(directory) as d:
        for name, payload in helpers.items():
            with (d / name).open("xb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        _save(d, s)
    _sync_dir(directory.parent)
    return s


def submit(directory, device, *, efi, size_mib=4):
    with _locked(directory) as d:
        s = _load(d)
        _require(s["phase"] == "ready" and s["completed"] < s["count"],
                 "Session is not ready for a new step; no replay")
        x = _status(device, s)
        _local_status(x, s)
        for name, digest in s["helper_sha256"].items():
            _require(_digest(d / name, image.MAX_EFI) == digest, "Pinned EFI helper changed")
        step = s["completed"] + 1
        generation = s["first_generation"] + step - 1
        nonce = secrets.token_hex(16)
        p = {"step": step, "generation": generation, "nonce": nonce,
             "previous_media": x["media_generation"]}
        # An interrupted offline preparation also consumes this local session.
        # This is conservative; there is no recovery/reset subcommand.
        s.update(phase="preparing", pending=p)
        _save(d, s)
        path = d / f"step-{step:02d}-input.img"
        r = image.create_image(efi, path, nonce, eject_efi=d/"eject.efi",
                               target_serial=s["serial"], size_mib=size_mib,
                               session_id=s["session_id"], session_step=step,
                               session_count=s["count"], runner_efi=d/"runner.efi" if step == 1 else None)
        p.update(bytes=r["bytes"], input_sha256=r["sha256"], efi_sha256=r["efi_sha256"])
        x = _status(device, s)
        _local_status(x, s)
        s["phase"] = "upload-intent"
        _save(d, s)
        r = device.upload(s["boot_id"], generation, path)
        _require(r.get("storage") == "staged" and r.get("generation") == generation
                 and r.get("sha256") == p["input_sha256"] and r.get("bytes") == p["bytes"],
                 "Upload response mismatch; no replay")
        x = _status(device, s)
        _generation_status(x, p)
        _require(x["storage"] == "staged", "Upload not confirmed by status")
        s["phase"] = "export-intent"
        _save(d, s)
        r = device.request("/v1/storage/export", {"boot_id": s["boot_id"], "generation": generation})
        _require(r.get("storage") == "export-pending", "Export response mismatch; no replay")
        s["phase"] = "submitted"
        _save(d, s)
        return {"phase": "submitted", "session_id": s["session_id"], **p,
                "operator_start_required": step == 1,
                "next": "Wait for exported; start RUN.EFI once on the selected volume" if step == 1
                        else "Resident runner should consume this image"}


def collect(directory, device, *, wait=0):
    _require(isinstance(wait, (int, float)) and math.isfinite(wait) and 0 <= wait <= 300,
             "Wait must be 0–300 seconds")
    with _locked(directory) as d:
        s = _load(d)
        _require(s["phase"] == "submitted", "No confirmed export request to collect; no replay")
        p = s["pending"]
        deadline = time.monotonic() + wait
        while True:
            x = _status(device, s)
            _generation_status(x, p)
            _require(x["storage"] in ("export-pending", "exported", "returned"), "Unexpected storage phase; stop")
            if x["storage"] == "returned":
                break
            if time.monotonic() >= deadline:
                return {"phase": "submitted", "storage": x["storage"], **p}
            time.sleep(min(0.5, max(0, deadline - time.monotonic())))
        # Download is permitted only after the actual controller handoff.
        # Failure leaves an intent record; no hidden second transfer.
        s["phase"] = "collect-intent"
        _save(d, s)
        path = d / f"step-{p['step']:02d}-returned.img"
        r = device.download(s["boot_id"], p["generation"], path, p["bytes"])
        _require(r.get("generation") == p["generation"] and r.get("bytes") == p["bytes"],
                 "Returned image response mismatch")
        report = image.read_report(path, p["nonce"])
        _require(report.get("nonce") == p["nonce"] and report.get("status") == "ok" and
                 report.get("image_sha256") == r.get("sha256"), "Returned report/hash mismatch")
        x = _status(device, s)
        _generation_status(x, p)
        _require(x["storage"] == "returned", "Return ownership changed during collection")
        result = {**p, "returned_path": str(path), "report": report, "ownership": "controller-returned"}
        # Separate durable receipt and local journal, both before allowing next step.
        receipt = d / f"step-{p['step']:02d}-receipt.json"
        with receipt.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        s.update(completed=p["step"], last_size=p["bytes"], pending=None,
                 phase="complete" if p["step"] == s["count"] else "ready")
        _save(d, s)
        return {"phase": s["phase"], "session_id": s["session_id"], **result}


def inspect(directory):
    with _locked(directory) as d:
        return _load(d)
