#!/usr/bin/env python3
"""Offline SD report and log checks after all simulator processes exit."""
import argparse, json, re
from pathlib import Path
from verify_media import receipt_files


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path);p.add_argument('--mcopy',default='mcopy');a=p.parse_args();r=a.result.resolve(strict=True)
    if not __debug__:p.error('assertions must be enabled')
    if not (r/'pass').is_file():raise RuntimeError('missing completion marker')
    state=json.loads((r/'session/state.json').read_text());assert state['phase']=='complete'
    receipts=state['receipts'];assert len(receipts)==state['count']
    result=[];previous=None;nonces=set()
    for i,receipt in enumerate(receipts,1):
        assert receipt['step']==i and receipt['generation']==i and receipt['nonce'] not in nonces
        nonces.add(receipt['nonce'])
        expected={'PROBE.EFI':r/('probe-real.efi' if i==1 else 'feedback.efi'),'EJECT.EFI':r/'eject.efi'}
        if i==1:expected['RUN.EFI']=r/'session.efi'
        row,data=receipt_files(r,receipt,mcopy=a.mcopy,expected_efi=expected)
        text=data.decode('ascii')
        assert 'nonce='+receipt['nonce']+'\n' in text and 'payload=native\n' in text
        assert f'last_block={receipt["bytes"]//512-1:016x}\n' in text
        if previous:assert 'previous_sha256='+previous+'\n' in text
        previous=row['result_sha256'];result.append(row)
    serial=(r/'serial.log').read_text(errors='replace');bridge=(r/'bridge.log').read_text(errors='replace');emu=(r/'emu.log').read_text(errors='replace')
    assert emu.count('ESP-ROM:esp32s3')==1
    assert bridge.count('set config 0 1')==1
    assert bridge.count('real attach reset after reclaim')==2
    assert len(re.findall(r'LabKVM step \d+/\d+',serial))==state['count']
    assert serial.count('LabKVM eject sent;')==state['count']
    assert serial.count('LoadImage status: 0000000000000000')==1 and serial.count('StartImage status: 0000000000000000')==1
    assert 'Security Policy Violation' not in serial and 'FAIL CLOSED' not in bridge
    print(json.dumps({'pass':True,'esp_rom_boots':1,'bridge_reported_initial_usb_resets':2,'bridge_reported_usb_configurations':1,'efi_runner_starts':1,'sd_report_bytes_verified':True,'receipts':result},indent=2))
if __name__=='__main__':main()
