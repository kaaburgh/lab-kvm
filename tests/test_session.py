from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from lab_kvm import session,control

SERIAL="012345abcdef"
BOOT="a"*32
SIZE=4*1024*1024
DIGEST="b"*64
OUT="c"*64
REPORT="d"*64

class FakeController:
    def __init__(self):
        self.g=0;self.m=0;self.size=0;self.phase="idle";self.calls=[];self.boot=BOOT
        self.fail_upload=False;self.fail_report=False;self.change_boot=False
    def request(self,url,ca,token,path,body=None,timeout=5):
        if path=="/v1/status":
            if self.phase=="export-pending":self.phase="exported"
            elif self.phase=="exported":self.phase="returned";self.m=self.g
            return {"version":1,"serial":SERIAL,"boot_id":self.boot,"connected":True,"armed":False,
                    "storage":self.phase,"storage_generation":self.g,"media_generation":self.m,"storage_bytes":self.size}
        assert path=="/v1/storage/export"
        assert body=={"boot_id":BOOT,"generation":self.g}
        self.calls.append(("export",self.g));self.phase="export-pending"
        if self.change_boot:self.boot="f"*32
        return {"storage":"export-pending"}
    def upload(self,url,ca,token,boot,g,path,timeout):
        self.calls.append(("upload",g))
        self.g=g;self.size=SIZE;self.phase="staged"
        if self.fail_upload:raise control.ControlError("ambiguous response")
        return {"generation":g,"bytes":SIZE,"sha256":DIGEST,"storage":"staged"}
    def download(self,url,ca,token,boot,g,path,timeout,*,expected_bytes):
        assert self.phase=="returned" and self.m==g and expected_bytes==SIZE
        self.calls.append(("download",g));path.write_bytes(b"fixture")
        return {"generation":g,"bytes":SIZE,"sha256":OUT}
    def create(self,efi,path,nonce,**kw):
        assert kw["target_serial"]==SERIAL and kw["size_mib"]==4
        assert (kw["runner_efi"] is not None)==(kw["session_step"]==1)
        path.write_bytes(b"fixture")
        return {"bytes":SIZE,"sha256":DIGEST}
    def report(self,path,nonce,**kw):
        if self.fail_report:raise session.image.ImageError("stale report")
        result={"nonce":nonce,"status":"ok","image_sha256":OUT,"report_sha256":REPORT}
        if kw.get("artifact_names"):
            assert kw["expected_image_sha256"]==OUT
            raise session.image.ImageError("requested result missing")
        return result

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"session"
        self.fake=FakeController()
        for obj,name,fn in [(session.control,"request",self.fake.request),(session.storage,"upload",self.fake.upload),
                            (session.storage,"download",self.fake.download),(session.image,"create_image",self.fake.create),
                            (session.image,"read_report",self.fake.report),(session.time,"sleep",lambda s:None)]:
            p=patch.object(obj,name,side_effect=fn);p.start();self.addCleanup(p.stop)
        self.init()
    def init(self):
        session.initialize(self.path,"https://selected",Path("ca"),Path("token"),SERIAL,2)
    def step(self,first=True,notify=None,artifact_names=()):
        return session.step(self.path,"https://selected",Path("ca"),Path("token"),Path("probe"),
                            Path("eject"),Path("runner") if first else None,notify=notify,artifact_names=artifact_names)
    def test_two_steps(self):
        messages=[]
        self.assertEqual(self.step(notify=messages.append)["phase"],"ready")
        self.assertEqual(len(messages),1)
        self.assertEqual(self.step(False,notify=messages.append)["phase"],"complete")
        self.assertEqual(len(messages),1)
        self.assertEqual(self.fake.calls,[("upload",1),("export",1),("download",1),
                                         ("upload",2),("export",2),("download",2)])
        state=session.show(self.path);self.assertEqual(len(state["receipts"]),2)
        self.assertNotEqual(state["receipts"][0]["nonce"],state["receipts"][1]["nonce"])
        with self.assertRaises(session.SessionError):self.step(False)
    def test_ambiguous_upload_no_replay(self):
        self.fake.fail_upload=True
        with self.assertRaises(control.ControlError):self.step()
        self.assertEqual(session.show(self.path)["phase"],"inflight")
        with self.assertRaises(session.SessionError):self.step()
        self.assertEqual(self.fake.calls,[("upload",1)])
    def test_wrong_boot_after_export(self):
        self.fake.change_boot=True
        with self.assertRaises(session.SessionError):self.step()
        self.assertEqual(session.show(self.path)["phase"],"inflight")
        self.assertEqual(self.fake.calls,[("upload",1),("export",1)])
    def test_external_generation_prevents_upload(self):
        self.fake.g=1
        with self.assertRaises(session.SessionError):self.step()
        self.assertEqual(self.fake.calls,[])
    def test_wrong_report_blocks_next(self):
        self.fake.fail_report=True
        with self.assertRaises(session.image.ImageError):self.step()
        self.assertEqual(session.show(self.path)["phase"],"inflight")
        with self.assertRaises(session.SessionError):self.step(False)
        self.assertEqual(len(self.fake.calls),3)
    def test_missing_requested_result_blocks_next(self):
        with self.assertRaisesRegex(session.image.ImageError,"requested result missing"):
            self.step(artifact_names=["RESULT.TXT"])
        self.assertEqual(session.show(self.path)["phase"],"inflight")
        self.assertFalse((self.path/"artifacts-01").exists())
        with self.assertRaises(session.SessionError):self.step(False)
        self.assertEqual(len(self.fake.calls),3)

    def test_local_lock(self):
        with session._locked(self.path):
            with self.assertRaises(session.SessionError):self.step()
        self.assertEqual(self.fake.calls,[])
