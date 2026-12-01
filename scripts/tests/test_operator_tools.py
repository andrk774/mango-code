import importlib.util
from pathlib import Path
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
export=module('export_backup');cli=module('mango')
class OperatorTests(unittest.TestCase):
    def test_export_idempotent_conflict_and_no_key(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'state.fernet';src.write_bytes(b'encrypted-fixture');dest=root/'external';dest.mkdir()
            first=export.publish(src,dest);self.assertFalse(first['already_present'])
            self.assertTrue(export.publish(src,dest)['already_present'])
            src.write_bytes(b'other')
            with self.assertRaises(FileExistsError):export.publish(src,dest)
            self.assertEqual((dest/'state.fernet').read_bytes(),b'encrypted-fixture')
    def test_no_plaintext_export(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'secret.key';src.write_bytes(b'key')
            with self.assertRaises(ValueError):export.publish(src,d)
    def test_cli_requires_remote_tls(self):
        for value in ['http://example.com','https://user:secret@example.com','https://example.com?token=secret']:
            with self.assertRaises(ValueError):cli.endpoint(value)
        self.assertEqual(cli.endpoint('http://localhost:8088/'),'http://localhost:8088')
if __name__=='__main__':unittest.main()
