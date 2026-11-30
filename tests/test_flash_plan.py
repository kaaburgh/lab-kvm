import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from lab_kvm import flash_plan, bundle, provision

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

@unittest.skipUnless(os.environ.get("LABKVM_TEST_PLAN")=="1","actual IDF artifact and NVS generator integration")
class RealFlashPlanTests(unittest.TestCase):
    def test_actual_managed_bundle_and_generated_nvs(self):
        gen=Path(os.environ["IDF_PATH"])/"components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
        with tempfile.TemporaryDirectory(prefix="labkvm-plan-ci-") as td:
            d=Path(td)
            # Fake credentials and a synthetic nonblank flash fixture; not a
            # device backup. Never print or upload these files.
            private=d/"private"
            provision.provision("LABKVM_CI_TEST","dummy-passphrase","127.0.0.1",private,gen)
            journal=private/"media-nvs.bin"
            provision.new_media_journal(journal,gen,new_device=True)
            a,b=d/"a.bin",d/"b.bin"
            for p in (a,b):
                with p.open("xb") as f:
                    for _ in range(16):f.write(b"\x01"*(1024*1024))
                p.chmod(0o600)
            result=flash_plan.plan(Path(os.environ["LABKVM_MANAGED_ARTIFACT"]),
                                  os.environ["GITHUB_SHA"],a,b,private/"nvs.bin",journal,
                                  initial_device=True)
            self.assertEqual([x["offset"] for x in result["ranges"]],[0,0x8000,0x9000,0x10000,0x410000])
            self.assertEqual(result["ranges"][2]["bytes"],0x6000)
            self.assertFalse(result["hardware_approved"])
            self.assertFalse(result["restore_verified"])
