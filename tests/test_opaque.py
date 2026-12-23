import io,json,os,pathlib,subprocess,sys,tempfile,unittest,warnings,zipfile,zlib,struct
from leakbench.opaque import inspect_opaque

MARK="SYNTHETIC-LEAK-MARKER-83427"
VALUES=[("T1",MARK)]
BASE={"[Content_Types].xml":b"<Types/>","xl/workbook.xml":b"<workbook/>"}

def zipped(items, compression=zipfile.ZIP_DEFLATED, comment=b""):
    f=io.BytesIO()
    with zipfile.ZipFile(f,"w",compression=compression) as z:
        for n,d in (items.items() if hasattr(items,"items") else items):z.writestr(n,d)
        z.comment=comment
    return f.getvalue()

def pkg(items,**kw):
    return zipped({**BASE,**items},**kw)

def kind(report,code):
    return any(e["code"]==code for e in report["events"])

class OpaqueTests(unittest.TestCase):
    def check(self,data,values=VALUES,**kw):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/(MARK+".xlsx")
            p.write_bytes(data)
            report=inspect_opaque(p,values,**kw)
            self.assertEqual(p.read_bytes(),data)
            public=json.dumps(report)
            self.assertNotIn(MARK,public)
            self.assertNotIn(d,public)
            return report

    def test_root_clean_scope(self):
        r=self.check(pkg({"xl/worksheets/sheet1.xml":b"<worksheet><v>safe</v></worksheet>"}))
        self.assertEqual(r["status"],"NO_MATCHES_IN_SCOPE")
        self.assertFalse(r["release_blocked"])
        self.assertFalse(r["scope_incomplete"])

    def test_structure_inventory(self):
        r=self.check(pkg({
            "xl/vbaProject.bin":b"non executable synthetic marker",
            "xl/activeX/activeX1.bin":b"fixture",
            "xl/embeddings/oleObject1.bin":bytes.fromhex("d0cf11e0a1b11ae1")+b"fixture",
            "xl/model/item.data":b"fixture",
            "xl/queryTables/queryTable1.xml":b"<x/>",
            "xl/connections.xml":b"<connections/>",
            "xl/externalLinks/externalLink1.xml":b"<x/>",
            "customXml/item1.xml":b"<datamashup>AAAA</datamashup>",
            "xl/threadedComments/threadedComment1.xml":b"<x/>",
            "xl/persons/person.xml":b"<x/>",
            "xl/charts/chart1.xml":b"<x/>",
            "xl/pivotCache/pivotCacheRecords1.xml":b"<x/>",
            "_xmlsignatures/sig1.xml":b"<x/>",
            "xl/printerSettings/printerSettings1.bin":b"fixture",
            "xl/worksheets/_rels/sheet1.xml.rels":b'<Relationships><Relationship Target="https://example.invalid/" TargetMode="External"/></Relationships>',
        }))
        for code in ("MACRO","ACTIVEX","EMBEDDED_OBJECT","OLE_COMPOUND_FILE","DATA_MODEL","POWER_QUERY","CONNECTION",
                     "EXTERNAL_LINK","CUSTOM_XML","ENCODED_XML_PAYLOAD","THREAD_COMMENT","PERSONS","CHART_CACHE",
                     "PIVOT_CACHE","SIGNATURE","PRINTER_SETTINGS","EXTERNAL_RELATIONSHIP"):
            self.assertTrue(kind(r,code),code)
        self.assertTrue(r["scope_incomplete"])
        self.assertTrue(r["release_blocked"])

    def test_opaque_unknown_binary_strings(self):
        from leakbench.opaque import local_auto_detector
        address="fake-private-asset@example.invalid"
        for enc in ("utf-8","utf-16-le","utf-16-be"):
            blob=bytes.fromhex("d0cf11e0a1b11ae1")+b"\xff"+address.encode(enc)+b"\xff"
            r=self.check(pkg({"xl/embeddings/object.bin":blob}),values=[],
                         detector=local_auto_detector,detector_scope="nested-and-opaque")
            self.assertTrue(kind(r,"AUTO_CANDIDATE_BINARY_STRINGS"),enc)
            self.assertTrue(kind(r,"OLE_STREAMS_NOT_DECODED"))
            self.assertTrue(r["scope_incomplete"])
            self.assertNotIn(address,json.dumps(r))

    def test_encoded_payload_known_and_unknown(self):
        import base64
        from leakbench.opaque import local_auto_detector
        address="fake-private-payload@example.invalid"
        b64=base64.b64encode((address+" "+MARK).encode()).decode()
        data=pkg({"customXml/item1.xml":("<DataMashup>"+b64+"</DataMashup>").encode()})
        r=self.check(data,detector=local_auto_detector,detector_scope="nested-and-opaque")
        self.assertTrue(kind(r,"KNOWN_VALUE_DECODED_PAYLOAD_RAW"))
        self.assertTrue(kind(r,"AUTO_CANDIDATE_DECODED_PAYLOAD_STRINGS"))
        self.assertTrue(kind(r,"ENCODED_XML_PAYLOAD_SEMANTICS_UNCHECKED"))
        self.assertTrue(r["release_blocked"])
        self.assertNotIn(address,json.dumps(r))
        self.assertNotIn(b64,json.dumps(r))

    def test_forensic_unsupported_and_bounds(self):
        from leakbench.opaque import local_auto_detector
        r=self.check(pkg({"customXml/item1.xml":b"<DataMashup>!!notbase64</DataMashup>"}))
        self.assertTrue(kind(r,"ENCODED_PAYLOAD_INVALID_OR_UNSUPPORTED"))
        r=self.check(pkg({"x.bin":b"x"*100}),limits={"forensic_part_bytes":10})
        self.assertTrue(kind(r,"FORENSIC_PART_SIZE_LIMIT"))
        r=self.check(pkg({"a.bin":b"x"*9,"b.bin":b"y"*9}),limits={"forensic_total_bytes":10})
        self.assertTrue(kind(r,"FORENSIC_TOTAL_SIZE_LIMIT"))
        r=self.check(pkg({"x.bin":b"x"*100}),limits={"forensic_run_chars":10})
        self.assertTrue(kind(r,"FORENSIC_RUN_SIZE_LIMIT"))
        r=self.check(pkg({"x.xml":b"<DataMashup>AAAA</DataMashup>"}),limits={"encoded_chars":3})
        self.assertTrue(kind(r,"ENCODED_PAYLOAD_SIZE_LIMIT"))
        r=self.check(pkg({"x.xml":b"<broken>fake-xml@example.invalid"}),values=[],
                     detector=local_auto_detector,detector_scope="nested-and-opaque")
        self.assertTrue(kind(r,"AUTO_CANDIDATE_BINARY_STRINGS"))
        self.assertTrue(kind(r,"XML_REJECTED_OR_LIMIT"))

    def test_nested_zip_xml(self):
        embedded=zipped({"[Content_Types].xml":b"<Types/>","word/document.xml":
                         ("<doc><p><t>"+MARK[:10]+"</t><t>"+MARK[10:]+"</t></p></doc>").encode()})
        r=self.check(pkg({"xl/embeddings/"+MARK+".docx":embedded}))
        self.assertTrue(kind(r,"KNOWN_VALUE_JOINED_TEXT"))
        self.assertTrue(kind(r,"KNOWN_VALUE_PART_NAME"))
        self.assertEqual(r["status"],"MATCHES_FOUND")
        self.assertEqual(r["statistics"]["archives"],2)

    def test_utf16_and_percent_encoded(self):
        encoded="".join("%"+format(ord(c),"02X") for c in MARK)
        nested=zipped({"ppt/slides/slide1.xml":
                        ("<x attr='"+encoded+"'>"+MARK+"</x>").encode("utf-16")})
        r=self.check(pkg({"xl/embeddings/a.pptx":nested}))
        self.assertTrue(kind(r,"KNOWN_VALUE_XML_TEXT"))
        self.assertTrue(kind(r,"KNOWN_VALUE_XML_ATTRIBUTE"))

    def test_nested_workbook_even_disguised(self):
        r=self.check(pkg({"xl/embeddings/opaque.bin":pkg({"xl/worksheets/sheet1.xml":("<x>"+MARK+"</x>").encode()})}))
        self.assertTrue(kind(r,"NESTED_SPREADSHEET_SEMANTIC_RULES_NOT_APPLIED"))
        self.assertEqual(r["status"],"MATCHES_FOUND")

    def test_nested_depth(self):
        nested=pkg({"a.zip":zipped({"b.zip":zipped({"c.xml":b"<x/>"})})})
        r=self.check(nested,limits={"depth":1})
        self.assertTrue(kind(r,"NESTED_DEPTH_LIMIT"))

    def test_global_decompressed_cap(self):
        data=pkg({"a.zip":zipped({"b.txt":b"a"*200}),"another.xml":b"<x/>"})
        r=self.check(data,limits={"total_bytes":100})
        self.assertEqual(r["stop_reason"],"GLOBAL_DECOMPRESSED_LIMIT")
        self.assertTrue(r["release_blocked"])

    def test_duplicate_and_unsafe_names(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for entries in (list(BASE.items())+[("same.xml",b"<x/>"),("same.xml",b"<x/>")],
                            list(BASE.items())+[("Zip.xml",b"<x/>"),("ZIP.XML",b"<x/>")],
                            list(BASE.items())+[("../escape",b"x")]):
                r=self.check(zipped(entries))
                self.assertTrue(kind(r,"ZIP_AMBIGUOUS_OR_UNSAFE_NAME"))

    def test_ratio_limit(self):
        r=self.check(pkg({"large.bin":b"a"*10000}),limits={"ratio_floor":10,"ratio":2})
        self.assertTrue(kind(r,"MEMBER_SIZE_OR_RATIO_LIMIT"))

    def test_dtd_fail_closed(self):
        r=self.check(pkg({"xl/others.xml":b'<!DOCTYPE x [<!ENTITY e "b">]><x>&e;</x>'}))
        self.assertTrue(kind(r,"XML_REJECTED_OR_LIMIT"))

    def test_archive_comment_match(self):
        r=self.check(pkg({},comment=MARK.encode()))
        self.assertTrue(kind(r,"KNOWN_VALUE_ZIP_COMMENT"))

    def test_callback_opaque_report(self):
        r=self.check(pkg({"xl/extra.xml":("<x>"+MARK+"</x>").encode()}),
                     values=(),detector=lambda t: MARK in t)
        self.assertTrue(kind(r,"AUTO_CANDIDATE_XML_TEXT"))
        r=self.check(pkg({"xl/extra.xml":b"<x>value</x>"}),values=(),
                     detector=lambda t: (_ for _ in ()).throw(RuntimeError(MARK)))
        self.assertTrue(kind(r,"DETECTOR_CALLBACK_FAILED"))

    def test_no_matcher(self):
        r=self.check(pkg({}),values=())
        self.assertEqual(r["status"],"INCOMPLETE")
        self.assertTrue(kind(r,"NO_MATCHER_CONFIGURED"))

    def test_unknown_binary(self):
        r=self.check(pkg({"xl/embeddings/blob.bin":b"\0"+MARK.encode()+b"\0"}))
        self.assertTrue(kind(r,"KNOWN_VALUE_OPAQUE_RAW"))
        self.assertTrue(kind(r,"BINARY_FORMAT_NOT_SEMANTICALLY_DECODED"))

    def test_input_not_zip(self):
        self.assertTrue(kind(self.check(b"not an archive"),"NOT_ZIP_PACKAGE"))

    def test_event_limit(self):
        r=self.check(pkg({"xl/model/blob.bin":b"fixture"}),limits={"events":1})
        self.assertEqual(r["stop_reason"],"EVENT_LIMIT")

    def test_ocr_sandbox_socket_denial(self):
        from leakbench.opaque import _sandbox_argv,_seccomp_fd
        if not (sys.platform.startswith("linux") and hasattr(os,"memfd_create")
                and all(os.path.isfile(p) for p in ["/usr/bin/bwrap","/usr/bin/prlimit","/usr/bin/python3"])):
            self.skipTest("Linux OCR sandbox unavailable")
        try:fd=_seccomp_fd()
        except OSError:self.skipTest("libseccomp unavailable")
        try:
            code=("import socket,os;assert not os.path.exists('/workspace');"
                  "assert not os.path.exists('/home');"
                  "s=None\ntry:\n s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)\n"
                  "except PermissionError:\n print('socket denied; workspace/home absent')\n"
                  "assert s is None")
            p=subprocess.run(_sandbox_argv(fd)+["/usr/bin/python3","-c",code],
                             pass_fds=(fd,),capture_output=True,timeout=8,env={"PATH":"/usr/bin:/bin"})
            if p.returncode and b"bwrap:" in p.stderr:
                self.skipTest("user namespace sandbox unavailable")
            self.assertEqual(p.returncode,0)
            self.assertIn(b"socket denied; workspace/home absent",p.stdout)
        finally:os.close(fd)

    def test_disabled_no_process(self):
        from unittest.mock import patch
        with patch("leakbench.opaque.subprocess.run",side_effect=AssertionError()):
            r=self.check(pkg({"xl/media/i.png":b"\x89PNG\r\n\x1a\n"}))
        self.assertTrue(kind(r,"OCR_NOT_REQUESTED"))

    def test_cli_privacy_and_exit(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/(MARK+".xlsx")
            p.write_bytes(pkg({"xl/custom.xml":("<x>"+MARK+"</x>").encode()}))
            values=pathlib.Path(d)/"values.json"
            values.write_text(json.dumps({"values":[{"id":"T1","value":MARK}]}))
            q=subprocess.run([sys.executable,"-m","leakbench.opaque",str(p),"--values",str(values)],
                             capture_output=True,text=True,timeout=10)
            self.assertEqual(q.returncode,1)
            self.assertNotIn(MARK,q.stdout+q.stderr)
            self.assertNotIn(d,q.stdout+q.stderr)

    def test_cli_auto_detects_nested_synthetic_email_without_echo(self):
        synthetic = "opaque.test.fixture@example.invalid"
        embedded=zipped({"word/document.xml":("<doc><p>"+synthetic+"</p></doc>").encode()})
        with tempfile.TemporaryDirectory() as d:
            f=pathlib.Path(d)/"test.xlsx"
            f.write_bytes(pkg({"xl/embeddings/synthetic.docx":embedded}))
            q=subprocess.run([sys.executable,"-m","leakbench.opaque",str(f),"--auto"],capture_output=True,text=True,timeout=10)
            self.assertEqual(q.returncode,1,q.stderr)
            self.assertNotIn(synthetic,q.stdout+q.stderr)
            self.assertNotIn(d,q.stdout+q.stderr)
            self.assertTrue(kind(json.loads(q.stdout),"AUTO_CANDIDATE_XML_TEXT"))

    def test_cli_bad_argument_not_echoed(self):
        q=subprocess.run([sys.executable,"-m","leakbench.opaque","--"+MARK],
                         capture_output=True,text=True,timeout=10)
        self.assertEqual(q.returncode,2)
        self.assertNotIn(MARK,q.stdout+q.stderr)

    def test_ocr_and_png_metadata(self):
        try:
            from PIL import Image,ImageDraw,ImageFont
        except ImportError:self.skipTest("Pillow is test-only")
        img=Image.new("RGB",(1800,220),"white")
        font="/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        if not os.path.isfile(font):self.skipTest("synthetic fixture font absent")
        ImageDraw.Draw(img).text((30,40),MARK,font=ImageFont.truetype(font,70),fill="black")
        b=io.BytesIO();img.save(b,format="PNG");data=b.getvalue()
        def chunk(typ,payload):
            return struct.pack(">I",len(payload))+typ+payload+struct.pack(">I",zlib.crc32(typ+payload)&0xffffffff)
        # insert zTXt ahead of IEND, not OCR pixels
        metadata="SYNTHETIC-METADATA-MARKER-51627"
        new=data[:-12]+chunk(b"zTXt",b"Comment\0\0"+zlib.compress(metadata.encode()))+data[-12:]
        r=self.check(pkg({"xl/media/image1.png":new}),values=VALUES+[("T2",metadata)],ocr=True)
        self.assertNotIn(metadata,json.dumps(r))
        self.assertTrue(kind(r,"KNOWN_VALUE_IMAGE_METADATA"))
        self.assertTrue(kind(r,"IMAGE_METADATA_OR_OCR_CANNOT_PROVE_ABSENCE"))
        if r["statistics"].get("ocr_completed"):
            self.assertTrue(kind(r,"KNOWN_VALUE_OCR_TEXT"))
        else:
            self.assertTrue(any(e["code"].startswith("OCR_") for e in r["events"]))
        print("opaque OCR fixture:",r["statistics"].get("ocr_completed",0),
              "known OCR match:",kind(r,"KNOWN_VALUE_OCR_TEXT"))
        r=self.check(pkg({"xl/media/image1.png":data}),ocr=False)
        self.assertTrue(kind(r,"OCR_NOT_REQUESTED"))

if __name__=="__main__":unittest.main()
