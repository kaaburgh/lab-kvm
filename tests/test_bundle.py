import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from lab_kvm import bundle

COMMIT="a"*40

class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name)
        self.build=self.d/"build"
        (self.build/"bootloader").mkdir(parents=True)
        (self.build/"partition_table").mkdir()
        (self.build/"bootloader/bootloader.bin").write_bytes(b"\xe9"+b"a"*63)
        (self.build/"labkvm.bin").write_bytes(b"\xe9"+b"b"*127)
        table=b"".join(struct.pack("<2sBBII16sI",b"\xaa\x50",t,sub,offset,size,label.encode(),flags)
                       for label,t,sub,offset,size,flags in bundle.PARTITIONS)
        table+=b"\xeb\xeb"+b"\xff"*14+hashlib.md5(table,usedforsecurity=False).digest()
        self.table=table+b"\xff"*(0xc00-len(table))
        (self.build/"partition_table/partition-table.bin").write_bytes(self.table)
        self.args={"flash_files":{hex(k):v for k,v in bundle.FLASH_FILES.items()}}
        (self.build/"flasher_args.json").write_text(json.dumps(self.args))
        self.config=self.d/"sdkconfig";self.config.write_text('CONFIG_IDF_TARGET="esp32s3"\nCONFIG_ESPTOOLPY_FLASHSIZE_16MB=y\nCONFIG_LABKVM_TEMBED_PLUS_MANAGED_SD=y\nCONFIG_PARTITION_TABLE_CUSTOM=y\nCONFIG_ESP_CONSOLE_NONE=y\nCONFIG_BOOTLOADER_LOG_LEVEL_NONE=y\n')
        self.lock=self.d/"lock";self.lock.write_text("test lock")
        self.csv=self.d/"partitions.csv";self.csv.write_text("fixture")
        self.out=self.d/"artifact"

    def create(self):
        return bundle.create(self.build,self.config,self.lock,self.csv,self.out,COMMIT)

    def test_roundtrip_tamper_and_identity(self):
        self.assertTrue(self.create()["managed_sd"])
        self.assertFalse(bundle.verify(self.out,COMMIT)["hardware_approved"])
        with self.assertRaises(ValueError):bundle.verify(self.out,"b"*40)
        with self.assertRaises(ValueError):self.create()
        (self.out/"labkvm.bin").write_bytes(b"\xe9"+b"c"*127)
        with self.assertRaises(ValueError):bundle.verify(self.out,COMMIT)

    def test_wrong_config(self):
        self.config.write_text(self.config.read_text().replace("MANAGED_SD=y","MANAGED_SD=n"))
        with self.assertRaises(ValueError):self.create()
        self.assertFalse(self.out.exists())

    def test_wrong_partition(self):
        table=bytearray(self.table);table[5]^=1
        (self.build/"partition_table/partition-table.bin").write_bytes(table)
        with self.assertRaises(ValueError):self.create()

    def test_wrong_flash_map(self):
        self.args["flash_files"]["0x9000"]="secret.bin"
        (self.build/"flasher_args.json").write_text(json.dumps(self.args))
        with self.assertRaises(ValueError):self.create()

    def test_extra_file_rejected(self):
        self.create()
        (self.out/"secret.bin").write_bytes(b"not permitted")
        with self.assertRaises(ValueError):bundle.verify(self.out,COMMIT)
