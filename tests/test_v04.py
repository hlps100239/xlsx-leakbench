"""v0.4 local privacy integration tests. Values are synthetic or published test checksums."""
import contextlib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from leakbench.discovery import discover, recognize, tw_id_valid, tw_ubn_valid, luhn_valid
from leakbench.sanitize import sanitize_copy
from leakbench.verify import UsageError, load_values, verify
from leakbench.xlsxpkg import build_parts, zip_bytes, validate_package

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "fictional.customer@example.invalid"
NAME = "測試姓名甲"
ADDRESS = "虛構測試縣示例路88號"
MOBILE = "0900-000-000"
TW_ID = "A123456789"    # official published checksum illustration, not a claimed identity
UBN = "10458570"         # official published test case
CARD = "4242 4242 4242 4242"  # public test card number
FAKE_KEY = "ghp_" + "Z" * 36
MARKER = "SYNTHETIC_LEAK_CHECK"
PRIVATE_KEY_MARKER = "-----BEGIN PRIVATE KEY-----"


def make(dst, cells=None, **extra):
    spec = {"sheets": [{"name": "Sheet1", "cells": cells or [("A1", ("inline", "ordinary data"))]}], **extra}
    dst.write_bytes(zip_bytes(build_parts(spec)))
    return dst


def repack(src, dst, edits=None, add=None, *, comment=None, metadata=None):
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(dst, "w") as out:
        for i in z.infolist():
            data = z.read(i)
            if i.filename in (edits or {}):
                data = edits[i.filename](data.decode("utf8")).encode("utf8")
            if metadata and i.filename == "xl/workbook.xml":
                i.comment = metadata
                i.extra = bytes.fromhex("feca") + len(metadata).to_bytes(2, "little") + metadata
            out.writestr(i, data)
        for n, data in (add or {}).items():
            out.writestr(n, data)
        if comment:
            out.comment = comment
    return dst


def raw_members(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


class Recognition(unittest.TestCase):
    def test_checksum_validators(self):
        self.assertTrue(tw_id_valid(TW_ID))
        self.assertFalse(tw_id_valid(TW_ID[:-1] + "0"))
        self.assertTrue(tw_ubn_valid(UBN))
        self.assertFalse(tw_ubn_valid("00000000"))
        self.assertTrue(luhn_valid(CARD))
        self.assertFalse(luhn_valid(CARD[:-1]+"0"))

    def test_recognizers(self):
        expected = {EMAIL: "email", MOBILE: "tw_mobile", TW_ID: "tw_personal_id", UBN: "tw_business_id_candidate",
                    CARD: "payment_card_candidate", FAKE_KEY: "github_token"}
        for value, kind in expected.items():
            with self.subTest(kind=kind):
                self.assertIn((kind, value), list(recognize(value)))
        self.assertIn(("credential", "fictional-key-abc"), list(recognize("api_key=fictional-key-abc")))
        self.assertIn(("email", EMAIL), list(recognize(EMAIL.replace("@", "%40"))))
        self.assertFalse(list(recognize("invoice total 135.21")))
        self.assertFalse(list(recognize("abcdefghijk12345678z")))
        self.assertFalse(list(recognize("x" + TW_ID + "x")))

    def test_fullwidth_normalization(self):
        wide = "".join(chr(ord(c)+0xfee0) if "!"<=c<="~" else c for c in EMAIL)
        self.assertIn(("email", EMAIL), list(recognize(wide)))


class Privacy(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.d = Path(self.temp.name)
        self.src, self.out = self.d/"input.xlsx", self.d/"output.xlsx"

    def tearDown(self):
        self.temp.cleanup()

    def assert_cleaned(self, src, known=None, auto=True):
        before = hashlib.sha256(src.read_bytes()).digest()
        r = sanitize_copy(src, self.out, known, auto=auto)
        self.assertEqual(r["verdict"], "SANITIZED", r)
        self.assertTrue(self.out.exists())
        self.assertTrue(r["output_created"])
        self.assertEqual(hashlib.sha256(src.read_bytes()).digest(), before)
        self.assertFalse(validate_package(self.out))
        if known:
            self.assertEqual(verify(self.out, known, strict=True)["verdict"], "CLEAN")
        if auto:
            self.assertEqual(discover(self.out)["verdict"], "CLEAN")
        return r

    def test_discovery_and_masking_contextual_and_shared(self):
        make(self.src, [
            ("A1",("inline","姓名")), ("B1",("inline","地址")), ("C1",("inline","Phone")),
            ("A2",("s",NAME)), ("B2",("inline",ADDRESS)), ("C2",("inline",MOBILE)),
            ("D2",("rich",[EMAIL[:12],EMAIL[12:]])), ("E2",("inline",FAKE_KEY)),
            ("F2",("inline",TW_ID)), ("G2",("inline",UBN)), ("H2",("inline",CARD)),
            ("I2",("f","1+2","3")), ("J2",("n","11.25")),
        ])
        r = discover(self.src)
        self.assertEqual(r["verdict"], "LEAK")
        for kind in ("person_name_column_candidate","address_column_candidate","tw_mobile","email",
                     "github_token","tw_personal_id","tw_business_id_candidate","payment_card_candidate"):
            self.assertIn(kind,r["categories"])
        report = json.dumps(r,ensure_ascii=False)
        for val in (NAME,ADDRESS,EMAIL,MOBILE,FAKE_KEY,TW_ID,UBN,CARD):
            self.assertNotIn(val,report)
        before = raw_members(self.src)
        self.assert_cleaned(self.src)
        after = raw_members(self.out)
        self.assertEqual(set(before),set(after))
        for n in before:
            if n not in ("xl/worksheets/sheet1.xml","xl/sharedStrings.xml"):
                self.assertEqual(before[n],after[n],n)
        self.assertIn(b"<f>1+2</f><v>3</v>",after["xl/worksheets/sheet1.xml"])
        self.assertIn(b"<v>11.25</v>",after["xl/worksheets/sheet1.xml"])

    def test_exact_mask_retains_surrounding_text_across_runs(self):
        make(self.src,[("A1",("rich",["prefix " + EMAIL[:12],EMAIL[12:] + " suffix"])),
                       ("B1",("inline","start "+EMAIL+" end"))])
        self.assert_cleaned(self.src)
        after=raw_members(self.out)
        self.assertIn(b"prefix REDACTED",after["xl/sharedStrings.xml"])
        self.assertIn(b" suffix",after["xl/sharedStrings.xml"])
        self.assertIn(b"start REDACTED end",after["xl/worksheets/sheet1.xml"])

    def test_ooxml_string_escape_detected_and_removed(self):
        escaped=EMAIL.replace("@","_x0040_")
        make(self.src,[("A1",("inline",escaped))])
        self.assertEqual(discover(self.src)["verdict"],"LEAK")
        self.assert_cleaned(self.src)
        self.assertNotIn(escaped.encode(),raw_members(self.out)["xl/worksheets/sheet1.xml"])

    def test_two_character_context_name_is_candidate_but_refused(self):
        make(self.src,[("A1",("inline","姓名")),("A2",("inline","測甲"))])
        r=discover(self.src)
        self.assertEqual(r["verdict"],"LEAK")
        self.assertFalse(r["coverage_complete"])
        self.assertFalse(sanitize_copy(self.src,self.out)["output_created"])

    def test_late_row_recognition(self):
        make(self.src,[("A1",("inline","header")),("A10000",("inline",EMAIL))])
        self.assert_cleaned(self.src)

    def test_typed_rgb_color_is_not_business_id(self):
        make(self.src)
        p=repack(self.src,self.d/"colors.xlsx",edits={"xl/styles.xml":
            lambda x:x.replace("</styleSheet>",f'<colors><indexedColors><rgbColor rgb="{UBN}"/></indexedColors></colors></styleSheet>')})
        self.assertEqual(discover(p)["verdict"],"CLEAN")
        p2=make(self.d/"cell.xlsx",[("A1",("n",UBN))])
        self.assertEqual(discover(p2)["verdict"],"LEAK")

    def test_explicit_column_and_ambiguous_opt_in(self):
        make(self.src,[("A1",("inline","name")),("A2",("inline",NAME)),("B1",("inline","private field")),
                       ("B2",("inline","fictional-user-value"))])
        r=discover(self.src)
        self.assertGreater(r["ambiguous_context_candidates"],0)
        self.assertEqual(sanitize_copy(self.src,self.out).get("reason"),"ambiguous_header_candidate_requires_opt_in")
        self.assertFalse(self.out.exists())
        r=sanitize_copy(self.src,self.out,allow_ambiguous=True,columns={1:{2}})
        self.assertEqual(r["verdict"],"SANITIZED",r)
        self.assertNotIn(b"fictional-user-value",raw_members(self.out)["xl/worksheets/sheet1.xml"])
        self.assertNotIn(NAME.encode(),raw_members(self.out)["xl/worksheets/sheet1.xml"])

    def test_selected_missing_column_refuses(self):
        make(self.src)
        self.assertEqual(discover(self.src,columns={2:{1}})["exit_code"],2)
        self.assertFalse(sanitize_copy(self.src,self.out,columns={2:{1}})["output_created"])

    def test_utf16_metadata_lexical_roundtrip(self):
        make(self.src,core={"title":EMAIL})
        p=self.d/"utf16.xlsx"
        with zipfile.ZipFile(self.src) as z, zipfile.ZipFile(p,"w") as out:
            for n in z.namelist():
                data=z.read(n)
                if n=="docProps/core.xml":
                    data=data.decode("utf8").replace('encoding="UTF-8"','encoding="UTF-16"').encode("utf-16")
                out.writestr(n,data)
        r=self.assert_cleaned(p)
        changed=raw_members(self.out)["docProps/core.xml"]
        self.assertTrue(changed.startswith((bytes.fromhex("fffe"),bytes.fromhex("feff"))))
        self.assertIn('encoding="UTF-16"',changed.decode("utf-16"))
        self.assertNotIn(EMAIL,changed.decode("utf-16"))

    def test_stale_constant_formula_cache_opt_in(self):
        make(self.src,[("A1",("f",'"fixed text"',EMAIL))])
        self.assertFalse(sanitize_copy(self.src,self.out)["output_created"])
        r=sanitize_copy(self.src,self.out,clear_stale_constant_cache=True)
        self.assertEqual(r["verdict"],"SANITIZED",r)
        self.assertIn("stale_constant_formula_caches",r["counts"])
        self.assertIn(b'<f>"fixed text"</f>',raw_members(self.out)["xl/worksheets/sheet1.xml"])

    def test_derived_formula_and_dynamic_string_refusal(self):
        make(self.src,[("A1",("f",'"fictional.customer"&"@example.invalid"',""))])
        r=verify(self.src,[("k",EMAIL)],strict=True)
        self.assertEqual(r["verdict"],"LEAK")
        self.assertTrue(any(f["kind"]=="formula-derived-literal" for f in r["findings"]))
        self.assertEqual(discover(self.src)["verdict"],"LEAK")
        self.assertFalse(sanitize_copy(self.src,self.out,clear_stale_constant_cache=True)["output_created"])
        make(self.src,[("A1",("f","B1&C1",""))])
        self.assertEqual(verify(self.src,[("k",EMAIL)])["verdict"],"INCOMPLETE")
        self.assertEqual(discover(self.src)["verdict"],"INCOMPLETE")

    def test_relationship_case_mismatch_no_false_clean(self):
        p=repack(ROOT/"fixtures/L04_date_serial.xlsx",self.src,edits={"xl/_rels/workbook.xml.rels":
                 lambda x:x.replace("worksheets/sheet1.xml","Worksheets/Sheet1.xml")})
        values=load_values(ROOT/"fixtures/values.json")
        r=verify(p,values)
        self.assertEqual(r["verdict"],"LEAK",r)
        self.assertFalse(r["coverage"]["complete"])
        self.assertFalse(sanitize_copy(p,self.out,values,auto=False)["output_created"])

    def test_untyped_date_serial_ambiguous_sanitizer_refusal(self):
        p=repack(ROOT/"fixtures/L04_date_serial.xlsx",self.src,edits={"xl/worksheets/sheet1.xml":
                 lambda x:x.replace(' s="1"',"")})
        values=load_values(ROOT/"fixtures/values.json")
        # Nonstrict verify preserves the historical wrong-style decoy convention but
        # surfaces ambiguity explicitly; strict verification and sanitizer refuse.
        r=verify(p,values)
        self.assertEqual(r["verdict"],"CLEAN")
        self.assertTrue(any("untyped date-serial ambiguity" in g["reason"] for g in r["coverage"]["coverage_gaps"]))
        self.assertTrue(any("untyped numeric" in note for note in r["notes"]))
        self.assertEqual(verify(p,values,strict=True)["verdict"],"INCOMPLETE")
        self.assertFalse(sanitize_copy(p,self.out,values,auto=False)["output_created"])

    def test_zip_overlapping_local_entries_and_count_lie(self):
        make(self.src)
        raw=bytearray(self.src.read_bytes())
        eocd=raw.rfind(b"PK"+bytes([5,6]))
        import struct
        central=struct.unpack_from("<I",raw,eocd+16)[0]
        nlen,xlen,clen=struct.unpack_from("<HHH",raw,central+28)
        second=central+46+nlen+xlen+clen
        offset=struct.unpack_from("<I",raw,central+42)[0]
        struct.pack_into("<I",raw,second+42,offset)
        aliased=self.d/"alias.xlsx";aliased.write_bytes(raw)
        self.assertEqual(verify(aliased,[("k",EMAIL)])["verdict"],"MALFORMED")
        self.assertEqual(discover(aliased)["verdict"],"MALFORMED")
        raw=bytearray(self.src.read_bytes())
        eocd=raw.rfind(b"PK"+bytes([5,6]))
        struct.pack_into("<HH",raw,eocd+8,1,1)
        lied=self.d/"lied.xlsx";lied.write_bytes(raw)
        r=verify(lied,[("k",EMAIL)],{"max_members":2})
        self.assertEqual(r["verdict"],"INCOMPLETE")
        self.assertTrue(any("actual member count" in p for p in r["problems"]))

    def test_threaded_guid_not_confused_with_payment_card(self):
        make(self.src)
        guid="{42424242-4242-4242-4242-424242424242}"
        p=repack(self.src,self.d/"guids.xlsx",edits={"[Content_Types].xml":lambda x:x.replace("</Types>",
            '<Override PartName="/xl/persons/person.xml" ContentType="application/vnd.ms-excel.person+xml"/></Types>')},
            add={"xl/persons/person.xml":f'<personList xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"><person id="{guid}" userId="{EMAIL}" displayName="Test"/></personList>'.encode()})
        r=discover(p)
        self.assertEqual(r["verdict"],"LEAK")
        self.assertIn("email",r["categories"])
        self.assertNotIn("payment_card_candidate",r["categories"])
        self.assert_cleaned(p)
        self.assertIn(guid.encode(),raw_members(self.out)["xl/persons/person.xml"])

    def test_cli_invalid_argument_is_not_echoed(self):
        make(self.src)
        secret="synthetic-secret-not-a-real-value"
        r=subprocess.run([sys.executable,"-B","-m","leakbench","discover",str(self.src),"--"+secret],
                         cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(r.returncode,3)
        self.assertNotIn(secret,r.stdout+r.stderr)
        self.assertIn("invalid arguments",r.stderr)

    def test_formatted_phone_exact_and_normalized_residue(self):
        phone="(02) 1234-0000"
        pairs=[("known-phone",phone)]
        make(self.src,[("A1",("inline","before "+phone+" after")),
                       ("A2",("inline","before 02 - 1234-0000 after")),
                       ("A3",("inline","longer 10212340000 decoy"))])
        r=verify(self.src,pairs,strict=True)
        self.assertEqual(r["verdict"],"LEAK")
        self.assertEqual(len(r["findings"]),2)
        self.assert_cleaned(self.src,pairs,False)
        sheet=raw_members(self.out)["xl/worksheets/sheet1.xml"]
        self.assertNotIn(phone.encode(),sheet)
        self.assertIn(b"10212340000",sheet)
        self.assertIn(b"before REDACTED after",sheet)

    def test_exact_digit_format_with_extended_separators(self):
        value="1234           5678"
        make(self.src,[("A1",("inline",value))])
        self.assertEqual(verify(self.src,[("k",value)],strict=True)["verdict"],"LEAK")
        self.assert_cleaned(self.src,[("k",value)],False)

    def test_automatic_formatted_tw_and_nanp_phone(self):
        tw="(02) 1234-0000"; us="+1 202-555-0100"
        make(self.src,[("A1",("inline","call "+tw)),("A2",("inline","call "+us))])
        r=discover(self.src)
        self.assertIn("tw_landline",r["categories"])
        self.assertIn("nanp_phone_candidate",r["categories"])
        self.assert_cleaned(self.src)
        sheet=raw_members(self.out)["xl/worksheets/sheet1.xml"]
        self.assertNotIn(tw.encode(),sheet);self.assertNotIn(us.encode(),sheet)

    def test_numeric_known_cell_blank_preserves_cell(self):
        make(self.src, [("A1",("n","1234567890")),("B1",("n","9"))])
        self.assert_cleaned(self.src,[("k","1234567890")],False)
        sheet=raw_members(self.out)["xl/worksheets/sheet1.xml"]
        self.assertIn(b'<c r="A1"></c>',sheet)
        self.assertIn(b'<c r="B1"><v>9</v></c>',sheet)

    def test_split_rich_and_hidden_fixtures(self):
        cases=("L05_rich_text_split","L08_hidden_sheet","L09_very_hidden_sheet",
               "L10_hidden_row","L11_hidden_column","L12_comment","L17_orphan_shared_string",
               "L19_document_property","L04_date_serial")
        v=load_values(ROOT/"fixtures/values.json")
        for name in cases:
            with self.subTest(case=name):
                self.assert_cleaned(ROOT/f"fixtures/{name}.xlsx",v,False)
                self.out.unlink()

    def test_native_excel_pivot(self):
        p=ROOT/"excel/E01_pivot_cache_marker.xlsx"
        v=load_values(ROOT/"excel/values.json")
        r=self.assert_cleaned(p,v,False)
        self.assertGreater(r["counts"]["pivot_string_values"],0)
        before,after=raw_members(p),raw_members(self.out)
        self.assertEqual(set(before),set(after))
        for n in before:
            if not n.startswith("xl/pivotCache/"):
                self.assertEqual(before[n],after[n],n)

    def test_issue_specific_metadata_and_validation(self):
        v=load_values(ROOT/"heldout/values.json")
        for name in ("H15_validation_prompt","H16_page_header","H11_keywords_property"):
            with self.subTest(case=name):
                self.assert_cleaned(ROOT/f"heldout/{name}.xlsx",v,False)
                self.out.unlink()

    def test_unsupported_reference_and_formula_surfaces_block(self):
        v=load_values(ROOT/"fixtures/values.json")
        for name in ("L13_formula_text","L14_formula_cache","L18_defined_name","L20_sheet_name",
                     "L16_pivot_record_number","L21_embedded_binary_utf16","C04_clean_image_gap","L22_dtd_entity_literal"):
            with self.subTest(case=name):
                r=sanitize_copy(ROOT/f"fixtures/{name}.xlsx",self.out,v,auto=False)
                self.assertEqual(r["exit_code"],2,r)
                self.assertFalse(self.out.exists())
        v=load_values(ROOT/"heldout/values.json")
        for n in ("H17_number_format_literal","H18_table_header"):
            r=sanitize_copy(ROOT/f"heldout/{n}.xlsx",self.out,v,auto=False)
            self.assertFalse(r["output_created"])
            self.assertFalse(self.out.exists())

    def test_zip_comment_and_local_metadata_stripped(self):
        make(self.src)
        p=repack(self.src,self.d/"metadata.xlsx",comment=EMAIL.encode(),metadata=EMAIL.encode())
        r=discover(p)
        self.assertEqual(r["verdict"],"LEAK")
        self.assertFalse(r["coverage_complete"])
        self.assert_cleaned(p)
        with zipfile.ZipFile(self.out) as z:
            self.assertFalse(z.comment)
            self.assertTrue(all(not i.comment and not i.extra for i in z.infolist()))

    def test_zip_trailing_bytes_and_prefix_not_clean(self):
        make(self.src)
        for payload in (self.src.read_bytes()+b"surplus-data",b"surplus-data"+self.src.read_bytes()):
            p=self.d/"envelope.xlsx";p.write_bytes(payload)
            r=discover(p)
            self.assertEqual(r["exit_code"],2,r)
            self.assertFalse(sanitize_copy(p,self.out)["output_created"])
            self.assertFalse(self.out.exists())

    def test_private_key_marker_fail_closed(self):
        make(self.src,[("A1",("inline",PRIVATE_KEY_MARKER)),("A2",("inline","TEST-NOT-A-REAL-KEY"))])
        r=sanitize_copy(self.src,self.out)
        self.assertEqual(r.get("reason"),"private_key_requires_manual_review",r)
        self.assertFalse(self.out.exists())

    def test_existing_output_and_in_place_refuse(self):
        make(self.src)
        self.out.write_bytes(b"do not overwrite")
        with self.assertRaises(UsageError):
            sanitize_copy(self.src,self.out)
        with self.assertRaises(UsageError):
            sanitize_copy(self.src,self.src)
        self.assertEqual(self.out.read_bytes(),b"do not overwrite")

    def test_sensitive_output_filename_blocks(self):
        make(self.src,[("A1",("inline",EMAIL))])
        with self.assertRaises(UsageError):
            sanitize_copy(self.src,self.d/(EMAIL+".xlsx"),[("k",EMAIL)],auto=False)

    def test_unvalidated_copy_not_installed(self):
        make(self.src,[("A1",("inline",EMAIL))])
        with patch("leakbench.sanitize.validate_package",side_effect=[[],["synthetic failure"]]):
            r=sanitize_copy(self.src,self.out)
        self.assertEqual(r.get("reason"),"output_structure_validation_failed",r)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.d.iterdir()),[self.src])

    def test_no_raw_filename_or_marker_in_auto_report(self):
        p=make(self.d/(EMAIL+".xlsx"),[("A1",("inline",FAKE_KEY))])
        text=json.dumps(discover(p))
        self.assertNotIn(EMAIL,text)
        self.assertNotIn(FAKE_KEY,text)

    def test_hidden_comment_xml(self):
        make(self.src)
        p=repack(self.src,self.d/"comment.xlsx",edits={"xl/workbook.xml":lambda x:x.replace("</workbook>",f"<!--{EMAIL}--></workbook>")})
        self.assert_cleaned(p)
        self.assertNotIn(EMAIL.encode(),raw_members(self.out)["xl/workbook.xml"])

    def test_unclassified_sensitive_attribute_blocks(self):
        make(self.src)
        p=repack(self.src,self.d/"attribute.xlsx",edits={"xl/worksheets/sheet1.xml":
                 lambda x:x.replace('<c r="A1"',f'<c testAttribute="{EMAIL}" r="A1"')})
        self.assertEqual(discover(p)["verdict"],"LEAK")
        self.assertFalse(sanitize_copy(p,self.out)["output_created"])
        self.assertFalse(self.out.exists())

    def test_relationship_target_percent_encoded_and_chart_cache(self):
        make(self.src)
        # Synthetic OOXML structural fixtures (not an assertion of native Excel chart rendering).
        ns="http://schemas.openxmlformats.org/package/2006/relationships"
        rt="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        chartns="http://schemas.openxmlformats.org/drawingml/2006/chart"
        target=EMAIL.replace("@","%40")
        p=repack(self.src,self.d/"extra.xlsx",edits={"xl/worksheets/sheet1.xml":
            lambda x:x.replace("</worksheet>",'<hyperlinks><hyperlink ref="A1" r:id="rId1"/></hyperlinks></worksheet>'),
            "[Content_Types].xml": lambda x:x.replace("</Types>",'<Override PartName="/xl/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>')},
            add={"xl/worksheets/_rels/sheet1.xml.rels":f'<Relationships xmlns="{ns}"><Relationship Id="rId1" Type="{rt}/hyperlink" Target="mailto:{target}" TargetMode="External"/></Relationships>'.encode(),
                 "xl/charts/chart1.xml":f'<c:chartSpace xmlns:c="{chartns}"><c:strCache><c:pt idx="0"><c:v>{EMAIL}</c:v></c:pt></c:strCache></c:chartSpace>'.encode()})
        r=self.assert_cleaned(p)
        self.assertGreater(r["counts"]["external_hyperlinks"],0)
        self.assertGreater(r["counts"]["chart_string_cache"],0)

    def test_threaded_comment_text_and_display_name(self):
        make(self.src)
        p=repack(self.src,self.d/"threaded.xlsx",edits={"[Content_Types].xml":lambda x:x.replace("</Types>",
            '<Override PartName="/xl/threadedComments/threadedComment1.xml" ContentType="application/vnd.ms-excel.threadedcomments+xml"/><Override PartName="/xl/persons/person.xml" ContentType="application/vnd.ms-excel.person+xml"/></Types>')},
            add={"xl/threadedComments/threadedComment1.xml":f'<ThreadedComments xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"><threadedComment ref="A1"><text>{EMAIL}</text></threadedComment></ThreadedComments>'.encode(),
                 "xl/persons/person.xml":f'<personList xmlns="http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments"><person displayName="{EMAIL}" userId="{EMAIL}" id="{{00000000-0000-0000-0000-000000000000}}"/></personList>'.encode()})
        r=self.assert_cleaned(p)
        self.assertGreater(r["counts"]["comments"],0)
        self.assertGreater(r["counts"]["comment_authors"],0)
        self.assertIn(b"{00000000-0000-0000-0000-000000000000}",raw_members(self.out)["xl/persons/person.xml"])
