import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from lab_kvm import flash_plan, bundle

class FlashPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)
        self.nvs=self.d/"nvs.bin";self.journal=self.d/"journal.bin"
        for p,c in ((self.nvs,b"a"),(self.journal,b"b")):
            p.write_bytes(c*0x6000);p.chmod(0o600)
        self.receipt={"files":{Path(p).name:{"bytes":32,"sha256":"a"*64} for p in bundle.FLASH_FILES.values()}}
        for obj,name,value in ((flash_plan.bundle,"verify",self.receipt),
                               (flash_plan.backup,"verify",{"bytes":0x1000000,"sha256":"b"*64})):
            m=patch.object(obj,name,return_value=value);m.start();self.addCleanup(m.stop)
    def plan(self,**kwargs):
        return flash_plan.plan(self.d,"c"*40,self.d/"a",self.d/"b",self.nvs,self.journal,**kwargs)
    def test_map(self):
        r=self.plan(initial_device=True)
        self.assertEqual([x["offset"] for x in r["ranges"]],[0,0x8000,0x9000,0x10000,0x410000])
        self.assertFalse(r["hardware_approved"])
        self.assertFalse(r["nvs_semantics_verified"])
        self.assertEqual(r["ranges"][2]["sha256"],hashlib.sha256(self.nvs.read_bytes()).hexdigest())
    def test_initial_required(self):
        with self.assertRaises(ValueError):self.plan()
    def test_nvs_alias_blank_or_permissions(self):
        self.journal.write_bytes(self.nvs.read_bytes())
        with self.assertRaises(ValueError):self.plan(initial_device=True)
        self.journal.write_bytes(b"\xff"*0x6000)
        with self.assertRaises(ValueError):self.plan(initial_device=True)
        self.journal.write_bytes(b"b"*0x6000);self.journal.chmod(0o644)
        with self.assertRaises(ValueError):self.plan(initial_device=True)
