"""One explicit resident-runner session, persisted before any remote mutation.

No HID injection, remote retries, forced detach, or automatic recovery.
The operator starts RUN.EFI once on the selected physical target.
"""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import math
import json
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time
from . import control, image, storage, diagnostics


class SessionError(RuntimeError):
    pass


def _private_dir(path: Path):
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise SessionError("Session directory must be a private real directory (0700)")


@contextmanager
def _locked(path: Path):
    _private_dir(path)
    fd=os.open(path/"session.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):raise SessionError("Invalid session lock")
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
    if not isinstance(s,dict) or s.get("version")!=3:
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
            s.get("phase") not in ("ready","inflight","submitted","collecting","complete") or
            not isinstance(s.get("receipts"),list) or len(s["receipts"])!=s["next_step"]-1):
        raise SessionError("Invalid session state invariants")
    if s["phase"]=="ready" and (s["next_step"]>s["count"] or s["next_generation"]>storage.MAX_GENERATION):
        raise SessionError("Session already exhausted")
    attempts=s.get("reconnect_attempts")
    if type(attempts) is not int or not image.MIN_RECONNECT_ATTEMPTS<=attempts<=image.MAX_RECONNECT_ATTEMPTS:
        raise SessionError("Invalid reconnect attempt budget")
    endpoint=s.get("endpoint")
    if not isinstance(endpoint,dict) or not isinstance(endpoint.get("url"),str) or not isinstance(endpoint.get("ca_sha256"),str) or len(endpoint["ca_sha256"])!=64:
        raise SessionError("Invalid endpoint binding")
    if s["phase"] in ("inflight","submitted","collecting"):
        a=s.get("active")
        if (not isinstance(a,dict) or a.get("step")!=s["next_step"] or a.get("generation")!=s["next_generation"] or
                a.get("bytes") not in image.SUPPORTED_IMAGE_SIZES or not isinstance(a.get("nonce"),str) or
                not image.NONCE_RE.fullmatch(a["nonce"]) or a.get("input")!=f"input-{s['next_step']:02d}.img" or
                a.get("output")!=f"output-{s['next_step']:02d}.img"):
            raise SessionError("Invalid active session record")
        image.validate_artifact_names(a.get("requested_artifacts",()))
    return s


def _binding(url,ca):
    return {"url":url,"ca_sha256":hashlib.sha256(image._regular(Path(ca),1024*1024)).hexdigest()}


def _bound(state,url,ca):
    if _binding(url,ca)!=state["endpoint"]:
        raise SessionError("Controller endpoint or CA changed; stop")


def _status(url,ca,token_file,timeout,serial,boot_id=None):
    s=control.request(url,ca,token_file,"/v1/status",timeout=timeout)
    if s.get("version")!=1 or s.get("serial")!=serial:
        raise SessionError("Selected controller identity mismatch")
    boot=s.get("boot_id")
    if not isinstance(boot,str) or not image.NONCE_RE.fullmatch(boot) or (boot_id is not None and boot!=boot_id):
        raise SessionError("Controller boot changed; stop, do not replay")
    if s.get("connected") is not True or s.get("armed") is not False or s.get("ready") is not True:
        raise SessionError("USB target not connected and disarmed/idle")
    for key in ("storage_generation","media_generation","storage_bytes"):
        if type(s.get(key)) is not int or s[key]<0:
            raise SessionError("Missing or invalid storage status; update firmware")
    if max(s["storage_generation"],s["media_generation"])>storage.MAX_GENERATION:
        raise SessionError("Storage generation outside supported range")
    if s["storage_bytes"] not in (0,*image.SUPPORTED_IMAGE_SIZES):
        raise SessionError("Unsupported storage size")
    return s


def _idle(s,state=None):
    if s.get("storage") not in ("idle","returned") or s.get("armed") is not False:
        raise SessionError("Require disarmed controller with idle or returned storage")
    if state is not None and (s["storage_generation"],s["media_generation"])!=(state["baseline_storage"],state["baseline_media"]):
        raise SessionError("Storage changed outside this session; stop")


def initialize(path: Path,url,ca,token_file,serial,count,timeout=5,*,approved=False,boot_id=None,first_generation=None,
               reconnect_attempts=image.DEFAULT_RECONNECT_ATTEMPTS):
    path=Path(path)
    if approved is not True or not isinstance(boot_id,str) or not image.NONCE_RE.fullmatch(boot_id):
        raise SessionError("Require explicit approved session and selected boot ID")
    if not isinstance(serial,str) or not image.SERIAL_RE.fullmatch(serial) or type(count) is not int or not 1<=count<=20:
        raise SessionError("Require exact controller serial and step count 1–20")
    if type(reconnect_attempts) is not int or not image.MIN_RECONNECT_ATTEMPTS<=reconnect_attempts<=image.MAX_RECONNECT_ATTEMPTS:
        raise SessionError("Reconnect attempts must be 10–1800")
    s=_status(url,ca,token_file,timeout,serial,boot_id)
    _idle(s)
    minimum=max(s["storage_generation"],s["media_generation"])+1
    g=minimum if first_generation is None else first_generation
    if type(g) is not int or g<minimum:raise SessionError("Stale initial generation")
    if g+count-1>storage.MAX_GENERATION:
        raise SessionError("Insufficient generation numbers")
    path.mkdir(mode=0o700,parents=False,exist_ok=False)
    state={"version":3,"reconnect_attempts":reconnect_attempts,"endpoint":_binding(url,ca),"id":secrets.token_hex(16),"serial":serial,"boot_id":s["boot_id"],
           "count":count,"next_step":1,"next_generation":g,"phase":"ready",
           "baseline_storage":s["storage_generation"],"baseline_media":s["media_generation"],
           "receipts":[]}
    if s.get("event_log_version")==1:state["event_log_version"]=1
    with _locked(path):
        _save(path,state)
        if state.get("event_log_version")==1:
            diagnostics.capture(path,url,ca,token_file,state["boot_id"],timeout)
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return state


def show(path: Path):
    path=Path(path)
    with _locked(path):return _load(path)


def _timeouts(timeout,transfer_timeout,wait):
    if not all(isinstance(x,(int,float)) and math.isfinite(x) for x in (timeout,transfer_timeout,wait)) or not 0<timeout<=30 or not 0<transfer_timeout<=300 or not 0<=wait<=900:
        raise SessionError("Invalid timeout")


def _observe(path, operation, fn, *args, **kwargs):
    start=time.monotonic()
    try:
        result=fn(*args,**kwargs)
    except Exception as exc:
        diagnostics.trace(path,operation,start,error=exc)
        raise
    diagnostics.trace(path,operation,start,result=result)
    return result


def _observed_session(path,url,ca,token_file,timeout,operation,fn,*args,**kwargs):
    state=_load(path)
    _bound(state,url,ca)
    try:
        return _observe(path,operation,fn,path,url,ca,token_file,*args,timeout=timeout,**kwargs)
    finally:
        if state.get("event_log_version")==1:
            diagnostics.capture(path,url,ca,token_file,state["boot_id"],timeout)


def _submit(path,url,ca,token_file,efi,eject_efi,runner_efi,*,size_mib,timeout,transfer_timeout,names):
    state=_load(path)
    if state["phase"]!="ready":
        raise SessionError("Session not ready; inspect state and device, never replay an inflight step")
    _bound(state,url,ca)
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
                               session_count=state["count"],runner_efi=runner_efi,
                               reconnect_attempts=state["reconnect_attempts"])
    size=created["bytes"]
    helper=created.get("eject_sha256")
    if not isinstance(helper,str) or len(helper)!=64:raise SessionError("Missing eject helper digest")
    if n>1 and helper!=state.get("eject_sha256"):raise SessionError("Eject helper changed; stop")
    state["eject_sha256"]=helper
    # Persist an irrevocable inflight record BEFORE first remote mutation.
    # Any crash, timeout or failed proof leaves this state in place.
    state["phase"]="inflight"
    state["active"]={"step":n,"generation":g,"nonce":nonce,"bytes":size,
                     "input_sha256":created["sha256"],"input":source.name,"output":result.name,
                     "requested_artifacts":list(names)}
    _save(path,state)
    _bound(state,url,ca)
    s=_status(url,ca,token_file,timeout,serial,boot)
    _idle(s,state)
    uploaded=_observe(path,"upload",storage.upload,url,ca,token_file,boot,g,source,transfer_timeout)
    if (uploaded.get("generation"),uploaded.get("bytes"),uploaded.get("sha256"),uploaded.get("storage"))!=(g,size,created["sha256"],"staged"):
        raise SessionError("Upload proof mismatch; stop")
    s=_status(url,ca,token_file,timeout,serial,boot)
    if (s.get("storage"),s["storage_generation"],s["storage_bytes"],s.get("armed"))!=("staged",g,size,False) or s["media_generation"]!=state["baseline_media"]:
        raise SessionError("Expected staged generation; stop")
    reply=_observe(path,"export",control.request,url,ca,token_file,"/v1/storage/export",{"boot_id":boot,"generation":g},timeout)
    if reply!={"storage":"export-pending"}:
        raise SessionError("Unexpected export reply; stop")
    state["phase"]="submitted"
    _save(path,state)
    return {"session_id":state["id"],"phase":"submitted",**state["active"],
            "operator_start_required":n==1}


def _collect(path,url,ca,token_file,*,timeout,transfer_timeout,wait,notify=None):
    state=_load(path)
    if state["phase"]!="submitted":
        raise SessionError("No confirmed export request; do not replay")
    _bound(state,url,ca)
    active=state["active"]
    n,g,size,nonce=active["step"],active["generation"],active["bytes"],active["nonce"]
    serial,boot=state["serial"],state["boot_id"]
    result=path/active["output"]
    artifact_dir=path/f"artifacts-{n:02d}"
    names=image.validate_artifact_names(active["requested_artifacts"])
    deadline=time.monotonic()+wait
    announced=False
    while True:
        s=_status(url,ca,token_file,timeout,serial,boot)
        if s["storage_generation"]!=g or s["storage_bytes"]!=size:
            raise SessionError("Unexpected generation/size during export; stop")
        phase=s.get("storage")
        expected=g if phase in ("exported","returned") else state["baseline_media"]
        if s["media_generation"]!=expected:raise SessionError("Unexpected media generation")
        if phase=="returned":break
        if phase not in ("export-pending","exported"):raise SessionError("Unexpected storage state; stop")
        if phase=="exported" and not announced:
            if n==1 and notify is not None:notify("First image exported. Identify the selected LabKVM volume and explicitly launch RUN.EFI once.")
            announced=True
        if time.monotonic()>=deadline:
            return {"session_id":state["id"],"phase":"submitted","storage":phase,**active}
        time.sleep(min(0.5,max(0,deadline-time.monotonic())))
    state["phase"]="collecting"
    _save(path,state)
    received=_observe(path,"download",storage.download,url,ca,token_file,boot,g,result,transfer_timeout,expected_bytes=size)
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
    s=_status(url,ca,token_file,timeout,serial,boot)
    if (s["storage"],s["storage_generation"],s["media_generation"],s["storage_bytes"])!=("returned",g,g,size):
        raise SessionError("Returned ownership changed during collection")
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


def submit(path,url,ca,token_file,efi,eject_efi,runner_efi=None,*,size_mib=4,timeout=5,transfer_timeout=300,artifact_names=()):
    path=Path(path)
    _timeouts(timeout,transfer_timeout,0)
    names=image.validate_artifact_names(artifact_names)
    with _locked(path):
        return _observed_session(path,url,ca,token_file,timeout,"submit",_submit,efi,eject_efi,runner_efi,
                                 size_mib=size_mib,transfer_timeout=transfer_timeout,names=names)


def collect(path,url,ca,token_file,*,timeout=5,transfer_timeout=300,wait=0,notify=None):
    path=Path(path)
    _timeouts(timeout,transfer_timeout,wait)
    with _locked(path):
        return _observed_session(path,url,ca,token_file,timeout,"collect",_collect,
                                 transfer_timeout=transfer_timeout,wait=wait,notify=notify)


def step(path,url,ca,token_file,efi,eject_efi,runner_efi=None,*,size_mib=4,timeout=5,
         transfer_timeout=300,return_timeout=180,notify=None,artifact_names=()):
    path=Path(path)
    _timeouts(timeout,transfer_timeout,return_timeout)
    names=image.validate_artifact_names(artifact_names)
    with _locked(path):
        _observed_session(path,url,ca,token_file,timeout,"submit",_submit,efi,eject_efi,runner_efi,
                          size_mib=size_mib,transfer_timeout=transfer_timeout,names=names)
        return _observed_session(path,url,ca,token_file,timeout,"collect",_collect,
                                 transfer_timeout=transfer_timeout,wait=return_timeout,notify=notify)
