"""Synthetic inputs only; no actual personal data or accounts."""
from __future__ import annotations
from io import BytesIO
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import tempfile
import unittest

from leakbench import pdf_format as pdf

try:
    for pin in pdf.DEPENDENCIES:
        pkg, rev = pin.split("==")
        if importlib.metadata.version(pkg) != rev:
            raise ImportError
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject
    from pdfminer.high_level import extract_text
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.utils import ImageReader
    from PIL import Image
except (ImportError, importlib.metadata.PackageNotFoundError):
    AVAILABLE = False
else:
    AVAILABLE = True


@unittest.skipUnless(AVAILABLE, "Optional pinned PDF and synthetic-fixture dependencies unavailable")
class PDFFormatTests(unittest.TestCase):
    EMAIL = "fixture.test@example.invalid"
    TOKEN = "LBK_tokenabcdefghijklmnopqrstuv"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source.pdf"
        self.out = self.root / "output.pdf"

    def build(self, text=None, *, compression=1, metadata=None, draw=None):
        c = Canvas(str(self.source), invariant=1, pageCompression=compression)
        if metadata is not None:
            c.setTitle(metadata)
        if text is not None:
            c.drawString(40, 750, text)
        if draw:
            draw(c)
        c.save()

    def digest(self):
        return hashlib.sha256(self.source.read_bytes()).digest()

    def assert_block(self, targets=()):
        original = self.digest()
        report = pdf.inspect_document(self.source, known_values=targets)
        self.assertFalse(report["coverage_complete"])
        self.assertTrue(report["blockers"])
        self.assertNotIn(self.EMAIL, json.dumps(report))
        result = pdf.transform_document(self.source, self.out,
                                        replacements={v: self.TOKEN for v in targets},
                                        allow_lossy=True)
        self.assertNotEqual("VERIFIED_COPY_CREATED", result["status"])
        self.assertFalse(self.out.exists())
        self.assertEqual(original, self.digest())

    def test_plain_compressed_auto_detect_and_rebuild(self):
        self.build("Contact " + self.EMAIL + " and preserve SENTINEL",compression=1)
        original = self.digest()
        report = pdf.inspect_document(self.source)
        self.assertEqual("LEAK", report["status"])
        self.assertTrue(report["coverage_complete"])
        self.assertIn("email", {x["category"] for x in report["findings"]})
        self.assertNotIn(self.EMAIL, json.dumps(report))
        self.assertIn(self.EMAIL, pdf.extract_candidate_values(self.source))
        result = pdf.transform_document(self.source, self.out,
                                        replacements={self.EMAIL:self.TOKEN},allow_lossy=True)
        self.assertEqual("VERIFIED_COPY_CREATED", result["status"], result)
        self.assertTrue(result["lossy"])
        self.assertEqual(original, self.digest())
        self.assertNotIn(self.EMAIL, json.dumps(result))
        self.assertNotIn(self.TOKEN, json.dumps(result))
        p = PdfReader(str(self.out),strict=True).pages[0].extract_text()
        i = extract_text(str(self.out))
        for t in (p, i):
            self.assertIn(self.TOKEN, t)
            self.assertIn("SENTINEL", t)
            self.assertNotIn(self.EMAIL,t)
        self.assertNotIn(self.EMAIL.encode("ascii"),self.out.read_bytes())
        self.assertEqual("SCANNED",pdf.inspect_document(self.out,known_values=[self.EMAIL])["status"])

    def test_no_lossy_consent_and_no_overwrite(self):
        self.build(self.EMAIL)
        report = pdf.transform_document(self.source,self.out,replacements={self.EMAIL:self.TOKEN})
        self.assertIn("EXPLICIT_LOSSY_CONSENT_REQUIRED",report["blockers"])
        self.assertFalse(self.out.exists())
        self.out.write_bytes(b"do not overwrite")
        pdf.transform_document(self.source,self.out,replacements={self.EMAIL:self.TOKEN},allow_lossy=True)
        self.assertEqual(b"do not overwrite",self.out.read_bytes())

    def test_metadata_is_detected_then_dropped_not_copied(self):
        marker = "PRIVATE_META_MARKER_KRING"
        self.build("Visible unrelated control",metadata=marker)
        report = pdf.inspect_document(self.source,known_values=[marker])
        self.assertEqual("LEAK",report["status"],report)
        self.assertIn("object_string", {x["location"]["kind"] for x in report["findings"]})
        self.assertNotIn(marker,json.dumps(report))
        exported = pdf.transform_document(self.source,self.out,replacements={marker:self.TOKEN},allow_lossy=True)
        self.assertEqual("VERIFIED_COPY_CREATED",exported["status"],exported)
        self.assertTrue(exported["metadata_discarded"])
        self.assertEqual(0,exported["replacement_count"])
        self.assertNotIn(marker.encode(),self.out.read_bytes())
        self.assertIn("Visible unrelated control",extract_text(str(self.out)))

    def test_annotation_is_blocked_even_if_page_text_known(self):
        self.build(self.EMAIL)
        source = PdfReader(str(self.source))
        writer = PdfWriter(clone_from=source)
        annotation = DictionaryObject({NameObject("/Type"): NameObject("/Annot"),
                                       NameObject("/Subtype"): NameObject("/Text"),
                                       NameObject("/Contents"): TextStringObject("ANCHOR_PRIVATE_ANNOT")})
        writer.add_annotation(0,annotation)
        with self.source.open("wb") as f:
            writer.write(f)
        self.assert_block([self.EMAIL, "ANCHOR_PRIVATE_ANNOT"])

    def test_image_is_blocked(self):
        image = ImageReader(Image.new("RGB",(8,8),(120,20,70)))
        self.build(self.EMAIL,draw=lambda c:c.drawImage(image,20,20))
        self.assert_block([self.EMAIL])

    def test_hidden_render_mode_is_blocked(self):
        def hide(c):
            t = c.beginText(40,730)
            t.setTextRenderMode(3)
            t.textLine("HIDDEN_MARKER_91")
            c.drawText(t)
        self.build(self.EMAIL, draw=hide)
        self.assert_block(["HIDDEN_MARKER_91",self.EMAIL])

    def test_off_page_td_and_white_text_stay_blocked(self):
        def hidden(c):
            c.setFillColorRGB(1,1,1)
            c.drawString(40,720,"WHITE_MARKER_31")
            c.setFillColorRGB(0,0,0)
            t=c.beginText(40,700)
            t.moveCursor(10000,0)
            t.textLine("OFFPAGE_MARKER_31")
            c.drawText(t)
        self.build(draw=hidden)
        report=pdf.inspect_document(self.source,known_values=["WHITE_MARKER_31","OFFPAGE_MARKER_31"])
        self.assertIn("POSSIBLY_HIDDEN_WHITE_TEXT",report["blockers"])
        self.assertIn("OFF_PAGE_TEXT",report["blockers"])
        self.assert_block(["WHITE_MARKER_31","OFFPAGE_MARKER_31"])

    def test_attachment_is_blocked(self):
        self.build(self.EMAIL)
        writer=PdfWriter(clone_from=PdfReader(str(self.source)))
        writer.add_attachment("test.txt",b"synthetic hidden marker")
        with self.source.open("wb") as f:
            writer.write(f)
        self.assert_block([self.EMAIL])

    def test_encrypted_is_blocked(self):
        self.build(self.EMAIL)
        writer=PdfWriter(clone_from=PdfReader(str(self.source)))
        writer.encrypt("synthetic-password")
        with self.source.open("wb") as f:
            writer.write(f)
        self.assert_block([self.EMAIL])

    def test_malformed_and_nonregular(self):
        self.source.write_bytes(b"%PDF-1.4\ntruncated")
        self.assert_block([self.EMAIL])
        if hasattr(os,"mkfifo"):
            target=self.root/"fifo.pdf"
            os.mkfifo(target)
            self.assertFalse(pdf.inspect_document(target)["coverage_complete"])

    def test_fragment_across_lines_refuses_instead_of_false_clean(self):
        def split(c):
            t=c.beginText(40,750)
            t.textLine("FIXTURE-SPLIT")
            t.textLine("-KNOWN-42")
            c.drawText(t)
        self.build(draw=split)
        self.assert_block(["FIXTURE-SPLIT-KNOWN-42"])

    def test_automatic_email_fragment_across_lines_blocks(self):
        def split(c):
            t=c.beginText(40,750)
            t.textLine("fixture.test@")
            t.textLine("example.invalid")
            c.drawText(t)
        self.build(draw=split)
        report = pdf.inspect_document(self.source)
        self.assertIn("AUTOMATIC_SPLIT_CANDIDATE", report["blockers"])
        self.assertNotIn(self.EMAIL,json.dumps(report))
        self.assert_block()

    def test_cjk_roundtrip_in_fresh_text_only_pdf(self):
        marker="王小明"
        self.source.write_bytes(pdf._fresh_pdf(["姓名："+marker+"，保留項目"]))
        self.assertIn(marker,extract_text(str(self.source)))
        result=pdf.transform_document(self.source,self.out,replacements={marker:self.TOKEN},allow_lossy=True)
        self.assertEqual("VERIFIED_COPY_CREATED",result["status"],result)
        for actual in (extract_text(str(self.out)),PdfReader(str(self.out)).pages[0].extract_text()):
            self.assertIn("保留項目",actual)
            self.assertIn(self.TOKEN,actual)
            self.assertNotIn(marker,actual)

    def test_filename_match_and_destination_refusal(self):
        self.build("unrelated synthetic text")
        marker="FILENAME-MARKER"
        self.source=self.source.rename(self.root/(marker+".pdf"))
        result=pdf.inspect_document(self.source,known_values=[marker])
        self.assertEqual("LEAK",result["status"])
        self.assertNotIn(marker,json.dumps(result))
        target=self.root/(marker+"-copy.pdf")
        result=pdf.transform_document(self.source,target,replacements={marker:self.TOKEN},allow_lossy=True)
        self.assertIn("OUTPUT_NAME_CONTAINS_TARGET",result["blockers"])
        self.assertFalse(target.exists())

    def test_token_roundtrip_at_wrap_boundary(self):
        # Long preceding words force wrapping; the opaque token must stay intact.
        self.build("long words repeated always "+self.EMAIL+" after control")
        result=pdf.transform_document(self.source,self.out,replacements={self.EMAIL:self.TOKEN},allow_lossy=True)
        self.assertEqual("VERIFIED_COPY_CREATED",result["status"],result)
        self.assertIn(self.TOKEN,extract_text(str(self.out)))

    def test_recognized_font_and_xmp_lossy_route_marks_source_gap(self):
        import reportlab
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from pypdf.generic import DecodedStreamObject
        font = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
        pdfmetrics.registerFont(TTFont("LeakBenchSyntheticTestFont", str(font)))
        c = Canvas(str(self.source), invariant=1)
        c.setFont("LeakBenchSyntheticTestFont", 10)
        c.drawString(40, 750, "Contact " + self.EMAIL)
        c.save()
        w = PdfWriter(clone_from=PdfReader(str(self.source)))
        xmp = DecodedStreamObject()
        xmp.set_data(b'<synthetic><value>PRIVATE_XMP_MARKER</value></synthetic>')
        xmp.update({NameObject("/Type"):NameObject("/Metadata"),NameObject("/Subtype"):NameObject("/XML")})
        w.root_object[NameObject("/Metadata")] = w._add_object(xmp)
        with self.source.open("wb") as f:
            w.write(f)
        known = [self.EMAIL,"PRIVATE_XMP_MARKER"]
        report = pdf.inspect_document(self.source,known_values=known)
        self.assertTrue(report["text_only_eligible"],report)
        self.assertFalse(report["source_coverage_complete"])
        self.assertFalse(report["coverage_complete"])
        self.assertIn("embedded_truetype_font",report["discarded_structures"])
        self.assertIn("xmp_xml",report["discarded_structures"])
        with self.assertRaisesRegex(ValueError,"PDF_COVERAGE_INCOMPLETE"):
            pdf.extract_candidate_values(self.source,known_values=known)
        self.assertTrue(set(known).issubset(pdf.extract_candidate_values(self.source,known_values=known,allow_lossy=True)))
        result = pdf.transform_document(self.source,self.out,replacements={v:self.TOKEN for v in known},allow_lossy=True)
        self.assertEqual("VERIFIED_COPY_CREATED",result["status"],result)
        self.assertFalse(result["source_coverage_complete"])
        self.assertTrue(result["coverage_complete"])
        self.assertIn(self.TOKEN,extract_text(str(self.out)))
        self.assertNotIn(b"PRIVATE_XMP_MARKER",self.out.read_bytes())
        self.assertNotIn(self.EMAIL.encode(),self.out.read_bytes())

    def test_arbitrary_clip_stays_a_hard_blocker(self):
        def clipped(c):
            p=c.beginPath()
            p.rect(0,0,100,100)
            c.clipPath(p,stroke=0,fill=0)
            c.drawString(40,750,self.EMAIL)
        self.build(draw=clipped)
        self.assert_block([self.EMAIL])

    def test_credential_requires_complete_handling(self):
        self.build('password: "unclosed secret candidate')
        self.assertFalse(pdf.inspect_document(self.source)["coverage_complete"])


if __name__ == "__main__":
    unittest.main()
