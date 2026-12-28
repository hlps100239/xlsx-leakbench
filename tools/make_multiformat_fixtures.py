"""Independent, synthetic-only QA fixtures; never use real user documents.

Optional developer-only writers: python-docx, python-pptx, reportlab, pypdf.
All content uses invented values and the reserved .invalid TLD. Generated files
are disposable and must not be published as representative real-world accuracy.
"""
from __future__ import annotations

import io
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

VISIBLE = "synthetic-test@example.invalid"
SPLIT = "QA-SPLIT-F17B39"
HIDDEN = "QA-HIDDEN-Q8F4"
METADATA = "QA-META-A8FD"
NOTE = "QA-NOTE-08CA"
COMMENT = "QA-COMMENT-018A"
STRUCTURAL = "QA-STRUCT-FA95"
AUXILIARY = "QA-AUX-32AC"
CONTROL = "ordinary content 2026"
TOKEN = "QAREPLACEMENT-4B909C"

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"

def docx(path: Path, *, extended: bool = False, remove_custom: bool = True) -> Path:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    d = Document()
    d.core_properties.author = "Synthetic QA"
    d.core_properties.last_modified_by = "Synthetic QA"
    d.add_paragraph(VISIBLE)
    d.add_paragraph(CONTROL)
    if extended:
        p = d.add_paragraph()
        p.add_run(SPLIT[:5])
        p.add_run(SPLIT[5:])
        d.sections[0].header.paragraphs[0].text = HIDDEN
        d.sections[0].footer.paragraphs[0].text = NOTE
        d.core_properties.author = METADATA
        p = d.add_paragraph()
        run = p.add_run(HIDDEN)
        run.font.hidden = True
        # Tracked deletion: not a normal visible run.
        p = d.add_paragraph()
        deletion = OxmlElement("w:del")
        deletion.set(qn("w:id"), "1")
        deletion.set(qn("w:author"), "QA")
        r = OxmlElement("w:r")
        t = OxmlElement("w:delText")
        t.text = COMMENT
        r.append(t)
        deletion.append(r)
        p._p.append(deletion)
        # Real comments part (python-docx >= 1.2, dev-only writer).
        if hasattr(d, "add_comment"):
            anchor = d.add_paragraph().add_run("comment anchor")
            d.add_comment(anchor, text=COMMENT, author="QA", initials="Q")

    d.save(path)
    if remove_custom:
        # The default Word generator includes a bibliography custom XML package.
        # Remove it in supported positives; arbitrary custom XML is a separate test.
        def mutate(parts):
            targets = {n for n in parts if n.startswith("customXml/")}
            for n in targets: parts.pop(n)
            for n in list(parts):
                if n.endswith(".rels"):
                    tree = ET.fromstring(parts[n]); gone = [c for c in tree if c.get("Type","").endswith("/customXml")]
                    for c in gone: tree.remove(c)
                    if gone: parts[n] = ET.tostring(tree,encoding="utf-8",xml_declaration=True)
                if n == "[Content_Types].xml":
                    tree=ET.fromstring(parts[n])
                    for c in list(tree):
                        if c.get("PartName","").lstrip("/") in targets:tree.remove(c)
                    parts[n]=ET.tostring(tree,encoding="utf-8",xml_declaration=True)
        rewrite_zip(path,mutate)
    return path

def remove_pptx_printer_settings(path: Path) -> None:
    """Remove default vendor opaque printer binary from *synthetic* positives.
    Real files with it remain a separate refusal/explicit-removal case.
    """
    def mutate(parts):
        targets = {n for n in parts if n.startswith("ppt/printerSettings/")}
        for n in targets:
            parts.pop(n)
        for n in list(parts):
            if n.endswith(".rels"):
                # Remove relationships and their reference attributes if present.
                tree = ET.fromstring(parts[n])
                gone = [c for c in tree if c.get("Type", "").endswith("/printerSettings")]
                if gone:
                    ids = {c.get("Id") for c in gone}
                    for c in gone:
                        tree.remove(c)
                    parts[n] = ET.tostring(tree, encoding="utf-8", xml_declaration=True)
                    source = n.replace("/_rels/", "/").removesuffix(".rels")
                    if source in parts:
                        doc = ET.fromstring(parts[source])
                        for el in doc.iter():
                            for key, value in list(el.attrib.items()):
                                if key.startswith("{"+R+"}") and value in ids:
                                    del el.attrib[key]
                        # Avoid reserializing unchanged OOXML (prefix-valued attributes).
                        if any(value.encode() in parts[source] for value in ids if value):
                            parts[source] = ET.tostring(doc, encoding="utf-8", xml_declaration=True)
            if n == "[Content_Types].xml":
                tree = ET.fromstring(parts[n])
                for c in list(tree):
                    if c.get("ContentType", "").endswith("printerSettings") or c.get("PartName", "").lstrip("/") in targets:
                        tree.remove(c)
                parts[n] = ET.tostring(tree, encoding="utf-8", xml_declaration=True)
    rewrite_zip(path, mutate)

def pptx(path: Path, *, extended: bool = False, remove_printer: bool = True) -> Path:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.core_properties.author = "Synthetic QA"
    prs.core_properties.last_modified_by = "Synthetic QA"
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    text = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(7), Inches(3)).text_frame
    text.paragraphs[0].text = VISIBLE
    text.add_paragraph().text = CONTROL
    if extended:
        p = text.add_paragraph()
        p.add_run().text = SPLIT[:5]
        p.add_run().text = SPLIT[5:]
        slide._element.set("show", "0")  # Hidden slide.
        slide.notes_slide.notes_text_frame.text = NOTE
        prs.core_properties.author = METADATA
        slide.shapes[0]._element.xpath(".//p:cNvPr")[0].set("descr", HIDDEN)
    prs.save(path)
    if remove_printer:
        remove_pptx_printer_settings(path)
    return path

def pdf(path: Path, *, extended: bool = False) -> Path:
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(path), pageCompression=1, invariant=1)
    c.setTitle(METADATA if extended else "Synthetic QA")
    t = c.beginText(72, 740)
    t.textLine(VISIBLE)
    t.textLine(CONTROL)
    if extended:
        t.textOut(SPLIT[:5])
        t.textOut(SPLIT[5:])
        t.textLine("")
    c.drawText(t)
    c.showPage()
    c.save()
    return path

def rewrite_zip(path: Path, fn) -> None:
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    fn(parts)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for n, content in parts.items():
            z.writestr(n, content)

def add_opaque_office_member(path: Path) -> None:
    def mutate(parts):
        n = "word/media/unknown.bin" if path.suffix == ".docx" else "ppt/media/unknown.bin"
        parts[n] = ("invisible-opaque-" + HIDDEN).encode()
        root = ET.fromstring(parts["[Content_Types].xml"])
        child = ET.SubElement(root, "{"+CT+"}Override")
        child.set("PartName", "/"+n)
        child.set("ContentType", "application/octet-stream")
        parts["[Content_Types].xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    rewrite_zip(path, mutate)

def add_structural_secret(path: Path) -> None:
    def mutate(parts):
        n = "word/document.xml" if path.suffix == ".docx" else "ppt/slides/slide1.xml"
        # Unrecognized XML namespace URI with the complete marker, not an ordinary text run.
        old = parts[n]
        offset = old.find(b">", old.find(b"?>")+2)
        parts[n] = old[:offset] + (' xmlns:qa="urn:synthetic:'+STRUCTURAL+'" qa:note="ok"').encode() + old[offset:]
    rewrite_zip(path, mutate)

def add_external_office_link(path: Path) -> None:
    def mutate(parts):
        if path.suffix == ".docx":
            n = "word/_rels/document.xml.rels"
        else:
            n = "ppt/slides/_rels/slide1.xml.rels"
        root = ET.fromstring(parts[n])
        c = ET.SubElement(root, "{"+REL+"}Relationship")
        c.set("Id", "rIdQAExternal")
        c.set("Type", R+"/hyperlink")
        c.set("TargetMode", "External")
        c.set("Target", "https://fixture.example.invalid/"+HIDDEN)
        parts[n] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    rewrite_zip(path, mutate)

def add_default_auxiliary_marker(path: Path) -> None:
    """Invented value retained in a Word custom XML or PPT printer binary."""
    def mutate(parts):
        if path.suffix == ".docx":
            n="customXml/item1.xml"
            root=ET.fromstring(parts[n])
            ET.SubElement(root,"qa").text=AUXILIARY
            parts[n]=ET.tostring(root,encoding="utf-8",xml_declaration=True)
        else:
            n="ppt/printerSettings/printerSettings1.bin"
            parts[n] += b"\0"+AUXILIARY.encode("utf-16le")
    rewrite_zip(path,mutate)

def add_xml_dtd(path: Path) -> None:
    def mutate(parts):
        n = "word/document.xml" if path.suffix == ".docx" else "ppt/slides/slide1.xml"
        # Harmless purely local DTD; engine should reject DTD rather than expand it.
        x = parts[n]
        p = x.find(b"?>") + 2
        parts[n] = x[:p] + b'<!DOCTYPE q [<!ENTITY qa "QA-DTD-CONTROL">]>' + x[p:]
    rewrite_zip(path, mutate)

def pdf_attachment(path: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter(clone_from=PdfReader(path))
    writer.add_attachment("qa.txt", HIDDEN.encode())
    buf = io.BytesIO()
    writer.write(buf)
    path.write_bytes(buf.getvalue())

def pdf_encrypted(path: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter(clone_from=PdfReader(path))
    writer.encrypt("synth-test-password")
    buf = io.BytesIO()
    writer.write(buf)
    path.write_bytes(buf.getvalue())

def pdf_annotation(path: Path) -> None:
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Text
    writer = PdfWriter(clone_from=PdfReader(path))
    writer.add_annotation(0, Text(rect=(20,20,100,40), text=HIDDEN))
    buf = io.BytesIO()
    writer.write(buf)
    path.write_bytes(buf.getvalue())

def pdf_invisible_text(path: Path) -> None:
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(path), invariant=1, pageCompression=1)
    c.drawString(72, 740, VISIBLE)
    c.drawString(72, 700, CONTROL)
    t = c.beginText(72, 670)
    t.setTextRenderMode(3)  # PDF invisible text rendering mode.
    t.textLine(HIDDEN)
    c.drawText(t)
    c.showPage()
    c.save()

def pdf_image(path: Path) -> None:
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas
    c = Canvas(str(path), invariant=1, pageCompression=1)
    c.drawString(72, 740, VISIBLE)
    picture = Image.new("RGB", (20,20), (5,12,20))
    c.drawImage(ImageReader(picture), 72, 72, 20,20)
    c.showPage()
    c.save()

def main():
    import argparse
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for ext, make in (("docx", docx), ("pptx", pptx)):
        native_args = {"remove_custom":False} if ext=="docx" else {"remove_printer":False}
        make(args.out / ("native-basic."+ext), **native_args)
        make(args.out / ("native-extended."+ext), extended=True, **native_args)
        auxiliary=make(args.out / ("native-auxiliary."+ext), extended=True, **native_args)
        add_default_auxiliary_marker(auxiliary)
        make(args.out / ("basic."+ext))
        make(args.out / ("extended."+ext), extended=True)
        for name, mutate in (("opaque", add_opaque_office_member), ("structural", add_structural_secret), ("link", add_external_office_link), ("dtd", add_xml_dtd)):
            p = make(args.out / (name+"."+ext)); mutate(p)
    pdf(args.out / "basic.pdf")
    pdf(args.out / "extended.pdf", extended=True)
    for name, mutate in (("attachment", pdf_attachment), ("encrypted", pdf_encrypted), ("annotation", pdf_annotation)):
        p = pdf(args.out / (name+".pdf")); mutate(p)
    pdf_image(args.out / "image.pdf")
    pdf_invisible_text(args.out / "invisible.pdf")
    print("Generated synthetic-only fixture variants.")

if __name__ == "__main__":
    main()
