"""Offline initial standalone flash input check. Never invokes esptool.

No device or security state inspection, no approval, no restore proof.
The operator must resolve hardware gates and independently confirm initial
installation. Never use an initial journal to recover an existing device.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

from . import backup, bundle, provision


def _private_nvs(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        m=os.fstat(f.fileno())
        if not stat.S_ISREG(m.st_mode) or m.st_uid!=os.getuid() or m.st_mode&0o077:
            raise ValueError("Require owned private regular NVS input")
        if m.st_size!=provision.NVS_SIZE:
            raise ValueError("Unexpected NVS input length")
        data=f.read(provision.NVS_SIZE+1)
        after=os.fstat(f.fileno())
        if len(data)!=m.st_size or (m.st_size,m.st_mtime_ns,m.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
            raise ValueError("NVS input changed")
        if data==bytes(len(data)) or data==b"\xff"*len(data):
            raise ValueError("Blank NVS input")
        return (m.st_dev,m.st_ino),hashlib.sha256(data).hexdigest()


def plan(directory,commit,first,second,nvs,journal,*,initial_device=False):
    if initial_device is not True:
        raise ValueError("Initial install only; never use to reset a live journal")
    directory=Path(directory)
    verified=bundle.verify(directory,commit)
    backups=backup.verify(first,second,16)
    a,ha=_private_nvs(Path(nvs));b,hb=_private_nvs(Path(journal))
    if a==b or ha==hb:raise ValueError("NVS and journal inputs must be distinct")
    rows=[]
    for offset,relative in sorted(bundle.FLASH_FILES.items()):
        name=Path(relative).name
        item=verified["files"][name]
        rows.append({"offset":offset,"bytes":item["bytes"],"file":str(directory/relative),"sha256":item["sha256"]})
    for offset,path,digest in ((0x9000,nvs,ha),(0x410000,journal,hb)):
        rows.append({"offset":offset,"bytes":provision.NVS_SIZE,"file":str(path),"sha256":digest})
    rows.sort(key=lambda x:x["offset"])
    limits={0:0x8000,0x8000:0x9000,0x9000:0xf000,0x10000:0x410000,0x410000:0x416000}
    for r in rows:
        if r["offset"]+r["bytes"]>limits[r["offset"]]:raise ValueError("Flash range overlap")
    return {"git_commit":commit,"flash_bytes":backups["bytes"],"backup_sha256":backups["sha256"],
            "ranges":rows,"device_identity_verified":False,"security_state_verified":False,
            "nvs_semantics_verified":False,"restore_verified":False,"hardware_approved":False,
            "warning":"Offline inputs only. No flash performed. NVS meaning and initial-only journal not proven."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("directory","first","second","nvs","journal"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--commit",required=True)
    p.add_argument("--initial-device",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(plan(a.directory,a.commit,a.first,a.second,a.nvs,a.journal,initial_device=a.initial_device),
                     sort_keys=True,indent=2))


if __name__=="__main__":
    main()
