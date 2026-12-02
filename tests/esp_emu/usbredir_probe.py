#!/usr/bin/env python3
"""Experimental USB redirection subset for one esp-emu full-speed device.
No physical USB. No generic reset/cancellation emulation. Protocol fields based on
usbredir 0.15 usbredirproto.h and usb-redirection-protocol.txt, not libusbredirhost code.
This is a feasibility prototype, not a fully compliant usbredir server.
"""
import argparse, queue, socket, struct, threading, time, collections
from cosim_tcp import wire

HELLO,CONNECT,DISCONNECT,RESET,INTERFACE,ENDPOINT,SET_CONFIG,GET_CONFIG,CONFIG_STATUS,SET_ALT,GET_ALT,ALT_STATUS=range(12)
START_INTR,STOP_INTR,INTR_STATUS=15,16,17
CANCEL=21
CONTROL,BULK,INTERRUPT=100,101,103
CAPS=(1<<1)|(1<<4)|(1<<5)|(1<<6)
STATUS={'ok':0,'stall':4,'timeout':5,'overflow':6,'no-device':3,'refused':2}
MAX=240*1024 # esp-emu docs: frames >256KiB disconnect

class ProtocolError(RuntimeError): pass

def exact(s,n):
    chunks=bytearray()
    while len(chunks)<n:
        v=s.recv(n-len(chunks))
        if not v:raise EOFError('peer closed')
        chunks.extend(v)
    return bytes(chunks)

class Redir:
    def __init__(self,s):self.s=s;self.caps=0;self.lock=threading.Lock()
    def send(self,typ,ident,payload=b''):
        fmt='<IIQ' if typ!=HELLO and self.caps&(1<<5) else '<III'
        with self.lock:self.s.sendall(struct.pack(fmt,typ,len(payload),ident)+payload)
    def recv(self):
        typ,n=struct.unpack('<II',exact(self.s,8))
        fmt='<Q' if typ!=HELLO and self.caps&(1<<5) else '<I'
        ident=struct.unpack(fmt,exact(self.s,struct.calcsize(fmt)))[0]
        if n>MAX+64:raise ProtocolError('oversize redir message')
        return typ,ident,exact(self.s,n)
    def hello(self):
        self.send(HELLO,0,struct.pack('<64sI',b'labkvm experimental bridge',CAPS))
        typ,ident,p=self.recv()
        if typ!=HELLO or ident or len(p)<64 or (len(p)-64)%4:raise ProtocolError('bad hello')
        peer=struct.unpack_from('<I',p,64)[0] if len(p)>=68 else 0
        self.caps=CAPS&peer
        print('hello caps',hex(self.caps),flush=True)

class Cosim:
    def __init__(self,port):
        self.port=port;self.s=wire.connect(port);self.s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);self.s.settimeout(90)
        wire.send(self.s,wire.register('labkvm-redir',wire.usb_host_claim()))
        _,p=wire.recv(self.s)
        if not wire.accepted(p)[0]:raise ProtocolError('claim refused')
        self.now=0;self.ident=0;self.waiting={};self.lock=threading.Lock();self.dead=threading.Event()
        while True:
            _,p=wire.recv(self.s)
            if p is None:raise EOFError('cosim closed')
            m=wire.decode(p);self.now=max(self.now,m.get(1,0));link=wire.usb_link(m)
            if link and link[0]:
                if link[1]!='full':raise ProtocolError('only full-speed supported')
                break
        self.thread=threading.Thread(target=self.reader,daemon=True);self.thread.start()
    def reader(self):
        try:
            while not self.dead.is_set():
                _,p=wire.recv(self.s)
                if p is None:raise EOFError('cosim closed')
                m=wire.decode(p);self.now=max(self.now,m.get(1,0))
                link=wire.usb_link(m)
                if link and not link[0]:raise ProtocolError('device detached')
                v=wire.usb_result(m)
                if v:
                    with self.lock:q=self.waiting.get(v[0])
                    if q:q.put(v)
        except Exception as e:
            print('cosim reader ended',repr(e),flush=True);self.dead.set()
            with self.lock:
                for q in self.waiting.values():q.put(None)
    def xfer(self,ep,*,setup=b'',data=b'',length=0,timeout_us=5000000):
        if len(data)>MAX or length>MAX or self.dead.is_set():raise ProtocolError('cosim unavailable or transfer too large')
        q=queue.Queue()
        with self.lock:
            self.ident+=1;i=self.ident;self.waiting[i]=q
            wire.send(self.s,wire.usb_transfer(self.now,i,ep,setup,data,length,timeout_us))
        try:v=q.get(timeout=90)
        finally:
            with self.lock:self.waiting.pop(i,None)
        if v is None:raise ProtocolError('cosim closed in transfer')
        _,status,received,sent=v
        return STATUS.get(status,3),received,sent
    def ctrl(self,rt,req,value=0,index=0,n=0,data=b''):
        return self.xfer(0,setup=struct.pack('<BBHHH',rt,req,value,index,n),data=data,length=n if rt&128 else 0)
    def close(self):
        self.dead.set()
        try:self.s.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        self.s.close()
        self.thread.join(timeout=2)

class Bridge:
    def __init__(self,redir,cosim):
        self.r=redir;self.c=cosim;self.reset_seen=False;self.config=0;self.streams={};self.closed=threading.Event();self.completed_reads=collections.deque(maxlen=256)
        st,self.dev,_=cosim.ctrl(0x80,6,0x100,n=18)
        if st or len(self.dev)!=18:raise ProtocolError('device descriptor')
        st,h,_=cosim.ctrl(0x80,6,0x200,n=9)
        if st or len(h)!=9:raise ProtocolError('config header')
        n=int.from_bytes(h[2:4],'little');st,self.cfg,_=cosim.ctrl(0x80,6,0x200,n=n)
        if st or len(self.cfg)!=n:raise ProtocolError('configuration descriptor')
        self.types=[255]*32;self.intervals=[0]*32;self.owners=[0]*32;self.mps=[0]*32
        for i in [0,16]:self.types[i]=0;self.mps[i]=self.dev[7]
        self.ifaces=[];self.ep={};off=0;iface=None
        while off<len(self.cfg):
            size=self.cfg[off];d=self.cfg[off:off+size];off+=size
            if size<2 or len(d)!=size:raise ProtocolError('malformed descriptor')
            if d[1]==4:
                if size<9 or d[3]!=0:raise ProtocolError('only alt 0')
                iface=d[2];self.ifaces.append((iface,d[5],d[6],d[7]))
            elif d[1]==5:
                if size<7 or iface is None:raise ProtocolError('endpoint without interface')
                addr=d[2];j=(addr&15)+(16 if addr&128 else 0);mps=int.from_bytes(d[4:6],'little')&2047
                kind=d[3]&3;self.ep[addr]=(kind,mps);self.types[j]=kind;self.intervals[j]=d[6];self.owners[j]=iface;self.mps[j]=mps
        if len(self.ifaces)!=3 or set(self.ep)!={0x81,0x82,3,0x83}:raise ProtocolError('unexpected LabKVM descriptor')
        print('device',self.dev.hex(),'config',self.cfg.hex(),flush=True)
    def metadata(self):
        ep=bytes(self.types+self.intervals+self.owners)
        if self.r.caps&(1<<4):ep+=struct.pack('<32H',*self.mps)
        self.r.send(ENDPOINT,0,ep)
        info=struct.pack('<I',len(self.ifaces))+b''.join(bytes(t[j] for t in self.ifaces).ljust(32,b'\0') for j in range(4))
        self.r.send(INTERFACE,0,info)
    def announce(self):
        self.metadata();d=self.dev
        p=bytes([1,d[4],d[5],d[6]])+d[8:12]
        if self.r.caps&(1<<1):p+=d[12:14]
        self.r.send(CONNECT,0,p)
    def intr(self,ep,token):
        try:
            while not self.closed.is_set() and self.streams.get(ep) is token:
                st,b,_=self.c.xfer(ep,length=self.ep[ep][1],timeout_us=500000)
                if self.streams.get(ep) is not token or self.closed.is_set():break
                if st==5:continue # no report during this polling interval
                self.r.send(INTERRUPT,0,struct.pack('<BBH',ep,st,len(b))+b)
                if st:break
        except Exception as e:
            if not self.closed.is_set():print('interrupt worker failed',repr(e),flush=True);self.closed.set()
    def control(self,ident,p):
        if len(p)<10:raise ProtocolError('short control')
        ep,req,rt,_,val,idx,n=struct.unpack_from('<BBBBHHH',p);data=p[10:]
        if ep!=(rt&128) or len(data)!=(0 if rt&128 else n):raise ProtocolError('control direction/length')
        # QEMU handles address locally and sends dedicated config/alt messages.
        # Never allow raw controls to bypass the bridge's state accounting.
        if (rt,req) in ((0,5),(0,9),(1,11)):raise ProtocolError('use dedicated state transition, not raw control')
        start=time.monotonic()
        st,b,sent=self.c.ctrl(rt,req,val,idx,n,data)
        if rt==0x80 and req==6:print("descriptor response",ident,hex(val),st,len(b),round(time.monotonic()-start,6),flush=True)
        actual=len(b) if rt&128 else sent
        self.r.send(CONTROL,ident,struct.pack('<BBBBHHH',ep,req,rt,st,val,idx,actual)+(b if rt&128 else b''))
        if rt==0x80 and req==6:self.completed_reads.append(ident)
    def bulk(self,ident,p):
        hdr=10 if self.r.caps&(1<<6) else 8
        if len(p)<hdr:raise ProtocolError('short bulk')
        ep,_,lo,stream=struct.unpack_from('<BBHI',p);n=lo+(struct.unpack_from('<H',p,8)[0]<<16 if hdr==10 else 0);data=p[hdr:]
        if stream or self.ep.get(ep,(None,))[0]!=2 or n>MAX or len(data)!=(0 if ep&128 else n):raise ProtocolError('unsupported bulk stream/length')
        st,b,sent=self.c.xfer(ep,data=data,length=n if ep&128 else 0)
        actual=len(b) if ep&128 else sent
        out=struct.pack('<BBHI',ep,st,actual&65535,0)
        if hdr==10:out+=struct.pack('<H',actual>>16)
        self.r.send(BULK,ident,out+(b if ep&128 else b''))
    def serve(self):
        self.announce()
        while not self.closed.is_set():
            typ,ident,p=self.r.recv()
            print("request",round(time.monotonic(),3),typ,ident,len(p),p[:20].hex(),flush=True)
            if typ!=CANCEL:
                while ident in self.completed_reads:self.completed_reads.remove(ident)
            if typ==RESET:
                self.completed_reads.clear()
                # In builtin-host mode releasing/reclaiming the port triggers
                # the emulator's documented real attach reset, not a chip reset.
                # Restrict to preconfiguration to avoid active media operations.
                if p or self.config or self.streams:raise ProtocolError('unsupported configured reset; disconnect')
                port=self.c.port
                self.c.close();time.sleep(0.02)
                self.c=Cosim(port)
                st,conf,_=self.c.ctrl(0x80,8,n=1)
                if st or conf!=b'\x00':raise ProtocolError(f'reclaimed port not unconfigured: {st} {conf!r}')
                st,_,_=self.c.ctrl(0,5,1)
                if st:raise ProtocolError('SET_ADDRESS after attach reset failed')
                self.reset_seen=True;print('real attach reset after reclaim + GET_CONFIGURATION=0 + SET_ADDRESS(1)',flush=True)
            elif not self.reset_seen:raise ProtocolError('first reset expected before requests')
            elif typ==CONTROL:self.control(ident,p)
            elif typ==BULK:self.bulk(ident,p)
            elif typ==SET_CONFIG:
                if len(p)!=1 or p[0]!=self.cfg[5] or self.config:raise ProtocolError('only first configuration supported')
                st,_,_=self.c.ctrl(0,9,p[0]);self.config=p[0] if st==0 else 0
                if st==0:self.metadata()
                self.r.send(CONFIG_STATUS,ident,bytes([st,self.config]));print('set config',st,self.config,flush=True)
            elif typ==GET_CONFIG:
                st,b,_=self.c.ctrl(0x80,8,n=1);self.r.send(CONFIG_STATUS,ident,bytes([st,b[0] if b else 0]))
            elif typ in (SET_ALT,GET_ALT):
                if len(p)!=(2 if typ==SET_ALT else 1):raise ProtocolError('alt length')
                iface=p[0]
                if typ==SET_ALT:
                    if p[1]!=0:raise ProtocolError('alt unsupported')
                    st,_,_=self.c.ctrl(1,11,0,iface);alt=0
                    if st==0:self.metadata()
                else:
                    st,b,_=self.c.ctrl(0x81,10,0,iface,1);alt=b[0] if b else 0
                self.r.send(ALT_STATUS,ident,bytes([st,iface,alt]))
            elif typ==START_INTR:
                if len(p)!=1 or self.ep.get(p[0],(None,))[0]!=3 or not p[0]&128 or p[0] in self.streams:raise ProtocolError('unsupported interrupt start')
                ep=p[0];token=object();self.streams[ep]=token;self.r.send(INTR_STATUS,ident,bytes([0,ep]));threading.Thread(target=self.intr,args=(ep,token),daemon=True).start()
            elif typ==STOP_INTR:
                if len(p)!=1:raise ProtocolError('bad interrupt stop')
                self.streams.pop(p[0],None);self.r.send(INTR_STATUS,ident,bytes([0,p[0]]))
            elif typ==CANCEL:
                if ident not in self.completed_reads:raise ProtocolError('cosim cannot safely cancel an in-flight or mutating USB transfer')
                self.completed_reads.remove(ident);print('late cancellation of completed GET_DESCRIPTOR',ident,flush=True)
            else:raise ProtocolError(f'unsupported usbredir message {typ}')
    def close(self):self.closed.set();self.streams.clear();self.c.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('cosim_port',type=int);p.add_argument('listen_port',type=int);a=p.parse_args()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',a.listen_port));listener.listen(1);listener.settimeout(90);print('listening',listener.getsockname(),flush=True)
        s,_=listener.accept()
        with s:
            s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);s.settimeout(90);r=Redir(s);r.hello();c=Cosim(a.cosim_port);b=None
            try:
                b=Bridge(r,c);b.serve()
            except EOFError:print('peer closed',flush=True)
            except ProtocolError as e:
                print('FAIL CLOSED:',e,flush=True)
                try:r.send(DISCONNECT,0)
                except OSError:pass
                raise
            finally:
                if b:b.close()
                else:c.close()

if __name__=='__main__':main()
