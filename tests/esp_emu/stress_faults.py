#!/usr/bin/env python3
"""Optional SIM fault suite on a prepared esp-emu tree. No physical device.
Each case provisions a fresh board, private SD/flash and loopback endpoints.
No automatic mutation replay, journal clearing, or direct mounted-SD access.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import threading
import time

CASES = ('drop-upload', 'reset-upload', 'dirty-reset', 'clean-reset',
         'network-outage', 'drop-download', 'full-sd', 'leftover-recovery',
         'bus-reset-unsynced', 'bus-reset-synced', 'eject-chip-reset',
         'eject-bot-reset', 'eject-bus-reset')
USB_FAULTS=('bus-reset-unsynced','bus-reset-synced','eject-chip-reset','eject-bot-reset','eject-bus-reset')


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def log(*v):
    print(*v, flush=True)


def reject(fn, text, kinds):
    try:
        fn()
    except kinds as e:
        log('expected refusal', str(e))
        assert text in str(e), str(e)
    else:
        raise AssertionError('unsafe operation accepted')


class UsbPeer:
    def __init__(self, port):
        from usbredir_probe import Cosim
        self.c = Cosim(port)
        self.tag = 0
        st, conf, _ = self.c.ctrl(0x80, 8, n=1)
        assert st == 0 and conf == b'\x00', (st, conf)
        assert self.c.ctrl(0, 5, 1)[0] == 0
        st, d, _ = self.c.ctrl(0x80, 6, 0x100, n=18)
        assert st == 0 and d[8:12] == bytes.fromhex('3a300a40')
        assert self.c.ctrl(0, 9, 1)[0] == 0
        self.c.ctrl(0x21, 0x0a, index=0)
        self.stop = threading.Event()
        self.neutral_violation = None
        self.poll_error = None
        self.poll_completions = 0
        self.poller = threading.Thread(target=self.poll, daemon=True)
        self.poller.start()
        log('USB configured', d.hex())

    def poll(self):
        try:
            while not self.stop.is_set():
                st, b, _ = self.c.xfer(0x81, length=8, timeout_us=500000)
                if st not in (0, 5):
                    self.poll_error = f'USB interrupt status {st}'
                    log('HID polling error', self.poll_error)
                    break
                self.poll_completions += 1
                if st == 0:
                    if b != bytes(8):
                        self.neutral_violation = b.hex()
                        log('non-neutral HID violation', self.neutral_violation)
                        break
        except Exception as e:
            self.poll_error = repr(e)
            log('HID polling error', self.poll_error)

    def send_cbw(self, cdb, length=0, write=b''):
        self.tag += 1
        cbw = struct.pack('<IIIBBB', 0x43425355, self.tag,
                          len(write) if write else length, 0 if write else 0x80,
                          0, len(cdb)) + cdb.ljust(16, b'\0')
        assert self.c.xfer(3, data=cbw)[0] == 0
        return self.tag

    def scsi(self, cdb, length=0, write=b'', allow_failure=False):
        self.send_cbw(cdb,length,write)
        if write:
            assert self.c.xfer(3, data=write)[0] == 0
        b = b''
        if length:
            st, b, _ = self.c.xfer(0x83, length=length)
            if st == 4:
                assert self.c.ctrl(2, 1, 0, 0x83)[0] == 0
            else:
                assert st == 0, st
        return self.read_csw(allow_failure), b

    def read_csw(self, allow_failure=False):
        st, csw, _ = self.c.xfer(0x83, length=13)
        if st == 4:
            assert self.c.ctrl(2, 1, 0, 0x83)[0] == 0
            st, csw, _ = self.c.xfer(0x83, length=13)
        assert st == 0 and len(csw) == 13
        sig, tag, residue, code = struct.unpack('<IIIB', csw)
        log('CSW observed',csw.hex(),'expected tag',self.tag)
        assert sig == 0x53425355 and tag == self.tag, (sig,tag,self.tag)
        if not allow_failure:
            assert code == 0 and residue == 0, csw.hex()
        return code

    def ready_medium(self):
        for _ in range(5):
            if self.scsi(bytes(6), allow_failure=True)[0] == 0:
                break
            log('sense', self.scsi(bytes([3, 0, 0, 0, 18, 0]), 18)[1].hex())
        else:
            raise RuntimeError('medium not ready')
        assert self.scsi(bytes([0x25])+bytes(9), 8)[1] == struct.pack('>II', 8191, 512)

    def no_medium(self):
        assert self.scsi(bytes(6), allow_failure=True)[0] == 1
        sense = self.scsi(bytes([3, 0, 0, 0, 18, 0]), 18)[1]
        assert sense[2] & 15 == 2 and sense[12] == 0x3a, sense.hex()

    def stop_polling(self):
        # Drain and check the last report while the USB claim is still alive.
        # Deliberate resets must call this BEFORE disconnecting the device.
        self.stop.set()
        self.poller.join(timeout=15)
        assert not self.poller.is_alive(), 'HID worker did not drain'
        assert self.neutral_violation is None, self.neutral_violation
        assert self.poll_error is None, self.poll_error
        assert self.poll_completions > 0, 'no successful HID poll'

    def close(self):
        try:
            self.stop_polling()
        finally:
            self.c.close()
            self.poller.join(timeout=2)


def peer(r, case, hp, up, cp, reset_mode):
    from lab_kvm import control, storage, session
    kinds = (control.ControlError, session.SessionError)
    args = (f'https://127.0.0.1:{hp}', r/'synthetic/device.pem', r/'synthetic/token.txt')
    state = r/'session'
    usb = UsbPeer(up)
    observations = {}
    diag_required=os.environ.get('LABKVM_REQUIRE_DIAGNOSTICS')=='1'
    if diag_required:
        import check_diagnostics as diag
        os.environ['LABKVM_TRACE_FILE']=str(r/'host-trace.jsonl')
    reset_number=0
    def current():
        return control.request(*args, '/v1/status', timeout=10)
    def poll(predicate, label):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                v = current()
                if predicate(v):
                    return v
            except control.ControlError:
                pass
            time.sleep(.25)
        raise TimeoutError(label)
    def ctl(cmd):
        nonlocal reset_number
        if diag_required and cmd in ('reset','en low') and case!='reset-upload':
            # No HTTPS query during the deliberately interrupted active upload.
            reset_number+=1
            diag.capture(args,r,f'device-before-reset-{reset_number}')
        if cmd in ('reset', 'en low') and usb is not None:
            usb.stop_polling()  # intentional fault; no HID transfer in flight
        with socket.create_connection(('127.0.0.1', cp), timeout=10) as c:
            c.sendall((cmd+'\n').encode()); c.shutdown(socket.SHUT_WR)
            answer = c.makefile('rb').readline().decode().strip()
        assert answer == 'ok', (cmd, answer)
        log('sim control', cmd, answer)
    def checked_state(phase):
        s = session.show(state)
        assert s['phase'] == phase and s['next_step'] == 1 and not s['receipts'], s
        return s
    def submit():
        return session.submit(state, *args, r/'probe.efi', r/'eject.efi', r/'runner.efi',
                              timeout=30, artifact_names=['RESULT.TXT'])
    def collect():
        return session.collect(state, *args, timeout=30, wait=0)
    def write_payload(usb,session_dir,sub,expected_name,*,sync=True):
        usb.ready_medium()
        original=(session_dir/sub['input']).read_bytes(); expected=r/expected_name;expected.write_bytes(original)
        (r/'report.txt').write_text('LABKVM-PROBE/1\nnonce='+sub['nonce']+'\nstatus=ok\n')
        (r/'result.txt').write_text('SYNTHETIC fault fixture\n')
        for name in ('report','result'):
            subprocess.run(['mcopy','-i',expected,r/(name+'.txt'),'::'+name.upper()+'.TXT'],check=True)
        mod=expected.read_bytes(); changes=[i for i in range(8192) if original[i*512:(i+1)*512]!=mod[i*512:(i+1)*512]]
        def rd(i):
            return usb.scsi(struct.pack('>BBIBHB',0x28,0,i,0,1,0),512)[1]
        for i in changes:
            assert rd(i)==original[i*512:(i+1)*512]
            usb.scsi(struct.pack('>BBIBHB',0x2a,0,i,0,1,0),write=mod[i*512:(i+1)*512])
            assert rd(i)==mod[i*512:(i+1)*512]
        if sync:usb.scsi(bytes([0x35])+bytes(9))
        log('actual WRITE10; sync',sync,changes)
        return mod
    try:
        init = poll(lambda v: v['ready'] and v['connected'] and v['storage']=='idle' and not v['armed'], 'initial idle')
        boot = init['boot_id']; log('initial status', init)
        if diag_required:
            meta,events=diag.capture(args,r,'device-initial',boot)
            diag.ordered(events,['boot','journal.open','storage.idle'])
        usb.no_medium()
        session.initialize(state, *args, init['serial'], 1, timeout=30, approved=True, boot_id=boot)
        if case in ('drop-upload','reset-upload','full-sd','leftover-recovery'):
            if case != 'full-sd':
                real_upload=storage.upload
                def interrupted(url, ca, token_file, boot_id, generation, path, timeout):
                    data = path.read_bytes(); c, token = control.connection(url, ca, token_file, timeout, 300)
                    try:
                        c.putrequest('POST','/v1/storage/upload')
                        headers = {**storage.identity(boot_id,generation), 'X-LabKVM-SHA256':hashlib.sha256(data).hexdigest(),
                                   'Authorization':'Bearer '+token,'Content-Length':str(len(data)),
                                   'Content-Type':'application/octet-stream','Connection':'close'}
                        for k, v in headers.items():
                            c.putheader(k,v)
                        c.endheaders(); c.send(data[:524288]); log('sent only 512 KiB body'); time.sleep(3)
                        if case == 'reset-upload':
                            ctl('reset')
                    finally:
                        c.close()
                    raise control.ControlError('injected partial upload transport cut; no replay')
                storage.upload = interrupted
                reject(submit, 'injected partial', kinds)
                storage.upload=real_upload
            else:
                reject(submit, 'Upload', kinds)
            checked_state('inflight')
            if case == 'reset-upload':
                usb.close(); usb = None
                v = poll(lambda v: v['boot_id'] != boot, 'reset boot')
                assert v['storage']=='idle' and v['media_generation']==0 and not v['armed'], v
            else:
                v = poll(lambda v: v['storage']=='failed', 'failed staging')
                assert v['boot_id']==boot and v['storage_generation']==1 and v['media_generation']==0 and not v['armed'], v
            reject(submit, 'Session not ready', kinds)
            reject(collect, 'No confirmed export request', kinds)
            assert not (state/'output-01.img').exists()
            if case=='full-sd':
                reject(lambda:session.initialize(r/'blocked-session',*args,v['serial'],1,timeout=10,approved=True,boot_id=v['boot_id'],first_generation=2),'Require disarmed controller with idle or returned storage',kinds)
                observations['operator_cleanup_required']=True
            if case=='leftover-recovery':
                def idle_reboot(previous_boot):
                    nonlocal usb
                    # Controlled synthetic reset only after observed failed staging,
                    # no writable export and no journal generation in use.
                    ctl('reset');usb.close();usb=None
                    v=poll(lambda x:x['boot_id']!=previous_boot,'new boot after failed upload')
                    assert v['storage']=='idle' and v['media_generation']==v['storage_generation']==0 and not v['armed'],v
                    usb=UsbPeer(up);usb.no_medium()
                    return poll(lambda x:x['ready'] and x['connected'],'USB re-enumerated')
                v=idle_reboot(boot)
                collision=r/'collision-session'
                collision_state=session.initialize(collision,*args,v['serial'],1,timeout=30,approved=True,boot_id=v['boot_id'])
                assert collision_state['next_generation']==1
                reject(lambda:session.submit(collision,*args,r/'probe.efi',r/'eject.efi',r/'runner.efi',timeout=30),'Upload',kinds)
                assert session.show(collision)['phase']=='inflight'
                v=poll(lambda x:x['storage']=='failed','generation 1 collision rejected')
                assert v['storage_generation']==1 and v['media_generation']==0
                usb.no_medium();log('default generation collision safely refused',v)
                v=idle_reboot(v['boot_id'])
                recovery=r/'recovery-session'
                recovery_state=session.initialize(recovery,*args,v['serial'],1,timeout=30,approved=True,boot_id=v['boot_id'],first_generation=2)
                assert recovery_state['next_generation']==2
                sub=session.submit(recovery,*args,r/'probe.efi',r/'eject.efi',r/'runner.efi',timeout=30,artifact_names=['RESULT.TXT'])
                assert sub['generation']==2
                v=poll(lambda x:x['storage']=='exported','new generation export')
                assert v['media_generation']==2 and v['boot_id']==recovery_state['boot_id']
                mod=write_payload(usb,recovery,sub,'expected-2.img')
                usb.scsi(bytes([0x1b,0,0,0,2,0]))
                receipt=session.collect(recovery,*args,timeout=30,wait=30)
                assert receipt['phase']=='complete' and receipt['generation']==2 and (recovery/'output-01.img').read_bytes()==mod
                v=current();assert v['storage']=='returned' and v['media_generation']==2 and not v['armed']
                observations['recovery_receipt']=receipt
                log('explicit unused generation 2 completed',receipt)
                checked_state('inflight');assert session.show(collision)['phase']=='inflight'
        else:
            sub = submit(); log('submitted', sub)
            v = poll(lambda v: v['storage']=='exported', 'export')
            assert v['boot_id']==boot and v['media_generation']==1 and not v['armed'], v
            if case=='network-outage':
                (r/'proxy-mode').write_text('reject')
                reject(collect, 'HTTPS request failed', kinds); checked_state('submitted')
                (r/'proxy-mode').write_text('pass')
                v=current(); assert v['boot_id']==boot and v['storage']=='exported' and v['media_generation']==1
                assert collect()['phase']=='submitted'; log('same boot read-only collect resumed',v)
            mod=write_payload(usb,state,sub,'expected.img',sync=case!='bus-reset-unsynced')
            if case in USB_FAULTS:
                if case.startswith('eject-'):
                    tag=usb.send_cbw(bytes([0x1b,0,0,0,2,0]))
                    # Later SETUP is a control barrier, not direct proof that
                    # start_stop_cb has run. No bulk IN for CSW before fault.
                    assert usb.c.ctrl(0x80,8,n=1)[1]==b'\x01'
                    before=current();assert before['boot_id']==boot and before['storage']=='exported',before
                    observations['eject_cbw']=tag;observations['eject_csw_read_before_fault']=False
                    observations['eject_callback_precondition']='inferred-from-ordering'
                    log('eject CBW acknowledged; no CSW read',tag,before)
                    if diag_required:
                        meta,events=diag.capture(args,r,'device-before-eject-fault',boot)
                        diag.ordered(events,['journal.dirty','storage.exported','msc.eject_begin','msc.eject_prepared'],1)
                        assert not any(e['event'] in ('msc.eject_complete_cb','journal.clean') and e['generation']==1 for e in events)
                        observations['eject_callback_precondition']='observed-prepared-event-before-fault'
                if case=='eject-chip-reset':
                    ctl('reset');usb.close();usb=None
                    v=poll(lambda v:v['boot_id']!=boot,'new boot after unacknowledged eject')
                    assert v['storage']=='quarantined' and v['storage_boot_detail']=='journal-dirty',v
                    usb=UsbPeer(up)
                elif case=='eject-bot-reset':
                    assert usb.c.ctrl(0x21,0xff,index=2)[0]==0
                    observations['after_bot_reset']=current();log('after BOT reset',observations['after_bot_reset'])
                    assert observations['after_bot_reset']['storage']!='returned',observations
                    for ep in (0x03,0x83):assert usb.c.ctrl(2,1,0,ep)[0]==0
                    # TUR must not expose the medium. A subsequent completion
                    # is also the firmware abort_eject sequencing boundary.
                    st,raw,_=usb.c.xfer(0x83,length=13,timeout_us=500000)
                    log('read pending CSW after class reset',st,raw.hex(),current())
                    # The pinned stack exposes this completed eject CSW. Require
                    # its actual tag and success, not merely a nonempty packet.
                    assert st==0 and len(raw)==13, (st,raw.hex())
                    assert struct.unpack('<IIIB',raw)==(0x53425355,tag,0,0),raw.hex()
                    observations['post_reset_eject_csw']=raw.hex()
                    observations['eject_callback_precondition']='confirmed-by-matching-success-csw-after-bot-reset' if not diag_required else 'observed-prepared-event-and-matching-success-csw'
                    time.sleep(1)
                    after_csw=current();log('status after old CSW',after_csw)
                    assert after_csw['storage']!='returned','BOT reset led to returned after stale CSW'
                    usb.no_medium()
                else:
                    usb.close();usb=None;usb=UsbPeer(up)
                v=poll(lambda v:v['storage']=='quarantined','quarantine after USB fault')
                assert (v['boot_id']!=boot)==(case=='eject-chip-reset') and v['media_generation']==1 and not v['armed'],v
                usb.no_medium()
                reject(lambda:control.request(*args,'/v1/arm',{'boot_id':v['boot_id'],'serial':v['serial'],'lease_ms':1000},timeout=10),'HTTP 409',kinds)
                reject(collect,'Controller boot changed' if case=='eject-chip-reset' else 'Unexpected',kinds)
                checked_state('submitted');assert not (state/'output-01.img').exists()
            elif case=='dirty-reset':
                assert current()['storage']=='exported'; checked_state('submitted')
            else:
                usb.scsi(bytes([0x1b,0,0,0,2,0]))
                poll(lambda v: v['storage']=='returned', 'returned')
                if case=='drop-download':
                    (r/'proxy-mode').write_text('cut-download')
                    reject(collect, 'Download failed', kinds); checked_state('collecting')
                    assert not (state/'output-01.img').exists() and not list(state.glob('.labkvm-download-*'))
                    (r/'proxy-mode').write_text('pass')
                    v=poll(lambda v: v['storage']=='returned', 'returned after download cut')
                    assert v['boot_id']==boot and v['media_generation']==1 and not v['armed']
                    reject(collect, 'No confirmed export request', kinds); reject(submit, 'Session not ready', kinds)
                    # Explicit read-only diagnostic; never advances the session.
                    result=storage.download(*args,boot,1,r/'diagnostic-return.img',timeout=30,expected_bytes=4194304)
                    assert (r/'diagnostic-return.img').read_bytes()==mod; checked_state('collecting');log('diagnostic recovery',result)
                else:
                    receipt=session.collect(state,*args,timeout=30,wait=30)
                    assert receipt['phase']=='complete' and (state/'output-01.img').read_bytes()==mod
                    log('safe return verified', receipt)
            if case in USB_FAULTS:
                pass
            elif case in ('dirty-reset','clean-reset'):
                if reset_mode=='en':
                    ctl('en low');usb.close();usb=None
                    time.sleep(1);ctl('en high')
                else:
                    ctl('reset');usb.close();usb=None
                v=poll(lambda v: v['boot_id']!=boot, 'new boot')
                assert v['media_generation']==1 and not v['armed'],v
                if case=='dirty-reset':
                    assert v['storage']=='quarantined' and v['storage_boot_detail']=='journal-dirty' and not v['ready'],v
                    reject(collect,'Controller boot changed',kinds);checked_state('submitted')
                    reject(lambda:control.request(*args,'/v1/arm',{'boot_id':v['boot_id'],'serial':v['serial'],'lease_ms':1000},timeout=10),'HTTP 409',kinds)
                    reject(lambda:session.initialize(r/'new-session',*args,v['serial'],1,timeout=10,approved=True,boot_id=v['boot_id']),'USB target not connected and disarmed/idle',kinds)
                else:
                    assert v['storage']=='idle' and v['storage_boot_detail']=='ok',v
                    usb=UsbPeer(up)
                    v=poll(lambda v:v['ready'] and v['connected'] and v['storage']=='idle','clean USB re-enumeration')
                    usb.no_medium()
                    nxt=session.initialize(r/'new-session',*args,v['serial'],1,timeout=10,approved=True,boot_id=v['boot_id']);assert nxt['next_generation']==2
                    reject(submit,'Session not ready',kinds);log('new session generation 2',nxt)
            else:
                v=current();assert v['boot_id']==boot and v['storage']=='returned' and not v['armed']
        if case not in ('network-outage','drop-download'):
            reject(lambda:control.request(*args,'/v1/storage/export',{'boot_id':v['boot_id'],'generation':1},timeout=10),'HTTP 409',kinds)
            reject(lambda:storage.download(*args,v['boot_id'],1,r/'forbidden.img',timeout=10),'HTTP 409',kinds)
            assert not (r/'forbidden.img').exists()
        if diag_required:
            meta,events=diag.capture(args,r,'device-final',v['boot_id'])
            names=[e['event'] for e in events]
            assert meta['status']['storage']==v['storage'],(meta,v)
            if case in ('drop-upload','full-sd'):
                diag.ordered(events,['storage.uploading','storage.failed'],1)
                assert ('upload.incomplete' if case=='drop-upload' else 'stage.error') in names
            elif case=='reset-upload':
                assert meta['boot_id']!=boot and 'storage.idle' in names and 'storage.uploading' not in names
            elif case=='leftover-recovery':
                diag.nominal(events,2,4<<20)
            elif case in ('dirty-reset','eject-chip-reset'):
                assert meta['boot_id']!=boot
                assert any(e['event']=='journal.open' and e['generation']==1 and e['value']==1 for e in events)
                diag.ordered(events,['journal.open','storage.quarantined'],1)
            elif case=='clean-reset':
                assert meta['boot_id']!=boot
                assert any(e['event']=='journal.open' and e['generation']==1 and e['value']==0 for e in events)
                diag.ordered(events,['journal.open','storage.idle'],1)
            elif case in USB_FAULTS:
                diag.ordered(events,['journal.dirty','storage.exported','storage.quarantined'],1)
                assert 'journal.clean' not in names
            else:
                diag.nominal(events,1,4<<20)
            observations['diagnostics_verified']=True
            diag.trace_check(r)
        if usb is not None:
            usb.close();usb=None
        log('final status',v)
        (r/'verified.json').write_text(json.dumps({'case':case,'pass':True,'old_boot':boot,'status':v,'session':session.show(state),'observations':observations},indent=2)+'\n')
    finally:
        if usb is not None:
            usb.close()


def run_case(w, case, tag, reset_mode):
    r=w/'results'/(tag+'-'+case)
    env=dict(os.environ,PYTHONPATH=f'{w}/src/host:{w}/upstream/tools:{w}/wheels',
             PATH=f'{w}/tools/usr/bin:{w}/tools/usr/sbin:'+os.environ['PATH'],ESP_EMU_DISABLE_AUTOUPDATES='1')
    subprocess.run([sys.executable,w/'setup.py',r],check=True,env=env)
    if case=='full-sd':
        listing=subprocess.check_output(['mdir','-i',r/'sd.img','::/'],env=env,text=True)
        free=int(re.search(r'([\d ]+) bytes free',listing)[1].replace(' ',''));filler=r/'filler.bin'
        with filler.open('xb') as f:f.truncate(free-6*1024*1024)
        subprocess.run(['mcopy','-i',r/'sd.img',filler,'::FILL.BIN'],env=env,check=True)
        listing=subprocess.check_output(['mdir','-i',r/'sd.img','::/'],env=env,text=True);log(listing)
        assert int(re.search(r'([\d ]+) bytes free',listing)[1].replace(' ',''))==6*1024*1024
    ports=[]
    for _ in range(4):
        s=socket.socket();s.bind(('127.0.0.1',0));ports.append(s)
    hp,up,cp,proxy_port=[s.getsockname()[1] for s in ports]
    for s in ports:s.close()
    proxy=None
    if case in ('network-outage','drop-download'):
        from net_proxy import Proxy
        proxy=Proxy(proxy_port,hp,r)
    cmd=[w/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin','--sd',f'{r}/sd.img,cs=13',
         '--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk',
         '--cosim-tcp',f'127.0.0.1:{up}','--control-tcp',f'127.0.0.1:{cp}','--usb-host','builtin','--timeout','420s' if case=='leftover-recovery' else '240s']
    try:
        with (r/'emu.log').open('w') as el:
            emu=subprocess.Popen(cmd,stdout=el,stderr=subprocess.STDOUT,env=env,cwd=r)
            try:
                time.sleep(2)
                with (r/'host.log').open('w') as hl:
                    subprocess.run([sys.executable,'-u',Path(__file__).resolve(),'--peer',str(r),case,str(proxy_port if proxy else hp),str(up),str(cp),reset_mode],env=env,stdout=hl,stderr=subprocess.STDOUT,check=True,timeout=400 if case=='leftover-recovery' else 220)
            finally:
                emu.terminate()
                try:emu.wait(timeout=5)
                except subprocess.TimeoutExpired:emu.kill();emu.wait()
    finally:
        if proxy:proxy.close()
    # Only after all simulator processes exit, inspect copies without mounting.
    result=json.loads((r/'verified.json').read_text());copies={}
    for prefix in ('I','O'):
        name=prefix+'0000001.IMG';out=r/name
        proc=subprocess.run(['mcopy','-i',r/'sd.img','::LABKVM/'+name,out],env=env,capture_output=True)
        if proc.returncode:
            assert case=='reset-upload',proc.stderr.decode();copies[prefix]={'absent':True};continue
        reference=r/'session/input-01.img' if prefix=='I' or not (r/'expected.img').exists() else r/'expected.img'
        content=out.read_bytes();expected=reference.read_bytes()
        if case in ('drop-upload','reset-upload','full-sd','leftover-recovery'):
            assert len(content)<len(expected) and content==expected[:len(content)]
            if case in ('drop-upload','leftover-recovery'):assert len(content)==524288
        elif case=='bus-reset-unsynced' and prefix=='O':
            assert len(content)==len(expected) # durability of unsynced writes not assumed
        else:assert content==expected
        copies[prefix]={'bytes':len(content),'sha256':digest(out)}
    if case=='full-sd':
        subprocess.run(['mcopy','-i',r/'sd.img','::FILL.BIN',r/'filler-after.bin'],env=env,check=True)
        assert digest(filler)==digest(r/'filler-after.bin');result['filler_sha256']=digest(filler)
    if case=='leftover-recovery':
        for prefix,key in [('I','input'),('O','output')]:
            name=prefix+'0000002.IMG';out=r/name
            subprocess.run(['mcopy','-i',r/'sd.img','::LABKVM/'+name,out],env=env,check=True)
            ref=r/'recovery-session'/result['observations']['recovery_receipt'][key]
            assert digest(out)==digest(ref)==result['observations']['recovery_receipt'][key+'_sha256']
            copies[prefix+'2']={'bytes':out.stat().st_size,'sha256':digest(out)}
    result['sd_copies']=copies
    result['rom_boots']=(r/'emu.log').read_text(errors='replace').count('ESP-ROM:esp32s3')
    assert result['rom_boots']==(3 if case=='leftover-recovery' else 2 if case in ('reset-upload','dirty-reset','clean-reset','eject-chip-reset') else 1)
    result['reset_mode']=reset_mode
    if reset_mode=='en':
        assert (r/'emu.log').read_text(errors='replace').count('rst:0x1 (POWERON)')==2
        result['second_reset_reason']='POWERON'
    (r/'offline-verified.json').write_text(json.dumps(result,indent=2)+'\n');log('OFFLINE PASS',case,copies)


def main():
    if not __debug__:
        raise SystemExit('assertions must be enabled')
    if len(sys.argv)>1 and sys.argv[1]=='--peer':
        peer(Path(sys.argv[2]),sys.argv[3],*[int(x) for x in sys.argv[4:7]],sys.argv[7]);return
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--tag',required=True);p.add_argument('--case',choices=CASES,action='append');p.add_argument('--en-cycle',action='store_true');a=p.parse_args()
    if a.en_cycle and (not a.case or any(c not in ('dirty-reset','clean-reset') for c in a.case)):p.error('--en-cycle requires explicit dirty-reset or clean-reset cases')
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',a.tag):p.error('invalid tag')
    w=a.work.resolve(strict=True)
    # Imports for the parent are the exact archived adapter and loopback proxy.
    sys.path.insert(0,str(w))
    for case in a.case or CASES:
        run_case(w,case,a.tag,'en' if a.en_cycle else 'reset')


if __name__=='__main__':main()
