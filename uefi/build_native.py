"""Build a trusted freestanding x64 EFI payload on macOS or Linux.

No installer, shell interpolation, external downloads or physical operations.
Requires installed clang and lld-link (e.g. Homebrew LLVM).
"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile

SDK=Path(__file__).resolve().parent


def pe_check(path):
    data=path.read_bytes()
    if not 0<len(data)<=16*1024*1024 or data[:2]!=b"MZ":raise ValueError("Invalid PE image")
    offset=struct.unpack_from("<I",data,0x3c)[0]
    if data[offset:offset+4]!=b"PE\0\0":raise ValueError("Missing PE signature")
    machine,_,_,_,_,optional_size,_=struct.unpack_from("<HHIIIHH",data,offset+4)
    optional=offset+24
    if machine!=0x8664 or optional_size<160 or struct.unpack_from("<H",data,optional)[0]!=0x20b:
        raise ValueError("Expected x64 PE32+")
    if struct.unpack_from("<H",data,optional+68)[0]!=10:raise ValueError("Not EFI application")
    dirs=struct.unpack_from("<I",data,optional+108)[0]
    if dirs<6 or struct.unpack_from("<II",data,optional+120)!=(0,0):
        raise ValueError("Unexpected import directory")
    reloc=struct.unpack_from("<II",data,optional+152)
    if not all(reloc):raise ValueError("Missing base relocations")


def build(source,output,clang="clang",lld="lld-link"):
    source=Path(source).resolve(strict=True)
    output=Path(output)
    if not source.is_file() or source.suffix.lower()!=".c":raise ValueError("Expected a C source file")
    if os.path.lexists(output):raise ValueError("Refusing to overwrite an existing binary")
    flags=["--target=x86_64-pc-windows-msvc","-std=c11","-Os","-ffreestanding","-fno-builtin",
           "-fno-stack-protector","-fshort-wchar","-mno-red-zone","-fno-asynchronous-unwind-tables",
           "-Wall","-Wextra","-Werror","-I",str(SDK)]
    with tempfile.TemporaryDirectory(prefix=".labkvm-native-",dir=output.parent) as td:
        d=Path(td)
        for src,obj in ((SDK/"payload.c",d/"payload.obj"),(source,d/"user.obj")):
            subprocess.run([clang,*flags,"-c",str(src),"-o",str(obj)],check=True,timeout=60)
        binary=d/"payload.efi"
        subprocess.run([lld,"/Brepro","/subsystem:efi_application","/entry:efi_main","/nodefaultlib","/machine:x64",
                        "/dynamicbase","/fixed:no",f"/out:{binary}",str(d/"payload.obj"),str(d/"user.obj")],
                       check=True,timeout=60)
        pe_check(binary)
        with binary.open("rb") as f:os.fsync(f.fileno())
        os.link(binary,output)
    return output


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--clang",default="clang")
    p.add_argument("--lld-link",default="lld-link")
    a=p.parse_args()
    print(build(a.source,a.output,a.clang,a.lld_link))

if __name__=="__main__":
    main()
