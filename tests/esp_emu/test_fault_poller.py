#!/usr/bin/env python3
"""Deterministic checks for the SIM fault peer's HID lifecycle."""
import threading
import unittest
from stress_faults import UsbPeer


class FakeCosim:
    def __init__(self, outcome):
        self.outcome = outcome
        self.entered = threading.Event()
        self.release = threading.Event()
        self.closed = False

    def xfer(self, *args, **kwargs):
        self.entered.set()
        if not self.release.wait(3):
            raise TimeoutError('fixture transfer did not drain')
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome

    def close(self):
        self.closed = True
        self.release.set()


class Poller(unittest.TestCase):
    def peer(self, outcome):
        p = UsbPeer.__new__(UsbPeer)
        p.c = FakeCosim(outcome)
        p.stop = threading.Event()
        p.neutral_violation = None
        p.poll_error = None
        p.poll_completions = 0
        p.poller = threading.Thread(target=p.poll, daemon=True)
        p.poller.start()
        self.addCleanup(p.c.release.set)
        self.assertTrue(p.c.entered.wait(1))
        return p

    def test_drain_neutral_and_timeout_before_close(self):
        for outcome in ((0, bytes(8), 0), (5, b'', 0)):
            with self.subTest(outcome=outcome):
                p = self.peer(outcome)
                p.stop.set()
                p.c.release.set()
                p.stop_polling()
                self.assertEqual(p.poll_completions, 1)
                self.assertFalse(p.c.closed)  # USB claim still held
                p.close()
                self.assertTrue(p.c.closed)

    def test_unexpected_status_not_hidden_by_stop(self):
        for status in (2, 3, 4, 6):
            with self.subTest(status=status):
                p = self.peer((status, b'', 0))
                p.stop.set()
                p.c.release.set()
                with self.assertRaisesRegex(AssertionError, f'USB interrupt status {status}'):
                    p.close()
                self.assertTrue(p.c.closed)

    def test_exception_not_hidden_by_stop(self):
        p = self.peer(OSError('injected USB failure'))
        p.stop.set()
        p.c.release.set()
        with self.assertRaisesRegex(AssertionError, 'injected USB failure'):
            p.close()
        self.assertTrue(p.c.closed)

    def test_non_neutral_not_hidden_by_stop(self):
        p = self.peer((0, bytes.fromhex('0000040000000000'), 0))
        p.stop.set()
        p.c.release.set()
        with self.assertRaisesRegex(AssertionError, '0000040000000000'):
            p.close()
        self.assertTrue(p.c.closed)


if __name__ == '__main__':
    unittest.main()
