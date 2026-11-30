"""Offline managed-firmware artifact packaging/verification. Never flashes.

Exact standalone development layout only; not a Bruce/launcher installer.
A manifest is integrity evidence, not a signature or hardware approval.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct

FILES={
    "bootloader.bin":("bootloader/bootloader.bin",0x8000),
    "partition-table.bin":("partition_table/partition-table.bin",0x1000),
    "labkvm.bin":("labkvm.bin",0x400000),
    "flasher_args.json":("flasher_args.json",65536),
}
PARTITIONS=[
    ("nvs",1,2,0x9000,0x6000,0),
    ("phy_init",1,1,0xf000,0x1000,0),
    ("factory",0,0,0x10000,0x400000,0),
    ("media_nvs",1,2,0x410000,0x6000,0),
]
FLASH_FILES={0:"bootloader/bootloader.bin",0x8000:"partition_table/partition-table.bin",0x10000:"labkvm.bin"}
EXTRA={"sdkconfig":256*1024,"dependencies.lock":128*1024,"partitions.csv":16384}
LIMITS={**{k:v[1] for k,v in FILES.items()},**EXTRA}
SHA_RE=re.compile(r"[0-9a-f]{40}")


def read(path,maximum):
    from .image import _regular
    return _regular(Path(path),maximum)


def validate_partition(data):
    if len(data)!=0xc00:raise ValueError("Unexpected partition table length")
    entries=[]
    n=len(PARTITIONS)*32
    for pos in range(0,n,32):
        magic,t,sub,offset,size,label,flags=struct.unpack_from("<2sBBII16sI",data,pos)
        if magic!=b"\xaa\x50":raise ValueError("Invalid partition entry")
        entries.append((label.split(b"\0",1)[0].decode("ascii"),t,sub,offset,size,flags))
    if entries!=PARTITIONS:raise ValueError("Unexpected standalone partition layout")
    if data[n:n+16]!=b"\xeb\xeb"+b"\xff"*14 or data[n+16:n+32]!=hashlib.md5(data[:n],usedforsecurity=False).digest():
        raise ValueError("Partition table checksum mismatch")
    if data[n+32:]!=b"\xff"*(len(data)-n-32):raise ValueError("Extra partition data")


def validate(data):
    cfg=data["sdkconfig"].decode("utf-8").splitlines()
    required=("CONFIG_IDF_TARGET=\"esp32s3\"","CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y",
              "CONFIG_LABKVM_TEMBED_PLUS_MANAGED_SD=y","CONFIG_PARTITION_TABLE_CUSTOM=y",
              "CONFIG_ESP_CONSOLE_NONE=y","CONFIG_BOOTLOADER_LOG_LEVEL_NONE=y")
    if not all(x in cfg for x in required) or "CONFIG_LABKVM_TEMBED_PLUS_SD=y" in cfg:
        raise ValueError("Wrong firmware config; require managed standalone ESP32-S3 build")
    validate_partition(data["partition-table.bin"])
    args=json.loads(data["flasher_args.json"])
    actual={int(k,0):v for k,v in args["flash_files"].items()}
    if len(actual)!=len(args["flash_files"]) or actual!=FLASH_FILES:
        raise ValueError("Unexpected IDF flash file map")
    for name in ("bootloader.bin","labkvm.bin"):
        if len(data[name])<24 or data[name][0]!=0xe9:raise ValueError("Invalid ESP image header")
    # No credentials or generated NVS partitions in the package.
    return {"flash_size_bytes":16*1024*1024,"partition_layout":"standalone-development",
            "managed_sd":True,"hardware_approved":False}


def create(build,config,lock,partitions,output,commit):
    if not SHA_RE.fullmatch(commit):raise ValueError("Expected exact Git commit SHA")
    output=Path(output)
    if output.exists() or output.is_symlink():raise ValueError("Output directory already exists")
    data={name:read(Path(build)/path,limit) for name,(path,limit) in FILES.items()}
    for name,path in (("sdkconfig",config),("dependencies.lock",lock),("partitions.csv",partitions)):
        data[name]=read(path,EXTRA[name])
    facts=validate(data)
    manifest={"version":1,"git_commit":commit,"idf":"5.5.2",**facts,
              "files":{name:{"bytes":len(content),"sha256":hashlib.sha256(content).hexdigest()} for name,content in data.items()}}
    # New directory only, no write or merge into another artifact.
    output.mkdir(mode=0o700)
    try:
        # Keep IDF's original relative paths so its own metadata remains coherent.
        for name,content in data.items():
            dest=output/(FILES[name][0] if name in FILES else name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("xb") as stream:stream.write(content)
        with (output/"manifest.json").open("x") as stream:json.dump(manifest,stream,indent=2,sort_keys=True)
        return verify(output,commit)
    except BaseException:
        shutil.rmtree(output)
        raise


def verify(directory,expected_commit):
    directory=Path(directory)
    if not SHA_RE.fullmatch(expected_commit):raise ValueError("Expected exact Git commit SHA")
    manifest=json.loads(read(directory/"manifest.json",65536))
    if manifest.get("version")!=1 or manifest.get("git_commit")!=expected_commit or manifest.get("idf")!="5.5.2":
        raise ValueError("Artifact identity mismatch")
    expected={FILES[n][0] if n in FILES else n for n in LIMITS}|{"manifest.json"}
    # Disallow additional regular files and any symlink entries.
    actual=set()
    for p in directory.rglob("*"):
        if p.is_symlink():raise ValueError("Symlink in artifact")
        if not p.is_dir():actual.add(p.relative_to(directory).as_posix())
    if actual!=expected:raise ValueError("Unexpected artifact contents")
    data={name:read(directory/(FILES[name][0] if name in FILES else name),limit) for name,limit in LIMITS.items()}
    if manifest.get("files")!={name:{"bytes":len(v),"sha256":hashlib.sha256(v).hexdigest()} for name,v in data.items()}:
        raise ValueError("Artifact file digest mismatch")
    facts=validate(data)
    if any(manifest.get(k)!=v for k,v in facts.items()):raise ValueError("Artifact metadata mismatch")
    return manifest


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="op",required=True)
    pack=sub.add_parser("create")
    for field in ("build","config","lock","partitions","output"):
        pack.add_argument("--"+field,type=Path,required=True)
    pack.add_argument("--commit",required=True)
    check=sub.add_parser("verify")
    check.add_argument("--directory",type=Path,required=True)
    check.add_argument("--commit",required=True)
    a=p.parse_args()
    result=(create(a.build,a.config,a.lock,a.partitions,a.output,a.commit)
            if a.op=="create" else verify(a.directory,a.commit))
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
