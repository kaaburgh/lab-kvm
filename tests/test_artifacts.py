from pathlib import Path
import tempfile
import unittest
from lab_kvm import image

class ArtifactTests(unittest.TestCase):
    def test_strict_names(self):
        for names in [["../BAD.TXT"],["*.TXT"],["RESULT.JSON"],["REPORT.TXT"],
                      ["X.EFI"],["X.NSH"],["result.txt"],["A.TXT","A.TXT"],["/A.TXT"]]:
            with self.assertRaises(image.ImageError):image.validate_artifact_names(names)
        self.assertEqual(image.validate_artifact_names(["RESULT.TXT","DUMP.BIN"]),("RESULT.TXT","DUMP.BIN"))
    def test_publication_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"out"
            results=image._publish_artifacts(out,{"RESULT.TXT":b"test","EMPTY.TXT":b""})
            self.assertEqual((out/"RESULT.TXT").read_bytes(),b"test")
            self.assertEqual(results[1]["bytes"],0)
            with self.assertRaises(FileExistsError):image._publish_artifacts(out,{"RESULT.TXT":b"bad"})
            self.assertEqual((out/"RESULT.TXT").read_bytes(),b"test")
