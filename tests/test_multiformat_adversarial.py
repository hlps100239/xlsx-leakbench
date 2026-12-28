"""Independent adversarial QA. A refusal is NOT a successful transformation.

All documents contain invented markers, never real identities or credentials.
The positive common-subset tests require output; adversarial edge cases may
fail closed, but if they create a copy its residuals are independently checked.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from tools import make_multiformat_fixtures as f

ROOT = Path(__file__).resolve().parents[1]
MARKERS = (f.VISIBLE, f.SPLIT, f.HIDDEN, f.METADATA, f.NOTE, f.COMMENT, f.STRUCTURAL, f.AUXILIARY)

def available(*mods):
    return all(importlib.util.find_spec(mod) is not None for mod in mods)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def report_json(report):
    return json.dumps(report, ensure_ascii=False)

def independent_office_content(path):
    """Decode every ZIP member plus XML text/attrs/names; also join split runs.
    This intentionally does not call any project parser or verifier.
    """
    fields = []
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        for name in z.namelist():
            fields.append(name)
            data = z.read(name)
            for encoding in ("utf-8", "utf-16le", "utf-16be"):
                fields.append(data.decode(encoding, errors="ignore"))
            if name.endswith((".xml", ".rels")):
                tree = ET.fromstring(data)
                for element in tree.iter():
                    fields.append(element.tag)
                    fields.extend(element.attrib.keys())
                    fields.extend(element.attrib.values())
                fields.extend(tree.itertext())
                fields.append("".join(tree.itertext()))
    return "\n".join(fields)

def independent_pdf_content(path):
    """Read text, decoded streams and dictionaries with independent accessors;
    optionally use Poppler as a second parser (not needed for minimal builds).
    """
    from pypdf import PdfReader
    from pypdf.generic import DictionaryObject, ArrayObject, IndirectObject, StreamObject
    reader = PdfReader(path, strict=True)
    fields = [path.read_bytes().decode("latin-1", errors="ignore")]
    seen = set()
    def walk(obj, depth=0):
        if depth > 60:
            return
        if isinstance(obj, IndirectObject):
            key = (obj.idnum, obj.generation)
            if key in seen:
                return
            seen.add(key)
            walk(obj.get_object(), depth+1)
        elif isinstance(obj, (DictionaryObject, StreamObject)):
            if isinstance(obj, StreamObject):
                try:
                    data = obj.get_data()
                    fields.append(data.decode("latin-1", errors="ignore"))
                except Exception:
                    pass
            for k, v in obj.items():
                fields.append(str(k)); walk(v, depth+1)
        elif isinstance(obj, ArrayObject):
            for v in obj: walk(v, depth+1)
        else:
            fields.append(str(obj))
    walk(reader.trailer)
    for page in reader.pages:
        fields.append(page.extract_text() or "")
    if shutil.which("pdftotext"):
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True)
        fields.append(p.stdout)
    return "\n".join(fields)

class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lbqa-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def assert_redacted_report(self, report, markers=MARKERS):
        encoded = report_json(report)
        for marker in markers:
            self.assertNotIn(marker, encoded, "report emitted raw synthetic target")

    def assert_no_residual(self, out, markers):
        extract = independent_pdf_content if out.suffix == ".pdf" else independent_office_content
        content = extract(out)
        for marker in markers:
            self.assertNotIn(marker, content, "independent parser found residual target")
        return content

    def check_transform(self, name, make, factory, markers, *, must_create=False, mutate=None, allow_lossy=False):
        src = self.root / name
        make(src)
        if mutate: mutate(src)
        before = sha(src)
        out = self.root / ("safe" + src.suffix)
        report = factory.inspect_document(src, known_values=markers)
        self.assert_redacted_report(report)
        args = {"replacements": {v: f.TOKEN+str(i) for i,v in enumerate(markers)}}
        if src.suffix == ".pdf": args["allow_lossy"] = allow_lossy
        transformed = factory.transform_document(src, out, **args)
        self.assertEqual(sha(src), before, "original mutated")
        self.assert_redacted_report(transformed)
        if transformed["status"] == "VERIFIED_COPY_CREATED":
            self.assertTrue(out.is_file(), "success without output")
            text = self.assert_no_residual(out, markers)
            self.assertIn(f.CONTROL, text, "lost ordinary control")
            if must_create:
                self.assertIn(f.TOKEN, text, "no actual token/replacement appears")
        else:
            self.assertFalse(out.exists(), "refusal left output behind")
            self.assertFalse(must_create, "ordinary supported example refused: "+report_json(transformed))
        return transformed

@unittest.skipUnless(available("leakbench.office_formats", "docx", "pptx"), "optional independent Office fixture writers or engine unavailable")
class OfficeAdversarial(Base):
    def test_basic_word_and_powerpoint_positive(self):
        from leakbench import office_formats as engine
        for ext, make in (("docx", f.docx), ("pptx", f.pptx)):
            with self.subTest(ext=ext):
                self.check_transform("plain."+ext, make, engine, (f.VISIBLE,), must_create=True)

    def test_hidden_runs_notes_deleted_text_metadata_and_alt_text(self):
        from leakbench import office_formats as engine
        for ext, gen in (("docx", f.docx), ("pptx", f.pptx)):
            with self.subTest(ext=ext):
                markers = (f.VISIBLE, f.SPLIT, f.HIDDEN, f.METADATA, f.NOTE)
                if ext == "docx": markers += (f.COMMENT,)
                self.check_transform("extended."+ext, lambda p: gen(p,extended=True), engine, markers)
    def test_opaque_relationship_and_xml_namespace_fail_closed_or_remove(self):
        from leakbench import office_formats as engine
        for ext, gen in (("docx", f.docx), ("pptx", f.pptx)):
            for name, modifier, marker in (("opaque", f.add_opaque_office_member, f.HIDDEN),
                                           ("link", f.add_external_office_link, f.HIDDEN),
                                           ("namespace", f.add_structural_secret, f.STRUCTURAL),
                                           ("dtd", f.add_xml_dtd, f.HIDDEN)):
                with self.subTest(ext=ext, case=name):
                    # check_transform uses the same safe output; avoid cross-case collisions.
                    out = self.root / ("safe."+ext)
                    if out.exists(): out.unlink()
                    result = self.check_transform(name+"."+ext, gen, engine, (f.VISIBLE, marker), mutate=modifier)
                    if name in {"opaque", "dtd"}:
                        self.assertNotEqual(result["status"], "VERIFIED_COPY_CREATED", "opaque/invalid content green-lit")

    def test_native_template_opaque_auxiliary_parts_are_not_silently_accepted(self):
        from leakbench import office_formats as engine
        for ext, gen in (("docx", lambda p:f.docx(p,remove_custom=False)),
                         ("pptx", lambda p:f.pptx(p,remove_printer=False))):
            with self.subTest(ext=ext):
                self.check_transform("native-template."+ext,gen,engine,(f.VISIBLE,))
    def test_default_auxiliary_marker_never_silently_retained(self):
        from leakbench import office_formats as engine
        for ext, gen in (("docx", lambda p:f.docx(p,extended=True,remove_custom=False)),
                         ("pptx", lambda p:f.pptx(p,extended=True,remove_printer=False))):
            with self.subTest(ext=ext):
                result=self.check_transform("default-auxiliary."+ext,gen,engine,(f.VISIBLE,f.AUXILIARY),mutate=f.add_default_auxiliary_marker)
                # Opaque auxiliary parts are not supported by this release; don't silently accept an omitted scope.
                self.assertNotEqual(result["status"],"VERIFIED_COPY_CREATED")
    def test_powerpoint_printer_binary_requires_explicitly_approved_removal(self):
        from leakbench import office_formats as engine
        p=f.pptx(self.root/"native.pptx",remove_printer=False)
        f.add_default_auxiliary_marker(p)
        before=sha(p);out=self.root/"new.pptx"
        scan=engine.inspect_document(p,known_values=(f.VISIBLE,))
        self.assertIn("PRINTER_SETTINGS_UNINSPECTED",scan["coverage"]["blockers"])
        denied=engine.transform_document(p,out,replacements={f.VISIBLE:f.TOKEN})
        self.assertNotEqual(denied["status"],"VERIFIED_COPY_CREATED");self.assertFalse(out.exists())
        allowed=engine.transform_document(p,out,replacements={f.VISIBLE:f.TOKEN},remove_printer_settings=True)
        self.assertEqual(allowed["status"],"VERIFIED_COPY_CREATED",report_json(allowed))
        self.assertEqual(sha(p),before);self.assertEqual(allowed["removed_printer_settings"],1)
        text=self.assert_no_residual(out,(f.VISIBLE,f.AUXILIARY))
        self.assertIn(f.CONTROL,text);self.assertNotIn("printerSettings1.bin",text)
        # Unknown binary bytes were not recognized as PII; the entire known
        # validated optional part was explicitly discarded, rather than falsely scanned.
        from pptx import Presentation
        self.assertEqual(len(Presentation(out).slides),1)
    def test_zip_duplicate_and_truncated_are_blocked(self):
        from leakbench import office_formats as engine
        for ext, gen in (("docx", f.docx),("pptx", f.pptx)):
            for case in ("duplicate","truncated"):
                with self.subTest(ext=ext,case=case):
                    p = gen(self.root/("invalid-"+case+"."+ext))
                    if case == "duplicate":
                        import warnings
                        with warnings.catch_warnings():
                            warnings.simplefilter("ignore", UserWarning)
                            with zipfile.ZipFile(p,"a") as z: z.writestr("[Content_Types].xml",b"duplicate")
                    else: p.write_bytes(p.read_bytes()[:120])
                    before = sha(p)
                    out = self.root/("candidate-"+case+"."+ext)
                    rep = engine.transform_document(p,out,replacements={f.VISIBLE:f.TOKEN})
                    self.assertNotEqual(rep["status"],"VERIFIED_COPY_CREATED")
                    self.assertFalse(out.exists()); self.assertEqual(before,sha(p)); self.assert_redacted_report(rep)
    def test_existing_dest_and_source_path_never_overwritten(self):
        from leakbench import office_formats as engine
        p=f.docx(self.root/"source.docx")
        out=self.root/"present.docx"; out.write_bytes(b"preserve existing")
        old=sha(p)
        for dst in (p,out):
            rep=engine.transform_document(p,dst,replacements={f.VISIBLE:f.TOKEN})
            self.assertNotEqual(rep["status"],"VERIFIED_COPY_CREATED")
            self.assertEqual(old,sha(p)); self.assertEqual(out.read_bytes(),b"preserve existing")

@unittest.skipUnless(available("leakbench.pdf_format","reportlab","pypdf"), "optional independent PDF writer or engine unavailable")
class PDFAdversarial(Base):
    def test_positive_plain_text_reconstructed(self):
        from leakbench import pdf_format as engine
        self.check_transform("plain.pdf", f.pdf, engine, (f.VISIBLE,), must_create=True,allow_lossy=True)

    def test_pdf_lossy_copy_requires_explicit_consent(self):
        from leakbench import pdf_format as engine
        p=f.pdf(self.root/"plain.pdf"); old=sha(p); out=self.root/"new.pdf"
        r=engine.transform_document(p, out, replacements={f.VISIBLE:f.TOKEN})
        self.assertNotEqual(r["status"],"VERIFIED_COPY_CREATED")
        self.assertFalse(out.exists()); self.assertEqual(old,sha(p))

    def test_pdf_split_text_and_metadata(self):
        from leakbench import pdf_format as engine
        self.check_transform("split.pdf",lambda p:f.pdf(p,extended=True),engine,(f.VISIBLE,f.SPLIT,f.METADATA),allow_lossy=True)

    def test_pdf_opaque_and_interactive_are_refused(self):
        from leakbench import pdf_format as engine
        for label, modify in (("attachment",f.pdf_attachment),("encrypted",f.pdf_encrypted),("annotation",f.pdf_annotation),("image",None)):
            if label=="image" and not available("PIL"): continue
            with self.subTest(case=label):
                result=self.check_transform(label+".pdf",f.pdf_image if label=="image" else f.pdf,engine,(f.VISIBLE,f.HIDDEN),mutate=modify,allow_lossy=True)
                self.assertNotEqual(result["status"],"VERIFIED_COPY_CREATED")
    @unittest.skipUnless(shutil.which("soffice") or shutil.which("libreoffice"), "optional LibreOffice exported-PDF fixture writer unavailable")
    def test_real_writer_export_pdf_checked_or_refused(self):
        from leakbench import pdf_format as engine
        binary=shutil.which("soffice") or shutil.which("libreoffice")
        profile=self.root/"lo-profile"
        export=self.root/"writer-pdf";export.mkdir()
        for mode in ("basic","extended"):
            with self.subTest(mode=mode):
                doc=f.docx(self.root/("writer-"+mode+".docx"),extended=mode=="extended",remove_custom=False)
                subprocess.run([binary,"-env:UserInstallation="+profile.as_uri(),"--headless","--convert-to","pdf","--outdir",str(export),str(doc)],capture_output=True,text=True,timeout=60,check=True)
                generated=export/("writer-"+mode+".pdf");self.assertTrue(generated.is_file())
                self.check_transform("writer-export-"+mode+".pdf",lambda p:shutil.copyfile(generated,p),engine,(f.VISIBLE,),allow_lossy=True)
                safe=self.root/"safe.pdf"
                if safe.exists():safe.unlink()
    def test_pdf_hidden_text_is_checked_or_refused(self):
        from leakbench import pdf_format as engine
        self.check_transform("invisible.pdf",f.pdf_invisible_text,engine,(f.VISIBLE,f.HIDDEN),allow_lossy=True)
    def test_pdf_malformed_and_output_collision(self):
        from leakbench import pdf_format as engine
        p=self.root/"broken.pdf"; p.write_bytes(b"%PDF-1.7\ntruncated\n"+f.VISIBLE.encode()); before=sha(p)
        out=self.root/"new.pdf"
        r=engine.transform_document(p,out,replacements={f.VISIBLE:f.TOKEN},allow_lossy=True)
        self.assertNotEqual(r["status"],"VERIFIED_COPY_CREATED"); self.assertFalse(out.exists());self.assertEqual(before,sha(p));self.assert_redacted_report(r)
        p=f.pdf(self.root/"valid.pdf"); old=sha(p); out.write_bytes(b"preserve existing")
        for dst in (p,out):
            r=engine.transform_document(p,dst,replacements={f.VISIBLE:f.TOKEN},allow_lossy=True)
            self.assertNotEqual(r["status"],"VERIFIED_COPY_CREATED");self.assertEqual(old,sha(p));self.assertEqual(out.read_bytes(),b"preserve existing")

@unittest.skipUnless(available("leakbench.token_vault","leakbench.prompt_tokens"), "token modules unavailable")
class TokenAdversarial(Base):
    def test_session_opaque_exact_roundtrip_and_foreign_token(self):
        from leakbench.token_vault import TokenVault,TOKEN_RE
        one=TokenVault(); two=TokenVault()
        t=one.token_for(f.VISIBLE); t2=one.token_for(f.HIDDEN)
        self.assertRegex(t,TOKEN_RE); self.assertNotEqual(t,t2)
        self.assertEqual(t,one.token_for(f.VISIBLE))
        other=two.token_for(f.VISIBLE); self.assertNotEqual(t,other)
        modified=t.replace("LB1_","LB1_",1)[:-2]+"]"
        result=one.restore(" ".join((t,other,modified,t2)))
        self.assertEqual(result.text," ".join((f.VISIBLE,other,modified,f.HIDDEN)))
        self.assertEqual(result.summary()["restored_count"],2)
        self.assertGreaterEqual(result.summary()["unknown_count"],1)
        self.assertGreaterEqual(result.summary()["malformed_count"],1)
        self.assert_redacted_report(result.summary())

    def test_prompt_mask_exact_known_recovery_and_summary(self):
        from leakbench.token_vault import TokenVault
        from leakbench.prompt_tokens import mask_text
        vault=TokenVault()
        original=f"{f.VISIBLE} {f.HIDDEN} {f.VISIBLE} {f.CONTROL}"
        masked=mask_text(original,vault,known_values=(f.HIDDEN,f.VISIBLE))
        self.assertNotIn(f.HIDDEN,masked.text);self.assertNotIn(f.VISIBLE,masked.text)
        self.assertIn(f.CONTROL,masked.text)
        self.assertEqual(vault.restore(masked.text).text,original)
        self.assert_redacted_report(masked.summary())

    def test_credential_not_automatically_reversible(self):
        from leakbench.token_vault import TokenVault,VaultError
        from leakbench.prompt_tokens import mask_text,MaskError
        # Shape only, intentionally fake and never used for authentication.
        fake="ghp_"+"Z"*36
        for auto, known in ((True,()),(False,(fake,))):
            with self.subTest(auto=auto):
                v=TokenVault()
                with self.assertRaises((MaskError,VaultError)) as caught:
                    mask_text("token: "+fake,v,known_values=known,auto=auto)
                self.assertNotIn(fake,str(caught.exception))
        with self.assertRaises(VaultError):TokenVault().replacements((fake,))
    def test_tokens_in_url_html_code_headers_are_not_rehydrated(self):
        from leakbench.token_vault import TokenVault
        v=TokenVault();token=v.token_for(f.VISIBLE)
        # Treat remote output as untrusted text; don't rehydrate potentially
        # executable or transmittable URL/header/code contexts automatically.
        risky=(f"https://fixture.example.invalid/{token}",f'<a href="{token}">x</a>',
               f"Authorization: Bearer {token}",f"```sh\necho {token}\n```")
        for phrase in risky:
            with self.subTest(phrase=phrase.split()[0]):
                restored=v.restore(phrase)
                self.assertEqual(restored.text,phrase)
                self.assertGreaterEqual(restored.summary().get("risky_count",0),1)
                self.assert_redacted_report(restored.summary())
        # Ordinary prose remains supported.
        self.assertEqual(v.restore("Hello "+token+".").text,"Hello "+f.VISIBLE+".")
    @unittest.skipUnless(available("pexpect","cryptography"), "optional POSIX PTY or crypto unavailable")
    def test_user_cli_prompt_and_restore_with_hidden_password(self):
        import pexpect
        from leakbench.token_vault import TokenVault,TOKEN_RE
        password="synthetic-long-passphrase"
        def invoke(args,repeat=False):
            child=pexpect.spawn(sys.executable,["-B","-m","leakbench.prompt_tokens",*map(str,args)],cwd=str(ROOT),encoding="utf-8",timeout=30, echo=False)
            child.expect("Local vault passphrase:")
            child.sendline(password)
            if repeat:
                child.expect("Repeat local vault passphrase:")
                child.sendline(password)
            child.expect(pexpect.EOF)
            message=child.before
            child.close()
            self.assertNotIn(password,message)
            self.assertNotIn(f.VISIBLE,message)
            return child.exitstatus,message
        src=self.root/"original-prompt.txt";src.write_text(f"Hello {f.VISIBLE}",encoding="utf-8")
        masked=self.root/"masked.txt";vault=self.root/"prompt.lbvault"
        code,_=invoke(["mask",src,"--out",masked,"--vault",vault],repeat=True)
        self.assertEqual(code,0)
        original=src.read_text();masked_text=masked.read_text()
        self.assertNotIn(f.VISIBLE,masked_text)
        reply=self.root/"reply.txt";reply.write_text(masked_text+"!",encoding="utf-8")
        restored=self.root/"restored.txt"
        code,_=invoke(["restore",reply,"--out",restored,"--vault",vault])
        self.assertEqual(code,0);self.assertEqual(restored.read_text(),original+"!")
        foreign=TokenVault().token_for(f.HIDDEN)
        reply.write_text(masked_text+" "+foreign,encoding="utf-8")
        unresolved=self.root/"unresolved.txt"
        code,_=invoke(["restore",reply,"--out",unresolved,"--vault",vault])
        self.assertNotEqual(code,0);self.assertFalse(unresolved.exists())
        self.assertEqual(src.read_text(),original)
    @unittest.skipUnless(available("cryptography"),"optional encrypted-vault dependency unavailable")
    def test_persisted_vault_wrong_password_tamper_collision(self):
        from leakbench.token_vault import TokenVault,VaultError
        vault=TokenVault();token=vault.token_for(f.VISIBLE)
        path=self.root/"test.vault";password="synthetic-only-strong-password"
        vault.save(path,password); raw=path.read_bytes()
        for marker in (f.VISIBLE, password, token): self.assertNotIn(marker.encode(),raw)
        self.assertEqual(TokenVault.load(path,password).restore(token).text,f.VISIBLE)
        with self.assertRaises(VaultError) as wrong:TokenVault.load(path,"wrong-synth-password")
        self.assertNotIn(f.VISIBLE,str(wrong.exception))
        with self.assertRaises(VaultError):vault.save(path,password)
        self.assertEqual(raw,path.read_bytes())
        tampered=self.root/"tampered.vault"; b=bytearray(raw);b[len(b)//2]^=1;tampered.write_bytes(b)
        with self.assertRaises(VaultError):TokenVault.load(tampered,password)
        if hasattr(Path,"symlink_to"):
            link=self.root/"symlink.vault"
            try: link.symlink_to(path)
            except OSError: pass
            else:
                with self.assertRaises(VaultError):TokenVault.load(link,password)
                with self.assertRaises(VaultError):vault.save(link,password)
                self.assertEqual(raw,path.read_bytes())

@unittest.skipUnless(available("leakbench.document_workflow","docx","pptx","reportlab","pypdf","cryptography","openpyxl"), "optional integrated workflow dependencies unavailable")
class IntegratedAdversarial(Base):
    def test_unified_four_formats_tokenization_and_exact_restore(self):
        from leakbench.document_workflow import scan,protect
        from leakbench.token_vault import TokenVault,TOKEN_RE
        from openpyxl import Workbook, load_workbook
        def xlsx(path):
            w=Workbook();s=w.active;s["A1"]=f.VISIBLE;s["A2"]=f.CONTROL;w.save(path)
        values=[("qa-value",f.VISIBLE)]
        for ext, make in (("xlsx",xlsx),("docx",f.docx),("pptx",f.pptx),("pdf",f.pdf)):
            with self.subTest(ext=ext):
                if ext=="pdf" and not available("leakbench.pdf_format"): continue
                p=self.root/("original."+ext);make(p);before=sha(p)
                folder=self.root/("out-"+ext);folder.mkdir();vault_path=self.root/(ext+".lbvault")
                rev=scan(p,values)
                self.assert_redacted_report(rev.report)
                result=protect(rev,action="tokenize",lossy=ext=="pdf",output_dir=folder,vault_path=vault_path,password="synthetic-only-password")
                self.assert_redacted_report(result)
                self.assertEqual(before,sha(p));self.assertTrue(result["output_created"],report_json(result))
                self.assertTrue(vault_path.is_file())
                vault=TokenVault.load(vault_path,"synthetic-only-password")
                out=folder/result["output_name"]
                if ext=="xlsx":
                    w=load_workbook(out,read_only=True); text=w.active["A1"].value
                    self.assertEqual(w.active["A2"].value,f.CONTROL);w.close()
                    self.assert_no_residual(out,(f.VISIBLE,))  # Independent OOXML ZIP, not just visible cell.
                else:text=self.assert_no_residual(out,(f.VISIBLE,))
                tokens=set(TOKEN_RE.findall(text))
                self.assertTrue(tokens,"no opaque token present")
                self.assertIn(f.VISIBLE,{vault.restore(t).text for t in tokens})
                self.assertNotIn(f.VISIBLE,vault_path.read_bytes().decode("latin-1"))
    def test_integrated_reversible_credential_refused(self):
        from leakbench.document_workflow import scan,protect
        from openpyxl import Workbook
        fake="ghp_"+"Z"*36
        p=self.root/"synthetic.xlsx"; w=Workbook();w.active["A1"]=fake;w.save(p)
        before=sha(p);revision=scan(p,[("qa-secret",fake)])
        folder=self.root/"out";folder.mkdir();vault=self.root/"new.lbvault"
        result=protect(revision,action="tokenize",output_dir=folder,vault_path=vault,password="synthetic-only-password")
        self.assertFalse(result["output_created"]);self.assertFalse(vault.exists());self.assertEqual(list(folder.iterdir()),[])
        self.assertEqual(before,sha(p));self.assertNotIn(fake,report_json(result))
    def test_final_basename_collision_not_released(self):
        from unittest.mock import patch
        from leakbench.document_workflow import scan,protect
        secret="qa-hidden"
        p=f.docx(self.root/"original.docx");before=sha(p)
        rev=scan(p,[("qa-filename",secret),("qa-visible",f.VISIBLE)])
        folder=self.root/"out";folder.mkdir()
        outname="protected-"+secret+".docx"
        with patch("leakbench.document_workflow._new_name",return_value=outname):
            result=protect(rev,action="mask",output_dir=folder)
        self.assertFalse(result["output_created"]);self.assertFalse((folder/outname).exists())
        self.assertEqual(before,sha(p));self.assertNotIn(secret,report_json(result))
    def test_xlsx_structural_unicode_known_residual_or_safe_refusal(self):
        from leakbench.document_workflow import scan,protect
        from leakbench.xlsxpkg import build_parts,zip_bytes
        # Namespaces/attributes and decoded character references are not visible cells.
        # Each successful copy must pass an independent raw/decoded ZIP walk.
        marker="QA-STRUCT-FA95"
        for variant in ("namespace","foreign-attr","unicode-entity"):
            with self.subTest(variant=variant):
                parts=build_parts({"sheets":[{"name":"ordinary","cells":[("A1",("inline",f.VISIBLE)),("B1",("inline",f.CONTROL))]}]})
                key="xl/worksheets/sheet1.xml"
                if variant=="namespace": fragment=f'<probe:meta xmlns:probe="urn:{marker}"/>'
                elif variant=="foreign-attr": fragment=f'<probe:meta xmlns:probe="urn:synthetic" probe:uid="{marker}"/>'
                else: fragment='<probe:meta xmlns:probe="urn:synthetic" probe:uid="QA-STRUCT-FA&#x39;5"/>'
                ext=f'<extLst><ext uri="{{42D2B30A-7C55-4DD4-B88C-A728CC8CE072}}">{fragment}</ext></extLst>'.encode()
                parts[key]=parts[key].replace(b"</worksheet>",ext+b"</worksheet>")
                p=self.root/(variant+".xlsx");p.write_bytes(zip_bytes(parts));before=sha(p)
                folder=self.root/("out-"+variant);folder.mkdir()
                result=protect(scan(p,[("qa-visible",f.VISIBLE),("z-target-2",marker)]),action="mask",output_dir=folder)
                self.assertEqual(before,sha(p));self.assertNotIn(marker,report_json(result))
                if result["output_created"]:
                    self.assert_no_residual(folder/result["output_name"],(f.VISIBLE,marker))
                else:self.assertEqual(list(folder.iterdir()),[])
    def test_file_changes_between_preview_and_action_are_refused(self):
        from leakbench.document_workflow import scan,protect
        p=f.docx(self.root/"original.docx"); revision=scan(p,[("qa-target",f.VISIBLE)])
        p.write_bytes(b"changed since review")
        folder=self.root/"out";folder.mkdir()
        result=protect(revision,action="mask",output_dir=folder)
        self.assertFalse(result["output_created"]);self.assertEqual(list(folder.iterdir()),[])
    def test_replaced_file_same_bytes_not_same_identity(self):
        from leakbench.document_workflow import scan,protect
        p=f.docx(self.root/"original.docx");before=sha(p)
        rev=scan(p,[("z-target",f.VISIBLE)])
        swap=self.root/"swap.docx";swap.write_bytes(p.read_bytes());swap.replace(p)
        self.assertEqual(before,sha(p))
        folder=self.root/"out";folder.mkdir()
        result=protect(rev,action="mask",output_dir=folder)
        self.assertFalse(result["output_created"]);self.assertEqual(list(folder.iterdir()),[])
    def test_cli_scan_report_no_raw_values_or_output(self):
        p=f.docx(self.root/"sensitive-name.docx")
        values=self.root/"local-values.json"
        values.write_text(json.dumps({"values":[{"id":"qa-target","value":f.VISIBLE}]}),encoding="utf-8")
        before=sha(p)
        run=subprocess.run([sys.executable,"-B","-m","leakbench","documents",str(p),"--values",str(values)],cwd=ROOT,capture_output=True,text=True)
        self.assertTrue(run.stdout,run.stderr)
        self.assertNotIn(f.VISIBLE,run.stdout+run.stderr)
        self.assertEqual(before,sha(p));self.assertEqual({p,values},set(self.root.iterdir()))

if __name__=="__main__":
    unittest.main()
