"""Two different FAT generations in one actual OVMF boot.

A resident simulator-only EFI app retains the original USB handle.
QMP replaces the medium only after the guest's first SCSI eject.
No USB-device removal or VM reset is permitted.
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

def main():
    code = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
    vars_template = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
    with tempfile.TemporaryDirectory(prefix="labkvm-session-") as td:
        d=Path(td)
        for i,size in ((1,64),(2,4)):
            image.create_image(ROOT/"uefi/build/probe.efi",d/f"disk{i}.img",f"{i:032x}",
                               eject_efi=ROOT/"uefi/build/eject-return-sim.efi",
                               target_serial=SERIAL,size_mib=size)
        image._tool(["mmd","-i","disk1.img","::/EFI","::/EFI/BOOT"],d)
        shutil.copyfile(ROOT/"uefi/build/session_sim.efi",d/"BOOTX64.EFI")
        image._tool(["mcopy","-i","disk1.img","BOOTX64.EFI","::/EFI/BOOT/BOOTX64.EFI"],d)
        shutil.copyfile(vars_template,d/"vars.fd")
        cmd=["qemu-system-x86_64","-machine","q35,accel=tcg","-m","256","-nodefaults",
             "-display","none","-serial","none","-monitor","none","-no-reboot","-net","none",
             "-device","isa-debug-exit,iobase=0xf4,iosize=0x04","-qmp","unix:qmp.sock,server=on,wait=on",
             "-drive",f"if=pflash,format=raw,readonly=on,file={code}",
             "-drive","if=pflash,format=raw,file=vars.fd","-device","qemu-xhci",
             "-drive","if=none,id=stick,format=raw,file=disk1.img,cache=writeback",
             "-device",f"usb-storage,drive=stick,removable=on,serial={SERIAL},bootindex=1"]
        opened=0;changed=False;inserted=False;events=[]
        with (d/"qemu.log").open("w+") as log:
            proc=subprocess.Popen(cmd,cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            try:
                deadline=time.monotonic()+120
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(0.5)
                    for _ in range(100):
                        try:sock.connect(str(d/"qmp.sock"));break
                        except (FileNotFoundError,ConnectionRefusedError):
                            if proc.poll() is not None:raise RuntimeError("QEMU exited early")
                            time.sleep(0.05)
                    else:raise RuntimeError("QMP socket not ready")
                    buf=b""
                    def send(obj):sock.sendall(json.dumps(obj).encode()+b"\n")
                    while time.monotonic()<deadline:
                        try:data=sock.recv(65536)
                        except TimeoutError:
                            if proc.poll() is not None:break
                            continue
                        if not data:break
                        buf+=data
                        while b"\n" in buf:
                            line,buf=buf.split(b"\n",1)
                            if not line.strip():continue
                            msg=json.loads(line)
                            if "QMP" in msg:send({"execute":"qmp_capabilities","id":"caps"})
                            if "error" in msg:raise RuntimeError(f"QMP error: {msg}")
                            if msg.get("id")=="change" and "return" in msg:changed=True
                            if "event" in msg:
                                events.append(msg)
                                if msg["event"] in ("RESET","DEVICE_DELETED"):
                                    raise RuntimeError(f"Unexpected reset/removal: {msg}")
                                data=msg.get("data",{})
                                if msg["event"]=="DEVICE_TRAY_MOVED" and data.get("device")=="stick":
                                    if data.get("tray-open") is True:
                                        opened+=1
                                        if opened==1:
                                            send({"execute":"blockdev-change-medium","arguments":{
                                                "device":"stick","filename":str(d/"disk2.img"),"format":"raw"
                                            },"id":"change"})
                                    elif data.get("tray-open") is False and opened==1:inserted=True
                    if proc.poll() is None:proc.wait(timeout=max(0.1,deadline-time.monotonic()))
                log.seek(0)
                print({"exit":proc.returncode,"events":events,"change_completed":changed,
                       "inserted":inserted,"qemu_log":log.read()[-3000:]},flush=True)
                assert proc.returncode==33, "resident session failed (see exit code)"
                assert opened==2 and changed and inserted, "expected eject/insert/eject"
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
        for i in (1,2):
            print({"generation":i,**image.read_report(d/f"disk{i}.img",f"{i:032x}")},flush=True)

if __name__=="__main__":
    main()
