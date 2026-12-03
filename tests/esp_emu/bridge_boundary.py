#!/usr/bin/env python3
"""Independent usbredir peer for the narrow fail-closed simulator boundary.
Each case starts a fresh virtual board; no physical USB, writable export or replay.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time


class Peer:
    def __init__(self, sock):
        self.sock = sock

    def exact(self, n):
        result = bytearray()
        while len(result) < n:
            data = self.sock.recv(n - len(result))
            if not data:
                raise EOFError('bridge closed before expected response')
            result.extend(data)
        return bytes(result)

    def send(self, typ, ident=0, payload=b'', hello=False):
        self.sock.sendall(struct.pack('<III' if hello else '<IIQ', typ, len(payload), ident) + payload)

    def recv(self, hello=False):
        typ, n, ident = struct.unpack('<III' if hello else '<IIQ', self.exact(12 if hello else 16))
        assert n < 256 * 1024, (typ, n)
        return typ, ident, self.exact(n)

    def expect(self, typ, ident, payload):
        while True:
            t, i, p = self.recv()
            if t not in (4, 5):
                break
        assert (t, i, p) == (typ, ident, payload), (t, i, p)

    def init(self):
        self.send(0, payload=struct.pack('<64sI', b'LabKVM independent boundary peer', 0x72), hello=True)
        t, i, p = self.recv(True)
        assert t == 0 and i == 0 and len(p) >= 68 and struct.unpack_from('<I', p, 64)[0] & 0x72 == 0x72
        t, i, p = self.recv()
        assert t == 5 and len(p) == 160
        t, i, p = self.recv()
        assert t == 4 and len(p) == 132
        t, i, p = self.recv()
        assert t == 1 and len(p) == 10
        self.send(3)  # real preconfiguration reset, not a local fake
        self.send(7, 1 << 32)
        self.expect(8, 1 << 32, b'\x00\x00')

    def descriptor(self, ident):
        self.send(100, ident, struct.pack('<BBBBHHH', 128, 6, 128, 0, 0x100, 0, 18))
        t, i, p = self.recv()
        assert t == 100 and i == ident and len(p) == 28 and p[3] == 0
        assert p[10:12] == b'\x12\x01'


def run_case(work, case):
    r = work / 'results' / ('boundary-' + case)
    env = dict(os.environ, PYTHONPATH=f'{work}/src/host:{work}/upstream/tools:{work}/wheels',
               PATH=f'{work}/tools/usr/bin:{work}/tools/usr/sbin:' + os.environ['PATH'],
               ESP_EMU_DISABLE_AUTOUPDATES='1')
    subprocess.run([sys.executable, work / 'setup.py', r], check=True, env=env, stdout=subprocess.DEVNULL)
    reserved = []
    for _ in range(3):
        s = socket.socket(); s.bind(('127.0.0.1', 0)); reserved.append(s)
    hp, up, rp = [s.getsockname()[1] for s in reserved]
    for s in reserved:
        s.close()
    commands = [
        [work / 'emu/esp-emu-1.3.0-x86_64-unknown-linux-gnu/esp-emu', '--chip', 'esp32s3',
         '--firmware', r / 'flash.bin', '--sd', f'{r}/sd.img,cs=13', '--net',
         f'user,restrict=yes,net=192.168.4.0/24,hostfwd=tcp:127.0.0.1:{hp}-:443',
         '--wifi-ssid', 'labkvm-sim', '--wifi-password', 'synthetic-only-12345', '--wifi-auth', 'wpa2-psk',
         '--cosim-tcp', f'127.0.0.1:{up}', '--usb-host', 'builtin', '--timeout', '120s'],
        [sys.executable, '-u', work / 'usbredir_probe.py', str(up), str(rp)],
    ]
    procs = []
    try:
        for name, cmd in zip(('emu', 'bridge'), commands):
            with (r / (name + '.log')).open('w') as log:
                procs.append(subprocess.Popen(cmd, cwd=r, env=env, stdin=subprocess.DEVNULL,
                                              stdout=log, stderr=subprocess.STDOUT))
        for _ in range(50):
            assert all(p.poll() is None for p in procs), 'simulator exited before peer connected'
            try:
                sock = socket.create_connection(('127.0.0.1', rp), timeout=1)
                break
            except OSError:
                time.sleep(.2)
        else:
            raise TimeoutError('bridge listener')
        with sock:
            sock.settimeout(30)
            peer = Peer(sock); peer.init()
            ident = (1 << 32) + 1
            peer.descriptor(ident)
            if case == 'configured-reset':
                # Late cancel of a completed GET_DESCRIPTOR is safe; then
                # configure through the dedicated usbredir state transition.
                peer.send(21, ident)
                peer.send(6, ident + 1, b'\x01')
                peer.expect(8, ident + 1, b'\x00\x01')
                peer.send(7, ident + 2)
                peer.expect(8, ident + 2, b'\x00\x01')
                peer.send(3)
                reason = 'unsupported configured reset'
            elif case == 'reused-cancel':
                # Reuse the completed descriptor ID for another operation.
                # Cancellation must not be grandfathered by the older read.
                peer.send(7, ident)
                peer.expect(8, ident, b'\x00\x00')
                peer.send(21, ident)
                reason = 'cannot safely cancel'
            elif case.startswith('raw-'):
                # Refuse state changes regardless of direction/recipient bits.
                rt,req,value,index = {'raw-config':(0,9,1,0),'raw-config-in':(0x80,9,1,0),
                                      'raw-address-in':(0x80,5,1,0),'raw-interface-in':(0x81,11,0,0),
                                      'raw-config-other':(0x81,9,1,0)}[case]
                peer.send(100, ident + 1, struct.pack('<BBBBHHH', rt&128, req, rt, 0, value, index, 0))
                reason = 'dedicated state transition'
            else:
                raise AssertionError(case)
            peer.expect(2, 0, b'')
        assert procs[1].wait(timeout=10) != 0, 'bridge falsely reported success'
        log = (r / 'bridge.log').read_text()
        assert 'FAIL CLOSED:' in log and reason in log, log[-1000:]
        assert log.count('real attach reset after reclaim') == 1
        assert (r / 'emu.log').read_text().count('ESP-ROM:esp32s3') == 1
        result = {'case': case, 'pass': True, 'reason': reason, 'bridge_exit': procs[1].returncode}
        (r / 'verified.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result), flush=True)
    finally:
        for proc in reversed(procs):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work', required=True, type=Path)
    p.add_argument('--case', choices=('configured-reset', 'reused-cancel', 'raw-config', 'raw-config-in', 'raw-address-in', 'raw-interface-in', 'raw-config-other'), action='append')
    a = p.parse_args()
    if not __debug__:
        p.error('assertions must be enabled')
    for case in a.case or ('configured-reset', 'reused-cancel', 'raw-config', 'raw-config-in', 'raw-address-in', 'raw-interface-in', 'raw-config-other'):
        run_case(a.work.resolve(strict=True), case)


if __name__ == '__main__':
    main()
