"""MOCK negative controls; actual firmware evidence is collected separately."""
import json
from pathlib import Path
import tempfile
import unittest
from verify_device_events import EXPECTED, verify_generation, verify_interrupted_eject


def log(names):
    return {"boot_id":"a"*32,"last_seq":len(names),"overwritten":0,"stack_min_free":2048,
            "events":[{"seq":i,"generation":1,"event":name}
                      for i,name in enumerate(names,1)]}


class EventTests(unittest.TestCase):
    def check_generation(self,names,modify=lambda x:None):
        with tempfile.TemporaryDirectory() as d:
            snapshot=log(names)
            modify(snapshot)
            (Path(d)/"device-events.jsonl").write_text(json.dumps({"snapshot":snapshot})+"\n")
            return verify_generation(d,1,require_stack=True)

    def test_nominal(self):
        self.check_generation(EXPECTED)

    def test_duplicate_dirty_clean_callback(self):
        for name in ("journal.dirty","journal.clean","msc.eject-complete-cb"):
            names=list(EXPECTED);names.insert(names.index(name),name)
            with self.subTest(name=name), self.assertRaises(AssertionError):
                self.check_generation(names)

    def test_extra_event_between_callback_and_clean(self):
        names=list(EXPECTED);names.insert(names.index("journal.clean"),"unexpected")
        with self.assertRaises(AssertionError):
            self.check_generation(names)

    def test_abort_or_reset_in_export_window(self):
        for name in ("msc.eject-aborted","usb.reset-or-unplug"):
            names=list(EXPECTED);names.insert(names.index("msc.eject-request"),name)
            with self.subTest(name=name),self.assertRaises(AssertionError):
                self.check_generation(names)
        with self.assertRaises(AssertionError):
            self.check_generation(names,lambda s:s["events"][names.index("usb.reset-or-unplug")].update(generation=0))

    def test_interrupted_eject(self):
        names=EXPECTED[:EXPECTED.index("msc.eject-complete-cb")]
        verify_interrupted_eject(log(names),1,"a"*32)
        for invalid in (names[:-1],names+("msc.eject-complete-cb",),names+("journal.clean",),names+("returned",)):
            with self.subTest(invalid=invalid),self.assertRaises(AssertionError):
                verify_interrupted_eject(log(invalid),1,"a"*32)
        with self.assertRaises(AssertionError):
            verify_interrupted_eject(log(names),1,"b"*32)

    def test_missing_stack_and_gap(self):
        with self.assertRaises(AssertionError):
            self.check_generation(EXPECTED,lambda s:s.pop("stack_min_free"))
        with self.assertRaises(AssertionError):
            self.check_generation(EXPECTED,lambda s:s["events"][0].update(seq=9))


if __name__=="__main__":
    unittest.main()
