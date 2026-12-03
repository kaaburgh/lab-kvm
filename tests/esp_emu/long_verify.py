#!/usr/bin/env python3
"""Verify completed receipts only, after ALL processes stopped. Hex SD names."""
import argparse,json,re
from verify_media import receipt_files
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('result',type=Path);p.add_argument('--require-complete',action='store_true');a=p.parse_args();r=a.result.resolve(strict=True)
if not __debug__:p.error('assertions must be enabled')
s=json.loads((r/'session/state.json').read_text());rr=s['receipts'];out=[];prev=None;nonces=set()
assert 1<=s['count']<=20 and len(rr)==s['next_step']-1 and len(rr)<=s['count']
for i,v in enumerate(rr,1):
 g=v['generation'];assert g==i and v['step']==i and v['nonce'] not in nonces;nonces.add(v['nonce'])
 expected={'PROBE.EFI':r/('probe-real.efi' if i==1 else f'feedback-{i:02d}.efi'),'EJECT.EFI':r/'eject.efi'}
 if i==1:expected['RUN.EFI']=r/'session.efi'
 row,raw=receipt_files(r,v,expected_efi=expected);data=raw.decode('ascii')
 assert 'nonce='+v['nonce']+'\n' in data and 'last_block=0000000000001fff\n' in data and 'payload=native\n' in data
 if prev is not None:assert 'previous_sha256='+prev+'\n' in data and 'step='+str(i)+'\n' in data
 prev=row['result_sha256'];out.append(row)
serial=(r/'serial.log').read_text(errors='replace');bridge=(r/'bridge.log').read_text(errors='replace');emu=(r/'emu.log').read_text(errors='replace')
counts={'esp_rom_boots':emu.count('ESP-ROM:esp32s3'),'bridge_reported_initial_usb_resets':bridge.count('real attach reset after reclaim'),'bridge_reported_usb_configurations':bridge.count('set config 0 1'),'runner_loads':serial.count('LoadImage status: 0000000000000000'),'runner_success_exits':serial.count('StartImage status: 0000000000000000'),'runner_steps':len(re.findall(r'LabKVM step \d+/\d+',serial)),'ejects':serial.count('LabKVM eject sent;')}
assert counts['esp_rom_boots']==1 and counts['bridge_reported_initial_usb_resets']==2 and counts['bridge_reported_usb_configurations']==1 and counts['runner_loads']==1
assert counts['runner_steps']>=len(rr) and counts['ejects']>=len(rr)
complete=s['phase']=='complete' and len(rr)==s['count'] and (r/'pass').is_file()
if complete:assert counts['runner_success_exits']==1 and counts['runner_steps']==counts['ejects']==s['count'] and 'FAIL CLOSED' not in bridge and 'Security Policy Violation' not in serial
print(json.dumps({'complete':complete,'verified_receipts':len(rr),'phase':s['phase'],'expected':s['count'],'counts':counts,'sd_report_bytes_verified':True,'receipts':out},indent=2))

if a.require_complete and not complete:raise SystemExit(2)
