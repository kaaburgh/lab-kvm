from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from lab_kvm.control import ControlError, request


class ControlTests(unittest.TestCase):
    def test_requires_https_and_private_token(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"token"
            p.write_text("0"*64)
            p.chmod(0o644)
            with self.assertRaises(ControlError):
                request("http://device", p, p, "/v1/status")
            with self.assertRaises(ControlError):
                request("https://device", p, p, "/v1/status")

    def test_no_retry_and_no_redirect(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"token"
            p.write_text("0"*64)
            p.chmod(0o600)
            with patch("lab_kvm.control.ssl.create_default_context"), patch(
                    "lab_kvm.control.http.client.HTTPSConnection") as ctor:
                con = ctor.return_value
                con.getresponse.side_effect = TimeoutError
                with self.assertRaises(ControlError):
                    request("https://device", p, p, "/v1/key", {"seq":1})
                self.assertEqual(con.request.call_count,1)
                con.getresponse.side_effect = None
                con.getresponse.return_value.status = 302
                con.getresponse.return_value.read.return_value = b"{}"
                with self.assertRaises(ControlError):
                    request("https://device", p, p, "/v1/arm", {"lease_ms":2000})
                self.assertEqual(con.request.call_count,2)
                self.assertEqual(con.close.call_count,2)

    def test_response(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"token"
            p.write_text("0"*64)
            p.chmod(0o600)
            with patch("lab_kvm.control.ssl.create_default_context"), patch(
                    "lab_kvm.control.http.client.HTTPSConnection") as ctor:
                con = ctor.return_value
                con.getresponse.return_value.status = 200
                con.getresponse.return_value.read.return_value = b'{"armed":false}'
                self.assertEqual(request("https://device",p,p,"/v1/status"),{"armed":False})
                self.assertEqual(con.request.call_args.args[:2],("GET","/v1/status"))


if __name__ == "__main__":
    unittest.main()
