"""Synthetic-only office format regression tests; no user documents."""
import hashlib
import json
from pathlib import Path
import stat
import tempfile
import unittest
from xml.dom import minidom
import zipfile

from leakbench import office_formats as o

EMAIL = "fixture-user@example.invalid"
SECOND = "synthetic-notes@example.invalid"
CODE = "LB_TOKEN_9d1fd2cbacfe"
AUTHOR = "Synthetic Fixture Author"
DOC_ROOT = '<w:document xmlns:w="'+o.W+'"><w:body>{}<w:sectPr/></w:body></w:document>'
PRES_ROOT = '<p:presentation xmlns:p="'+o.P+'"><p:sldIdLst/></p:presentation>'
def _word_para(*values):
    return "<w:p>"+"".join("<w:r><w:t>"+v+"</w:t></w:r>" for v in values)+"</w:p>"
def _slide(text):
    return '<p:sld xmlns:p="'+o.P+'" xmlns:a="'+o.A+'" show="0"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>'+text+'</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
def _pkg(path, fmt, *, extra=None, external=False, thumbnail=False, custom_main=None, core=None, edit_types=None, archive_comment=b""):
    main, ns, local, ctype = o.MAIN[fmt]
    root = custom_main or (DOC_ROOT.format(_word_para("Contact ", EMAIL[:12], EMAIL[12:])) if fmt=="docx" else PRES_ROOT)
    parts = {main: root}
    if fmt=="pptx":
        parts["ppt/slides/slide1.xml"] = _slide(EMAIL)
    if extra:
        parts.update(extra)
    if core is not None:
        parts["docProps/core.xml"] = '<cp:coreProperties xmlns:cp="'+o.CP+'" xmlns:dc="'+o.DC+'"><dc:creator>'+core+'</dc:creator></cp:coreProperties>'
    root_rels = '<Relationships xmlns="'+o.REL+'"><Relationship Id="rId1" Type="'+o.RT+'officeDocument" Target="'+main+'"/>'
    if external:
        root_rels += '<Relationship Id="rId2" Type="'+o.RT+'hyperlink" TargetMode="External" Target="https://example.invalid/"/>'
    if core is not None:
        root_rels += '<Relationship Id="rIdCore" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    if thumbnail:
        parts['docProps/thumbnail.jpeg']=b'\xff\xd8\xff'+b"fake optional cache"+b'\xff\xd9'
        root_rels += '<Relationship Id="rIdThumb" Type="'+o.THUMB_RT+'" Target="docProps/thumbnail.jpeg"/>'
    parts["_rels/.rels"] = root_rels+"</Relationships>"
    t = '<Types xmlns="'+o.CT+'"><Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/'+main+'" ContentType="'+ctype+'"/>'
    if thumbnail:
        t += '<Default Extension="jpeg" ContentType="image/jpeg"/>'
    t += '<Default Extension="bin" ContentType="application/octet-stream"/><Default Extension="png" ContentType="image/png"/>'
    parts["[Content_Types].xml"] = edit_types(t+"</Types>") if edit_types else t+"</Types>"
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name,data)
        z.comment=archive_comment
    return path


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir=Path(self.temp.name)
    def source(self, fmt, **kwargs):
        return _pkg(self.dir/("source."+fmt),fmt,**kwargs)
    def output(self, fmt, name="copy"):
        return self.dir/(name+"."+fmt)
    def report_safe(self,r,*markers):
        txt=json.dumps(r,ensure_ascii=False)
        for m in markers: self.assertNotIn(m,txt)
    def assertBlocked(self,r,code=None):
        self.assertEqual(r["status"],"BLOCKED",r)
        if code: self.assertIn(code,r["coverage"]["blockers"])
    def test_docx_split_and_header_and_comment(self):
        src=self.source("docx",extra={
            "word/header1.xml":'<w:hdr xmlns:w="'+o.W+'">'+_word_para(SECOND)+'</w:hdr>',
            "word/comments.xml":'<w:comments xmlns:w="'+o.W+'"><w:comment w:author="'+AUTHOR+'">'+_word_para(SECOND)+'</w:comment></w:comments>',
        },core=AUTHOR)
        before=hashlib.sha256(src.read_bytes()).digest()
        scan=o.inspect_document(src)
        self.assertTrue(scan["coverage"]["complete"],scan)
        self.assertEqual(scan["status"],"CANDIDATES")
        self.report_safe(scan,EMAIL,SECOND,AUTHOR,"header1.xml")
        self.assertEqual(set(o.extract_candidate_values(src)),{EMAIL,SECOND,AUTHOR})
        dest=self.output("docx")
        result=o.transform_document(src,dest,replacements={EMAIL:CODE,SECOND:"REDACTED",AUTHOR:"REDACTED"})
        self.assertEqual(result["status"],"VERIFIED_COPY_CREATED",result)
        self.assertEqual(before,hashlib.sha256(src.read_bytes()).digest())
        self.report_safe(result,EMAIL,SECOND,AUTHOR,CODE)
        with zipfile.ZipFile(dest) as z:
            payload=z.read("word/document.xml").decode()
            self.assertIn(CODE,payload)
            self.assertIn("Contact ",payload)
            self.assertNotIn(EMAIL,payload)
        self.assertEqual(o.inspect_document(dest,known_values=[EMAIL,SECOND,AUTHOR])["findings"],[])
    def test_pptx_hidden_and_speaker_notes(self):
        extra={"ppt/notesSlides/notesSlide1.xml":
               '<p:notes xmlns:p="'+o.P+'" xmlns:a="'+o.A+'"><a:p><a:r><a:t>'+SECOND+'</a:t></a:r></a:p></p:notes>',
               "ppt/comments/comment1.xml":'<p:cmLst xmlns:p="'+o.P+'"><p:cm><p:text>'+SECOND+'</p:text></p:cm></p:cmLst>'}
        src=self.source("pptx",extra=extra)
        scan=o.inspect_document(src)
        self.assertEqual(scan["status"],"CANDIDATES",scan)
        self.assertTrue(scan["coverage"]["complete"],scan)
        self.assertEqual(set(o.extract_candidate_values(src)),{EMAIL,SECOND})
        dest=self.output("pptx")
        result=o.transform_document(src,dest,replacements={EMAIL:CODE,SECOND:CODE+"X"})
        self.assertEqual(result["status"],"VERIFIED_COPY_CREATED",result)
        with zipfile.ZipFile(dest) as z:
            raw=z.read("ppt/slides/slide1.xml")
            self.assertIn(b'show="0"',raw)
            self.assertIn(CODE.encode(),raw)
        self.assertEqual(o.inspect_document(dest,known_values=[EMAIL,SECOND])["findings"],[])
    def test_reversible_exact_literal_restore(self):
        src=self.source("docx")
        dest=self.output("docx")
        self.assertEqual(o.transform_document(src,dest,replacements={EMAIL:CODE})["status"],"VERIFIED_COPY_CREATED")
        back=self.output("docx","restored")
        self.assertEqual(o.transform_document(dest,back,replacements={CODE:EMAIL})["status"],"VERIFIED_COPY_CREATED")
        self.assertIn(EMAIL,o.extract_candidate_values(back))
    def test_custom_properties_and_xml_comments(self):
        src=self.source("docx",extra={"docProps/custom.xml":'<Properties xmlns="'+o.CUSTOM+'" xmlns:vt="'+o.VT+'"><property name="Profile"><vt:lpwstr>'+SECOND+'</vt:lpwstr></property></Properties>','word/settings.xml':'<w:settings xmlns:w="'+o.W+'"><!--'+EMAIL+'--></w:settings>'})
        dest=self.output("docx")
        r=o.transform_document(src,dest,replacements={EMAIL:"REDACTED",SECOND:CODE})
        self.assertEqual(r["status"],"VERIFIED_COPY_CREATED",r)
    def test_optional_thumbnail_removed_and_counted(self):
        src=self.source("pptx",thumbnail=True)
        scan=o.inspect_document(src)
        self.assertFalse(scan["coverage"]["complete"])
        self.assertTrue(scan["coverage"]["safe_to_rewrite"])
        self.assertIn("THUMBNAIL_UNINSPECTED",scan["coverage"]["blockers"])
        self.assertIn(EMAIL,o.extract_candidate_values(src))
        dest=self.output("pptx")
        r=o.transform_document(src,dest,replacements={EMAIL:CODE})
        self.assertEqual(r["status"],"VERIFIED_COPY_CREATED",r)
        self.assertEqual(r["removed_thumbnails"],1)
        self.assertTrue(r["coverage"]["complete"])
        with zipfile.ZipFile(dest) as z:
            self.assertNotIn("docProps/thumbnail.jpeg",z.namelist())
            self.assertNotIn(b"thumbnail.jpeg",z.read("_rels/.rels"))
    def _printer_options(self, *, source_reference=False, outbound=False, wrong_type=False):
        relation = '<Relationships xmlns="'+o.REL+'"><Relationship Id="rIdPrinter" Type="'+o.PRINTER_RT+'" Target="printerSettings/printerSettings1.bin"/></Relationships>'
        extra = {"ppt/printerSettings/printerSettings1.bin": b"synthetic printer settings",
                 "ppt/_rels/presentation.xml.rels": relation}
        if outbound:
            extra["ppt/printerSettings/_rels/printerSettings1.bin.rels"] = '<Relationships xmlns="'+o.REL+'"/>'
        custom_main = PRES_ROOT if not source_reference else (
            '<p:presentation xmlns:p="'+o.P+'" xmlns:r="'+o.RT[:-1]+'" r:id="rIdPrinter"><p:sldIdLst/></p:presentation>')
        return dict(extra=extra, custom_main=custom_main,
                    edit_types=lambda t:t if wrong_type else t.replace("application/octet-stream",o.PRINTER_CT))
    def test_printer_requires_consent_and_removes_only_valid_optional_part(self):
        source=self.source("pptx",**self._printer_options())
        report=o.inspect_document(source)
        self.assertTrue(report["coverage"]["safe_to_rewrite"],report)
        self.assertIn("PRINTER_SETTINGS_UNINSPECTED",report["coverage"]["blockers"])
        output=self.output("pptx")
        self.assertBlocked(o.transform_document(source,output,replacements={EMAIL:CODE}),"PRINTER_SETTINGS_REMOVAL_NOT_APPROVED")
        self.assertFalse(output.exists())
        result=o.transform_document(source,output,replacements={EMAIL:CODE},remove_printer_settings=True)
        self.assertEqual(result["status"],"VERIFIED_COPY_CREATED",result)
        self.assertEqual(result["removed_printer_settings"],1)
        with zipfile.ZipFile(output) as z:
            self.assertNotIn("ppt/printerSettings/printerSettings1.bin",z.namelist())
            self.assertNotIn(o.PRINTER_RT.encode(),z.read("ppt/_rels/presentation.xml.rels"))
            self.assertNotIn(o.PRINTER_CT.encode(),z.read("[Content_Types].xml"))
    def test_printer_explicit_reference_wrong_type_or_outbound_blocks(self):
        for opts in (dict(source_reference=True),dict(outbound=True),dict(wrong_type=True)):
            with self.subTest(opts=opts):
                src=self.source("pptx",**self._printer_options(**opts))
                self.assertBlocked(o.inspect_document(src),"OPAQUE_OR_UNSUPPORTED_PART")
                dest=self.output("pptx")
                self.assertBlocked(o.transform_document(src,dest,replacements={EMAIL:CODE},remove_printer_settings=True))
                self.assertFalse(dest.exists())
    def test_no_generic_custom_xml_exemption(self):
        p=self.source("docx",extra={"customXml/item1.xml":"<custom>"+SECOND+"</custom>"})
        self.assertBlocked(o.inspect_document(p),"MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML")
    def test_typed_numbering_id_still_known_sensitive(self):
        marker="38441652"
        source=self.source("docx",extra={"word/numbering.xml":'<w:numbering xmlns:w="'+o.W+'"><w:abstractNum w:abstractNumId="0"><w:tmpl w:val="'+marker+'"/></w:abstractNum></w:numbering>'})
        self.assertEqual(o.inspect_document(source)["status"],"CANDIDATES")
        self.assertBlocked(o.inspect_document(source,known_values=[marker]),"UNREWRITABLE_STRUCTURAL_CANDIDATE")
    def test_trailing_compressed_stream_bytes_refused(self):
        # Inject a hidden synthetic marker after a valid DEFLATE stream and
        # amend local+central sizes/offsets. zipfile accepts this, our parser
        # rejects ignored compressed bytes rather than declaring scan complete.
        import struct
        source=self.source("docx")
        with zipfile.ZipFile(source) as z:
            cd=z.start_dir
            first=min(z.infolist(),key=lambda x:x.header_offset)
            comp=first.compress_size
            hd=first.header_offset
        data=bytearray(source.read_bytes())
        n,x=struct.unpack_from("<HH",data,hd+26)
        end=hd+30+n+x+comp
        pad=b"PRIVATE_COMPRESSED_PADDING_FIXTURE"
        delta=len(pad)
        struct.pack_into("<I",data,hd+18,comp+delta)
        pos=cd
        while data[pos:pos+4]==b"PK\x01\x02":
            off=struct.unpack_from("<I",data,pos+42)[0]
            if off==hd: struct.pack_into("<I",data,pos+20,comp+delta)
            elif off>hd: struct.pack_into("<I",data,pos+42,off+delta)
            nl,xl,cl=struct.unpack_from("<HHH",data,pos+28)
            pos+=46+nl+xl+cl
        self.assertEqual(data[pos:pos+4],b"PK\x05\x06")
        struct.pack_into("<I",data,pos+16,cd+delta)
        data[end:end]=pad
        source.write_bytes(data)
        with zipfile.ZipFile(source) as z: z.read(first.filename)
        self.assertBlocked(o.inspect_document(source),"ZIP_AMBIGUOUS_COMPRESSED_STREAM")
    def test_native_word_roundtrip_if_writer_available(self):
        try:
            from docx import Document
        except ImportError:
            self.skipTest("optional python-docx writer unavailable")
        src=self.dir/"native.docx"; out=self.output("docx")
        doc=Document(); paragraph=doc.add_paragraph("Contact: "); paragraph.add_run("fixture-user@");paragraph.add_run("example.invalid")
        doc.core_properties.author=AUTHOR;doc.sections[0].header.paragraphs[0].text=SECOND;doc.save(src)
        scan=o.inspect_document(src)
        # python-docx built-in empty bibliography is permitted; modified
        # templates can contain unsupported data and are intentionally blocked.
        self.assertTrue(scan["coverage"]["safe_to_rewrite"],scan)
        values=o.extract_candidate_values(src)
        self.assertTrue({EMAIL,SECOND,AUTHOR}.issubset(set(values)))
        result=o.transform_document(src,out,replacements={v:"REDACTED" for v in values})
        self.assertEqual(result["status"],"VERIFIED_COPY_CREATED",result)
        reopened=Document(out)
        self.assertEqual(reopened.paragraphs[0].text,"Contact: REDACTED")
        self.assertEqual(reopened.sections[0].header.paragraphs[0].text,"REDACTED")
    def test_native_ppt_roundtrip_if_writer_available(self):
        try:
            from pptx import Presentation
            from pptx.util import Inches
        except ImportError:
            self.skipTest("optional python-pptx writer unavailable")
        src=self.dir/"native.pptx"; out=self.output("pptx")
        doc=Presentation(); slide=doc.slides.add_slide(doc.slide_layouts[6])
        shape=slide.shapes.add_textbox(Inches(1),Inches(1),Inches(2),Inches(1))
        shape.text_frame.text=EMAIL; slide.notes_slide.notes_text_frame.text=SECOND
        doc.core_properties.author=AUTHOR;doc.save(src)
        scan=o.inspect_document(src)
        self.assertTrue(scan["coverage"]["safe_to_rewrite"],scan)
        values=o.extract_candidate_values(src)
        self.assertTrue({EMAIL,SECOND,AUTHOR}.issubset(set(values)))
        result=o.transform_document(src,out,replacements={v:"REDACTED" for v in values},remove_printer_settings=True)
        self.assertEqual(result["status"],"VERIFIED_COPY_CREATED",result)
        reopened=Presentation(out)
        self.assertEqual(reopened.slides[0].shapes[0].text,"REDACTED")
        self.assertEqual(reopened.slides[0].notes_slide.notes_text_frame.text,"REDACTED")
    def test_non_thumbnail_opaque_refuses(self):
        src=self.source("docx",extra={"word/media/image1.png":b'\x89PNG\r\n\x1a\nsynthetic'})
        scan=o.inspect_document(src)
        self.assertBlocked(scan,"OPAQUE_OR_UNSUPPORTED_PART")
        self.assertFalse(scan["coverage"]["safe_to_rewrite"])
        with self.assertRaises(o.OfficeFormatError): o.extract_candidate_values(src)
        dest=self.output("docx")
        self.assertBlocked(o.transform_document(src,dest,replacements={EMAIL:CODE}))
        self.assertFalse(dest.exists())
    def test_external_and_macro_and_zip_comment(self):
        for options,code in [
            ({"external":True},"EXTERNAL_RELATIONSHIP"),
            ({"extra":{"word/vbaProject.bin":b"fixture"}},"MACRO_EMBEDDED_SIGNATURE_OR_CUSTOM_XML"),
            ({"archive_comment":EMAIL.encode()},"ZIP_OPAQUE_METADATA"),
        ]:
            with self.subTest(code=code):
                src=self.source("docx",**options)
                r=o.inspect_document(src); self.assertBlocked(r,code); self.report_safe(r,EMAIL)
                dest=self.output("docx")
                self.assertBlocked(o.transform_document(src,dest,replacements={EMAIL:CODE}))
                self.assertFalse(dest.exists())
    def test_dynamic_field_refuses(self):
        src=self.source("docx",custom_main=DOC_ROOT.format(_word_para(EMAIL)+'<w:p><w:r><w:instrText>MERGEFIELD User</w:instrText></w:r></w:p>'))
        self.assertBlocked(o.inspect_document(src),"DYNAMIC_FIELD_OR_BINDING")
    def test_known_in_foreign_qname_and_namespace(self):
        marker="SENSITIVEFIXTURE"
        src=self.source("docx",extra={"word/settings.xml":'<w:settings xmlns:w="'+o.W+'" xmlns:f="urn:'+marker+'"><f:'+marker+'/></w:settings>'})
        scan=o.inspect_document(src,known_values=[marker])
        self.assertBlocked(scan,"UNREWRITABLE_STRUCTURAL_CANDIDATE"); self.report_safe(scan,marker)
        dest=self.output("docx")
        self.assertBlocked(o.transform_document(src,dest,replacements={marker:CODE}))
        self.assertFalse(dest.exists())
    def test_known_split_across_paragraph_boundary(self):
        src=self.source("docx",custom_main=DOC_ROOT.format(_word_para("SENSITIVE")+_word_para("FIXTURE")))
        marker="SENSITIVEFIXTURE"
        scan=o.inspect_document(src,known_values=[marker])
        self.assertBlocked(scan,"UNREWRITABLE_CROSS_STRUCTURE_CANDIDATE")
        dest=self.output("docx")
        self.assertBlocked(o.transform_document(src,dest,replacements={marker:CODE}))
        self.assertFalse(dest.exists())
    def test_literal_missed_cross_boundary_after_one_replaced(self):
        marker="SENSITIVEFIXTURE"
        src=self.source("docx",custom_main=DOC_ROOT.format(_word_para(marker)+_word_para("SENSITIVE")+_word_para("FIXTURE")))
        dest=self.output("docx")
        r=o.transform_document(src,dest,replacements={marker:CODE})
        self.assertBlocked(r,"POSTCHECK_RESIDUE")
        self.assertFalse(dest.exists())
    def test_filename_only_neutralization(self):
        path=self.dir/(EMAIL+".docx")
        src=_pkg(path,"docx",custom_main=DOC_ROOT.format(_word_para("ordinary")))
        scan=o.inspect_document(src,known_values=[EMAIL])
        self.assertEqual(scan["status"],"CANDIDATES")
        dest=self.output("docx")
        r=o.transform_document(src,dest,replacements={EMAIL:CODE})
        self.assertEqual(r["status"],"VERIFIED_COPY_CREATED",r)
        self.assertEqual(r["transformed_count"],0)
        self.assertEqual(r["source_count"],1)
        self.assertTrue(src.exists())
    def test_missing_targets_and_overwrite(self):
        src=self.source("docx")
        dest=self.output("docx")
        self.assertBlocked(o.transform_document(src,dest,replacements={"MISSINGSYNTHETICTARGET":CODE}),"TARGET_NOT_OBSERVED")
        self.assertFalse(dest.exists())
        dest.write_bytes(b"do not overwrite")
        self.assertBlocked(o.transform_document(src,dest,replacements={EMAIL:CODE}),"OUTPUT_EXISTS")
        self.assertEqual(dest.read_bytes(),b"do not overwrite")
    def test_escaped_or_normalized_target_refused_if_not_rewritable(self):
        src=self.source("docx",custom_main=DOC_ROOT.format(_word_para("fixture-user%40example.invalid")))
        scan=o.inspect_document(src)
        self.assertBlocked(scan,"UNREWRITABLE_ENCODED_CANDIDATE")
        dest=self.output("docx")
        self.assertBlocked(o.transform_document(src,dest,replacements={EMAIL:CODE}))
        self.assertFalse(dest.exists())
    def test_invalid_package_dtd_duplicate_fifo(self):
        bad=self.dir/"bad.docx"
        bad.write_bytes(b"not an Office container")
        self.assertBlocked(o.inspect_document(bad))
        src=self.source("docx",extra={"word/settings.xml":'<!DOCTYPE a [<!ENTITY x "bad">]><a>&x;</a>'})
        self.assertBlocked(o.inspect_document(src),"XML_DTD_OR_ENTITY")
        with zipfile.ZipFile(bad,"w") as z:
            z.writestr("x", "one")
            z.writestr("X", "two")
        self.assertBlocked(o.inspect_document(bad),"ZIP_UNSAFE_OR_DUPLICATE_NAME")
        import os
        if hasattr(os,"mkfifo"):
            fifo=self.dir/"pipe.docx"; os.mkfifo(fifo)
            self.assertBlocked(o.inspect_document(fifo))
    def test_wrong_main_and_invalid_mapping(self):
        src=self.source("docx",custom_main="<wrong/>")
        self.assertBlocked(o.inspect_document(src),"FORMAT_MAIN_MISMATCH")
        src=self.source("docx")
        for mapping in [{},{EMAIL:EMAIL+"x"},{EMAIL:"\x01"},{EMAIL:None}]:
            self.assertBlocked(o.transform_document(src,self.output("docx"),replacements=mapping))
    def test_partial_map_never_claims_other_candidates_removed(self):
        src=self.source("docx",core=AUTHOR)
        dest=self.output("docx")
        r=o.transform_document(src,dest,replacements={EMAIL:CODE})
        self.assertEqual(r["status"],"VERIFIED_COPY_CREATED",r)
        self.assertIn(AUTHOR,o.extract_candidate_values(dest))
        self.assertEqual(r["source_count"],1)

if __name__=="__main__":
    unittest.main()
