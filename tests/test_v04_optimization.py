"""Streaming and necessary-detector-gate regressions using only synthetic data."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from leakbench.discovery import recognize, PRIVACY_LIMITS
from leakbench.sanitize import Patcher, Blocked, sanitize_copy, _patch_xml
from leakbench.verify import verify
from leakbench.xlsxpkg import build_parts, zip_bytes

EMAIL="synthetic-streaming@example.invalid"


def make(path,cells):
    path.write_bytes(zip_bytes(build_parts({"sheets":[{"name":"Data","cells":cells}]})))
    return path


class Streaming(unittest.TestCase):
    def test_streamed_cells_release_tree_and_preserve_bytes(self):
        n=2000
        cells=b"".join(b'<row r="'+str(i).encode()+b'"><c r="A'+str(i).encode()+b'" t="inlineStr"><is><t>normal</t></is></c></row>' for i in range(1,n+1))
        data=b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+cells+b'</sheetData></worksheet>'
        sizes=[]
        def consume(p,nodes):
            sizes.append(len(p.nodes))
            for node in nodes:
                if node.tag=="t" and node.parent and node.parent.parent and node.parent.parent.attrs.get("r")=="A1000":
                    p.leaf(node,"masked")
        parser=Patcher(data,PRIVACY_LIMITS,stream="worksheet",consume=consume)
        self.assertLess(max(sizes),20)
        expected=data.replace(b'<c r="A1000" t="inlineStr"><is><t>normal</t>',b'<c r="A1000" t="inlineStr"><is><t>masked</t>',1)
        self.assertEqual(parser.done(),expected)

    def test_streamed_shared_strings_release_tree(self):
        data=b"<sst>"+2000*b"<si><r><t>x</t></r><r><t>y</t></r></si>"+b"</sst>"
        sizes=[]
        parser=Patcher(data,PRIVACY_LIMITS,stream="sst",consume=lambda p,n:sizes.append(len(p.nodes)))
        self.assertEqual(len(sizes),2000)
        self.assertLess(max(sizes),12)
        self.assertEqual(parser.done(),data)

    def test_lazy_quoted_attribute_span(self):
        data=b"""<root><node a="before > secret after" b='keep &amp; unchanged'>other</node></root>"""
        p=Patcher(data,PRIVACY_LIMITS)
        n=next(n for n in p.nodes if n.tag=="node")
        p.attr(n,"a","before > masked after")
        self.assertEqual(p.done(),data.replace(b'before > secret after',b'before &gt; masked after'))

    def test_partial_stream_parse_failure(self):
        data=b'<worksheet><sheetData><row><c><v>123</v></c></row><row><c></sheetData></worksheet>'
        consumed=[]
        with self.assertRaises(Blocked):
            Patcher(data,PRIVACY_LIMITS,stream="worksheet",consume=lambda p,n:consumed.append(len(n)))
        self.assertGreater(len(consumed),0)

    def test_unchanged_mutator_cannot_bypass_postcheck(self):
        with tempfile.TemporaryDirectory() as d:
            src=make(Path(d)/"in.xlsx",[("A1",("inline",EMAIL))])
            out=Path(d)/"out.xlsx"
            def ineffective_patch(name,data,*args,**kwargs):
                # Simulate a mutator bug even when the independent pre-read succeeded.
                return data
            with patch("leakbench.sanitize._patch_xml",side_effect=ineffective_patch):
                result=sanitize_copy(src,out,[("known",EMAIL)],auto=False)
            self.assertEqual(result["exit_code"],2)
            self.assertFalse(out.exists())

    def test_encoded_drawing_runs_independent_readback(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);src=make(d/"in.xlsx",[("A1",("inline","normal"))])
            drawing=d/"drawing.xlsx"
            # An encoded sensitive literal is split across drawing text runs. It
            # must hit the known reader after percent decoding the joined paragraph.
            escaped=EMAIL.replace("@","%40")
            with zipfile.ZipFile(src) as zin,zipfile.ZipFile(drawing,"w") as zout:
                for info in zin.infolist():
                    data=zin.read(info)
                    if info.filename=="[Content_Types].xml":
                        data=data.replace(b"</Types>",b'<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
                    zout.writestr(info,data)
                xml=f'<x xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>{escaped[:10]}</a:t></a:r><a:r><a:t>{escaped[10:]}</a:t></a:r></a:p></x>'
                zout.writestr("xl/drawings/drawing1.xml",xml)
            out=d/"out.xlsx"
            r=sanitize_copy(drawing,out,[("known",EMAIL)],auto=False)
            self.assertEqual(r["verdict"],"SANITIZED",r)
            self.assertEqual(r["counts"]["rich_text_units"],1)
            with zipfile.ZipFile(out) as z:
                self.assertNotIn(escaped.encode(),z.read("xl/drawings/drawing1.xml"))

    def test_mixed_streamed_cells_and_late_sheet_attributes(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d);src=make(d/"original.xlsx",[("A1",("inline","before "+EMAIL+" after")),
                                                 ("A2",("rich",[EMAIL[:6],EMAIL[6:]])),
                                                 ("A100",("n","42"))])
            altered=d/"with-meta.xlsx"
            with zipfile.ZipFile(src) as zin, zipfile.ZipFile(altered,"w") as zout:
                for info in zin.infolist():
                    data=zin.read(info)
                    if info.filename=="xl/worksheets/sheet1.xml":
                        addition=f'<dataValidations count="1"><dataValidation sqref="A1" prompt="prefix &gt; {EMAIL} suffix"/></dataValidations><headerFooter><oddHeader>{EMAIL}</oddHeader></headerFooter>'.encode()
                        data=data.replace(b"</worksheet>",addition+b"</worksheet>")
                    zout.writestr(info,data)
            out=d/"out.xlsx"
            r=sanitize_copy(altered,out,[("known",EMAIL)],auto=False)
            self.assertEqual(r["verdict"],"SANITIZED",r)
            self.assertEqual(verify(out,[("known",EMAIL)],strict=True)["verdict"],"CLEAN")
            with zipfile.ZipFile(out) as z:
                sheet=z.read("xl/worksheets/sheet1.xml")
                self.assertIn(b"prefix &gt; REDACTED suffix",sheet)
                self.assertIn(b'<c r="A100"><v>42</v></c>',sheet)


class RecognitionGates(unittest.TestCase):
    def test_every_credential_prefix_reaches_existing_pattern(self):
        cases=(
            ("aws_access_key","AKIA"+"X"*16),("aws_access_key","ASIA"+"X"*16),
            ("github_token","ghp_"+"X"*36),("github_token","gho_"+"X"*36),
            ("github_token","ghu_"+"X"*36),("github_token","ghs_"+"X"*36),
            ("github_token","ghr_"+"X"*36),("github_token","github_pat_"+"X"*40),
            ("openai_anthropic_key","sk-"+"X"*24),("google_api_key","AIza"+"X"*35),
            ("slack_token","xoxb-"+"X"*12),("stripe_key","rk_test_"+"X"*16),
            ("jwt","eyJ"+"X"*8+"."+"X"*8+"."+"X"*8),
            ("email",EMAIL),("credential","Bearer "+"X"*12),
            ("credential","password=synthetic-not-real"),
            ("credential","https://someone:synthetic-not-real@example.invalid"),
            ("tw_landline","(02) 1234-0000"),("nanp_phone_candidate","+1 202-555-0100"),
            ("person_name_context","姓名：測試甲"),("address_context","地址:虛構測試路123號"),
        )
        for kind,text in cases:
            with self.subTest(kind=kind):
                self.assertIn(kind,[k for k,_ in recognize(text)])

    def test_encoded_variants_not_short_circuited(self):
        for value in (EMAIL.replace("@","%40"),EMAIL.replace("@","_x0040_")):
            self.assertIn(("email",EMAIL),list(recognize(value)))
