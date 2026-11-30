"""One explicit resident-runner session, persisted before any remote mutation.

No HID injection, remote retries, forced detach, or automatic recovery.
The operator starts RUN.EFI once on the selected physical target.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time
from . import control, image, storage


class SessionError(RuntimeError):
    pass


def _private_dir(path: Path):
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o077:
        raise SessionError("Session directory must be a private real directory (0700)")


@contextmanager
def _locked(path: Path):
    _private_dir(path)
    fd=os.open(path/"session.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise SessionError("Another session operation holds the lock") from exc
        yield
    finally:os.close(fd)


def _save(path: Path, state: dict):
    fd,name=tempfile.mkstemp(prefix=".state-",dir=path)
    tmp=Path(name)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(state,f,sort_keys=True,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,path/"state.json")
        dfd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:tmp.unlink(missing_ok=True)


def _load(path: Path) -> dict:
    _private_dir(path)
    fd=os.open(path/"state.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        m=os.fstat(f.fileno())
        if not stat.S_ISREG(m.st_mode) or m.st_mode&0o077 or not 0<m.st_size<=131072:
            raise SessionError("Invalid private session state")
        try:s=json.loads(f.read(131073))
        except (ValueError,UnicodeError) as exc:raise SessionError("Invalid session state JSON") from exc
    if not isinstance(s,dict) or s.get("version")!=1:
        raise SessionError("Unknown session state")
    for key,regex in (("id",image.NONCE_RE),("boot_id",image.NONCE_RE),("serial",image.SERIAL_RE)):
        if not isinstance(s.get(key),str) or not regex.fullmatch(s[key]):
            raise SessionError("Invalid session identity")
    for key in ("count","next_step","next_generation","baseline_storage","baseline_media"):
        if type(s.get(key)) is not int:
            raise SessionError("Invalid session counters")
    if (not 1<=s["count"]<=20 or not 1<=s["next_step"]<=s["count"]+1 or
            not 1<=s["next_generation"]<=storage.MAX_GENERATION+1 or
            not 0<=s["baseline_storage"]<=storage.MAX_GENERATION or
            not 0<=s["baseline_media"]<=storage.MAX_GENERATION or
            s.get("phase") not in ("ready","inflight","complete") or
            not isinstance(s.get("receipts"),list) or len(s["receipts"])!=s["next_step"]-1):
        raise SessionError("Invalid session state invariants")
    if s["phase"]=="ready" and (s["next_step"]>s["count"] or s["next_generation"]>storage.MAX_GENERATION):
        raise SessionError("Session already exhausted")
    return s


def _status(url,ca,token_file,timeout,serial,boot_id=None):
    s=control.request(url,ca,token_file,"/v1/status",timeout=timeout)
    if s.get("version")!=1 or s.get("serial")!=serial:
        raise SessionError("Selected controller identity mismatch")
    boot=s.get("boot_id")
    if not isinstance(boot,str) or not image.NONCE_RE.fullmatch(boot) or (boot_id is not None and boot!=boot_id):
        raise SessionError("Controller boot changed; stop, do not replay")
    if s.get("connected") is not True:
        raise SessionError("USB target not connected")
    for key in ("storage_generation","media_generation","storage_bytes"):
        if type(s.get(key)) is not int or s[key]<0:
            raise SessionError("Missing or invalid storage status; update firmware")
    if max(s["storage_generation"],s["media_generation"])>storage.MAX_GENERATION:
        raise SessionError("Storage generation outside supported range")
    return s


def _idle(s,state=None):
    if s.get("storage") not in ("idle","returned") or s.get("armed") is not False:
        raise SessionError("Require disarmed controller with idle or returned storage")
    if state is not None and (s["storage_generation"],s["media_generation"])!=(state["baseline_storage"],state["baseline_media"]):
        raise SessionError("Storage changed outside this session; stop")


def initialize(path: Path,url,ca,token_file,serial,count,timeout=5):
    path=Path(path)
    if not isinstance(serial,str) or not image.SERIAL_RE.fullmatch(serial) or type(count) is not int or not 1<=count<=20:
        raise SessionError("Require exact controller serial and step count 1–20")
    s=_status(url,ca,token_file,timeout,serial)
    _idle(s)
    g=max(s["storage_generation"],s["media_generation"])+1
    if g+count-1>storage.MAX_GENERATION:
        raise SessionError("Insufficient generation numbers")
    path.mkdir(mode=0o700,parents=False,exist_ok=False)
    state={"version":1,"id":secrets.token_hex(16),"serial":serial,"boot_id":s["boot_id"],
           "count":count,"next_step":1,"next_generation":g,"phase":"ready",
           "baseline_storage":s["storage_generation"],"baseline_media":s["media_generation"],
           "receipts":[]}
    with _locked(path):_save(path,state)
    return state


def show(path: Path):
    path=Path(path)
    with _locked(path):return _load(path)


def step(path: Path,url,ca,token_file,efi: Path,eject_efi: Path,runner_efi: Path|None,
         *,size_mib=4,timeout=5,transfer_timeout=300,return_timeout=180,
         notify=None,artifact_names=()):
    path=Path(path)
    names=image.validate_artifact_names(artifact_names)
    if not 0<return_timeout<=900 or not 0<timeout<=30 or not 0<transfer_timeout<=300:
        raise SessionError("Invalid timeout")
    with _locked(path):
        state=_load(path)
        if state["phase"]!="ready":
            raise SessionError("Session not ready; inspect state and device, never replay an inflight step")
        n,g=state["next_step"],state["next_generation"]
        if (runner_efi is not None)!=(n==1):
            raise SessionError("Runner binary required on first step only")
        serial,boot=state["serial"],state["boot_id"]
        s=_status(url,ca,token_file,timeout,serial,boot)
        _idle(s,state)
        nonce=secrets.token_hex(16)
        source=path/f"input-{n:02d}.img"
        result=path/f"output-{n:02d}.img"
        artifact_dir=path/f"artifacts-{n:02d}"
        if names and os.path.lexists(artifact_dir):
            raise SessionError("Refusing to overwrite artifact directory")
        if os.path.lexists(result):
            raise SessionError("Refusing to overwrite returned image")
        created=image.create_image(efi,source,nonce,eject_efi=eject_efi,target_serial=serial,
                                   size_mib=size_mib,session_id=state["id"],session_step=n,
                                   session_count=state["count"],runner_efi=runner_efi)
        size=created["bytes"]
        # Persist an irrevocable inflight record BEFORE first remote mutation.
        # Any crash, timeout or failed proof leaves this state in place.
        state["phase"]="inflight"
        state["active"]={"step":n,"generation":g,"nonce":nonce,"bytes":size,
                         "input_sha256":created["sha256"],"input":source.name,"output":result.name,
                         "requested_artifacts":list(names)}
        _save(path,state)
        uploaded=storage.upload(url,ca,token_file,boot,g,source,transfer_timeout)
        if (uploaded.get("generation"),uploaded.get("bytes"),uploaded.get("sha256"),uploaded.get("storage"))!=(g,size,created["sha256"],"staged"):
            raise SessionError("Upload proof mismatch; stop")
        s=_status(url,ca,token_file,timeout,serial,boot)
        if (s.get("storage"),s["storage_generation"],s["storage_bytes"],s.get("armed"))!=("staged",g,size,False):
            raise SessionError("Expected staged generation; stop")
        reply=control.request(url,ca,token_file,"/v1/storage/export",{"boot_id":boot,"generation":g},timeout)
        if reply!={"storage":"export-pending"}:
            raise SessionError("Unexpected export reply; stop")
        deadline=time.monotonic()+return_timeout
        announced=False
        while True:
            if time.monotonic()>=deadline:
                raise SessionError("Timed out waiting for clean return; do not replay or force detach")
            s=_status(url,ca,token_file,timeout,serial,boot)
            if s["storage_generation"]!=g or s["storage_bytes"]!=size:
                raise SessionError("Unexpected generation/size during export; stop")
            phase=s.get("storage")
            if phase=="returned":
                if s["media_generation"]!=g:
                    raise SessionError("Returned media generation mismatch")
                break
            if phase not in ("export-pending","exported"):
                raise SessionError(f"Unexpected storage state {phase!r}; stop")
            if phase=="exported" and not announced:
                if n==1 and notify is not None:
                    notify("First image exported. On the approved target, identify the LabKVM volume and explicitly launch RUN.EFI once. Do not guess its Shell mapping.")
                announced=True
            time.sleep(min(0.5,max(0,deadline-time.monotonic())))
        received=storage.download(url,ca,token_file,boot,g,result,transfer_timeout,expected_bytes=size)
        digest=received.get("sha256")
        if ((received.get("generation"),received.get("bytes"))!=(g,size) or
                not isinstance(digest,str) or len(digest)!=64 or
                any(c not in "0123456789abcdef" for c in digest)):
            raise SessionError("Invalid returned image receipt")
        report=(image.read_report(result,nonce,artifact_names=names,artifact_dir=artifact_dir,
                                   expected_image_sha256=digest)
                if names else image.read_report(result,nonce))
        if (received.get("generation"),received.get("bytes"),received.get("sha256"))!=(g,size,report.get("image_sha256")):
            raise SessionError("Returned image digest mismatch")
        if report.get("nonce")!=nonce or report.get("status")!="ok":
            raise SessionError("Report identity/status mismatch")
        # No next generation until the returned report itself is verified.
        receipt={**state["active"],"output_sha256":received["sha256"],"report_sha256":report["report_sha256"]}
        if names:receipt["artifacts"]=report["artifacts"]
        state["receipts"].append(receipt)
        state.pop("active")
        state["baseline_storage"]=g;state["baseline_media"]=g
        state["next_generation"]=g+1;state["next_step"]=n+1
        state["phase"]="complete" if n==state["count"] else "ready"
        _save(path,state)
        return {"session_id":state["id"],"phase":state["phase"],**receipt}
