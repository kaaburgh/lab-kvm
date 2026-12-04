import sys,json,subprocess,os
from pathlib import Path
from lab_kvm.provision import provision,new_media_journal
root=Path(__file__).resolve().parent
r=Path(sys.argv[1]).resolve();r.mkdir(mode=0o700)
gen=root/'labkvm-esp-emu/support/nvs_partition_gen.py'
provision('labkvm-sim','synthetic-only-12345','127.0.0.1',r/'synthetic',gen)
new_media_journal(r/'synthetic/media-nvs.bin',gen,new_device=True)
a=root/'labkvm-esp-emu/labkvm/managed-artifact';flash=bytearray(b'\xff'*(16<<20))
for addr,name in json.loads((a/'flasher_args.json').read_text())['flash_files'].items():
 b=(a/name).read_bytes();off=int(addr,16);flash[off:off+len(b)]=b
for off,name in [(0x9000,'nvs.bin'),(0x410000,'media-nvs.bin')]:
 b=(r/'synthetic'/name).read_bytes();flash[off:off+len(b)]=b
(r/'flash.bin').write_bytes(flash)
with (r/'sd.img').open('wb') as f:f.truncate(256<<20)
subprocess.run(['mkfs.fat','-F','32',str(r/'sd.img')],check=True)
subprocess.run(['mmd','-i',str(r/'sd.img'),'::LABKVM'],check=True)
# Synthetic fixture bytes deliberately non-executable; never used with OVMF or hardware.
for name in ['probe','eject','runner']:(r/(name+'.efi')).write_bytes(b'MZ'+b'NONEXECUTABLE SYNTHETIC SESSION FIXTURE '+name.encode())
