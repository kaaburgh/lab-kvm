"""Bounded streaming transfers, no automatic retry or overwrite."""
from __future__ import annotations
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from . import control

IMAGE_SIZE = 64*1024*1024
MAX_GENERATION = 0x0fffffff

def identity(boot_id: str,generation: int) -> dict[str,str]:
    if not re.fullmatch(r"[0-9a-f]{32}",boot_id) or not 1<=generation<=MAX_GENERATION:
        raise control.ControlError("Invalid boot ID or generation")
    return {"X-LabKVM-Boot-Id":boot_id,"X-LabKVM-Generation":str(generation)}

def _budget(con,deadline,timeout):
    left=deadline-time.monotonic()
    if left<=0:raise control.ControlError("Transfer deadline; query status, do not replay upload")
    if con.sock is not None:con.sock.settimeout(min(timeout,left))

def upload(url,ca,token_file,boot_id,generation,path: Path,timeout=300):
    headers=identity(boot_id,generation)
    con,token=control.connection(url,ca,token_file,timeout,300)
    deadline=time.monotonic()+600
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            before=os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size!=IMAGE_SIZE:
                raise control.ControlError("Expected a regular 64 MiB image")
            digest=hashlib.file_digest(f,"sha256").hexdigest();f.seek(0)
            con.putrequest("POST","/v1/storage/upload")
            for key,value in {**headers,"X-LabKVM-SHA256":digest,"Authorization":"Bearer "+token,
                    "Content-Length":str(IMAGE_SIZE),"Content-Type":"application/octet-stream",
                    "Connection":"close"}.items():con.putheader(key,value)
            con.endheaders()
            remaining=IMAGE_SIZE
            while remaining:
                _budget(con,deadline,timeout)
                b=f.read(min(65536,remaining))
                if not b:raise control.ControlError("Image changed during upload; query status")
                con.send(b);remaining-=len(b)
            after=os.fstat(f.fileno())
            if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise control.ControlError("Image changed during upload; query status")
            _budget(con,deadline,timeout)
            res=con.getresponse();raw=res.read(4097)
            if res.status!=200 or len(raw)>4096 or json.loads(raw)!={"storage":"staged"}:
                raise control.ControlError(f"Upload not confirmed (HTTP {res.status}); query status")
            return {"generation":generation,"sha256":digest,"storage":"staged"}
    except (OSError,http.client.HTTPException,ValueError) as exc:
        raise control.ControlError("Upload outcome uncertain; query status, do not replay") from exc
    finally:con.close()

def download(url,ca,token_file,boot_id,generation,output: Path,timeout=300):
    headers=identity(boot_id,generation)
    output=Path(output)
    if os.path.lexists(output):raise control.ControlError("Refusing to overwrite an existing image")
    con,token=control.connection(url,ca,token_file,timeout,300)
    deadline=time.monotonic()+600
    tmp=None
    try:
        con.request("GET","/v1/storage/download",headers={**headers,"Authorization":"Bearer "+token,
                                                           "Connection":"close"})
        res=con.getresponse()
        if (res.status!=200 or res.getheader("X-LabKVM-Boot-Id")!=boot_id or
                res.getheader("X-LabKVM-Generation")!=str(generation)):
            raise control.ControlError(f"Download not authorized for this generation (HTTP {res.status})")
        fd,name=tempfile.mkstemp(prefix=".labkvm-download-",dir=output.parent);tmp=Path(name)
        digest=hashlib.sha256();remaining=IMAGE_SIZE
        with os.fdopen(fd,"wb") as f:
            while remaining:
                _budget(con,deadline,timeout)
                b=res.read(min(65536,remaining))
                if not b:raise control.ControlError("Incomplete returned image")
                f.write(b);digest.update(b);remaining-=len(b)
            _budget(con,deadline,timeout)
            if res.read(1):raise control.ControlError("Oversized returned image")
            f.flush();os.fsync(f.fileno())
        os.link(tmp,output)
        return {"generation":generation,"path":str(output),"bytes":IMAGE_SIZE,"sha256":digest.hexdigest()}
    except (OSError,http.client.HTTPException,ValueError) as exc:
        raise control.ControlError("Download failed; no partial output published") from exc
    finally:
        con.close()
        if tmp is not None:tmp.unlink(missing_ok=True)
