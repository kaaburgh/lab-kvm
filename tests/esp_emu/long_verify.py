#!/usr/bin/env python3
"""Verify completed receipts only, after ALL processes stopped. Hex SD names."""
import argparse,hashlib,json,re,subprocess,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('result',type=Path);p.add_argument('--require-complete',action='store_true');a=p.parse_args();r=a.result.resolve(strict=True)
def sha(f):
 with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
s=json.loads((r/'session/state.json').read_text());rr=s['receipts'];out=[];prev=None;nonces=set()
assert 1<=s['count']<=20 and len(rr)==s['next_step']-1 and len(rr)<=s['count']
with tempfile.TemporaryDirectory() as td:
 for i,v in enumerate(rr,1):
  g=v['generation'];assert g==i and v['step']==i and v['nonce'] not in nonces;nonces.add(v['nonce'])
  row={'generation':g}
  for prefix,key in [('I','input'),('O','output')]:
   f=Path(td)/f'{prefix}{g:07x}.IMG';subprocess.run(['mcopy','-i',str(r/'sd.img'),'::LABKVM/'+f.name,str(f)],check=True);assert sha(f)==sha(r/'session'/v[key])==v[key+'_sha256'];row[key+'_sha256']=sha(f);f.unlink()
  report=r/'session'/f'artifacts-{i:02d}'/'RESULT.TXT';data=report.read_text('ascii');assert 'nonce='+v['nonce']+'\n' in data and 'last_block=0000000000001fff\n' in data and 'payload=native\n' in data
  if prev is not None:assert 'previous_sha256='+prev+'\n' in data and 'step='+str(i)+'\n' in data
  prev=sha(report);assert prev==v['artifacts'][0]['sha256'];row['result_sha256']=prev;out.append(row)
serial=(r/'serial.log').read_text(errors='replace');bridge=(r/'bridge.log').read_text(errors='replace');emu=(r/'emu.log').read_text(errors='replace')
counts={'esp_rom_boots':emu.count('ESP-ROM:esp32s3'),'initial_usb_resets':bridge.count('real attach reset after reclaim'),'usb_configurations':bridge.count('set config 0 1'),'runner_loads':serial.count('LoadImage status: 0000000000000000'),'runner_success_exits':serial.count('StartImage status: 0000000000000000'),'runner_steps':len(re.findall(r'LabKVM step \d+/\d+',serial)),'ejects':serial.count('LabKVM eject sent;')}
assert counts['esp_rom_boots']==1 and counts['initial_usb_resets']==2 and counts['usb_configurations']==1 and counts['runner_loads']==1
assert counts['runner_steps']>=len(rr) and counts['ejects']>=len(rr)
complete=s['phase']=='complete' and len(rr)==s['count'] and (r/'pass').is_file()
if complete:assert counts['runner_success_exits']==1 and counts['runner_steps']==counts['ejects']==s['count'] and 'FAIL CLOSED' not in bridge and 'Security Policy Violation' not in serial
print(json.dumps({'complete':complete,'verified_receipts':len(rr),'phase':s['phase'],'expected':s['count'],'counts':counts,'receipts':out},indent=2))

if a.require_complete and not complete:raise SystemExit(2)
