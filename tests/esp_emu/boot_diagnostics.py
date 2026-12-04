#!/usr/bin/env python3
"""SIM only: fresh exact-candidate SD/journal boot fixtures, never hardware."""
import argparse, concurrent.futures, hashlib, http.client, json, os, re, socket, subprocess, sys, time
from pathlib import Path
from stress_faults import UsbPeer, reject
from lab_kvm import control, storage

CASES = {
    'clean': ('idle', 'ok'),
    'missing-directory': ('disabled', 'sd-invalid-state-or-directory'),
    'wrong-directory-type': ('disabled', 'sd-invalid-state-or-directory'),
    'unformatted-card': ('disabled', 'sd-mount-failed'),
    'missing-card': ('disabled', 'sd-mount-failed'),
    'blank-journal': ('quarantined', 'journal-open-failed'),
    'invalid-dirty-zero': ('quarantined', 'journal-open-failed'),
}

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def run_case(w, case, tag):
    r=w/'results'/(tag+'-'+case)
    env=dict(os.environ,PYTHONPATH=f'{w}/src/host:{w}/upstream/tools:{w}/wheels',
             PATH=f'{w}/tools/usr/bin:{w}/tools/usr/sbin:'+os.environ['PATH'],ESP_EMU_DISABLE_AUTOUPDATES='1')
    def run(*cmd,**kw): return subprocess.run([str(x) for x in cmd],check=True,env=env,**kw)
    run(sys.executable,w/'setup.py',r,stdout=subprocess.DEVNULL)
    sd=r/'sd.img';sentinel=r/'sentinel.bin';sentinel.write_bytes(b'LABKVM synthetic non-owned data\n'*257)
    if case=='unformatted-card':
        with sd.open('wb') as f:
            f.truncate(256<<20);f.seek(1<<20);f.write(sentinel.read_bytes())
    else:run('mcopy','-i',sd,sentinel,'::KEEP.BIN')
    if case in ('missing-directory','wrong-directory-type'):
        run('mrd','-i',sd,'::LABKVM')
        if case=='wrong-directory-type':run('mcopy','-i',sd,sentinel,'::LABKVM')
    if case in ('blank-journal','invalid-dirty-zero'):
        if case=='blank-journal':journal=b'\xff'*0x6000
        else:
            csv=r/'invalid.csv';csv.write_text('key,type,encoding,value\nlabkvm_media,namespace,,\nrecord_v1,data,u64,1\n')
            run(sys.executable,w/'labkvm-esp-emu/support/nvs_partition_gen.py','generate',csv,r/'invalid.bin','0x6000',stdout=subprocess.DEVNULL)
            journal=(r/'invalid.bin').read_bytes()
        assert len(journal)==0x6000
        with (r/'flash.bin').open('r+b') as f:f.seek(0x410000);f.write(journal)
    before=digest(sd);reserved=[]
    for _ in range(2):
        s=socket.socket();s.bind(('127.0.0.1',0));reserved.append(s)
    hp,up=[s.getsockname()[1] for s in reserved]
    for s in reserved:s.close()
    cmd=[w/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin',
         '--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim',
         '--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}',
         '--usb-host','builtin','--timeout','160s']
    if case!='missing-card':cmd+=['--sd',f'{sd},cs=13']
    args=(f'https://127.0.0.1:{hp}',r/'synthetic/device.pem',r/'synthetic/token.txt');peer=None;t=time.monotonic()
    with (r/'emu.log').open('w') as el:
        proc=subprocess.Popen([str(x) for x in cmd],stdout=el,stderr=subprocess.STDOUT,env=env,cwd=r)
        try:
            deadline=time.monotonic()+90
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError(f'emulator exited: {proc.returncode}')
                try:status=control.request(*args,'/v1/status',timeout=3);break
                except control.ControlError:time.sleep(.5)
            else:raise TimeoutError('authenticated boot status unavailable')
            assert (status['storage'],status['storage_boot_detail'])==CASES[case],status
            assert not status['armed'] and status['storage_generation']==status['media_generation']==0,status
            peer=UsbPeer(up);peer.no_medium()
            status=control.request(*args,'/v1/status',timeout=5);boot=status['boot_id'];upload_refusal=None
            assert (status['storage'],status['storage_boot_detail'])==CASES[case]
            assert not status['armed'] and status['storage_generation']==status['media_generation']==0
            reject(lambda:control.request(*args,'/v1/storage/export',{'boot_id':boot,'generation':1},timeout=5),'HTTP 409',(control.ControlError,))
            reject(lambda:storage.download(*args,boot,1,r/'forbidden.img',timeout=5),'HTTP 409',(control.ControlError,))
            assert not (r/'forbidden.img').exists()
            if case!='clean':
                # Valid identity/size/hash, no body: unavailable storage must reject before any append.
                c,token=control.connection(*args,5,5)
                try:
                    c.putrequest('POST','/v1/storage/upload')
                    for k,v in {**storage.identity(boot,1),'X-LabKVM-SHA256':'0'*64,'Authorization':'Bearer '+token,
                                'Content-Length':str(4<<20),'Content-Type':'application/octet-stream','Connection':'close'}.items():c.putheader(k,v)
                    c.endheaders()
                    try:
                        res=c.getresponse();assert res.status==409,res.status;upload_refusal='HTTP 409'
                    except (http.client.RemoteDisconnected,ConnectionResetError):
                        # ESP-IDF may close with an unread body. Verify final
                        # status, no medium and unchanged SD independently.
                        upload_refusal='peer-closed-before-response' 
                finally:c.close()
                if status['storage']=='quarantined':
                    reject(lambda:control.request(*args,'/v1/arm',{'boot_id':boot,'serial':status['serial'],'lease_ms':1000},timeout=5),'HTTP 409',(control.ControlError,))
            final=control.request(*args,'/v1/status',timeout=5)
            assert final['boot_id']==boot and not final['armed'] and final['storage_generation']==final['media_generation']==0
            assert (final['storage'],final['storage_boot_detail'])==CASES[case]
            peer.no_medium()
        finally:
            if peer:peer.close()
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
    after=digest(sd)
    if case in ('missing-card','unformatted-card','blank-journal','invalid-dirty-zero'):assert before==after,'unexpected SD mutation'
    if case!='unformatted-card':
        run('mcopy','-i',sd,'::KEEP.BIN',r/'sentinel-after.bin');assert digest(sentinel)==digest(r/'sentinel-after.bin')
        if case=='missing-directory':
            p=subprocess.run(['mdir','-i',str(sd),'::LABKVM'],env=env,capture_output=True);assert p.returncode!=0,'directory auto-created'
        elif case=='wrong-directory-type':
            run('mcopy','-i',sd,'::LABKVM',r/'wrong-type-after.bin');assert digest(sentinel)==digest(r/'wrong-type-after.bin')
        else:
            listing=subprocess.check_output(['mdir','-i',str(sd),'::LABKVM'],env=env,text=True);assert '0000001' not in listing
    assert (r/'emu.log').read_text(errors='replace').count('ESP-ROM:esp32s3')==1
    result={'case':case,'pass':True,'status':final,'upload_refusal':upload_refusal,'sd_unchanged':before==after,'sd_before_sha256':before,'sd_after_sha256':after,'wall_s':round(time.monotonic()-t,3)}
    (r/'verified.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result),flush=True);return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--tag',required=True);p.add_argument('--case',choices=CASES,action='append');p.add_argument('--workers',type=int,choices=(1,2,3),default=2);a=p.parse_args()
    if not __debug__:p.error('assertions must be enabled')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',a.tag):p.error('invalid tag')
    w=a.work.resolve(strict=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:results=list(pool.map(lambda c:run_case(w,c,a.tag),a.case or CASES))
    print('PASS',len(results),'boot diagnostics',flush=True)
if __name__=='__main__':main()
