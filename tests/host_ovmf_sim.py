"""Real host session + HTTPS client + FAT + OVMF resident runner.

Only the controller/USB transport is simulated by a loopback TLS/QMP bridge.
No physical hardware, no network other than 127.0.0.1, no real drives.
"""
from pathlib import Path
import hashlib
import http.server
import json
import re
import secrets
import select
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time

from lab_kvm import session, image

ROOT=Path(__file__).resolve().parents[1]
SERIAL="012345abcdef"
BOOT="a"*32


class Qmp:
    def __init__(self,sock):
        self.sock=sock
        self.buf=b""
        self.events=[]
        self.seq=0

    def recv(self,timeout):
        deadline=time.monotonic()+timeout
        while b"\n" not in self.buf:
            left=max(0,deadline-time.monotonic())
            if not select.select([self.sock],[],[],left)[0]:return None
            b=self.sock.recv(65536)
            if not b:
                if self.buf:raise RuntimeError("Truncated QMP response")
                return None
            self.buf+=b
        line,self.buf=self.buf.split(b"\n",1)
        msg=json.loads(line)
        if "event" in msg:
            self.events.append(msg)
            if msg["event"] in ("RESET","DEVICE_DELETED"):
                raise RuntimeError(f"Unexpected reset/removal: {msg}")
        return msg

    def call(self,cmd,args=None):
        self.seq+=1
        req={"execute":cmd,"id":self.seq}
        if args is not None:req["arguments"]=args
        self.sock.sendall(json.dumps(req).encode()+b"\n")
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            msg=self.recv(max(0,deadline-time.monotonic()))
            if msg is None:break
            if msg.get("id")==self.seq:
                if "error" in msg:raise RuntimeError(f"QMP {cmd}: {msg}")
                return msg["return"]
        raise RuntimeError(f"QMP timeout: {cmd}")

    def poll(self):
        while self.recv(0) is not None:pass


class Bridge:
    def __init__(self,d):
        self.d=d;self.g=0;self.m=0;self.size=0;self.phase="idle"
        self.proc=None;self.sock=None;self.qmp=None;self.log=None
        self.opened=0;self.inserted=0;self.tray_id=None;self.calls=[];self.errors=[]
        self.input_digests={}
        self.event_index=0

    def path(self,g,kind):
        return self.d/f"{kind}-{g}.img"

    def upload(self,g,data,digest):
        assert self.phase in ("idle","returned") and g>max(self.g,self.m)
        assert len(data) in image.SUPPORTED_IMAGE_SIZES and hashlib.sha256(data).hexdigest()==digest
        for kind in ("input","output"):
            with self.path(g,kind).open("xb") as f:f.write(data)
        self.input_digests[g]=digest
        self.calls.append(("upload",g));self.g=g;self.size=len(data);self.phase="staged"

    def start(self):
        # CI-only boot path on the writable copy, never the uploaded original.
        name=self.path(self.g,"output").name
        image._tool(["mmd","-i",name,"::/EFI","::/EFI/BOOT"],self.d)
        shutil.copyfile(ROOT/"uefi/build/session-runner-sim.efi",self.d/"BOOTX64.EFI")
        image._tool(["mcopy","-i",name,"BOOTX64.EFI","::/EFI/BOOT/BOOTX64.EFI"],self.d)
        shutil.copyfile("/usr/share/OVMF/OVMF_VARS_4M.fd",self.d/"vars.fd")
        cmd=["qemu-system-x86_64","-machine","q35,accel=tcg","-m","256","-nodefaults",
             "-display","none","-serial","none","-monitor","none","-no-reboot","-net","none",
             "-device","isa-debug-exit,iobase=0xf4,iosize=0x04",
             "-qmp","unix:qmp.sock,server=on,wait=on",
             "-drive","if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd",
             "-drive","if=pflash,format=raw,file=vars.fd","-device","qemu-xhci",
             "-drive",f"if=none,id=stick,format=raw,file={name},cache=writeback",
             "-device",f"usb-storage,drive=stick,removable=on,serial={SERIAL},bootindex=1"]
        self.log=(self.d/"qemu.log").open("w+")
        self.proc=subprocess.Popen(cmd,cwd=self.d,stdin=subprocess.DEVNULL,stdout=self.log,stderr=self.log)
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.settimeout(10)
        for _ in range(100):
            try:self.sock.connect(str(self.d/"qmp.sock"));break
            except (FileNotFoundError,ConnectionRefusedError):
                if self.proc.poll() is not None:raise RuntimeError("QEMU exited early")
                time.sleep(0.05)
        else:raise RuntimeError("QMP socket not ready")
        self.qmp=Qmp(self.sock)
        greeting=self.qmp.recv(10)
        assert greeting and "QMP" in greeting
        self.qmp.call("qmp_capabilities")

    def export(self,g):
        assert self.phase=="staged" and self.g==g
        self.calls.append(("export",g))
        if self.proc is None:self.start()
        else:
            assert self.tray_id and self.opened==1
            self.qmp.call("blockdev-change-medium",{"id":self.tray_id,
                          "filename":str(self.path(g,"output")),"format":"raw"})
        self.m=g;self.phase="exported"

    def update(self):
        if self.qmp is None:return
        self.qmp.poll()
        while self.event_index<len(self.qmp.events):
            event=self.qmp.events[self.event_index];self.event_index+=1
            data=event.get("data",{})
            if event["event"]!="DEVICE_TRAY_MOVED" or data.get("device")!="stick":continue
            if data.get("tray-open") is False:
                self.inserted+=1;continue
            assert data.get("tray-open") is True and self.phase=="exported"
            self.opened+=1;self.tray_id=data["id"]
            if self.opened==1:
                # The guest opened the tray; release the backing file before
                # returning it. No forced eject, reset, or guest-device removal.
                self.qmp.call("blockdev-remove-medium",{"id":self.tray_id})
                drives=self.qmp.call("query-block")
                assert not any(x.get("device")=="stick" and x.get("inserted") for x in drives)
            else:
                # The simulator-only runner exits on successful final eject.
                assert self.opened==2 and self.proc.wait(timeout=10)==33
            self.phase="returned"

    def status(self):
        self.update()
        return {"version":1,"serial":SERIAL,"boot_id":BOOT,"connected":True,
                "armed":False,"ready":True,"storage":self.phase,"storage_generation":self.g,
                "media_generation":self.m,"storage_bytes":self.size}

    def download(self,g):
        self.update()
        assert self.phase=="returned" and self.g==self.m==g
        self.calls.append(("download",g))
        assert hashlib.sha256(self.path(g,"input").read_bytes()).hexdigest()==self.input_digests[g]
        return self.path(g,"output").read_bytes()

    def close(self):
        if self.sock:self.sock.close()
        if self.proc and self.proc.poll() is None:self.proc.kill();self.proc.wait()
        if self.log:
            self.log.seek(0)
            print("QEMU:",self.log.read()[-2000:],flush=True)
            self.log.close()


def handler(bridge,token):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass

        def auth(self):
            assert secrets.compare_digest(self.headers.get("Authorization",""),"Bearer "+token)

        def reply(self,obj,status=200):
            data=json.dumps(obj).encode()
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)

        def generation(self):
            assert self.headers["X-LabKVM-Boot-Id"]==BOOT
            return int(self.headers["X-LabKVM-Generation"])

        def do_GET(self):
            try:
                self.auth()
                if self.path=="/v1/status":
                    self.reply(bridge.status());return
                assert self.path=="/v1/storage/download"
                g=self.generation();data=bridge.download(g)
                self.send_response(200)
                self.send_header("Content-Length",str(len(data)))
                self.send_header("X-LabKVM-Image-Bytes",str(len(data)))
                self.send_header("X-LabKVM-Boot-Id",BOOT)
                self.send_header("X-LabKVM-Generation",str(g))
                self.end_headers();self.wfile.write(data)
            except Exception as exc:
                bridge.errors.append(repr(exc));self.send_error(500)

        def do_POST(self):
            try:
                self.auth()
                size=int(self.headers["Content-Length"])
                if self.path=="/v1/storage/upload":
                    assert size in image.SUPPORTED_IMAGE_SIZES
                    bridge.upload(self.generation(),self.rfile.read(size),self.headers["X-LabKVM-SHA256"])
                    self.reply({"storage":"staged"});return
                assert self.path=="/v1/storage/export" and size<=512
                obj=json.loads(self.rfile.read(size));assert obj["boot_id"]==BOOT
                bridge.export(obj["generation"]);self.reply({"storage":"export-pending"},202)
            except Exception as exc:
                bridge.errors.append(repr(exc));self.send_error(500)
    return Handler


def main():
    with tempfile.TemporaryDirectory(prefix="labkvm-host-sim-") as td:
        d=Path(td);ca=d/"ca.pem";key=d/"key.pem";token=d/"token"
        secret=secrets.token_hex(32);token.write_text(secret);token.chmod(0o600)
        subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
                        "-nodes","-days","1","-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1",
                        "-keyout",str(key),"-out",str(ca)],check=True,capture_output=True,timeout=10)
        bridge=Bridge(d)
        server=http.server.HTTPServer(("127.0.0.1",0),handler(bridge,secret))
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(ca,key)
        server.socket=ctx.wrap_socket(server.socket,server_side=True)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        url=f"https://127.0.0.1:{server.server_port}"
        state=d/"private-session"
        eject=ROOT/"uefi/build/eject-return-sim.efi"
        runner=ROOT/"uefi/build/session-runner-sim.efi"
        first=ROOT/"uefi/build/probe.efi"
        try:
            session.initialize(state,url,ca,token,SERIAL,2,approved=True,boot_id=BOOT)
            a=session.submit(state,url,ca,token,first,eject,runner,size_mib=4,artifact_names=["RESULT.TXT"])
            assert a["phase"]=="submitted"
            a=session.collect(state,url,ca,token,wait=30)
            assert a["phase"]=="ready"
            data=(state/"artifacts-01/RESULT.TXT").read_text("ascii")
            assert "nonce="+a["nonce"]+"\n" in data
            last=int(re.search(r"last_block=([0-9a-f]{16})\n",data).group(1),16)
            assert last==8191
            # The next binary is actually compiled AFTER extracting generation 1.
            subprocess.run(["make","-C",str(ROOT/"uefi"),"build/probe-feedback.efi"],check=True,timeout=30)
            next_efi=ROOT/"uefi/build/probe-feedback.efi"
            assert next_efi.read_bytes()!=first.read_bytes()
            # Size is derived from the first observed capacity, not pre-staged.
            b=session.step(state,url,ca,token,next_efi,eject,size_mib=2*(last+1)*512//(1024*1024),
                           return_timeout=30,artifact_names=["RESULT.TXT"])
            assert b["phase"]=="complete" and a["nonce"]!=b["nonce"]
            second=(state/"artifacts-02/RESULT.TXT").read_text("ascii")
            assert "nonce="+b["nonce"]+"\n" in second and "feedback_variant=2\n" in second
            assert "last_block=0000000000003fff\n" in second
            assert bridge.calls==[("upload",1),("export",1),("download",1),
                                  ("upload",2),("export",2),("download",2)]
            assert bridge.opened==2 and bridge.inserted==1 and not bridge.errors
            assert session.show(state)["phase"]=="complete"
            print({"host_tls_ovmf_feedback":"PASS","generations":2,"tray_open":bridge.opened,
                   "tray_insert":bridge.inserted,"first_result":data,"second_result":second},flush=True)
        finally:
            server.shutdown();server.server_close();worker.join(5);bridge.close()
            if bridge.errors:print("Bridge errors:",bridge.errors,flush=True)

if __name__=="__main__":
    main()
