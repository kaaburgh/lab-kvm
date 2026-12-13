#!/usr/bin/env python3
"""OVMF runtime experiment: actual esp-emu + USBredir + stock host.
Requires QEMU, OVMF, clang/lld-link and a tree from prepare_ci.py.
GNU-EFI needed only for the optional ABI source-rebuild mode.
No physical device, no QMP medium injection, no direct mutation of LabKVM media.
The separate read-only boot disk contains only a simulator bootstrap.
"""
import argparse, hashlib, json, os, re, shutil, signal, socket, subprocess, sys, time
from pathlib import Path
from verify_device_events import verify_generation

HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True,help='existing tree produced by prepare_ci.py --prepare-only')
    p.add_argument('--ovmf-code',type=Path,default=Path('/usr/share/OVMF/OVMF_CODE_4M.fd'))
    p.add_argument('--ovmf-vars',type=Path,default=Path('/usr/share/OVMF/OVMF_VARS_4M.fd'))
    p.add_argument('--qemu',default='qemu-system-x86_64')
    p.add_argument('--two',action='store_true')
    p.add_argument('--require-device-events',action='store_true',help='require current-candidate event evidence; historical exact artifacts may lack the API')
    p.add_argument('--efi-artifact',type=Path,help='published UEFI artifact directory; otherwise explicit source rebuild')
    p.add_argument('--icount',help='optional QEMU virtual clock configuration')
    p.add_argument('--count',type=int,choices=range(1,21),help='fixed 4 MiB endurance count')
    p.add_argument('--emu-timeout',type=int,default=900)
    p.add_argument('--wall-budget',type=int,default=780)
    p.add_argument('--min-step-budget',type=int,default=120)
    p.add_argument('--stop-file',type=Path)
    a=p.parse_args();work=a.work.resolve(strict=True);r=work/('results/long20' if a.count is not None else 'results/ovmf-two' if a.two else 'results/ovmf-first')
    if not __debug__:p.error('assertions must be enabled')
    if a.count is not None and (a.two or not a.efi_artifact):p.error('endurance requires published EFI artifact, not --two')
    if not 0<a.min_step_budget<a.wall_budget<a.emu_timeout:p.error('require 0 < min-step-budget < wall-budget < emu-timeout')
    if a.stop_file and a.stop_file.exists():p.error('stop-file must initially be absent')
    count=a.count or (2 if a.two else 1)
    if r.exists():p.error('fresh result directory required; never replay a failed session')
    code=a.ovmf_code.resolve(strict=True);vars_=a.ovmf_vars.resolve(strict=True)
    env=dict(os.environ,PYTHONPATH=f'{work}/src/host:{work}/upstream/tools:{work}/wheels',PATH=f'{work}/tools/usr/bin:{work}/tools/usr/sbin:'+os.environ['PATH'])
    os.environ.update(PATH=env["PATH"]);started=time.monotonic()
    sys.path.insert(0,str(work/'src/host'))
    from lab_kvm import control,session
    subprocess.run([sys.executable,work/'setup.py',r],env=env,check=True)
    uefi=work/'src/uefi'
    if a.efi_artifact:
        for name,dest in [('probe-native.efi','probe-real.efi'),('eject.efi','eject.efi'),('session.efi','session.efi')]:
            src=a.efi_artifact/name
            if not src.is_file() or src.is_symlink():raise RuntimeError('missing or unsafe EFI artifact: '+name)
            shutil.copyfile(src,r/dest)
        print('published EFI artifact SHA256', {name:hashlib.sha256((r/name).read_bytes()).hexdigest() for name in ('probe-real.efi','eject.efi','session.efi')},flush=True)
    else:
        subprocess.run(['make','-C',uefi,'runner','eject'],check=True,timeout=120)
        subprocess.run([sys.executable,uefi/'build_native.py','--source',uefi/'probe_native.c','--output',r/'probe-real.efi'],check=True,timeout=120)
        for name in ('eject.efi','session.efi'):shutil.copyfile(uefi/'build'/name,r/name)
        print('ABI source rebuild (not release artifact evidence)',flush=True)
    managed=work/'labkvm-esp-emu/labkvm/managed-artifact'
    flash=(r/'flash.bin').read_bytes()
    for off,name in json.loads((managed/'flasher_args.json').read_text())['flash_files'].items():
        blob=(managed/name).read_bytes();addr=int(off,16)
        assert flash[addr:addr+len(blob)]==blob
        print('exact CI flash component',name,hashlib.sha256(blob).hexdigest(),flush=True)
    flags=['--target=x86_64-pc-windows-msvc','-std=c11','-Os','-ffreestanding','-fno-builtin','-fno-stack-protector','-fshort-wchar','-mno-red-zone','-fno-asynchronous-unwind-tables','-Wall','-Wextra','-Werror']
    subprocess.run(['clang',*flags,'-I',uefi,'-c',HERE/'ovmf_bootstrap.c','-o',r/'bootstrap.obj'],check=True,timeout=60)
    subprocess.run(['lld-link','/subsystem:efi_application','/entry:efi_main','/nodefaultlib','/machine:x64','/dynamicbase','/fixed:no',f'/out:{r}/BOOTX64.EFI',r/'bootstrap.obj'],check=True,timeout=60)
    sys.path.insert(0,str(uefi));from build_native import pe_check
    pe_check(r/'BOOTX64.EFI');pe_check(r/'probe-real.efi');pe_check(r/'eject.efi');pe_check(r/'session.efi')
    boot=r/'boot.img'
    with boot.open('xb') as f:f.truncate(32<<20)
    for cmd in (['mkfs.fat','-F','16',boot],['mmd','-i',boot,'::EFI','::EFI/BOOT'],['mcopy','-i',boot,r/'BOOTX64.EFI','::EFI/BOOT/BOOTX64.EFI']):
        subprocess.run(cmd,env=env,check=True)
    shutil.copyfile(vars_,r/'vars.fd')
    sockets=[]
    for _ in range(3):
        s=socket.socket();s.bind(('127.0.0.1',0));sockets.append(s)
    hp,up,rp=[s.getsockname()[1] for s in sockets]
    for s in sockets:s.close()
    commands={
      'emu':[work/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin','--sd',f'{r}/sd.img,cs=13','--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}','--usb-host','builtin','--timeout',f'{a.emu_timeout}s'],
      'bridge':[sys.executable,'-u',work/'usbredir_probe.py',str(up),str(rp)],
      'qemu':[a.qemu,'-machine','q35,accel=tcg','-m','256','-nodefaults','-display','none','-vga','std','-serial',f'file:{r}/serial.log','-monitor','none','-no-reboot','-nic','none','-qmp','unix:qmp.sock,server=on,wait=off','-drive',f'if=pflash,unit=0,format=raw,readonly=on,file={code}','-drive','if=pflash,unit=1,format=raw,file=vars.fd','-drive','if=none,id=bootstrap,format=raw,readonly=on,file=boot.img','-device','virtio-blk-pci,drive=bootstrap,bootindex=1','-device','qemu-xhci,id=xhci','-chardev',f'socket,id=redir,host=127.0.0.1,port={rp}','-device','usb-redir,bus=xhci.0,chardev=redir,id=labkvm']}
    if a.icount:commands['qemu'] += ['-icount',a.icount]
    commands={k:[str(x) for x in v] for k,v in commands.items()}
    (r/'commands.json').write_text(json.dumps(commands,indent=2)+'\n')
    procs={};logs={};qmp=None
    def launch(name):
        logs[name]=(r/f'{name}.log').open('w');procs[name]=subprocess.Popen(commands[name],cwd=r,env=env,stdin=subprocess.DEVNULL,stdout=logs[name],stderr=subprocess.STDOUT)
    def alive():
        for name,proc in procs.items():
            if proc.poll() is not None:raise RuntimeError(f'{name} exited with {proc.returncode}; see {r}/{name}.log')
    def status():return control.request(f'https://127.0.0.1:{hp}',r/'synthetic/device.pem',r/'synthetic/token.txt','/v1/status',timeout=10)
    def qmp_cmd(msg):
        qmp.sendall(json.dumps(msg).encode()+b'\n')
    def interrupted(signum,frame):
        raise InterruptedError(f'interrupted by signal {signum}')
    signal.signal(signal.SIGTERM,interrupted)
    try:
        launch('emu');launch('bridge');time.sleep(2);alive();launch('qemu')
        # QEMU does the actual USB enumeration; never attach a second USB host.
        for _ in range(90):
            alive()
            try:
                s=status()
                if s['connected'] and s['ready'] and not s['armed'] and s['storage']=='idle':break
            except control.ControlError:pass
            time.sleep(1)
        else:raise TimeoutError('real QEMU/OVMF USB enumeration did not reach ready state')
        assert s['serial']=='240ac4000001',s
        print('OVMF USB ready',s,flush=True)
        have_device_events=s.get('event_log_version')==1
        if a.require_device_events:
            assert have_device_events, 'candidate missing device event API'
        args=(f'https://127.0.0.1:{hp}',r/'synthetic/device.pem',r/'synthetic/token.txt')
        state=r/'session';session.initialize(state,*args,s['serial'],count,timeout=30,approved=True,boot_id=s['boot_id'])
        previous=None;last=None;nonces=set()
        for g in range(1,count+1):
            remaining=a.wall_budget-(time.monotonic()-started)
            if remaining<a.min_step_budget or (a.stop_file and a.stop_file.exists()):
                saved=session.show(state)
                assert saved['phase']=='ready' and saved['next_step']==g
                (r/'boundary-stop.json').write_text(json.dumps({'completed':g-1,'remaining_wall_s':remaining,'phase':saved['phase']})+'\n')
                print('BOUNDARY STOP',g-1,'of',count,flush=True)
                return 2
            t=time.monotonic();probe=r/'probe-real.efi';size_mib=4
            if previous is not None:
                size_mib=2*(last+1)*512//(1024*1024) if a.two else 4
                assert size_mib==(8 if a.two else 4)
                src=(uefi/'probe_native.c').read_text().replace('char data[256]','char data[512]')
                src=src.replace('    (void)context;','    (void)context;\n    if(info->last_block!=UINT64_C(%d)) return LK_SECURITY_VIOLATION;' % (size_mib*2048-1))
                src=src.replace('    return labkvm_result_write', '    text(&end,"previous_sha256='+previous+'\\n");\n    text(&end,"step='+str(g)+'\\n");\n    return labkvm_result_write')
                name='feedback' if a.two else f'feedback-{g:02d}'
                f=r/(name+'.c');f.write_text(src);probe=r/(name+'.efi')
                subprocess.run([sys.executable,uefi/'build_native.py','--source',f,'--output',probe],check=True,timeout=120)
                assert probe.read_bytes()!=(r/'probe-real.efi').read_bytes()
            sub=session.submit(state,*args,probe,r/'eject.efi',r/'session.efi' if g==1 else None,size_mib=size_mib,timeout=30,artifact_names=['RESULT.TXT'])
            print('submitted',g,sub,flush=True);assert sub['operator_start_required']==(g==1)
            receipt=session.collect(state,*args,timeout=30,wait=240 if size_mib==8 else 180)
            if have_device_events:
                event_snapshot=verify_generation(state,g,require_stack=a.require_device_events)
                print('device memory watermarks',g,{k:event_snapshot.get(k) for k in ('free_heap','min_free_heap','stack_min_free')},flush=True)
            print('receipt',g,receipt,flush=True)
            assert receipt['phase']==('complete' if g==count else 'ready') and receipt['generation']==g and receipt['nonce'] not in nonces
            nonces.add(receipt['nonce'])
            data=(state/f'artifacts-{g:02d}/RESULT.TXT').read_text('ascii')
            last=int(re.search(r'^last_block=([0-9a-f]{16})$',data,re.M)[1],16)
            assert 'nonce='+receipt['nonce']+'\n' in data and 'payload=native\n' in data and last==size_mib*2048-1,data
            if previous is not None:assert 'previous_sha256='+previous+'\n' in data and 'step='+str(g)+'\n' in data,data
            previous=hashlib.sha256(data.encode('ascii')).hexdigest()
            alive();now=status();assert now['boot_id']==s['boot_id'] and not now['armed'] and now['storage']=='returned'
            print('GENERATION PASS',g,round(time.monotonic()-t,3),'elapsed',round(time.monotonic()-started,3),previous,flush=True)
            with (r/'progress.jsonl').open('a') as f:f.write(json.dumps({'generation':g,'seconds':round(time.monotonic()-t,3),'elapsed':round(time.monotonic()-started,3),'result_sha256':previous,'boot_id':now['boot_id']})+'\n')
        (r/'pass').touch()
    finally:
        # A QMP screen capture is diagnostic only; no QMP media operations.
        if 'qemu' in procs and procs['qemu'].poll() is None:
            try:
                qmp=socket.socket(socket.AF_UNIX);qmp.settimeout(2);qmp.connect(str(r/'qmp.sock'))
                qmp.recv(65536);qmp_cmd({'execute':'qmp_capabilities'});qmp.recv(65536)
                qmp_cmd({'execute':'screendump','arguments':{'filename':str(r/'screen.ppm')}});qmp.recv(65536)
            except OSError:pass
            finally:
                if qmp:qmp.close()
        for name in ('qemu','bridge','emu'):
            proc=procs.get(name)
            if proc and proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
        for f in logs.values():f.close()

if __name__=='__main__':sys.exit(main())
