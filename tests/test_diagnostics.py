import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from lab_kvm import diagnostics as d, control
from lab_kvm.trace import operation

BOOT="a"*32
SERIAL="123456789abc"
def event(seq):
    return {"seq":seq,"us":seq*10,"event":"boot" if seq==1 else "storage.idle","generation":0,"value":0}
def page(after,latest,oldest=1,boot=BOOT):
    lost=max(0,oldest-1-after)
    events=[event(n) for n in range(after+lost+1,min(latest,after+lost+16)+1)]
    return {"version":1,"serial":SERIAL,"boot_id":boot,"oldest":oldest,"latest":latest,
            "lost":lost,"next":after+lost+len(events),"uptime_us":latest*10,
            "heap_free":100,"heap_min":90,"events":events}
class Diagnostics(unittest.TestCase):
    def test_validate_and_reject(self):
        self.assertEqual(d.validate_page(page(0,30),0)["next"],16)
        for key,value in (("lost",1),("next",15),("oldest",0),("heap_min",101),("version",True)):
            p=page(0,30);p[key]=value
            with self.assertRaises(control.ControlError):d.validate_page(p,0)
        p=page(0,30);p["events"][0]["event"]="untrusted string"
        with self.assertRaises(control.ControlError):d.validate_page(p,0)
        p=page(0,30);p["events"][1]["seq"]=1
        with self.assertRaises(control.ControlError):d.validate_page(p,0)
    def test_snapshot_high_water_mark(self):
        with patch.object(control,"request",return_value={"boot_id":BOOT,"serial":SERIAL}),patch.object(d,"page",side_effect=[page(0,20),page(16,25)]):
            meta,events=d.collect("x",None,None)
        self.assertEqual(meta["through"],20);self.assertEqual(len(events),20);self.assertEqual(meta["lost"],0)
    def test_wrap_and_boot_change(self):
        with patch.object(control,"request",return_value={"boot_id":BOOT,"serial":SERIAL}),patch.object(d,"page",side_effect=[page(0,520,9),page(24,1040,529)]):
            meta,events=d.collect("x",None,None)
        self.assertEqual(len(events)+meta["lost"],520)
        with patch.object(control,"request",return_value={"boot_id":BOOT,"serial":SERIAL}),patch.object(d,"page",side_effect=[page(0,20),page(16,25,boot="b"*32)]):
            with self.assertRaises(control.ControlError):d.collect("x",None,None)
        with self.assertRaises(control.ControlError):d.collect("x",None,None,after=1)
    def test_private_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"trace.jsonl";meta={"boot_id":BOOT}
            d.save(out,meta,[event(1)])
            self.assertEqual(out.stat().st_mode&0o777,0o600)
            self.assertEqual(len(out.read_text().splitlines()),2)
            with self.assertRaises(FileExistsError):d.save(out,meta,[])
    def test_trace_no_secrets_and_failure_unchanged(self):
        @operation("control")
        def fn(url,ca,token_file,path,body=None):
            if path=="/v1/key":raise control.ControlError("SECRET")
            return {"boot_id":BOOT,"storage":"idle","token":"SECRET"}
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"host.jsonl"
            with patch.dict(os.environ,{"LABKVM_TRACE_FILE":str(path)}):
                self.assertEqual(fn("SECRET","SECRET","SECRET","/v1/status")["storage"],"idle")
                with self.assertRaises(control.ControlError):
                    fn("SECRET",None,None,"/v1/key",{"boot_id":BOOT,"usage":99,"secret":"SECRET"})
            data=path.read_text();self.assertNotIn("SECRET",data);self.assertNotIn("usage",data)
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            rows=[json.loads(line) for line in data.splitlines()]
            self.assertEqual([r.get("outcome") for r in rows],[None,"ok",None,"error"])
            # Bad file permission must not suppress a successful operation.
            path.chmod(0o644)
            with patch.dict(os.environ,{"LABKVM_TRACE_FILE":str(path)}):
                self.assertEqual(fn("SECRET",None,None,"/v1/status")["storage"],"idle")
if __name__=="__main__":unittest.main()
