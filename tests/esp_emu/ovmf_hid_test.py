#!/usr/bin/env python3
"""One real HID press/release into OVMF while storage is idle; SIM only."""
import argparse, json, os, re, shutil, socket, subprocess, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--qemu',required=True)
    p.add_argument('--ovmf-code',type=Path,required=True)
    p.add_argument('--ovmf-vars',type=Path,required=True)
    a=p.parse_args(); work=a.work.resolve(strict=True); r=work/'results/ovmf-hid'
    env=dict(os.environ,PYTHONPATH=f'{work}/src/host:{work}/upstream/tools:{work}/wheels',ESP_EMU_DISABLE_AUTOUPDATES='1')
    sys.path.insert(0,str(work/'src/host'));sys.path.insert(0,str(work/'src/uefi'))
    from lab_kvm import control
    from build_native import pe_check
    subprocess.run([sys.executable,work/'setup.py',r],check=True,env=env,stdout=subprocess.DEVNULL)
    diag_required=os.environ.get('LABKVM_REQUIRE_DIAGNOSTICS')=='1'
    if diag_required:
        import check_diagnostics as diag
        os.environ['LABKVM_TRACE_FILE']=str(r/'host-trace.jsonl')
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
      'emu':[work/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu','--chip','esp32s3','--firmware',r/'flash.bin','--sd',f'{r}/sd.img,cs=13','--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}','--usb-host','builtin','--timeout','120s'],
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
        for _ in range(150):
            alive()
            serial=read('serial.log');log=read('bridge.log')
            if 'LabKVM HID single key window complete' in serial and 'HID report 0000040000000000' in log and 'HID report 0000000000000000' in log.split('HID report 0000040000000000',1)[1]:break
            time.sleep(.2)
        else:raise TimeoutError('actual UEFI key or release missing')
        control.request(*args,'/v1/disarm',timeout=10)
        final=control.request(*args,'/v1/status',timeout=10)
        assert final['boot_id']==s['boot_id'] and not final['armed'] and final['storage']=='idle' and final['storage_generation']==0 and final['media_generation']==0
        serial=read('serial.log');log=read('bridge.log')
        assert serial.count('LabKVM HID received a')==1 and 'LabKVM HID unexpected key' not in serial
        reports=re.findall(r'^HID report ([0-9a-f]{16})$',log,re.M)
        assert [x for x in reports if x!='0'*16]==['0000040000000000'],reports
        assert '0'*16 in reports[reports.index('0000040000000000')+1:]
        if diag_required:
            meta,events=diag.capture(args,r,'device-final',s['boot_id'])
            diag.ordered(events,['hid.arm','hid.key_accepted','hid.disarm_requested'])
            diag.trace_check(r)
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
