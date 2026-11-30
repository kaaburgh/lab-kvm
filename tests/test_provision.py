import http.server
import json
import os
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from lab_kvm import control, provision


class ProvisionTests(unittest.TestCase):
    def test_san_validation(self):
        self.assertEqual(provision.san("127.0.0.1"),"IP:127.0.0.1")
        self.assertEqual(provision.san("labkvm.local"),"DNS:labkvm.local")
        for bad in ("", "evil\nCN=x", "-x", "example.com/path", "example.com,IP:1.2.3.4"):
            with self.assertRaises(provision.ProvisionError):
                provision.san(bad)

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_PROVISION")=="1","IDF provisioning integration")
    def test_initial_media_journal(self):
        gen=Path(os.environ["IDF_PATH"])/"components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"media-nvs.bin"
            with self.assertRaises(provision.ProvisionError):
                provision.new_media_journal(out,gen,new_device=False)
            result=provision.new_media_journal(out,gen,new_device=True)
            self.assertEqual(result["initial_generation"],0)
            self.assertEqual(out.stat().st_size,0x6000)
            self.assertEqual(out.stat().st_mode&0o777,0o600)
            with self.assertRaises(provision.ProvisionError):
                provision.new_media_journal(out,gen,new_device=True)

    @unittest.skipUnless(os.environ.get("LABKVM_TEST_PROVISION")=="1","IDF provisioning integration")
    def test_real_nvs_and_tls(self):
        # Synthetic credentials, never printed or uploaded. Capture temporary
        # key solely inside the test hook to exercise the real HTTPS client.
        gen=Path(os.environ["IDF_PATH"])/"components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            original=provision._run
            def wrapped(args,cwd):
                original(args,cwd)
                if (cwd/"device-key.pem").exists():
                    (d/"server-key.pem").write_bytes((cwd/"device-key.pem").read_bytes())
                    (d/"server-key.pem").chmod(0o600)
            out=d/"private"
            with patch.object(provision,"_run",side_effect=wrapped):
                result=provision.provision("LABKVM_CI_TEST","dummy-passphrase","127.0.0.1",out,gen)
            self.assertEqual(result["nvs_bytes"],0x6000)
            self.assertEqual((out/"nvs.bin").stat().st_size,0x6000)
            self.assertEqual({p.name for p in out.iterdir()},{"device.pem","token.txt","nvs.bin"})
            self.assertEqual(out.stat().st_mode&0o777,0o700)
            self.assertEqual((out/"token.txt").stat().st_mode&0o777,0o600)
            self.assertEqual((out/"nvs.bin").stat().st_mode&0o777,0o600)
            expected="Bearer "+(out/"token.txt").read_text().strip()
            class Handler(http.server.BaseHTTPRequestHandler):
                def log_message(self,*args): pass
                def do_GET(self):
                    if self.headers.get("Authorization")!=expected:
                        self.send_error(401);return
                    data=b'{"version":1,"armed":false}'
                    self.send_response(200);self.send_header("Content-Length",str(len(data)))
                    self.end_headers();self.wfile.write(data)
            server=http.server.HTTPServer(("127.0.0.1",0),Handler)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(out/"device.pem",d/"server-key.pem")
            server.socket=ctx.wrap_socket(server.socket,server_side=True)
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                port=server.server_port
                self.assertEqual(control.request(f"https://127.0.0.1:{port}",out/"device.pem",
                                 out/"token.txt","/v1/status")["armed"],False)
                with self.assertRaises(control.ControlError):
                    control.request(f"https://localhost:{port}",out/"device.pem",
                                    out/"token.txt","/v1/status")
                bad=d/"bad-token";bad.write_text("0"*64);bad.chmod(0o600)
                with self.assertRaises(control.ControlError):
                    control.request(f"https://127.0.0.1:{port}",out/"device.pem",bad,"/v1/status")
            finally:
                server.shutdown();server.server_close();t.join(5)
            with self.assertRaises(provision.ProvisionError):
                provision.provision("LABKVM_CI_TEST","dummy-passphrase","127.0.0.1",out,gen)


if __name__=="__main__":
    unittest.main()
