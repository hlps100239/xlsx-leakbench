"""Regressions for synthetic credential recognition blind spots."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from leakbench.discovery import discover, recognize
from leakbench.data_only import export_data_only
from leakbench.sanitize import sanitize_copy
from leakbench.xlsxpkg import build_parts, zip_bytes
from zipfile import ZipFile

class CredentialHardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name)/"input.xlsx"
        self.dst = Path(self.tmp.name)/"output.xlsx"

    def workbook(self, *rows):
        cells = [(f"A{i}", ("inline", text)) for i,text in enumerate(rows,1)]
        self.src.write_bytes(zip_bytes(build_parts({"sheets":[{"name":"Sheet1","cells":cells}]})))
        return hashlib.sha256(self.src.read_bytes()).digest()

    def cleaned(self, *rows, values):
        before = self.workbook(*rows)
        d = discover(self.src)
        self.assertEqual(d["verdict"],"LEAK",d)
        r = sanitize_copy(self.src,self.dst)
        self.assertEqual(r["verdict"],"SANITIZED",r)
        with ZipFile(self.dst) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode()
            for value in values:
                self.assertNotIn(value, xml)
                self.assertNotIn(value, json.dumps(r))
        self.assertEqual(before,hashlib.sha256(self.src.read_bytes()).digest())

    def test_quoted_multitoken_and_json(self):
        self.cleaned('password="synthetic pass phrase"','"api_key": "invented other phrase"',values=["synthetic pass phrase","invented other phrase","pass phrase","other phrase"])

    def test_prefix_is_not_mask(self):
        self.cleaned("password=REDACTED-fictional","secret_key=MASKED-fictional",values=["REDACTED-fictional","MASKED-fictional"])

    def test_contextual_prefix(self):
        self.cleaned("password","REDACTED-example-credential",values=["REDACTED-example-credential"])

    def test_short_context_and_unterminated_quote_fail_closed(self):
        for text in ('password="unterminated','password=xy','"password": "'+'x'*257+'"'):
            with self.subTest(length=len(text)):
                self.workbook(text)
                self.assertFalse(discover(self.src)["coverage_complete"])
                r=sanitize_copy(self.src,self.dst)
                self.assertEqual(r["verdict"],"INCOMPLETE",r)
                self.assertFalse(self.dst.exists())

    def test_longer_jwt(self):
        token="eyJ"+"Q"*30+"."+"W"*100+"."+"E"*37
        self.cleaned(token,values=[token])

    def test_excessive_jwt_fails_closed(self):
        self.workbook("eyJ"+"Q"*258+"."+"W"*12+"."+"E"*16)
        self.assertFalse(discover(self.src)["coverage_complete"])
        self.assertEqual(sanitize_copy(self.src,self.dst)["verdict"],"INCOMPLETE")
        self.assertFalse(self.dst.exists())

    def test_data_only_uncertain_credential_refuses(self):
        self.workbook('password="unterminated')
        r=export_data_only(self.src,self.dst)
        self.assertFalse(self.dst.exists(),r)

    def test_oversized_bearer_refuses(self):
        self.workbook("Bearer "+"Q"*400)
        self.assertFalse(discover(self.src)["coverage_complete"])
        self.assertEqual(sanitize_copy(self.src,self.dst)["verdict"],"INCOMPLETE")
        self.assertFalse(self.dst.exists())

    def test_non_secret_word_prefix(self):
        self.assertNotIn(("credential","fictional"), list(recognize("notpassword=fictional")))
        self.assertEqual(list(recognize('password="REDACTED"')),[])
        self.assertIn(("credential","fictional"),list(recognize("測試密碼=fictional")))
