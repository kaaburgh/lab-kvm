"""LabKVM CLI; JSON on stdout and actionable failures on stderr."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from . import capture, image


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lab-kvm")
    sub = p.add_subparsers(dest="command", required=True)
    devices = sub.add_parser("devices", help="List AVFoundation video sources")
    devices.add_argument("--timeout", type=float, default=10)
    shot = sub.add_parser("screenshot", help="Capture one PNG from an explicitly named source")
    shot.add_argument("--device", required=True, help="Exact name from devices")
    shot.add_argument("--index", type=int, help="Disambiguate duplicate device names")
    shot.add_argument("--output", type=Path, required=True)
    shot.add_argument("--size", default="1920x1080")
    shot.add_argument("--fps", type=int, default=30)
    shot.add_argument("--timeout", type=float, default=15)
    img = sub.add_parser("image", help="Offline FAT image tools (never live/exported media)")
    image_sub = img.add_subparsers(dest="image_command", required=True)
    create = image_sub.add_parser("create")
    create.add_argument("--efi", required=True, type=Path)
    create.add_argument("--output", required=True, type=Path)
    create.add_argument("--nonce")
    report = image_sub.add_parser("report")
    report.add_argument("--image", required=True, type=Path)
    report.add_argument("--nonce", required=True)
    a = p.parse_args(argv)
    try:
        if a.command == "devices":
            result = {"devices": [asdict(d) for d in capture.list_devices(a.timeout)]}
        elif a.command == "image":
            if a.image_command == "create":
                result = image.create_image(a.efi, a.output, a.nonce)
            else:
                result = image.read_report(a.image, a.nonce)
        else:
            result = capture.screenshot(a.device, a.output, index=a.index,
                                        size=a.size, fps=a.fps, timeout=a.timeout)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (capture.CaptureError, image.ImageError, OSError) as exc:
        print(f"lab-kvm: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
