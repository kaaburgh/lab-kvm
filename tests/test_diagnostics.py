import unittest
from unittest.mock import patch
from lab_kvm import diagnostics, control

BOOT = "a"*32


def page(after, last=80, boot=BOOT):
    first=max(1,last-diagnostics.CAPACITY+1)
    events=[dict(seq=i,time_us=i,generation=1,event="staged",detail=0)
            for i in range(max(first,after+1),min(last+1,max(first,after+1)+diagnostics.PAGE))]
    return dict(version=1,boot_id=boot,first_seq=first,last_seq=last,overwritten=first-1,
                uptime_us=last,free_heap=100,min_free_heap=90,events=events)


class DiagnosticsTest(unittest.TestCase):
    def test_paged(self):
        with patch.object(diagnostics,"_page",side_effect=lambda u,c,t,a,to:page(a)):
            s=diagnostics.snapshot(None,None,None,BOOT)
        self.assertEqual([e["seq"] for e in s["events"]],list(range(1,81)))

    def test_overwrite(self):
        with patch.object(diagnostics,"_page",side_effect=lambda u,c,t,a,to:page(a,1200)):
            s=diagnostics.snapshot(None,None,None,BOOT)
        self.assertEqual(s["overwritten"],176)
        self.assertEqual(len(s["events"]),1024)

    def test_boot_changed(self):
        with patch.object(diagnostics,"_page",side_effect=[page(0),page(64,boot="b"*32)]):
            with self.assertRaises(control.ControlError):
                diagnostics.snapshot(None,None,None,BOOT)

    def test_gap(self):
        p=page(0);p["events"][1]["seq"]=7
        with patch.object(diagnostics,"_page",return_value=p):
            with self.assertRaises(control.ControlError):
                diagnostics.snapshot(None,None,None,BOOT)
