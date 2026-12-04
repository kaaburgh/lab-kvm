"""Opt-in local metadata-only operation trace. Never changes mutation outcomes."""
from datetime import datetime, timezone
import functools
import inspect
import json
import os
import re
import stat
import sys
import time

PATHS={"/v1/status","/v1/arm","/v1/key","/v1/disarm","/v1/storage/export"}
STATES={"idle","disabled","uploading","staged","export-pending","exported","returned",
        "downloading","failed","quarantined"}
def identity(dst,source):
    if not isinstance(source,dict):return
    for name in ("boot_id","serial"):
        value=source.get(name)
        if isinstance(value,str) and re.fullmatch(r"[0-9a-f]{"+str(32 if name=="boot_id" else 12)+r"}",value):
            dst[name]=value
    for name in ("generation","storage_generation","media_generation","bytes","storage_bytes"):
        value=source.get(name)
        if type(value) is int and 0<=value<1<<64:dst[name]=value
    for name in ("armed","ready","connected"):
        if type(source.get(name)) is bool:dst[name]=source[name]
    if isinstance(source.get("storage"),str) and source["storage"] in STATES:dst["storage"]=source["storage"]

def write(path,event):
    try:
        flags=os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW|os.O_NONBLOCK
        fd=os.open(path,flags,0o600)
        try:
            s=os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_mode&0o077 or s.st_uid!=os.getuid() or s.st_nlink!=1:
                raise OSError("not a private regular file")
            data=(json.dumps(event,separators=(",",":"))+"\n").encode("ascii")
            if os.write(fd,data)!=len(data):raise OSError("short trace write")
        finally:os.close(fd)
    except (OSError,ValueError):
        # Do not let an optional diagnostic failure turn a completed mutation
        # into a reported failure or an invitation to replay it.
        try:print("LabKVM: unable to write private operation trace",file=sys.stderr)
        except (OSError,ValueError):pass

def operation(name):
    def decorate(fn):
        signature=inspect.signature(fn)
        @functools.wraps(fn)
        def wrapped(*args,**kwargs):
            path=os.environ.get("LABKVM_TRACE_FILE")
            if not path:return fn(*args,**kwargs)
            values=signature.bind(*args,**kwargs).arguments
            info={"kind":"host_operation","operation":name}
            if name=="control":
                method=values.get("path")
                info["endpoint"]=method if isinstance(method,str) and method in PATHS else "unknown"
                identity(info,values.get("body"))
            else:identity(info,dict(values))
            started=time.monotonic_ns()
            info["id"]=f"{os.getpid()}-{started}"
            write(path,{**info,"phase":"start","host_utc":datetime.now(timezone.utc).isoformat(),"monotonic_ns":started})
            try:
                result=fn(*args,**kwargs)
            except BaseException as exc:
                write(path,{**info,"phase":"end","outcome":"error","error_type":type(exc).__name__,"host_utc":datetime.now(timezone.utc).isoformat(),
                            "elapsed_us":(time.monotonic_ns()-started)//1000})
                raise
            extra={};identity(extra,result)
            write(path,{**info,**extra,"phase":"end","outcome":"ok","host_utc":datetime.now(timezone.utc).isoformat(),
                        "elapsed_us":(time.monotonic_ns()-started)//1000})
            return result
        return wrapped
    return decorate
