#!/usr/bin/env python3
"""Prepare disposable firmware-in-the-loop tests from the exact candidate artifact.
Only pinned upstream downloads, local files and loopback; no physical device.
"""
import argparse, hashlib, os, shutil, subprocess, sys, tarfile, urllib.request
from pathlib import Path

HERE=Path(__file__).resolve().parent
EMU='esp-emu-1.3.0-x86_64-unknown-linux-gnu.tar.gz'
SOURCE='esp-emulator-source-v1.3.0.tar.gz'
NVS='nvs_partition_gen.py'
WHEEL='esp_idf_nvs_partition_gen-0.1.9-py3-none-any.whl'
PINS={
    EMU:'b4b7a4b5b02aae918514518d9163852ec54b4b4fcf40ded7e9d51e04801feac2',
    SOURCE:'b18a0c71c3a4cdf75df15554579531ea5ff14bd0020d7b09ea09b64c3b7746c2',
    NVS:'f43ae2f453bd3a76ca8fd3fe1b7d24cae03c6b22f9d04962833bf57070ebc3ae',
    WHEEL:'9655b81dcfac034372bc00ac301f26830619abdd622949efb70cb7f78c80ba12',
}
URLS={EMU:'https://github.com/espressif/esp-emulator/releases/download/v1.3.0/'+EMU,
      SOURCE:'https://codeload.github.com/espressif/esp-emulator/tar.gz/refs/tags/v1.3.0',
      NVS:'https://raw.githubusercontent.com/espressif/esp-idf/v5.5.2/components/nvs_flash/nvs_partition_generator/'+NVS}

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def run(cmd,**kw):subprocess.run([str(x) for x in cmd],check=True,**kw)

def unpack(p,d):
    d.mkdir()
    with tarfile.open(p,'r:gz') as t:t.extractall(d,filter='data')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',required=True,type=Path);p.add_argument('--artifact',required=True,type=Path)
    p.add_argument('--commit',required=True);p.add_argument('--work',required=True,type=Path)
    p.add_argument('--offline',type=Path,help='optional unpacked acquisition bundle root (pinned inputs only)')
    p.add_argument('--workers',type=int,choices=(1,2,4,8,16,32),default=1)
    p.add_argument('--mode',choices=('boot','single'),default='single')
    p.add_argument('--prepare-only',action='store_true');a=p.parse_args()
    if sys.version_info<(3,12) or os.uname().machine!='x86_64' or sys.platform!='linux':p.error('Linux amd64, Python 3.12+ required')
    repo=a.repo.resolve(strict=True);artifact=a.artifact.resolve(strict=True);w=a.work.resolve()
    if w.exists() or ':' in str(w):p.error('fresh colon-free work directory required')
    env=dict(os.environ,PYTHONPATH=str(repo/'host'),ESP_EMU_DISABLE_AUTOUPDATES='1')
    if not a.offline:
        actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
        if actual!=a.commit:raise RuntimeError('checkout commit mismatch')
    run([sys.executable,'-m','lab_kvm.bundle','verify','--directory',artifact,'--commit',a.commit],env=env)
    w.mkdir(mode=0o700);(w/'src').symlink_to(repo,target_is_directory=True)
    d=w/'downloads';d.mkdir();root=w/'labkvm-esp-emu';(root/'support').mkdir(parents=True);(root/'labkvm').mkdir()
    (root/'labkvm/managed-artifact').symlink_to(artifact,target_is_directory=True)
    for name in (EMU,SOURCE,NVS,WHEEL):
        dest=d/name
        if a.offline:
            rel=('esp-emu/'+name if name in (EMU,SOURCE) else 'support/'+('wheels/' if name==WHEEL else '')+name)
            shutil.copyfile(a.offline/rel,dest)
        elif name==WHEEL:
            req=d/'requirements.txt';req.write_text('esp-idf-nvs-partition-gen==0.1.9 --hash=sha256:'+PINS[WHEEL]+'\n')
            run([sys.executable,'-m','pip','download','--only-binary=:all:','--no-deps','--require-hashes','-r',req,'-d',d])
        else:
            with urllib.request.urlopen(URLS[name],timeout=120) as src,dest.open('xb') as out:shutil.copyfileobj(src,out)
        if sha(dest)!=PINS[name]:raise RuntimeError('input SHA-256 mismatch: '+name)
    unpack(d/EMU,w/'emu');unpack(d/SOURCE,w/'upstream-tar')
    (w/'upstream-tar/esp-emulator-1.3.0').rename(w/'upstream');(w/'upstream-tar').rmdir()
    exe=w/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu'
    if sha(exe)!='d2dc975ac07c97e9fe3cffa7a97cbb7b2a44bb66fd56fffcfa998a5bbb874784':raise RuntimeError('emulator executable mismatch')
    shutil.copyfile(d/NVS,root/'support'/NVS)
    run([sys.executable,'-m','pip','install','--no-index','--no-deps','--target',w/'wheels',d/WHEEL])
    for name in ('setup.py','bench.py','session_test.py','boot_test.py','verify_device_events.py'):shutil.copyfile(HERE/name,w/name)
    (w/'results').mkdir();run([exe,'--version'],env=env)
    if a.prepare_only:print('Prepared',w);return
    run([sys.executable,w/'bench.py',a.workers,'--mode',a.mode,'--tag','candidate'],cwd=w,env=env)
if __name__=='__main__':main()
