"""Loopback TLS tunnel. Does not terminate TLS or alter its contents."""
import socket,threading,select,time
from pathlib import Path
class Proxy:
 def __init__(self,src,dst,root):
  self.dst=dst;self.root=root;self.mode=root/'proxy-mode';self.mode.write_text('pass');self.log=root/'proxy.log';self.stop=threading.Event();self.listener=socket.socket();self.listener.bind(('127.0.0.1',src));self.listener.listen();self.listener.settimeout(.5);self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
 def emit(self,*v):
  with self.log.open('a') as f:print(time.monotonic(),*v,file=f,flush=True)
 def run(self):
  while not self.stop.is_set():
   try:c,_=self.listener.accept()
   except socket.timeout:continue
   except OSError:break
   threading.Thread(target=self.handle,args=(c,),daemon=True).start()
 def handle(self,c):
  mode=self.mode.read_text().strip();server=None;count=0
  try:
   if mode=='reject':self.emit('reject new TCP connection');return
   server=socket.create_connection(('127.0.0.1',self.dst),timeout=10);c.settimeout(30);server.settimeout(30)
   while not self.stop.is_set():
    rd,_,_=select.select([c,server],[],[],.5)
    for src in rd:
     data=src.recv(65536)
     if not data:return
     dest=server if src is c else c
     if src is server:
      if mode=='cut-download' and count+len(data)>=262144:
       dest.sendall(data[:262144-count]);self.emit('cut server-to-client at 262144 encrypted bytes');return
      count+=len(data)
     dest.sendall(data)
  except (OSError,ValueError) as e:self.emit('connection ended',str(e))
  finally:
   for s in (c,server):
    if s:
     try:s.shutdown(socket.SHUT_RDWR)
     except OSError:pass
     s.close()
 def close(self):self.stop.set();self.listener.close();self.thread.join(2)
