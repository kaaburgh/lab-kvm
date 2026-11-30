"""Actual OVMF USB-storage driver disconnect/BOT eject experiment.

Only disposable images and simulator-only binaries. Never attach a real drive.
"""
from pathlib import Path
import json
import shutil
import socket
import subprocess
import tempfile
import time

from lab_kvm import image

ROOT = Path(__file__).resolve().parents[1]
SERIAL = "012345abcdef"


def qemu(d: Path, code: Path) -> tuple[int, list[dict], str]:
    cmd = ["qemu-system-x86_64", "-machine", "q35,accel=tcg", "-m", "256",
           "-nodefaults", "-display", "none", "-serial", "none", "-monitor", "none",
           "-no-reboot", "-net", "none",
           "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04",
           "-qmp", "unix:qmp.sock,server=on,wait=on",
           "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
           "-drive", "if=pflash,format=raw,file=vars.fd",
           "-device", "qemu-xhci",
           "-drive", "if=none,id=stick,format=raw,file=disk.img,cache=writeback",
           "-device", f"usb-storage,drive=stick,removable=on,serial={SERIAL},bootindex=1"]
    events = []
    with (d / "qemu.log").open("w+") as log:
        proc = subprocess.Popen(cmd, cwd=d, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 120
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(0.5)
                for _ in range(100):
                    try:
                        sock.connect(str(d / "qmp.sock"))
                        break
                    except (FileNotFoundError, ConnectionRefusedError):
                        if proc.poll() is not None:
                            raise RuntimeError("QEMU exited before QMP was available")
                        time.sleep(0.05)
                else:
                    raise RuntimeError("QMP socket not ready")
                buf = b""
                greeting = False
                while time.monotonic() < deadline:
                    try:
                        data = sock.recv(65536)
                    except TimeoutError:
                        if proc.poll() is not None:
                            break
                        continue
                    if not data:
                        break
                    buf += data
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line.strip():
                            continue
                        msg = json.loads(line)
                        if "QMP" in msg and not greeting:
                            greeting = True
                            sock.sendall(b'{"execute":"qmp_capabilities"}\n')
                        if "event" in msg:
                            events.append(msg)
                if proc.poll() is None:
                    proc.wait(timeout=max(0.1, deadline-time.monotonic()))
            log.seek(0)
            return proc.returncode, events, log.read()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def main():
    code = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
    vars_template = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
    for size,valid in ((4,True),(8,True),(16,True),(32,True),(64,True),(64,False)):
        with tempfile.TemporaryDirectory(prefix="labkvm-eject-sim-") as td:
            d = Path(td)
            nonce = f"{size*2+int(valid):032x}"
            image.create_image(ROOT / "uefi/build/probe-eject-sim.efi", d / "disk.img", nonce,
                               eject_efi=ROOT / "uefi/build/eject-sim.efi",
                               target_serial=SERIAL if valid else "ffffffffffff",size_mib=size)
            image._tool(["mmd", "-i", "disk.img", "::/EFI", "::/EFI/BOOT"], d)
            shutil.copyfile(ROOT / "uefi/build/probe-eject-sim.efi", d / "BOOTX64.EFI")
            image._tool(["mcopy", "-i", "disk.img", "BOOTX64.EFI", "::/EFI/BOOT/BOOTX64.EFI"], d)
            shutil.copyfile(vars_template, d / "vars.fd")
            rc, events, log = qemu(d, code)
            print({"size_mib":size,"valid_identity": valid, "exit": rc, "events": events, "qemu_log": log[-3000:]}, flush=True)
            assert rc == (33 if valid else 35), "native helper did not report expected result"
            ejected = any(e.get("event") == "DEVICE_TRAY_MOVED" and
                          e.get("data", {}).get("device") == "stick" and
                          e.get("data", {}).get("tray-open") is True for e in events)
            assert ejected == valid, "QMP tray event mismatch"
            print(image.read_report(d / "disk.img", nonce), flush=True)


if __name__ == "__main__":
    main()
