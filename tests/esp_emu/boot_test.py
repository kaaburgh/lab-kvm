import sys,time,json,struct,hashlib,traceback,subprocess,threading,queue
from pathlib import Path
from cosim_tcp import wire
from lab_kvm import control,storage,session,image
r=Path(sys.argv[1]).resolve(); base=r/'synthetic'; args=(f'https://127.0.0.1:{sys.argv[2]}',base/'device.pem',base/'token.txt'); negative=sys.argv[4]=='negative'; count=1 if sys.argv[4]=='single' else 2; t=time.monotonic()
def log(*v): print(round(time.monotonic()-t,3),*v,flush=True)
s=wire.connect(int(sys.argv[3])); s.settimeout(60); wire.send(s,wire.register('labkvm-test',wire.usb_host_claim())); topic,p=wire.recv(s); assert wire.accepted(p)[0],p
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
  _,status,b,sent=q.get(timeout=90)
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
# A missing medium is normal, not fatal.
code,_=scsi(bytes(6),allow_failure=True);assert code==1
sense=scsi(bytes([3,0,0,0,18,0]),18)[1];log('initial no-medium sense',sense.hex());assert sense[2]&15==2 and sense[12]==0x3a


# Scope: real HTTPS identity/status, initial composite enumeration, no-medium, one HID press/release.
lease=control.request(*args,'/v1/arm',{'boot_id':boot,'serial':status['serial'],'lease_ms':60000},timeout=30)
n=len(reports);control.request(*args,'/v1/key',{'boot_id':boot,'lease_id':lease['lease_id'],'seq':1,'modifier':0,'usage':4,'hold_ms':100},timeout=30)
for _ in range(200):
 if any(len(x)==8 and x[2]==4 for x in reports[n:]) and reports[-1]==bytes(8):break
 time.sleep(.1)
else:raise RuntimeError('missing key press or release')
control.request(*args,'/v1/disarm',timeout=30)
assert control.request(*args,'/v1/status',timeout=30)['armed'] is False
log('PASS boot+HID');(r/'pass').touch()
