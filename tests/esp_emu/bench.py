#!/usr/bin/env python3
"""One isolated batch of real LabKVM firmware session tests, no hardware."""
import argparse, concurrent.futures, json, os, signal, socket, subprocess, sys, time
from pathlib import Path
root=Path(__file__).resolve().parent
os.chdir(root)
env=dict(os.environ,PYTHONPATH=f'{root}/src/host:{root}/upstream/tools:{root}/wheels',PATH=f'{root}/tools/usr/bin:{root}/tools/usr/sbin:'+os.environ['PATH'])
p=argparse.ArgumentParser();p.add_argument('workers',type=int,choices=(1,2,4,8,16,32));p.add_argument('--tag',required=True);p.add_argument('--mode',choices=('single','boot'),default='single');p.add_argument('--size-mib',type=int,choices=(4,8,16,32,64),default=4);p.add_argument('--outer-timeout',type=int,choices=range(550,1801),default=550);p.add_argument('--batch-size',type=int,nargs='+');p.add_argument('--profile',action='store_true');a=p.parse_args()
if not __debug__:p.error('assertions must be enabled')
if a.batch_size and (len(a.batch_size) not in (1,a.workers) or any(x<1 for x in a.batch_size)):p.error('provide one positive batch size or one per worker')
if a.profile and a.mode!='single':p.error('profiling requires session mode')
batches=(a.batch_size*a.workers if len(a.batch_size or [])==1 else a.batch_size) or [None]*a.workers
if a.profile:env['LABKVM_PROFILE']='1'
else:env.pop('LABKVM_PROFILE',None)
base=root/'results'/a.tag;base.mkdir(mode=0o700)
# Reserve ephemeral loopback ports simultaneously, release just before launching.
ports=[]
for i in range(2*a.workers):
 s=socket.socket();s.bind(('127.0.0.1',0));ports.append(s)
portnums=[s.getsockname()[1] for s in ports]
for i in range(a.workers):subprocess.run([sys.executable,str(root/'setup.py'),str(base/f'i{i:02d}')],env=env,check=True,stdout=subprocess.DEVNULL)
for s in ports:s.close()
clock=time.monotonic(); ticks=os.sysconf('SC_CLK_TCK')
def proc_sample(pid):
 try:
  stat=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split();status=Path(f'/proc/{pid}/status').read_text();rss=int(next(x.split()[1] for x in status.splitlines() if x.startswith('VmHWM:')))
  return (int(stat[11])+int(stat[12]))/ticks,rss
 except (OSError,StopIteration,IndexError):return 0,0
def run(i):
 r=base/f'i{i:02d}';hp,up=portnums[2*i:2*i+2];t=time.monotonic();cpu=peak=0;host=None
 cmd=[str(root/'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu'),'--chip','esp32s3','--firmware',str(r/'flash.bin'),'--sd',f'{r}/sd.img,cs=13','--net',f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443','--wifi-ssid','labkvm-sim','--wifi-password','synthetic-only-12345','--wifi-auth','wpa2-psk','--cosim-tcp',f'127.0.0.1:{up}','--usb-host','cosim','--timeout',f'{a.outer_timeout+50}s']
 if batches[i] is not None:cmd+=['--batch-size',str(batches[i])]
 with (r/'emu.log').open('w') as el,(r/'host.log').open('w') as hl:
  emu=subprocess.Popen(cmd,stdout=el,stderr=subprocess.STDOUT,env=dict(env,RUST_LOG='info'))
  try:
   # Wait for the TCP listener without claiming the co-sim USB port.
   time.sleep(2)
   test='boot_test.py' if a.mode=='boot' else 'session_test.py'
   host=subprocess.Popen([sys.executable,'-u',str(root/test),str(r),str(hp),str(up),'single',str(a.size_mib)],env=env,stdout=hl,stderr=subprocess.STDOUT)
   while host.poll() is None and time.monotonic()-t<a.outer_timeout:
    c,m=proc_sample(emu.pid);cpu=max(cpu,c);peak=max(peak,m);time.sleep(.2)
   if host.poll() is None:host.kill();host.wait()
   c,m=proc_sample(emu.pid);cpu=max(cpu,c);peak=max(peak,m)
   result={'instance':i,'batch_size':batches[i],'wall_s':round(time.monotonic()-t,3),'emu_cpu_s_sampled':round(cpu,3),'emu_peak_rss_kib':peak,'exit':host.returncode,'pass':host.returncode==0 and (r/'pass').exists(),'http_port':hp,'usb_port':up}
  finally:
   if host is not None and host.poll() is None:host.kill();host.wait()
   if emu.poll() is None:
    emu.terminate()
    try:emu.wait(timeout=5)
    except subprocess.TimeoutExpired:emu.kill();emu.wait()
 (r/'metrics.json').write_text(json.dumps(result,indent=2)+'\n');print(result,flush=True);return result
with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:rs=list(pool.map(run,range(a.workers)))
summary={'workers':a.workers,'mode':a.mode,'profile':a.profile,'size_mib':a.size_mib,'batch_wall_s':round(time.monotonic()-clock,3),'pass':sum(x['pass'] for x in rs),'instances':rs}
(base/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary),flush=True);sys.exit(0 if summary['pass']==a.workers else 1)
