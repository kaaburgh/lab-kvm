#!/usr/bin/env python3
"""Deterministic worker-lifecycle tests, separate from real USB peer cases."""
import socket
import threading
import unittest
from usbredir_probe import Bridge, ProtocolError, INTERRUPT, INTR_STATUS


class FakeCosim:
    transfer_timeout=2
    def __init__(self):
        self.entered=threading.Event(); self.release=threading.Event();self.failure=False
        self.active=0;self.peak=0
    def xfer(self,*args,**kw):
        self.active+=1;self.peak=max(self.peak,self.active);self.entered.set()
        try:
            if not self.release.wait(2):raise TimeoutError('fixture did not release')
            if self.failure:raise OSError('injected transfer failure')
            return 0,bytes(8),0
        finally:self.active-=1


class Redir:
    def __init__(self,s):self.s=s;self.messages=[]
    def send(self,*v):self.messages.append(v)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.sock,self.peer=socket.socketpair();self.addCleanup(self.sock.close);self.addCleanup(self.peer.close)
        self.b=Bridge.__new__(Bridge);self.b.r=Redir(self.sock);self.b.c=FakeCosim();self.b.ep={0x81:(3,8)}
        self.b.closed=threading.Event();self.b.streams={};self.b.worker_error=None
    def test_stop_drains_before_ack_and_restart(self):
        b=self.b;b.start_intr(0x81,1);self.assertTrue(b.c.entered.wait(1))
        stop,worker=b.streams[0x81];t=threading.Thread(target=b.stop_intr,args=(0x81,2));t.start()
        self.assertTrue(stop.wait(1));self.assertEqual(len(b.r.messages),1)
        b.c.release.set();t.join(3);self.assertFalse(t.is_alive());self.assertFalse(worker.is_alive())
        self.assertEqual([m[0] for m in b.r.messages],[INTR_STATUS,INTERRUPT,INTR_STATUS]);self.assertEqual(b.r.messages[-1][1],2)
        b.c.entered.clear();b.c.release.clear();b.start_intr(0x81,3);self.assertTrue(b.c.entered.wait(1))
        stop,worker=b.streams[0x81];stop.set();b.c.release.set();b.stop_intr(0x81,4)
        self.assertEqual(b.c.peak,1);self.assertFalse(worker.is_alive())
    def test_worker_failure_wakes_receiver(self):
        b=self.b;b.c.failure=True;b.start_intr(0x81,1);self.assertTrue(b.c.entered.wait(1))
        b.c.release.set();self.sock.settimeout(2);self.assertEqual(self.sock.recv(1),b'')
        with self.assertRaisesRegex(ProtocolError,'interrupt worker failed'):b.check_worker()
        b.streams[0x81][1].join(2)


if __name__=='__main__':unittest.main()
