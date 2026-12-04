import os,sys,time,json,struct,hashlib,traceback,subprocess,threading,queue
from pathlib import Path
from cosim_tcp import wire
from lab_kvm import control,storage,session,image
size_mib=int(sys.argv[5]) if len(sys.argv)>5 else 4
assert size_mib in (4,8,16,32,64)
sectors=size_mib*2048
r=Path(sys.argv[1]).resolve(); base=r/'synthetic'; args=(f'https://127.0.0.1:{sys.argv[2]}',base/'device.pem',base/'token.txt'); negative=sys.argv[4]=='negative'; count=1 if sys.argv[4]=='single' else 2; t=time.monotonic()
def log(*v): print(round(time.monotonic()-t,3),*v,flush=True)
diag_required=os.environ.get('LABKVM_REQUIRE_DIAGNOSTICS')=='1'
if diag_required:
 import check_diagnostics as diag
 os.environ['LABKVM_TRACE_FILE']=str(r/'host-trace.jsonl')
if os.environ.get('LABKVM_PROFILE')=='1':
 # Observe the existing TLS client's timing; do not modify bytes, headers,
 # credentials, response or production timeouts. No device-facing extra request.
 active=None
 real_connection=control.connection
 def instrumented_connection(*args,**kwargs):
  con,token=real_connection(*args,**kwargs)
  phase=active
  if phase is None:return con,token
  send=con.send;response=con.getresponse;connect=con.connect
  counters={'send_calls':0,'send_bytes':0,'send_s':0.0,'connect_s':0.0}
  def measure_connect():
   t0=time.monotonic()
   try:return connect()
   finally:counters['connect_s']+=time.monotonic()-t0
  def measure_send(data):
   t0=time.monotonic()
   try:return send(data)
   finally:
    counters['send_calls']+=1
    if isinstance(data,(bytes,bytearray,memoryview)):counters['send_bytes']+=len(data)
    counters['send_s']+=time.monotonic()-t0
  def measure_response():
   t0=time.monotonic();log('HTTP',phase,'body queued',json.dumps(counters))
   try:return response()
   finally:log('HTTP',phase,'response headers wait',round(time.monotonic()-t0,3))
  con.connect=measure_connect;con.send=measure_send;con.getresponse=measure_response
  return con,token
 control.connection=instrumented_connection
 def timed(name,fn):
  def call(*args,**kwargs):
   global active
   start=time.monotonic();log('PHASE',name,'start');active=name
   try:return fn(*args,**kwargs)
   finally:
    active=None;log('PHASE',name,'end',round(time.monotonic()-start,3))
  return call
 storage.upload=timed('upload',storage.upload)
 storage.download=timed('download',storage.download)
# Wall-clock budget only: leave emulated transfer timing unchanged.
s=wire.connect(int(sys.argv[3])); s.settimeout(540); wire.send(s,wire.register('labkvm-test',wire.usb_host_claim())); topic,p=wire.recv(s); assert wire.accepted(p)[0],p
now=0; ident=0; tag=0

def frame():
 global now
 topic,p=wire.recv(s)
 if topic is None:raise EOFError('emulator closed')
 m=wire.decode(p); now=max(now,m.get(1,0)); return m
while True:
 l=wire.usb_link(frame())
 if l and l[0]:log('attached',l);break

# One reader and independent outstanding HID/MSC transfers.
lock=threading.Lock(); waiting={}; reports=[]; stop=threading.Event()
def receiver():
 try:
  while not stop.is_set():
   m=frame(); v=wire.usb_result(m)
   if v:
    with lock:q=waiting.get(v[0])
    if q:q.put(v)
 except Exception as e:log('receiver stopped',repr(e));stop.set()
threading.Thread(target=receiver,daemon=True).start()
def xfer(ep,*,data=b'',length=0,setup=b'',timeout_us=5000000,allow_stall=False):
 global ident
 q=queue.Queue()
 with lock:
  ident+=1;i=ident;waiting[i]=q
  wire.send(s,wire.usb_transfer(now,i,ep,setup,data,length,timeout_us))
 try:
  _,status,b,sent=q.get(timeout=540)
 finally:
  with lock:waiting.pop(i,None)
 if status!='ok' and not (allow_stall and status=='stall'):raise RuntimeError(('transfer',i,hex(ep),status,len(b),sent))
 return status,b,sent

def ctrl(rt,req,val=0,idx=0,n=0,allow_stall=False):return xfer(0,setup=struct.pack('<BBHHH',rt,req,val,idx,n),length=n,allow_stall=allow_stall)[1]
dev=ctrl(0x80,6,0x100,n=18); log('device',dev.hex());ctrl(0,5,1)
hdr=ctrl(0x80,6,0x200,n=9); cfg=ctrl(0x80,6,0x200,n=int.from_bytes(hdr[2:4],'little'));log('config',cfg.hex());ctrl(0,9,cfg[5]);ctrl(0x21,0x0a,idx=0,allow_stall=True)
def poll_hid():
 try:
  while not stop.is_set():
   _,b,_=xfer(0x81,length=8,timeout_us=0);reports.append(b);log('HID',b.hex())
 except Exception as e:log('HID poll stopped',repr(e))
threading.Thread(target=poll_hid,daemon=True).start()
log('maxlun',ctrl(0xa1,0xfe,idx=2,n=1).hex())

def scsi(cdb,length=0,write=b'',allow_failure=False):
 global tag
 tag+=1; cbw=struct.pack('<IIIBBB',0x43425355,tag,len(write) if write else length,0 if write else 0x80,0,len(cdb))+cdb.ljust(16,b'\0'); xfer(3,data=cbw)
 if write:xfer(3,data=write)
 b=b''
 if length:
  status,b,_=xfer(0x83,length=length,allow_stall=True)
  if status=='stall':
   log('data stall',hex(cdb[0]));ctrl(0x02,1,0,0x83)
 status,csw,_=xfer(0x83,length=13,allow_stall=True)
 if status=='stall':
  log('CSW stall',hex(cdb[0]));ctrl(0x02,1,0,0x83);_,csw,_=xfer(0x83,length=13)
 if len(csw)!=13:raise RuntimeError(('bad csw length',cdb.hex(),csw.hex()))
 sig,ct,residue,result=struct.unpack('<IIIB',csw);assert sig==0x53425355 and ct==tag,(csw.hex(),tag)
 if result or residue:
  log('SCSI status',hex(cdb[0]),result,residue)
  if not allow_failure:raise RuntimeError(('failed SCSI',cdb.hex(),csw.hex()))
 return result,b
log('inquiry',scsi(bytes([0x12,0,0,0,36,0]),36)[1])
# Maintain one USB host and boot for both generations.
for attempt in range(20):
 try:
  status=control.request(*args,'/v1/status',timeout=10);log('initial status',status);assert status['storage']=='idle' and status['ready'];break
 except control.ControlError:time.sleep(1)
else:raise RuntimeError('no status')
boot=status['boot_id']
if diag_required:
 meta,events=diag.capture(args,r,'device-initial',boot)
 diag.ordered(events,['boot','journal.open','storage.idle'])
# A missing medium is normal, not fatal.
code,_=scsi(bytes(6),allow_failure=True);assert code==1
sense=scsi(bytes([3,0,0,0,18,0]),18)[1];log('initial no-medium sense',sense.hex());assert sense[2]&15==2 and sense[12]==0x3a

state=r/'session'
init=session.initialize(state,*args,status['serial'],count,timeout=30,approved=True,boot_id=boot)
log('session initialized',init)
for gen in range(1,2 if negative else count+1):
 g=r/f'g{gen}';g.mkdir()
 log('submit start',gen)
 sub=session.submit(state,*args,r/'probe.efi',r/'eject.efi',r/'runner.efi' if gen==1 else None,timeout=30,size_mib=size_mib,artifact_names=['RESULT.TXT'])
 log('submit',sub);assert sub['phase']=='submitted' and sub['generation']==gen
 path=state/sub['input'];original=path.read_bytes()
 for i in range(60):
  status=control.request(*args,'/v1/status',timeout=30)
  if status['storage']=='exported':break
  if status['storage'] in ('failed','quarantined'):raise RuntimeError(status)
  time.sleep(.25)
 else:raise TimeoutError('export')
 log('exported',status);assert status['boot_id']==boot and not status['armed'] and status['media_generation']==gen
 # Integrated ownership gate: try the real authenticated endpoints while RW
 # is exported. A header-only upload must never start another generation.
 def refused(fn):
  try:fn()
  except control.ControlError as e:assert 'HTTP 409' in str(e),e
  else:raise AssertionError('unsafe operation accepted during RW export')
 refused(lambda:control.request(*args,'/v1/arm',{'boot_id':boot,'serial':status['serial'],'lease_ms':1000},timeout=10))
 refused(lambda:storage.download(*args,boot,gen,g/'forbidden.img',timeout=10))
 assert not (g/'forbidden.img').exists() and not list(g.glob('.labkvm-download-*'))
 import http.client
 c,token=control.connection(*args,10,10)
 try:
  c.putrequest('POST','/v1/storage/upload')
  for k,v in {**storage.identity(boot,gen+1),'X-LabKVM-SHA256':hashlib.sha256(original).hexdigest(),'Authorization':'Bearer '+token,'Content-Length':str(len(original)),'Content-Type':'application/octet-stream','Connection':'close'}.items():c.putheader(k,v)
  c.endheaders()
  try:
   reply=c.getresponse();assert reply.status==409,reply.status
   log('exported upload HTTP 409')
  except (http.client.RemoteDisconnected,ConnectionResetError):log('exported upload peer closed before response')
 finally:c.close()
 after=control.request(*args,'/v1/status',timeout=10)
 for key in ('boot_id','storage','storage_generation','media_generation','armed'):assert after[key]==status[key],(key,after,status)
 assert all(b==bytes(8) for b in reports),reports
 log('RW ownership refusals and unchanged generations verified')
 pending=session.collect(state,*args,timeout=30,wait=0);assert pending['phase']=='submitted';log('pending collect did not advance')
 for i in range(5):
  code,_=scsi(bytes(6),allow_failure=True)
  if code==0:break
  log('sense',scsi(bytes([3,0,0,0,18,0]),18)[1].hex())
 else:raise RuntimeError('not ready')
 cap=scsi(bytes([0x25])+bytes(9),8)[1];assert struct.unpack('>II',cap)==(sectors-1,512)
 def rd(lba,n):return scsi(struct.pack('>BBIBHB',0x28,0,lba,0,n,0),n*512)[1]
 def wr(lba,data):return scsi(struct.pack('>BBIBHB',0x2a,0,lba,0,len(data)//512,0),write=data)
 read_start=time.monotonic(); received=bytearray()
 for lba in range(0,sectors,8):received.extend(rd(lba,8))
 assert received==original
 expected=g/'expected.img';expected.write_bytes(received)
 log('USB full read verified',hashlib.sha256(received).hexdigest(),time.monotonic()-read_start)
 subprocess.run(['mcopy','-i',str(expected),'::NONCE.TXT',str(g/'nonce.txt')],check=True)
 nonce=(g/'nonce.txt').read_text().strip();assert nonce==sub['nonce']
 report_nonce=('0'*32 if nonce!='0'*32 else '1'*32) if negative else nonce
 (g/'report.txt').write_text(f'LABKVM-PROBE/1\nnonce={report_nonce}\nstatus=ok\n')
 (g/'result.txt').write_text(f'SYNTHETIC USB host report; generation={gen}; nonce={nonce}\n')
 subprocess.run(['mcopy','-i',str(expected),str(g/'report.txt'),'::REPORT.TXT'],check=True)
 subprocess.run(['mcopy','-i',str(expected),str(g/'result.txt'),'::RESULT.TXT'],check=True)
 modified=expected.read_bytes();changes=[i for i in range(sectors) if original[i*512:(i+1)*512]!=modified[i*512:(i+1)*512]];log('changed sectors',changes)
 for i in changes:
  assert rd(i,1)==original[i*512:(i+1)*512];wr(i,modified[i*512:(i+1)*512]);assert rd(i,1)==modified[i*512:(i+1)*512]
 scsi(bytes([0x35])+bytes(9));scsi(bytes([0x1b,0,0,0,2,0]));log('sync and eject succeeded')
 if negative:
  try: session.collect(state,*args,timeout=30,wait=30)
  except image.ImageError as e: log('wrong nonce rejected',str(e));assert 'nonce' in str(e)
  else:raise AssertionError('stale report accepted')
  st=session.show(state);assert st['phase']=='collecting' and st['next_step']==1 and not st['receipts']
  try:session.submit(state,*args,r/'probe.efi',r/'eject.efi',r/'runner.efi',timeout=30)
  except session.SessionError as e:log('replay rejected',str(e))
  else:raise AssertionError('replay accepted')
 else:
  receipt=session.collect(state,*args,timeout=30,wait=30);log('receipt',receipt)
  assert receipt['phase']==('ready' if gen<count else 'complete') and receipt['generation']==gen and receipt['nonce']==nonce
  assert (state/f'artifacts-{gen:02d}/RESULT.TXT').read_bytes()==(g/'result.txt').read_bytes()
  assert receipt['output_sha256']==hashlib.sha256(modified).hexdigest()
 assert (state/sub['output']).read_bytes()==modified and path.read_bytes()==original
 code,_=scsi(bytes(6),allow_failure=True);assert code==1;sense=scsi(bytes([3,0,0,0,18,0]),18)[1];assert sense[12]==0x3a
 log('generation verified',gen)
assert all(b==bytes(8) for b in reports),reports
log('final state',session.show(state))
if diag_required:
 meta,events=diag.capture(args,r,'device-final',boot)
 for gen in range(1,2 if negative else count+1):diag.nominal(events,gen,size_mib<<20)
 diag.negative_reads(args)
 ends=diag.trace_check(r)
 assert any(e['operation']=='upload' and e['outcome']=='ok' for e in ends)
 assert any(e['operation']=='download' and e['outcome']=='ok' for e in ends)
log('PASS', 'negative' if negative else 'positive');(r/'pass').touch()
