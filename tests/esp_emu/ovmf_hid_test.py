#!/usr/bin/env python3
"""One real HID press/release into OVMF while storage is idle; SIM only."""
import argparse, json, os, re, shutil, socket, subprocess, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
TRANSPORT_WALL_S=30
OBSERVATION_WALL_S=120
PROGRESS=(500,1000,1500,2000)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--qemu',required=True)
    p.add_argument('--ovmf-code',type=Path,required=True)
    p.add_argument('--ovmf-vars',type=Path,required=True)
    p.add_argument('--tag',default='ovmf-hid')
    a=p.parse_args()
    if not re.fullmatch(r'ovmf-hid(?:-[a-z0-9]+)?',a.tag):p.error('invalid fresh test tag')
    work=a.work.resolve(strict=True); r=work/'results'/a.tag
    env=dict(os.environ,PYTHONPATH=f'{work}/src/host:{work}/upstream/tools:{work}/wheels',ESP_EMU_DISABLE_AUTOUPDATES='1')
    sys.path.insert(0,str(work/'src/host'));sys.path.insert(0,str(work/'src/uefi'))
    from lab_kvm import control
    from build_native import pe_check
    subprocess.run([sys.executable,work/'setup.py',r],check=True,env=env,stdout=subprocess.DEVNULL)
    uefi=work/'src/uefi'
    flags=['--target=x86_64-pc-windows-msvc','-std=c11','-Os','-ffreestanding','-fno-builtin','-fno-stack-protector','-fshort-wchar','-mno-red-zone','-fno-asynchronous-unwind-tables','-Wall','-Wextra','-Werror']
    subprocess.run(['clang',*flags,'-I',uefi,'-c',HERE/'ovmf_hid_probe.c','-o',r/'probe.obj'],check=True)
    subprocess.run(['lld-link','/subsystem:efi_application','/entry:efi_main','/nodefaultlib','/machine:x64','/dynamicbase','/fixed:no',f'/out:{r}/BOOTX64.EFI',r/'probe.obj'],check=True)
    pe_check(r/'BOOTX64.EFI')
    boot=r/'boot.img'
    with boot.open('xb') as f:f.truncate(32<<20)
    for cmd in (['mkfs.fat','-F','16',boot],['mmd','-i',boot,'::EFI','::EFI/BOOT'],['mcopy','-i',boot,r/'BOOTX64.EFI','::EFI/BOOT/BOOTX64.EFI']):subprocess.run(cmd,check=True)
    shutil.copyfile(a.ovmf_vars,r/'vars.fd')
    # Diagnostic-only addition: record real outgoing keyboard reports. No state changes.
    source=(work/'usbredir_probe.py').read_text();line="                self.r.send(INTERRUPT,0,struct.pack('<BBH',ep,st,len(b))+b)\n"
    assert source.count(line)==1
    bridge=r/'usbredir_hid_probe.py';bridge.write_text(source.replace(line,"                if ep==0x81 and st==0:print('HID report',b.hex(),flush=True)\n"+line))
    ports=[]
    for _ in range(3):s=socket.socket();s.bind(('127.0.0.1',0));ports.append(s)
    hp,up,rp=[s.getsockname()[1] for s in ports]
    for s in ports:s.close()
    commands={
      'emu':[work/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin','--sd',f'{r}/sd.img,cs=13','--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}','--usb-host','builtin','--timeout','240s'],
      'bridge':[sys.executable,'-u',bridge,str(up),str(rp)],
      'qemu':[a.qemu,'-machine','q35,accel=tcg','-m','256','-nodefaults','-display','none','-vga','std','-serial',f'file:{r}/serial.log','-monitor','none','-no-reboot','-nic','none','-drive',f'if=pflash,unit=0,format=raw,readonly=on,file={a.ovmf_code.resolve()}','-drive','if=pflash,unit=1,format=raw,file=vars.fd','-drive','if=none,id=bootstrap,format=raw,readonly=on,file=boot.img','-device','virtio-blk-pci,drive=bootstrap,bootindex=1','-device','qemu-xhci,id=xhci','-chardev',f'socket,id=redir,host=127.0.0.1,port={rp}','-device','usb-redir,bus=xhci.0,chardev=redir,id=labkvm','-icount','shift=0,sleep=on']}
    procs={}
    def launch(n):
        with (r/f'{n}.log').open('w') as f:procs[n]=subprocess.Popen(commands[n],env=env,cwd=r,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
    def alive():
        assert all(p.poll() is None for p in procs.values()),{k:p.poll() for k,p in procs.items()}
    def read(name):
        path=r/name;return path.read_text(errors='replace') if path.exists() else ''
    args=(f'https://127.0.0.1:{hp}',r/'synthetic/device.pem',r/'synthetic/token.txt')
    observation={'pass':False,'transport_wall_budget_s':TRANSPORT_WALL_S,
                 'observation_wall_budget_s':OBSERVATION_WALL_S,'first_seen_s':{}}
    start=None
    try:
        launch('emu');launch('bridge');time.sleep(2);launch('qemu')
        for _ in range(45):
            alive()
            try:
                s=control.request(*args,'/v1/status',timeout=5)
                if s['ready'] and not s['armed'] and s['storage']=='idle' and 'LabKVM HID probe ready' in read('serial.log'):break
            except control.ControlError:pass
            time.sleep(1)
        else:raise TimeoutError('HID ready')
        assert s['serial']=='240ac4000001'
        lease=control.request(*args,'/v1/arm',{'boot_id':s['boot_id'],'serial':s['serial'],'lease_ms':30000},timeout=10)
        control.request(*args,'/v1/key',{'boot_id':s['boot_id'],'lease_id':lease['lease_id'],'seq':1,'modifier':0,'usage':4,'hold_ms':100},timeout=10)
        # One mutation only. QEMU icount measures guest execution, not runner
        # wall time. Keep transport deadline; separately allow guest progress.
        start=time.monotonic()
        while True:
            alive()
            elapsed=time.monotonic()-start
            serial=read('serial.log');log=read('bridge.log')
            reports=re.findall(r'^HID report ([0-9a-f]{16})
        control.request(*args,'/v1/disarm',timeout=10)
        final=control.request(*args,'/v1/status',timeout=10)
        assert final['boot_id']==s['boot_id'] and not final['armed'] and final['storage']=='idle' and final['storage_generation']==0 and final['media_generation']==0
        serial=read('serial.log');log=read('bridge.log')
        assert serial.count('LabKVM HID received a')==1 and 'LabKVM HID unexpected key' not in serial
        reports=re.findall(r'^HID report ([0-9a-f]{16})$',log,re.M)
        assert [x for x in reports if x!='0'*16]==['0000040000000000'],reports
        assert '0'*16 in reports[reports.index('0000040000000000')+1:]
        result={'pass':True,'received':'a','neutral_after_press':True,'non_neutral_reports':1,'guest_observation_window_ms':2000,'storage':'idle','same_boot':True,'no_qmp':True}
        (r/'verified.json').write_text(json.dumps(result,indent=2)+'\n');print(result,flush=True)
        observation['pass']=True
    except Exception as exc:
        observation['error_type']=type(exc).__name__
        # Do not publish exception contents (may contain connection details).
        raise
    finally:
        seen=observation['first_seen_s']
        observation['elapsed_s']=round(time.monotonic()-start,6) if start is not None else None
        observation['complete_after_legacy_30s']=seen.get('complete',0)>30
        observation['process_exit_before_teardown']={name:proc.poll() for name,proc in procs.items()}
        (r/'observation.json').write_text(json.dumps(observation,indent=2)+'\n')
        print('HID observation evidence',json.dumps(observation),flush=True)
        for n in ('qemu','bridge','emu'):
            proc=procs.get(n)
            if proc and proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':main()
,log,re.M)
            nonneutral=[x for x in reports if x!='0'*16]
            assert nonneutral in ([],['0000040000000000']),nonneutral
            assert serial.count('LabKVM HID received a')<=1,serial
            for error in ('unexpected key','read error','stall error','guest loop exhausted'):
                if 'LabKVM HID '+error in serial:raise RuntimeError('guest '+error)
            progress=[int(n) for n in re.findall(r'LabKVM HID observed (\d+) ms',serial)]
            assert progress==list(PROGRESS[:len(progress)]),progress
            seen=observation['first_seen_s']
            def note(name,present):
                if present and name not in seen:
                    seen[name]=round(elapsed,6)
                    print('HID observation',name,seen[name],flush=True)
            note('key', 'LabKVM HID received a' in serial)
            note('press',bool(nonneutral))
            note('release',bool(nonneutral) and '0'*16 in reports[reports.index(nonneutral[0])+1:])
            for n in progress:note(f'guest_{n}ms',True)
            note('complete','LabKVM HID single key window complete' in serial)
            transport=all(x in seen for x in ('key','press','release'))
            if not transport and elapsed>=TRANSPORT_WALL_S:
                raise TimeoutError('HID key/press/release transport deadline')
            if transport and max(seen[x] for x in ('key','press','release'))>TRANSPORT_WALL_S:
                raise TimeoutError('HID transport observed after deadline')
            if 'complete' in seen:
                assert progress==list(PROGRESS),progress
                assert transport,'guest complete without full HID transport evidence'
                if elapsed>OBSERVATION_WALL_S:raise TimeoutError('HID guest observation after deadline')
                break
            if elapsed>=OBSERVATION_WALL_S:
                raise TimeoutError('HID guest observation window deadline')
            time.sleep(.2)
        control.request(*args,'/v1/disarm',timeout=10)
        final=control.request(*args,'/v1/status',timeout=10)
        assert final['boot_id']==s['boot_id'] and not final['armed'] and final['storage']=='idle' and final['storage_generation']==0 and final['media_generation']==0
        serial=read('serial.log');log=read('bridge.log')
        assert serial.count('LabKVM HID received a')==1 and 'LabKVM HID unexpected key' not in serial
        reports=re.findall(r'^HID report ([0-9a-f]{16})$',log,re.M)
        assert [x for x in reports if x!='0'*16]==['0000040000000000'],reports
        assert '0'*16 in reports[reports.index('0000040000000000')+1:]
        result={'pass':True,'received':'a','neutral_after_press':True,'non_neutral_reports':1,'guest_observation_window_ms':2000,'storage':'idle','same_boot':True,'no_qmp':True}
        (r/'verified.json').write_text(json.dumps(result,indent=2)+'\n');print(result,flush=True)
    finally:
        for n in ('qemu','bridge','emu'):
            proc=procs.get(n)
            if proc and proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':main()
