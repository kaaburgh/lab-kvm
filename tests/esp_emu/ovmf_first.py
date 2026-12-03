#!/usr/bin/env python3
"""OVMF runtime experiment: actual esp-emu + USBredir + stock host.
Requires QEMU, OVMF, clang/lld-link and a tree from prepare_ci.py.
GNU-EFI needed only for the optional ABI source-rebuild mode.
No physical device, no QMP medium injection, no direct mutation of LabKVM media.
The separate read-only boot disk contains only a simulator bootstrap.
"""
import argparse, hashlib, json, os, re, shutil, socket, subprocess, sys, time
from pathlib import Path

HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True,help='existing tree produced by prepare_ci.py --prepare-only')
    p.add_argument('--ovmf-code',type=Path,default=Path('/usr/share/OVMF/OVMF_CODE_4M.fd'))
    p.add_argument('--ovmf-vars',type=Path,default=Path('/usr/share/OVMF/OVMF_VARS_4M.fd'))
    p.add_argument('--qemu',default='qemu-system-x86_64')
    p.add_argument('--two',action='store_true')
    p.add_argument('--efi-artifact',type=Path,help='published UEFI artifact directory; otherwise explicit source rebuild')
    p.add_argument('--icount',help='optional QEMU virtual clock configuration')
    a=p.parse_args();work=a.work.resolve(strict=True);r=work/('results/ovmf-two' if a.two else 'results/ovmf-first')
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
      'emu':[work/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin','--sd',f'{r}/sd.img,cs=13','--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}','--usb-host','builtin','--timeout','900s'],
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
        args=(f'https://127.0.0.1:{hp}',r/'synthetic/device.pem',r/'synthetic/token.txt')
        state=r/'session';session.initialize(state,*args,s['serial'],2 if a.two else 1,timeout=30,approved=True,boot_id=s['boot_id'])
        sub=session.submit(state,*args,r/'probe-real.efi',r/'eject.efi',r/'session.efi',size_mib=4,timeout=30,artifact_names=['RESULT.TXT'])
        print('submitted',sub,flush=True)
        # No writes to the USB image outside the real firmware. The independent
        # OVMF boot shim waits for the selected MSC volume and invokes RUN.EFI.
        receipt=session.collect(state,*args,timeout=30,wait=180)
        print('receipt',receipt,flush=True)
        assert receipt['phase']==('ready' if a.two else 'complete') and receipt['generation']==1
        data=(state/'artifacts-01/RESULT.TXT').read_text('ascii')
        assert 'nonce='+receipt['nonce']+'\n' in data and 'payload=native\n' in data and 'last_block=0000000000001fff\n' in data,data
        alive();print('ACTUAL OVMF REPORT PASS',round(time.monotonic()-started,3),data,flush=True)
        if a.two:
            # Compile the second payload only after verifying the first receipt.
            previous_sha=hashlib.sha256(data.encode('ascii')).hexdigest()
            last=int(re.search(r'^last_block=([0-9a-f]{16})$',data,re.M)[1],16)
            next_mib=2*(last+1)*512//(1024*1024)
            assert next_mib==8
            source=(uefi/'probe_native.c').read_text().replace('char data[256]','char data[512]')
            source=source.replace('    (void)context;','    (void)context;\n    if(info->last_block!=UINT64_C(%d)) return LK_SECURITY_VIOLATION;' % (2*(last+1)-1))
            source=source.replace('    return labkvm_result_write', '    text(&end,"previous_sha256='+previous_sha+'\\n");\n    return labkvm_result_write')
            (r/'feedback.c').write_text(source)
            subprocess.run([sys.executable,uefi/'build_native.py','--source',r/'feedback.c','--output',r/'feedback.efi'],check=True,timeout=120)
            assert (r/'feedback.efi').read_bytes()!=(r/'probe-real.efi').read_bytes()
            sub2=session.submit(state,*args,r/'feedback.efi',r/'eject.efi',size_mib=next_mib,timeout=30,artifact_names=['RESULT.TXT'])
            print('submitted second',sub2,flush=True);assert not sub2['operator_start_required']
            receipt2=session.collect(state,*args,timeout=30,wait=240)
            print('receipt second',receipt2,flush=True)
            assert receipt2['phase']=='complete' and receipt2['generation']==2 and receipt2['nonce']!=receipt['nonce']
            second=(state/'artifacts-02/RESULT.TXT').read_text('ascii')
            assert 'nonce='+receipt2['nonce']+'\n' in second and 'last_block=0000000000003fff\n' in second and 'previous_sha256='+previous_sha+'\n' in second,second
            alive();print('ACTUAL OVMF TWO GENERATION PASS',round(time.monotonic()-started,3),second,flush=True)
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

if __name__=='__main__':main()
