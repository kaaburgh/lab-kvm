"""MOCK parser checks, not USB/guest runtime evidence."""
import unittest
from ovmf_hid_test import parse_hid_reports

P='0000040000000000'
N='0'*16

class ReportsTest(unittest.TestCase):
    def test_duplicates_preserved(self):
        self.assertEqual(parse_hid_reports(''),[])
        self.assertEqual(parse_hid_reports(P+'\n'+N+'\n'+P+'\n'),[P,N,P])

    def test_malformed_records_rejected(self):
        for log in (P+'request\n',P+N+'\n','short\n',P+'\n\n','00000g0000000000\n'):
            with self.subTest(log=log):
                with self.assertRaises(AssertionError):
                    parse_hid_reports(log)

if __name__=='__main__':
    unittest.main()
