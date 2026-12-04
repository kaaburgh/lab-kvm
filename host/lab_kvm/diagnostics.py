"""Authenticated read-only diagnostics. Collect at operation boundaries, not in parallel with transfers."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
from . import control

CAPACITY=512
PAGE=16
MAX_UINT64=(1<<64)-1
EVENTS=frozenset("""
boot sd.mount net.start journal.open journal.open_error journal.dirty journal.clean journal.error
storage.idle storage.uploading storage.staged storage.export-pending storage.exported
storage.returned storage.downloading storage.failed storage.quarantined
stage.write_us stage.sync_input_us stage.sync_output_us stage.hash_input_us stage.hash_output_us stage.error
upload.received upload.incomplete upload.refused export.refused download.refused download.complete download.incomplete
usb.reset_or_unplug usb.mount usb.umount usb.suspend usb.resume
msc.sync msc.eject_begin msc.eject_prepared msc.eject_complete_cb msc.eject_abort msc.eject_error
hid.arm hid.arm_refused hid.key_accepted hid.key_refused hid.disarm_requested hid.state
wifi.connected wifi.disconnected wifi.retry wifi.retry_error wifi.got_ip wifi.lost_ip wifi.stop
""".split())
STATUS_FIELDS=("serial","boot_id","connected","armed","ready","result","storage",
               "storage_generation","media_generation","storage_bytes","storage_boot_detail")

def require(ok, message):
    if not ok: raise control.ControlError(message)

def uint(v, maximum=MAX_UINT64):
    return type(v) is int and 0<=v<=maximum

def hex_id(value,n):
    return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{"+str(n)+r"}",value) is not None

def validate_page(obj, after):
    fields={"version","serial","boot_id","oldest","latest","lost","next","uptime_us","heap_free","heap_min","events"}
    require(isinstance(obj,dict) and set(obj)==fields and type(obj["version"]) is int and obj["version"]==1,
            "Unsupported diagnostics response")
    require(hex_id(obj["serial"],12) and hex_id(obj["boot_id"],32),"Invalid diagnostics identity")
    for name in ("oldest","latest","lost","next","uptime_us","heap_free","heap_min"):
        require(uint(obj[name]),"Invalid diagnostic counter")
    oldest,latest,lost,nxt=(obj[k] for k in ("oldest","latest","lost","next"))
    require(after<=latest and 1<=oldest<=latest+1 and latest+1-oldest<=CAPACITY,
            "Invalid diagnostic range")
    require(lost==max(0,oldest-1-after),"Unreported diagnostic gap")
    events=obj["events"]
    require(isinstance(events,list) and len(events)==min(PAGE,latest-after-lost)
            and nxt==after+lost+len(events),"Invalid diagnostic page length/cursor")
    require(obj["heap_min"]<=obj["heap_free"]<=0xffffffff,"Invalid diagnostic heap")
    prev=0
    for i,e in enumerate(events,after+lost+1):
        require(isinstance(e,dict) and set(e)=={"seq","us","event","generation","value"},"Invalid diagnostic event fields")
        require(uint(e["seq"]) and e["seq"]==i and uint(e["us"]) and prev<=e["us"]<=obj["uptime_us"]
                and isinstance(e["event"],str) and e["event"] in EVENTS
                and uint(e["generation"]) and uint(e["value"],0xffffffff),"Invalid diagnostic event")
        prev=e["us"]
    return obj

def page(url,ca,token_file,after=0,timeout=10):
    require(uint(after),"Invalid log cursor")
    con,token=control.connection(url,ca,token_file,timeout)
    try:
        con.request("GET","/v1/logs",headers={"Authorization":"Bearer "+token,
                    "X-LabKVM-After":str(after),"Connection":"close"})
        res=con.getresponse()
        raw=res.read(4097)
        require(res.status==200,"Diagnostic GET refused (HTTP %d)"%res.status)
        require(len(raw)<=4096,"Oversized diagnostic page")
        return validate_page(json.loads(raw),after)
    except (OSError,http.client.HTTPException,ValueError) as e:
        raise control.ControlError("Diagnostic GET failed") from e
    finally:
        con.close()

def collect(url,ca,token_file,*,after=0,boot_id=None,timeout=10):
    """Bounded snapshot to the first page's high-water mark; no retry or mutation."""
    require(uint(after) and (boot_id is None or hex_id(boot_id,32)),"Invalid snapshot identity/cursor")
    require(after==0 or boot_id is not None,"Nonzero cursor requires boot ID")
    status=control.request(url,ca,token_file,"/v1/status",timeout=timeout)
    require(hex_id(status.get("boot_id"),32) and hex_id(status.get("serial"),12),"Invalid status identity")
    if boot_id is not None: require(status["boot_id"]==boot_id,"Controller boot changed; collect from cursor zero")
    identity=(status["serial"],status["boot_id"])
    events=[];lost=0;cursor=after;end=None;previous_us=0
    for _ in range(CAPACITY//PAGE+2):
        p=page(url,ca,token_file,cursor,timeout)
        require((p["serial"],p["boot_id"])==identity,"Controller boot changed during diagnostic snapshot")
        if end is None:
            end=p["latest"]
            meta={"kind":"snapshot","version":1,"serial":identity[0],"boot_id":identity[1],
                  "host_utc":datetime.now(timezone.utc).isoformat(),"after":after,"through":end,
                  "uptime_us":p["uptime_us"],"heap_free":p["heap_free"],"heap_min":p["heap_min"],
                  "status":{k:status[k] for k in STATUS_FIELDS if k in status}}
        require(p["latest"]>=end,"Diagnostic counter moved backwards")
        lost+=min(p["lost"],end-cursor)
        for e in p["events"]:
            if e["seq"]>end:break
            require(e["us"]>=previous_us,"Diagnostic timestamps moved backwards")
            previous_us=e["us"];events.append(e)
        if p["next"]>=end:
            meta["lost"]=lost
            require(len(events)+lost==end-after,"Incomplete snapshot accounting")
            return meta,events
        require(p["next"]>cursor,"Diagnostic cursor did not advance")
        cursor=p["next"]
    raise control.ControlError("Diagnostic snapshot page budget exhausted")

def save(output,meta,events):
    """Publish a new private JSONL file, never overwrite or leave partial output."""
    output=Path(output)
    if os.path.lexists(output):raise FileExistsError(output)
    fd,tmp=tempfile.mkstemp(prefix=".labkvm-logs-",dir=output.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(json.dumps(meta,separators=(",",":"))+"\n")
            for event in events:
                f.write(json.dumps({"kind":"event","boot_id":meta["boot_id"],**event},separators=(",",":"))+"\n")
            f.flush();os.fsync(f.fileno())
        os.link(tmp,output)
    finally:
        os.unlink(tmp)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url",required=True);p.add_argument("--ca",type=Path,required=True)
    p.add_argument("--token-file",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--after",type=int,default=0);p.add_argument("--boot-id")
    p.add_argument("--timeout",type=float,default=10)
    a=p.parse_args()
    try:
        meta,events=collect(a.url,a.ca,a.token_file,after=a.after,boot_id=a.boot_id,timeout=a.timeout)
        save(a.output,meta,events)
    except (control.ControlError,OSError) as e:
        p.exit(1,f"Diagnostics failed: {e}\n")
    print(json.dumps({"output":str(a.output),"boot_id":meta["boot_id"],"through":meta["through"],
                      "events":len(events),"lost":meta["lost"],"heap_free":meta["heap_free"],"heap_min":meta["heap_min"]}))
if __name__=="__main__":main()
