import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lab_kvm import session, image

BOOT="b"*32
SERIAL="012345abcdef"
SIZE=4*1024*1024


class FakeDevice:
    def __init__(self):
        self.status={"version":1,"serial":SERIAL,"boot_id":BOOT,"connected":True,"armed":False,
                     "ready":True,"storage":"idle","storage_generation":0,"media_generation":0,"storage_bytes":0}
        self.calls=[]
        self.fail=None

    def binding(self):
        return {"url":"https://test.invalid","ca_sha256":"a"*64}

    def request(self,path,body=None):
        self.calls.append(path)
        if path=="/v1/status":return dict(self.status)
        assert path=="/v1/storage/export" and self.status["storage"]=="staged"
        self.status.update(storage="export-pending")
        if self.fail=="export":raise session.SessionError("lost export response")
        return {"storage":"export-pending"}

    def upload(self,boot,generation,path):
        self.calls.append("upload")
        assert boot==BOOT
        self.status.update(storage="staged",storage_generation=generation,storage_bytes=SIZE)
        if self.fail=="upload":raise session.SessionError("lost upload response")
        return {"storage":"staged","generation":generation,"bytes":SIZE,
                "sha256":hashlib.sha256(path.read_bytes()).hexdigest()}

    def returned(self):
        self.status.update(storage="returned",media_generation=self.status["storage_generation"])

    def download(self,boot,generation,path,size):
        self.calls.append("download")
        assert boot==BOOT and size==SIZE and self.status["storage"]=="returned"
        path.write_bytes(b"output")
        return {"generation":generation,"bytes":size,"sha256":hashlib.sha256(b"output").hexdigest()}


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.d=self.root/"run"
        self.helper=self.root/"helper.efi"
        self.helper.write_bytes(b"MZhelper")
        self.device=FakeDevice()

    def init(self):
        return session.initialize(self.d,self.device,serial=SERIAL,boot_id=BOOT,count=2,
                                  first_generation=7,eject_efi=self.helper,runner_efi=self.helper,approved=True)

    @staticmethod
    def create(efi,path,nonce,**kw):
        path.write_bytes(b"input"+nonce.encode())
        return {"bytes":SIZE,"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                "efi_sha256":"f"*64}

    @staticmethod
    def report(path,nonce):
        return {"nonce":nonce,"status":"ok","image_sha256":hashlib.sha256(path.read_bytes()).hexdigest()}

    def test_two_dynamic_steps(self):
        self.init()
        with patch.object(image,"create_image",side_effect=self.create) as create,patch.object(image,"read_report",side_effect=self.report):
            a=session.submit(self.d,self.device,efi=self.helper)
            self.assertTrue(a["operator_start_required"])
            self.assertIsNotNone(create.call_args.kwargs["runner_efi"])
            self.assertEqual(session.collect(self.d,self.device)["storage"],"export-pending")
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
            self.device.returned()
            self.assertEqual(session.collect(self.d,self.device)["phase"],"ready")
            b=session.submit(self.d,self.device,efi=self.helper)
            self.assertFalse(b["operator_start_required"])
            self.assertIsNone(create.call_args.kwargs["runner_efi"])
            self.assertNotEqual(a["nonce"],b["nonce"])
            self.assertEqual(b["generation"],8)
            self.device.returned()
            self.assertEqual(session.collect(self.d,self.device)["phase"],"complete")
            self.assertEqual(self.device.calls.count("upload"),2)
            self.assertEqual(self.device.calls.count("download"),2)
            self.assertTrue((self.d/"step-02-receipt.json").is_file())
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)

    def test_ambiguous_upload_never_replayed(self):
        self.init()
        self.device.fail="upload"
        with patch.object(image,"create_image",side_effect=self.create):
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
            self.assertEqual(session.inspect(self.d)["phase"],"upload-intent")
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
            with self.assertRaises(session.SessionError):session.collect(self.d,self.device)
            self.assertEqual(self.device.calls.count("upload"),1)

    def test_ambiguous_export_never_replayed(self):
        self.init()
        self.device.fail="export"
        with patch.object(image,"create_image",side_effect=self.create):
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
            self.assertEqual(session.inspect(self.d)["phase"],"export-intent")
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
            self.assertEqual(self.device.calls.count("/v1/storage/export"),1)

    def test_reboot_wrong_generation_and_quarantine(self):
        self.init()
        with patch.object(image,"create_image",side_effect=self.create):
            session.submit(self.d,self.device,efi=self.helper)
            for field,value in (("boot_id","c"*32),("storage_generation",8),("storage","quarantined")):
                old=self.device.status[field];self.device.status[field]=value
                with self.assertRaises(session.SessionError):session.collect(self.d,self.device)
                self.device.status[field]=old
            self.assertNotIn("download",self.device.calls)

    def test_bad_report_stops(self):
        self.init()
        with patch.object(image,"create_image",side_effect=self.create),patch.object(image,"read_report",side_effect=image.ImageError("stale")):
            session.submit(self.d,self.device,efi=self.helper)
            self.device.returned()
            with self.assertRaises(image.ImageError):session.collect(self.d,self.device)
            self.assertEqual(session.inspect(self.d)["phase"],"collect-intent")
            with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)

    def test_lock_and_helper_tamper(self):
        self.init()
        with session._locked(self.d):
            with self.assertRaises(session.SessionError):session.inspect(self.d)
        (self.d/"eject.efi").write_bytes(b"MZchanged")
        with self.assertRaises(session.SessionError):session.submit(self.d,self.device,efi=self.helper)
        self.assertNotIn("upload",self.device.calls)
