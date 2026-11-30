"""Local-only creation of a private NVS image and host trust credentials.

No flash operations. Never run with real credentials in CI.
"""
from __future__ import annotations

import csv
import getpass
import ipaddress
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile


class ProvisionError(RuntimeError):
    pass


NVS_SIZE = 0x6000


def san(identity: str) -> str:
    try:
        return "IP:" + str(ipaddress.ip_address(identity))
    except ValueError:
        pass
    if len(identity) > 253 or not all(re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in identity.split(".")):
        raise ProvisionError("Identity must be a DNS name or IP address")
    return "DNS:" + identity


def _run(args: list[str], cwd: Path) -> None:
    try:
        r = subprocess.run(args,cwd=cwd,stdin=subprocess.DEVNULL,
                           capture_output=True,timeout=60,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ProvisionError("Local provisioning tool failed to run") from exc
    if r.returncode:
        # Never echo tool output: an NVS parser error could contain credentials.
        raise ProvisionError(f"Local provisioning tool failed ({r.returncode}); check installed versions")


def provision(ssid: str, password: str, identity: str, output_dir: Path,
              nvs_generator: Path, openssl: str = "openssl") -> dict:
    alt = san(identity)
    if not 1 <= len(ssid.encode("utf-8")) <= 32 or any(c in ssid for c in ("\x00","\r","\n")):
        raise ProvisionError("SSID must have 1..32 UTF-8 bytes and no control line characters")
    if not re.fullmatch(r"[ -~]{8,63}",password):
        raise ProvisionError("WPA2 passphrase must have 8..63 printable ASCII characters")
    gen = Path(nvs_generator).resolve(strict=True)
    if not gen.is_file():
        raise ProvisionError("Expected ESP-IDF NVS generator script")
    out = Path(output_dir).resolve()
    # Protect a source checkout even if the caller changed working directory.
    for p in Path(__file__).resolve().parents:
        if (p/".git").exists() and out.is_relative_to(p):
            raise ProvisionError("Provisioning output must be outside the Git checkout")
    if out.exists():
        raise ProvisionError("Refusing to overwrite an existing provisioning directory")
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(prefix="labkvm-private-",dir=out.parent) as td:
        d=Path(td)
        (d/"openssl.cnf").write_text(
            "[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n"
            "[dn]\nCN=LabKVM development device\n"
            "[ext]\nbasicConstraints=critical,CA:TRUE\n"
            "keyUsage=critical,digitalSignature,keyCertSign\nextendedKeyUsage=serverAuth\n"
            f"subjectAltName={alt}\n",encoding="ascii")
        _run([openssl,"req","-new","-x509","-newkey","ec","-pkeyopt",
              "ec_paramgen_curve:prime256v1","-nodes","-sha256","-days","365",
              "-config","openssl.cnf","-keyout","device-key.pem","-out","device.pem"],d)
        with (d/"nvs.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f)
            w.writerow(["key","type","encoding","value"])
            w.writerow(["labkvm","namespace","",""])
            for name,value in (("ssid",ssid),("pass",password),("token",token)):
                w.writerow([name,"data","string",value])
            w.writerow(["cert","file","string","device.pem"])
            w.writerow(["key","file","string","device-key.pem"])
        _run([sys.executable,str(gen),"generate","nvs.csv","nvs.bin",hex(NVS_SIZE)],d)
        if (d/"nvs.bin").stat().st_size != NVS_SIZE:
            raise ProvisionError("NVS generator produced unexpected size")
        (d/"token.txt").write_text(token+"\n",encoding="ascii")
        out.mkdir(mode=0o700)
        try:
            for name in ("device.pem","token.txt","nvs.bin"):
                (d/name).chmod(0o600)
                os.link(d/name,out/name)
        except OSError:
            # Remove only files this invocation created, never an existing dir.
            for name in ("device.pem","token.txt","nvs.bin"):
                (out/name).unlink(missing_ok=True)
            out.rmdir()
            raise
    return {"directory":str(out),"identity":identity,"nvs_bytes":NVS_SIZE,
            "flash_offset":"0x9000 (standalone development layout only)",
            "warning":"NVS image contains secrets; do not commit, upload, or flash without verified recovery"}


def interactive(identity: str, output_dir: Path, nvs_generator: Path,
                openssl: str = "openssl") -> dict:
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ProvisionError("Provisioning requires a local interactive terminal")
    print("Wi-Fi SSID: ",end="",file=sys.stderr,flush=True)
    ssid=input()
    password=getpass.getpass("Wi-Fi WPA2 passphrase: ")
    return provision(ssid,password,identity,output_dir,nvs_generator,openssl)


def new_media_journal(output: Path, nvs_generator: Path, *, new_device: bool) -> dict:
    """Create a clean generation-zero partition image, ONLY for initial setup.

    This does not inspect a device, authorize a reset, or flash anything.
    The existing-device journal must never be replaced with this image.
    """
    if not new_device:
        raise ProvisionError("Explicit new-device initialization required")
    gen = Path(nvs_generator).resolve(strict=True)
    if not gen.is_file():
        raise ProvisionError("Expected ESP-IDF NVS generator script")
    out = Path(output)
    if os.path.lexists(out):
        raise ProvisionError("Refusing to overwrite an existing journal image")
    with tempfile.TemporaryDirectory(prefix="labkvm-journal-",dir=out.parent) as td:
        d=Path(td)
        (d/"journal.csv").write_text(
            "key,type,encoding,value\nlabkvm_media,namespace,,\nrecord_v1,data,u64,0\n",
            encoding="ascii")
        _run([sys.executable,str(gen),"generate","journal.csv","media-nvs.bin",hex(NVS_SIZE)],d)
        p=d/"media-nvs.bin"
        if p.stat().st_size != NVS_SIZE:
            raise ProvisionError("NVS generator produced unexpected size")
        p.chmod(0o600)
        os.link(p,out)
    return {"path":str(out),"bytes":NVS_SIZE,"initial_generation":0,
            "flash_offset":"0x410000 (standalone development layout only)",
            "warning":"Initial device only. Never replace a live/dirty/missing journal."}
