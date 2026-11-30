from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock
from lab_kvm import storage,control

class StorageTests(unittest.TestCase):
    def test_identity(self):
        for boot,g in [("bad",1),("a"*32,0),("a"*32,0x10000000)]:
            with self.assertRaises(control.ControlError):storage.identity(boot,g)
    @patch.object(storage,"SUPPORTED_IMAGE_SIZES",(1024,2048))
    def test_upload_and_no_replay(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.img";p.write_bytes(b"a"*1024)
            con=MagicMock();con.sock=None
            res=con.getresponse.return_value;res.status=200;res.read.return_value=b'{"storage":"staged"}'
            with patch.object(control,"connection",return_value=(con,"a"*64)):
                self.assertEqual(storage.upload("https://x",p,p,"b"*32,1,p)["storage"],"staged")
                self.assertEqual(con.send.call_args.args[0],b"a"*1024)
                con.getresponse.side_effect=TimeoutError
                with self.assertRaises(control.ControlError):storage.upload("https://x",p,p,"b"*32,2,p)
                self.assertEqual(con.putrequest.call_count,2)
    @patch.object(storage,"SUPPORTED_IMAGE_SIZES",(1024,2048))
    def test_download_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"returned.img"
            con=MagicMock();con.sock=None;res=con.getresponse.return_value
            res.status=200
            res.getheader.side_effect=lambda n: {"X-LabKVM-Boot-Id":"b"*32,"X-LabKVM-Generation":"1","X-LabKVM-Image-Bytes":"1024"}[n]
            with patch.object(control,"connection",return_value=(con,"a"*64)):
                with self.assertRaises(control.ControlError):storage.download("https://x",p,p,"b"*32,1,p,expected_bytes=2048)
                self.assertFalse(p.exists())
                res.read.side_effect=[b"a"*512,b""]
                with self.assertRaises(control.ControlError):storage.download("https://x",p,p,"b"*32,1,p)
                self.assertFalse(p.exists())
                res.read.side_effect=[b"a"*1024,b""]
                self.assertEqual(storage.download("https://x",p,p,"b"*32,1,p)["bytes"],1024)
                self.assertEqual(p.read_bytes(),b"a"*1024)
                with self.assertRaises(control.ControlError):storage.download("https://x",p,p,"b"*32,1,p)
                self.assertEqual(list(Path(td).iterdir()),[p])
