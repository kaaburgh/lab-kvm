#!/usr/bin/env python3
"""Offline read-only evidence check after *all* simulator processes exit."""
import argparse, hashlib, json, os, re, subprocess, tempfile
from pathlib import Path

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);p.add_argument('--mcopy',default='mcopy');a=p.parse_args();r=a.result.resolve(strict=True)
    if not (r/'pass').is_file():raise RuntimeError('missing completion marker')
    state=json.loads((r/'session/state.json').read_text());assert state['phase']=='complete'
    receipts=state['receipts'];assert len(receipts)==state['count']
    result=[]
    with tempfile.TemporaryDirectory() as d:
        for receipt in receipts:
            g=receipt['generation'];row={'generation':g}
            for sd_prefix,host_prefix in [('I','input'),('O','output')]:
                f=Path(d)/f'{sd_prefix}{g:07d}.IMG'
                subprocess.run([a.mcopy,'-i',str(r/'sd.img'),f'::LABKVM/{f.name}',str(f)],check=True)
                host=r/'session'/receipt[host_prefix];expected=receipt[f'{host_prefix}_sha256'];assert sha(f)==sha(host)==expected
                row[f'{host_prefix}_sha256']=expected
            data=r/'session'/f'artifacts-{g:02d}'/'RESULT.TXT';assert sha(data)==receipt['artifacts'][0]['sha256'];row['result_sha256']=sha(data);result.append(row)
    serial=(r/'serial.log').read_text(errors='replace');bridge=(r/'bridge.log').read_text(errors='replace');emu=(r/'emu.log').read_text(errors='replace')
    assert emu.count('ESP-ROM:esp32s3')==1
    assert bridge.count('set config 0 1')==1
    assert bridge.count('real attach reset after reclaim')==2
    assert len(re.findall(r'LabKVM step \d+/\d+',serial))==state['count']
    assert serial.count('LabKVM eject sent;')==state['count']
    assert serial.count('LoadImage status: 0000000000000000')==1 and serial.count('StartImage status: 0000000000000000')==1
    assert 'Security Policy Violation' not in serial and 'FAIL CLOSED' not in bridge
    if state['count']==2:
        previous=r/'session/artifacts-01/RESULT.TXT';second=(r/'session/artifacts-02/RESULT.TXT').read_text();assert 'previous_sha256='+sha(previous)+'\n' in second
    print(json.dumps({'pass':True,'esp_rom_boots':1,'initial_usb_resets':2,'usb_configurations':1,'efi_runner_starts':1,'receipts':result},indent=2))
if __name__=='__main__':main()
