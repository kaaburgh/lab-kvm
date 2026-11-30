"""Read-only local verification of independent full-flash backups.

No hardware access, no flashing, no firmware parsing or secret export.
The operator must separately verify device identity/security/flash size.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat


class BackupError(RuntimeError):
    pass


def _snapshot(path: Path, size: int):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before=os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_mode&0o077:
            raise BackupError("Require private regular backup files (chmod 600)")
        if before.st_size!=size:
            raise BackupError("Backup length differs from explicitly confirmed flash size")
        digest=hashlib.sha256()
        erased=True
        zero=True
        total=0
        while data:=f.read(1024*1024):
            total+=len(data)
            if total>size:raise BackupError("Backup grew during verification")
            digest.update(data)
            erased=erased and data.count(255)==len(data)
            zero=zero and data.count(0)==len(data)
        after=os.fstat(f.fileno())
        if total!=size or (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(
                after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns):
            raise BackupError("Backup changed during verification")
        if erased or zero:raise BackupError("Blank all-FF or all-zero backup")
        return (before.st_dev,before.st_ino),digest.hexdigest()


def verify(first: Path,second: Path,size_mib: int) -> dict:
    if type(size_mib) is not int or size_mib not in (4,8,16,32):
        raise BackupError("Explicit confirmed flash size must be 4, 8, 16 or 32 MiB")
    size=size_mib*1024*1024
    a,ha=_snapshot(Path(first),size)
    b,hb=_snapshot(Path(second),size)
    if a==b:raise BackupError("Backups alias the same file")
    if ha!=hb:raise BackupError("Independent backup SHA-256 mismatch")
    return {"bytes":size,"sha256":ha,"matching_distinct_files":True,
            "device_identity_verified":False,"restore_verified":False}
