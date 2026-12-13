"""LabKVM CLI; JSON on stdout and actionable failures on stderr."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

from . import capture, image, control, provision, storage, session, backup, diagnostics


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
    create.add_argument("--eject-efi", type=Path)
    create.add_argument("--target-serial")
    create.add_argument("--size-mib",type=int,choices=image.IMAGE_SIZES_MIB,default=64)
    create.add_argument("--session-id")
    create.add_argument("--session-step",type=int)
    create.add_argument("--session-count",type=int)
    create.add_argument("--runner-efi",type=Path)
    create.add_argument("--reconnect-attempts",type=int)
    report = image_sub.add_parser("report")
    report.add_argument("--image", required=True, type=Path)
    report.add_argument("--nonce", required=True)
    report.add_argument("--extract",action="append",default=[])
    report.add_argument("--artifact-dir",type=Path)
    ctl = sub.add_parser("control", help="Authenticated HTTPS control (explicit operator-selected device)")
    ctl.add_argument("--url", required=True)
    ctl.add_argument("--ca", required=True, type=Path)
    ctl.add_argument("--token-file", required=True, type=Path)
    ctl.add_argument("--timeout", type=float, default=5)
    ops = ctl.add_subparsers(dest="op", required=True)
    ops.add_parser("status")
    logs=ops.add_parser("logs",help="Read retained events without changing controller state")
    logs.add_argument("--boot-id",required=True)
    arm = ops.add_parser("arm")
    arm.add_argument("--serial", required=True)
    arm.add_argument("--boot-id", required=True)
    arm.add_argument("--lease-ms", required=True, type=int)
    key = ops.add_parser("key")
    key.add_argument("--boot-id", required=True)
    key.add_argument("--lease-id", required=True, type=int)
    key.add_argument("--seq", required=True, type=int)
    key.add_argument("--usage", required=True, type=lambda s: int(s,0))
    key.add_argument("--modifier", type=lambda s: int(s,0), default=0)
    key.add_argument("--hold-ms", type=int, default=50)
    ops.add_parser("disarm")
    for op in ("storage-upload","storage-export","storage-download"):
        transfer=ops.add_parser(op)
        transfer.add_argument("--boot-id",required=True)
        transfer.add_argument("--generation",required=True,type=int)
        if op=="storage-upload":transfer.add_argument("--image",required=True,type=Path)
        if op=="storage-download":
            transfer.add_argument("--output",required=True,type=Path)
            transfer.add_argument("--expected-size-mib",type=int,choices=image.IMAGE_SIZES_MIB)
        if op!="storage-export":transfer.add_argument("--transfer-timeout",type=float,default=300)
    sess=sub.add_parser("session",help="Explicit resident EFI session; no automatic HID input")
    sess_ops=sess.add_subparsers(dest="session_op",required=True)
    for op in ("init","step","submit","collect","show"):
        ss=sess_ops.add_parser(op)
        ss.add_argument("--dir",required=True,type=Path)
        if op!="show":
            ss.add_argument("--url",required=True)
            ss.add_argument("--ca",required=True,type=Path)
            ss.add_argument("--token-file",required=True,type=Path)
            ss.add_argument("--timeout",type=float,default=5)
        if op=="init":
            ss.add_argument("--serial",required=True)
            ss.add_argument("--count",required=True,type=int)
            ss.add_argument("--approved",required=True,action="store_true")
            ss.add_argument("--boot-id",required=True)
            ss.add_argument("--first-generation",type=int)
            ss.add_argument("--reconnect-attempts",type=int,default=image.DEFAULT_RECONNECT_ATTEMPTS)
        if op in ("step","submit"):
            ss.add_argument("--efi",required=True,type=Path)
            ss.add_argument("--eject-efi",required=True,type=Path)
            ss.add_argument("--runner-efi",type=Path)
            ss.add_argument("--size-mib",type=int,choices=image.IMAGE_SIZES_MIB,default=4)
            ss.add_argument("--transfer-timeout",type=float,default=300)
            if op=="step":ss.add_argument("--return-timeout",type=float,default=180)
            ss.add_argument("--result-file",action="append",default=[])
        if op=="collect":
            ss.add_argument("--transfer-timeout",type=float,default=300)
            ss.add_argument("--wait",type=float,default=0)
    check=sub.add_parser("backup-verify",help="Offline verification of two private independent full flash reads; no hardware access")
    check.add_argument("--first",type=Path,required=True)
    check.add_argument("--second",type=Path,required=True)
    check.add_argument("--size-mib",type=int,choices=(4,8,16,32),required=True)
    prov=sub.add_parser("provision",help="Local interactive generation of private NVS image (no flash)")
    prov.add_argument("--identity",required=True)
    prov.add_argument("--output-dir",required=True,type=Path)
    prov.add_argument("--nvs-generator",required=True,type=Path)
    prov.add_argument("--openssl",default="openssl")
    journal=sub.add_parser("new-media-journal",help="Initial-device-only clean journal image (no flash)")
    journal.add_argument("--new-device",action="store_true",required=True)
    journal.add_argument("--output",required=True,type=Path)
    journal.add_argument("--nvs-generator",required=True,type=Path)
    a = p.parse_args(argv)
    try:
        if a.command == "devices":
            result = {"devices": [asdict(d) for d in capture.list_devices(a.timeout)]}
        elif a.command == "session":
            if a.session_op=="show":
                result=session.show(a.dir)
            elif a.session_op=="init":
                result=session.initialize(a.dir,a.url,a.ca,a.token_file,a.serial,a.count,a.timeout,
                                          approved=a.approved,boot_id=a.boot_id,first_generation=a.first_generation,
                                          reconnect_attempts=a.reconnect_attempts)
            elif a.session_op=="submit":
                result=session.submit(a.dir,a.url,a.ca,a.token_file,a.efi,a.eject_efi,a.runner_efi,
                                      size_mib=a.size_mib,timeout=a.timeout,transfer_timeout=a.transfer_timeout,
                                      artifact_names=a.result_file)
            elif a.session_op=="collect":
                result=session.collect(a.dir,a.url,a.ca,a.token_file,timeout=a.timeout,
                                       transfer_timeout=a.transfer_timeout,wait=a.wait)
            else:
                result=session.step(a.dir,a.url,a.ca,a.token_file,a.efi,a.eject_efi,a.runner_efi,
                                    size_mib=a.size_mib,timeout=a.timeout,transfer_timeout=a.transfer_timeout,
                                    return_timeout=a.return_timeout,notify=lambda m:print(m,file=sys.stderr,flush=True),
                                    artifact_names=a.result_file)
        elif a.command == "backup-verify":
            result=backup.verify(a.first,a.second,a.size_mib)
        elif a.command == "provision":
            result=provision.interactive(a.identity,a.output_dir,a.nvs_generator,a.openssl)
        elif a.command == "new-media-journal":
            result=provision.new_media_journal(a.output,a.nvs_generator,new_device=a.new_device)
        elif a.command == "control":
            body = None
            if a.op == "arm":
                body = {"serial":a.serial, "boot_id":a.boot_id, "lease_ms":a.lease_ms}
            elif a.op == "key":
                body = {"boot_id":a.boot_id, "lease_id":a.lease_id, "seq":a.seq,
                        "usage":a.usage, "modifier":a.modifier, "hold_ms":a.hold_ms}
            if a.op=="logs":
                result=diagnostics.snapshot(a.url,a.ca,a.token_file,a.boot_id,a.timeout)
            elif a.op=="storage-upload":
                result=storage.upload(a.url,a.ca,a.token_file,a.boot_id,a.generation,a.image,a.transfer_timeout)
            elif a.op=="storage-download":
                result=storage.download(a.url,a.ca,a.token_file,a.boot_id,a.generation,a.output,a.transfer_timeout,
                                        expected_bytes=a.expected_size_mib*1024*1024 if a.expected_size_mib else None)
            elif a.op=="storage-export":
                storage.identity(a.boot_id,a.generation)
                result=control.request(a.url,a.ca,a.token_file,"/v1/storage/export",
                                       {"boot_id":a.boot_id,"generation":a.generation},a.timeout)
            else:
                result = control.request(a.url,a.ca,a.token_file,"/v1/"+a.op,body,a.timeout)
        elif a.command == "image":
            if a.image_command == "create":
                result = image.create_image(a.efi, a.output, a.nonce,
                                            eject_efi=a.eject_efi, target_serial=a.target_serial,size_mib=a.size_mib,
                                            session_id=a.session_id,session_step=a.session_step,
                                            session_count=a.session_count,runner_efi=a.runner_efi,
                                            reconnect_attempts=a.reconnect_attempts)
            else:
                result = image.read_report(a.image, a.nonce,artifact_names=a.extract,artifact_dir=a.artifact_dir)
        else:
            result = capture.screenshot(a.device, a.output, index=a.index,
                                        size=a.size, fps=a.fps, timeout=a.timeout)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (capture.CaptureError, image.ImageError, control.ControlError, provision.ProvisionError, session.SessionError, backup.BackupError, OSError) as exc:
        print(f"lab-kvm: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
