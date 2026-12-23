import io,json,pathlib,re,subprocess,sys,tempfile,unittest,warnings,zipfile
from leakbench.data_only import export_data_only
from leakbench.xlsxpkg import build_parts,zip_bytes
from leakbench.verify import verify
from leakbench.discovery import discover

M="SYNTHETIC-DATA-ONLY-MARKER-72651"
UNKNOWN="fixture-user@example.invalid"
VALUES=[("m01",M)]

def fixture(**kw):
    spec={"sheets":[{"name":"source name","cells":[("A1",("inline","safe")),("B1",("n","42"))]}]}
    spec.update(kw)
    return build_parts(spec)

def zipped(parts):
    return zip_bytes(parts,compress=zipfile.ZIP_DEFLATED)

def change(parts,name,needle,replacement):
    parts[name]=parts[name].replace(needle,replacement)
    return parts

class TestDataOnly(unittest.TestCase):
    def run_export(self,src,values=VALUES,expect=True,**kwargs):
        with tempfile.TemporaryDirectory() as d:
            source=pathlib.Path(d)/(M+".xlsx");output=pathlib.Path(d)/"safe-view.xlsx"
            source.write_bytes(src)
            r=export_data_only(source,output,values,**kwargs)
            self.assertEqual(source.read_bytes(),src)
            self.assertNotIn(M,json.dumps(r));self.assertNotIn(d,json.dumps(r))
            self.assertEqual(r["output_created"],expect,r)
            self.assertEqual(output.exists(),expect)
            if not expect:return r,None,None
            self.assertEqual(r["verdict"],"DATA_ONLY_EXPORTED",r)
            self.assertTrue(r["lossy"]);self.assertEqual(r["exit_code"],0)
            b=output.read_bytes()
            if values:self.assertEqual(verify(output,values,strict=True)["verdict"],"CLEAN")
            self.assertEqual(discover(output)["verdict"],"CLEAN")
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                self.assertFalse(z.comment)
                self.assertNotIn(M.encode(),b"".join(z.read(n) for n in z.namelist()))
                self.assertTrue(all(not x.extra and not x.comment for x in z.infolist()))
                self.assertTrue(all(n in {"[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels"} or
                                    re.fullmatch("xl/worksheets/sheet[0-9]+.xml",n) for n in z.namelist()))
            return r,b,json.dumps(r)

    def wb(self,data):
        try:import openpyxl
        except ImportError:self.skipTest("independent openpyxl output reader not available")
        return openpyxl.load_workbook(io.BytesIO(data),data_only=False)

    def test_ordinary_values_and_hidden(self):
        parts=fixture(sheets=[
            {"name":M,"hidden_rows":[2],"hidden_cols":[4],"cells":[
                ("A1",("inline","safe text")),("B1",("n","42")),("C1",("inline","=1+2")),
                ("D1",("inline",M)),("A2",("inline",M)),("A3",("f","A1",M)),
                ("C3",("inline","preserve me")),("A4",("inline",M)),("B4",("inline",UNKNOWN))]},
            {"name":"hidden original","state":"veryHidden","cells":[("A1",("inline",M))]}
        ],defined_names=[("secret",M)],core={"title":M},extra_parts=[("xl/embeddings/blob.bin",M.encode(),"application/octet-stream")])
        r,b,_=self.run_export(zipped(parts))
        w=self.wb(b);s=w.active
        self.assertEqual(w.sheetnames,["View1"])
        self.assertEqual(s["A1"].value,"safe text")
        self.assertEqual(s["B1"].value,42)
        self.assertEqual(s["C1"].value,"=1+2");self.assertEqual(s["C1"].data_type,"s")
        self.assertEqual(s["C3"].value,"preserve me")
        for q in ("D1","A2","A3","A4","B4"):self.assertIsNone(s[q].value,q)
        self.assertEqual(r["counts"]["hidden_sheets_omitted"],1)
        self.assertEqual(r["counts"]["hidden_grid_cells_omitted"],2)
        self.assertEqual(r["counts"]["formula_cells_omitted"],1)

    def test_openpyxl_production_style_fixture(self):
        try:import openpyxl
        except ImportError:self.skipTest("openpyxl input generation optional")
        w=openpyxl.Workbook();s=w.active
        s["A1"]="Summary";s["A2"]="Name";s["A2"].font=openpyxl.styles.Font(bold=True)
        s["A3"]="Fictional Person";s["B3"]="Fictional Person";s["C3"]="benign"
        s["C4"]=True;s["D4"]="=1+2";s["E4"]=99.5
        s["F4"]="fixture link";s["F4"].hyperlink="https://example.invalid/"+M
        s["F4"].comment=openpyxl.comments.Comment(M,"synthetic")
        s.row_dimensions[5].hidden=True;s["A5"]=M
        s.column_dimensions["G"].width=0;s.column_dimensions["G"].hidden=True;s["G3"]=M
        s2=w.create_sheet("hidden fixture");s2.sheet_state="hidden";s2["A1"]=M
        w.properties.title=M
        b=io.BytesIO();w.save(b)
        r,out,_=self.run_export(b.getvalue())
        a=self.wb(out).active
        self.assertIsNone(a["A3"].value);self.assertIsNone(a["B3"].value)
        self.assertEqual(a["C3"].value,"benign");self.assertIs(a["C4"].value,True)
        self.assertIsNone(a["D4"].value);self.assertEqual(a["E4"].value,99.5)
        self.assertFalse(a["F4"].hyperlink);self.assertIsNone(a["F4"].comment)
        self.assertEqual(r["counts"]["sensitive_columns_omitted"],1)

    def test_formula_range_and_typed_cache_omission(self):
        p=fixture(sheets=[{"name":"source","cells":[
            ("A1",("f","1+1","2")),("B1",("inline",M)),("C1",("n","7")),
            ("A2",("inline","ordinary")),("B2",("n","123")),("C2",("inline","safe"))]}])
        n="xl/worksheets/sheet1.xml"
        change(p,n,b"<f>1+1</f>",b'<f t="array" ref="A1:B1">1+1</f>')
        change(p,n,b'<c r="C1"><v>7</v></c>',f'<c r="C1" t="str"><v>{M}</v></c>'.encode())
        change(p,n,b'<c r="B2"><v>123</v></c>',b'<c r="B2" cm="1"><v>123</v></c>')
        r,b,_=self.run_export(zipped(p));s=self.wb(b).active
        self.assertIsNone(s["A1"].value);self.assertIsNone(s["B1"].value);self.assertIsNone(s["C1"].value)
        self.assertIsNone(s["B2"].value);self.assertEqual(s["C2"].value,"safe")
        self.assertEqual(r["counts"]["formula_range_cells_omitted"],1)
        self.assertEqual(r["counts"]["cache_error_or_date_cells_omitted"],1)

    def test_merged_interior_and_style(self):
        p=fixture(sheets=[{"name":"source","cells":[("A1",("inline","keep")),("B1",("inline",M)),("C1",("date","45000")),("D1",("inline","plain"))]}])
        n="xl/worksheets/sheet1.xml"
        change(p,n,b"</worksheet>",b'<mergeCells><mergeCell ref="A1:B1"/></mergeCells></worksheet>')
        r,b,_=self.run_export(zipped(p));s=self.wb(b).active
        self.assertEqual(s["A1"].value,"keep");self.assertIsNone(s["B1"].value);self.assertIsNone(s["C1"].value);self.assertEqual(s["D1"].value,"plain")
        self.assertEqual(r["counts"]["merged_interior_cells_omitted"],1)
        self.assertEqual(r["counts"]["formatted_cells_omitted"],1)

    def test_active_filter_and_conditional_formatting(self):
        p=fixture(sheets=[{"name":"first","cells":[("A1",("inline",M)),("B1",("inline","safe"))]},
                          {"name":"second","cells":[("A1",("inline",M))]}])
        change(p,"xl/worksheets/sheet1.xml",b"</worksheet>",b'<autoFilter ref="A1:A3"><filterColumn colId="0"><filters/></filterColumn></autoFilter></worksheet>')
        change(p,"xl/worksheets/sheet2.xml",b"</worksheet>",b'<conditionalFormatting sqref="A1"/></worksheet>')
        r,b,_=self.run_export(zipped(p));w=self.wb(b)
        self.assertIsNone(w["View1"]["A1"].value);self.assertEqual(w["View1"]["B1"].value,"safe")
        self.assertIsNone(w["View2"]["A1"].value)
        self.assertEqual(r["counts"]["active_filter_cells_omitted"],1)
        self.assertEqual(r["counts"]["visual_or_table_visibility_sheets_emptied"],1)

    def test_auto_only_and_empty_scope(self):
        p=fixture(sheets=[{"name":"source","cells":[("A1",("inline",UNKNOWN)),("B1",("inline","ordinary"))]}])
        _,b,_=self.run_export(zipped(p),values=None)
        a=self.wb(b).active
        self.assertIsNone(a["A1"].value);self.assertEqual(a["B1"].value,"ordinary")
        p=fixture(sheets=[{"name":"source","cells":[("A1",("inline",UNKNOWN))]}])
        r,b,_=self.run_export(zipped(p),values=None)
        self.assertTrue(r["empty_export"])

    def test_user_selected_column_and_short_duplicate(self):
        p=fixture(sheets=[{"name":"source","cells":[("A1",("inline","xy")),("B1",("inline","xy")),("C1",("inline","safe"))]}])
        _,b,_=self.run_export(zipped(p),columns={1:{1}})
        s=self.wb(b).active
        self.assertIsNone(s["A1"].value);self.assertIsNone(s["B1"].value);self.assertEqual(s["C1"].value,"safe")

    def test_adjacent_split_known_and_auto_candidates(self):
        p=fixture(sheets=[{"name":"source","cells":[
            ("A1",("inline",M[:12])),("B1",("inline",M[12:])),
            ("D1",("inline","fixture-user@")),("E1",("inline","example.invalid")),
            ("A3",("inline",M[:12])),("A4",("inline",M[12:])),("C3",("inline","benign"))]}])
        r,b,_=self.run_export(zipped(p));a=self.wb(b).active
        for c in ("A1","B1","D1","E1","A3","A4"):self.assertIsNone(a[c].value,c)
        self.assertEqual(a["C3"].value,"benign")
        self.assertEqual(r["counts"]["adjacent_text_cells_omitted"],6)

    def test_join_before_individual_redaction_qa_d05(self):
        marker="fixture-split@example.invalid"
        p=fixture(sheets=[{"name":"source","cells":[
            ("A1",("inline","Visible control")),
            ("D2",("inline","fixture-")),
            ("E2",("inline","split@example.invalid"))]}])
        r,b,_=self.run_export(zipped(p),values=[("m01",marker)])
        a=self.wb(b).active
        self.assertIsNone(a["D2"].value)
        self.assertIsNone(a["E2"].value)
        self.assertEqual(a["A1"].value,"Visible control")
        self.assertEqual(r["counts"]["adjacent_text_cells_omitted"],2)

    def test_selected_column_does_not_erase_unrelated_neighbors_qa_d04(self):
        p=fixture(sheets=[{"name":"source","cells":[
            ("A1",("inline","Visible control")),("D1",("inline","neutral")),
            ("E1",("inline","ordinary")),("D2",("inline","ordinary value")),
            ("E2",("inline","retain"))]}])
        r,b,_=self.run_export(zipped(p),values=None,columns={1:{4}})
        a=self.wb(b).active
        self.assertIsNone(a["D1"].value);self.assertIsNone(a["D2"].value)
        self.assertEqual(a["E1"].value,"ordinary");self.assertEqual(a["E2"].value,"retain")

    def test_joined_known_match_across_window_boundary(self):
        text="n"*32760
        p=fixture(sheets=[{"name":"source","cells":[
            ("A1",("inline",text)),("B1",("inline",M[:10])),("C1",("inline",M[10:])),
            ("E3",("inline","isolated safe"))]}])
        r,b,_=self.run_export(zipped(p))
        self.assertGreaterEqual(r["counts"]["joined_windows"],2)
        a=self.wb(b).active
        self.assertIsNone(a["A1"].value);self.assertIsNone(a["B1"].value)
        self.assertIsNone(a["C1"].value);self.assertEqual(a["E3"].value,"isolated safe")

    def test_dense_column_windows_3000_and_15000(self):
        # These had failed the old hard 65,536-character joined-run cap.
        for count in (3000,15000):
            with self.subTest(rows=count):
                dense=[(f"A{i}",("inline",f"ordinary synthetic alpha row-{i:05d}"))
                       for i in range(1,count+1)]
                p=fixture(sheets=[{"name":"source","cells":dense}])
                r,b,_=self.run_export(zipped(p),values=None)
                a=self.wb(b).active
                self.assertEqual(r["counts"]["retained_visible_cells"],count)
                self.assertGreater(r["counts"]["joined_windows"],2)
                self.assertEqual(a["A1"].value,"ordinary synthetic alpha row-00001")
                self.assertEqual(a[f"A{count}"].value,f"ordinary synthetic alpha row-{count:05d}")

    def test_duplicate_or_invalid_sheet_state(self):
        for needle,repl in [(b'name="source name"',b'name="source name" state="bad"'),(b'r:id="rId1"',b'r:id="missing"')]:
            p=fixture()
            self.run_export(zipped(change(p,"xl/workbook.xml",needle,repl)),expect=False)

    def test_shared_index_failure(self):
        p=fixture(sheets=[{"name":"source","cells":[("A1",("s","ordinary"))]}])
        change(p,"xl/worksheets/sheet1.xml",b"<v>0</v>",b"<v>9999</v>")
        self.run_export(zipped(p),expect=False)

    def test_duplicate_and_ambiguous_rows(self):
        p=fixture()
        change(p,"xl/worksheets/sheet1.xml",b"</sheetData>",b'<row r="1"><c r="A1"><v>1</v></c></row></sheetData>')
        self.run_export(zipped(p),expect=False)

    def test_dtd_and_resource_limits(self):
        p=fixture()
        p["xl/worksheets/sheet1.xml"]=b'<!DOCTYPE x [<!ENTITY e "unsafe">]><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        self.run_export(zipped(p),expect=False)
        self.run_export(zipped(fixture()),expect=False,limits={"cells":1})

    def test_unparsed_archive_bomb_blocked(self):
        p=fixture(extra_parts=[("xl/embeddings/bomb.bin",b"x"*(2<<20),"application/octet-stream")])
        r,_,_=self.run_export(zipped(p),expect=False)
        self.assertEqual(r["reason"],"source_archive_size_or_ratio_limit")

    def test_duplicate_or_invalid_zip_envelope(self):
        p=fixture()
        self.run_export(zipped(p)+b"trailing",expect=False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            io_=io.BytesIO()
            with zipfile.ZipFile(io_,"w") as z:
                for n,v in p.items():z.writestr(n,v)
                z.writestr("xl/workbook.xml",p["xl/workbook.xml"])
            self.run_export(io_.getvalue(),expect=False)

    def test_no_overwrite_and_sensitive_output_filename(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"source.xlsx";p.write_bytes(zipped(fixture()))
            q=pathlib.Path(d)/"already.xlsx";q.write_bytes(b"keep")
            r=export_data_only(p,q,VALUES)
            self.assertFalse(r["output_created"]);self.assertEqual(q.read_bytes(),b"keep")
            r=export_data_only(p,p,VALUES);self.assertFalse(r["output_created"])
            q=pathlib.Path(d)/(M+".xlsx")
            r=export_data_only(p,q,VALUES);self.assertFalse(r["output_created"]);self.assertFalse(q.exists())
            self.assertNotIn(M,json.dumps(r))

    def test_cli_and_badarg_privacy(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/(M+".xlsx");q=pathlib.Path(d)/"out.xlsx";vp=pathlib.Path(d)/"values.json"
            p.write_bytes(zipped(fixture()));vp.write_text(json.dumps({"values":[{"id":"m01","value":M}]}))
            z=subprocess.run([sys.executable,"-m","leakbench.data_only",str(p),str(q),"--values",str(vp)],capture_output=True,text=True)
            self.assertEqual(z.returncode,0,z.stdout);self.assertTrue(q.exists())
            self.assertNotIn(d,z.stdout+z.stderr);self.assertNotIn(M,z.stdout+z.stderr)
            bad=subprocess.run([sys.executable,"-m","leakbench.data_only","--"+M],capture_output=True,text=True)
            self.assertEqual(bad.returncode,2);self.assertNotIn(M,bad.stdout+bad.stderr)

if __name__=="__main__":unittest.main()
