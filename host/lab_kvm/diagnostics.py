"""Read-only bounded device snapshots, private host-side evidence."""
from __future__ import annotations
import http.client
import json
import os
import re
import stat
import time
from pathlib import Path
from . import control

CAPACITY = 1024
PAGE = 64
MAX_RESPONSE = 16384
NAME = re.compile(r"[a-z][a-z0-9.-]{0,47}")
BOOT_ID = re.compile(r"[0-9a-f]{32}")


def _uint(v):
    return type(v) is int and 0 <= v < 2**64


def _page(url, ca, token_file, after, timeout):
    con, token = control.connection(url, ca, token_file, timeout)
    try:
        con.request("GET", f"/v1/logs?after={after}",
                    headers={"Authorization": "Bearer " + token, "Connection": "close"})
        res = con.getresponse()
        if res.status != 200:
            raise control.ControlError(f"Device log HTTP {res.status}")
        raw = res.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise control.ControlError("Oversized device log page")
        return json.loads(raw)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise control.ControlError("Device log request failed") from exc
    finally:
        con.close()


def _validate(page, after, boot):
    if not isinstance(page, dict) or page.get("version") != 1 or page.get("boot_id") != boot:
        raise control.ControlError("Device log identity/version mismatch")
    keys = ("first_seq", "last_seq", "overwritten", "uptime_us", "free_heap", "min_free_heap")
    if not all(_uint(page.get(k)) for k in keys):
        raise control.ControlError("Invalid device log counters")
    first, last = page["first_seq"], page["last_seq"]
    if first != max(1, last-CAPACITY+1) or page["overwritten"] != first-1:
        raise control.ControlError("Invalid log retention")
    events = page.get("events")
    start = max(after+1, first)
    if not isinstance(events, list) or len(events) != min(PAGE, max(0, last-start+1)):
        raise control.ControlError("Invalid log page length")
    previous = 0
    for seq, event in enumerate(events, start):
        if (not isinstance(event, dict) or set(event) != {"seq", "time_us", "generation", "event", "detail"}
                or not _uint(event.get("seq")) or event["seq"] != seq
                or not _uint(event.get("time_us")) or not previous <= event["time_us"] <= page["uptime_us"]
                or not _uint(event.get("generation")) or not isinstance(event.get("event"), str)
                or not NAME.fullmatch(event["event"])
                or type(event.get("detail")) is not int or not -(2**31) <= event["detail"] < 2**31):
            raise control.ControlError("Invalid event record")
        previous = event["time_us"]
    return {k: page[k] for k in keys}


def snapshot(url, ca, token_file, boot_id, timeout=5):
    """Retained records through initial high-water mark, never across boots."""
    if not isinstance(boot_id, str) or not BOOT_ID.fullmatch(boot_id):
        raise control.ControlError("Expected explicit device boot ID")
    cursor = 0
    events = []
    initial = None
    for _ in range(CAPACITY // PAGE + 1):
        page = _page(url, ca, token_file, cursor, timeout)
        meta = _validate(page, cursor, boot_id)
        if initial is None:
            initial = meta
            cursor = meta["first_seq"]-1
        elif meta["first_seq"] > cursor+1 or meta["last_seq"] < initial["last_seq"]:
            raise control.ControlError("Device log overwritten during collection")
        for event in page["events"]:
            if event["seq"] > initial["last_seq"]:
                break
            if event["seq"] != cursor+1 or (events and event["time_us"] < events[-1]["time_us"]):
                raise control.ControlError("Device log sequence gap")
            events.append(event)
            cursor = event["seq"]
        if cursor == initial["last_seq"]:
            return {"version": 1, "boot_id": boot_id, **initial, "events": events}
    raise control.ControlError("Device log collection exceeded page budget")


def _append(directory, filename, record):
    fd = os.open(Path(directory)/filename, os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        s = os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_mode & 0o077 or s.st_uid != os.getuid() or s.st_nlink != 1:
            raise OSError("Unsafe diagnostic destination")
        f.write(json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n")


def trace(directory, operation, started, *, result=None, error=None):
    record = {"time_ns": time.time_ns(), "operation": operation,
              "elapsed_ms": round((time.monotonic()-started)*1000, 3), "ok": error is None}
    if error is not None:
        record["error_type"] = type(error).__name__
    if isinstance(result, dict):
        for key in ("phase", "storage", "generation", "step", "bytes"):
            value = result.get(key)
            if type(value) is int or (isinstance(value, str) and NAME.fullmatch(value)):
                record[key] = value
    try:
        _append(directory, "host-events.jsonl", record)
    except OSError:
        pass


def capture(directory, url, ca, token_file, boot_id, timeout):
    started = time.monotonic()
    try:
        value = snapshot(url, ca, token_file, boot_id, timeout)
        _append(directory, "device-events.jsonl", {"time_ns": time.time_ns(), "snapshot": value})
    except (control.ControlError, OSError, ValueError) as exc:
        trace(directory, "device-log", started, error=exc)
    else:
        trace(directory, "device-log", started)


def verify_generation(directory, generation):
    """Simulator assertion on captured production events, not synthetic proof."""
    snapshots = [json.loads(line)["snapshot"] for line in
                 (Path(directory)/"device-events.jsonl").read_text().splitlines()]
    assert snapshots and len({s["boot_id"] for s in snapshots}) == 1
    log = snapshots[-1]
    assert log["overwritten"] == 0
    names = [e["event"] for e in log["events"] if e["generation"] == generation]
    expected = ["uploading", "stage.write-us", "stage.fsync-us", "stage.sync-close-us", "stage.verify-us", "staged",
                "export-pending", "journal.dirty", "exported", "msc.eject-request",
                "msc.stream-closed", "msc.eject-complete-cb", "journal.clean", "returned", "downloading", "returned"]
    cursor = iter(names)
    for name in expected:
        assert name in cursor, (name, names)
