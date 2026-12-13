"""SIM-only verification of captured real device events (not runtime producers)."""
import json
from pathlib import Path

EXPECTED = (
    "uploading", "stage.write-us", "stage.fsync-us", "stage.sync-close-us",
    "stage.verify-us", "staged", "export-pending", "journal.dirty", "exported",
    "msc.eject-request", "msc.stream-closed", "msc.eject-complete-cb",
    "journal.clean", "returned", "downloading", "returned",
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def generation_events(log, generation):
    require(log["overwritten"] == 0, "device log overwritten")
    events=log["events"]
    require([e["seq"] for e in events] == list(range(1,log["last_seq"]+1)),
            "device log sequence gap")
    return [e for e in events if e["generation"] == generation]


def verify_generation(directory, generation, *, require_stack=False):
    snapshots=[json.loads(line)["snapshot"] for line in
               (Path(directory)/"device-events.jsonl").read_text().splitlines()]
    require(bool(snapshots) and len({s["boot_id"] for s in snapshots}) == 1,
            "missing snapshots or mixed device boots")
    log=snapshots[-1]
    if require_stack:
        require(type(log.get("stack_min_free")) is int and log["stack_min_free"] >= 0,
                "missing HTTPS stack watermark")
    events=generation_events(log,generation)
    names=[e["event"] for e in events]
    cursor=iter(names)
    for name in EXPECTED:
        require(name in cursor, (name,names))
    for name in ("journal.dirty","journal.clean","msc.eject-complete-cb","exported"):
        require(names.count(name)==1, ("expected exactly one",name,names))
    clean=names.index("journal.clean")
    require(names[clean-1]=="msc.eject-complete-cb", ("clean not adjacent to eject callback",names))
    lo,hi=events[names.index("exported")]["seq"],events[clean]["seq"]
    # A reset may be device-wide (generation zero). Inspect the full interval.
    require(not any(lo < e["seq"] < hi and e["event"] in
                    ("msc.eject-aborted","usb.reset-or-unplug") for e in log["events"]),
            "abort/reset between export and clean")
    return log


def verify_interrupted_eject(log, generation, boot):
    require(log["boot_id"]==boot,"eject evidence from wrong boot")
    names=[e["event"] for e in generation_events(log,generation)]
    cursor=iter(names)
    for name in ("journal.dirty","exported","msc.eject-request","msc.stream-closed"):
        require(names.count(name)==1 and name in cursor, ("missing/repeated/out-of-order",name,names))
    require(not any(n in names for n in ("msc.eject-complete-cb","journal.clean","returned")),
            ("interrupted eject reached clean/return",names))
