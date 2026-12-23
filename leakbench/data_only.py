"""Explicitly lossy, local-only XLSX data-view reconstruction.

Never writes in-place or copies an original package member. Unsupported or
ambiguous extraction, detection, verification/installation => no output.
"""
from __future__ import annotations

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import re
import secrets
import shutil
import stat
import struct
import tempfile
import time
import zipfile
import zlib
from xml.sax.saxutils import escape

from .discovery import recognize, text_variants, normalized, parse_columns, _HEADERS, analyze
from .sanitize import _known
from .verify import Value, check_values, load_values, UsageError, UnsafeXML, safe_parse, verify, _read_member, DEFAULT_LIMITS
from .xlsxpkg import (
    NS_MAIN, NS_R, NS_PKG_REL, NS_CT, RT, CT_SHEET, CT_SST, CT_WORKBOOK,
    CT_RELS, XML_DECL, split_ref, col_letters, rels_part_for, validate_package, zip_bytes
)
from .zipguard import local_layout

CAPS = {
    "max_file_bytes":64<<20,"max_member_bytes":8<<20,"max_total_bytes":32<<20,
    "max_members":4000,"max_xml_elements":250000,"max_ratio":200,
    "ratio_floor_bytes":1<<20,
    "cells":100000,"text_chars":8<<20,"match_work":128<<20,
    "range_work":2_000_000,"sheets":128,"seconds":30
}
MAX_ROW, MAX_COL = 1048576, 16384
MACRO_WB = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
CHARTSHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.chartsheet+xml"
STYLE_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"
Q = lambda n: "{"+NS_MAIN+"}"+n
R = lambda n: "{"+NS_R+"}"+n
P = lambda n: "{"+NS_PKG_REL+"}"+n
C = lambda n: "{"+NS_CT+"}"+n
NUMBER = re.compile(r"[+-]?(?:[0-9]{1,35}(?:\.[0-9]{0,35})?|\.[0-9]{1,35})(?:[eE][+-]?[0-9]{1,3})?")
EXCEL_ESC = re.compile(r"_x[0-9a-fA-F]{4}_")
URI_TEXT = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]{1,15}://|www\.|mailto:|(?:^|\s)\\\\[^\\\s]+\\)")
PCT_TEXT = re.compile(r"%[0-9a-fA-F]{2}")
HEADER_TOKENS = frozenset(v for vals in _HEADERS.values() for v in vals)
FALSE = {None,"0","false"}
TRUE = {"1","true"}

class Blocked(Exception):
    """The exception payload is a fixed code only."""

def fail(code):
    raise Blocked(code)

def truth(v):
    if v in FALSE:return False
    if v in TRUE:return True
    fail("ambiguous_boolean")

def uint(v, cap, minimum=0):
    if v is None or not re.fullmatch(r"[0-9]{1,9}",v):
        fail("ambiguous_integer")
    n=int(v)
    if not minimum<=n<=cap:
        fail("integer_outside_bounds")
    return n

def coord(ref):
    pos=split_ref(ref)
    if not pos or not (1<=pos[0]<=MAX_COL and 1<=pos[1]<=MAX_ROW):
        fail("ambiguous_cell_reference")
    return pos

def rect(ref):
    if not ref:return None
    args=ref.split(":")
    if len(args)>2:fail("ambiguous_range")
    a=coord(args[0]);b=coord(args[-1])
    if a[0]>b[0] or a[1]>b[1]:fail("ambiguous_range")
    return a[0],a[1],b[0],b[1]

def contains(r, x, y):
    return r[0]<=x<=r[2] and r[1]<=y<=r[3]

def zero_number(v):
    if v is None:return False
    if not NUMBER.fullmatch(v):fail("ambiguous_dimension")
    try:d=Decimal(v)
    except InvalidOperation:fail("ambiguous_dimension")
    if not d.is_finite() or d<0:fail("ambiguous_dimension")
    return d==0

def sha(data):
    return hashlib.sha256(data).digest()

def snapshot(path, cap):
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_BINARY",0))
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno())
        if not stat.S_ISREG(a.st_mode) or a.st_size>cap:fail("input_size_or_type")
        b=f.read(cap+1)
        z=os.fstat(f.fileno())
        if len(b)>cap or len(b)!=a.st_size or (a.st_size,a.st_mtime_ns,a.st_ino)!=(z.st_size,z.st_mtime_ns,z.st_ino):
            fail("input_changed_or_size_limit")
        return b

def _envelope(data, max_members):
    # Preflight *actual* fixed records before ZipFile creates any ZipInfo objects.
    if not data.startswith(b"PK\x03\x04") or len(data)<22:
        fail("input_not_zip_ooxml")
    eocd=data.rfind(b"PK\x05\x06",max(0,len(data)-65557))
    if eocd<0 or len(data)-eocd<22:fail("zip_envelope_invalid")
    _,disk,cd_disk,n1,n2,cd_size,offset,clen=struct.unpack_from("<4s4H2IH",data,eocd)
    if disk or cd_disk or n1!=n2 or n2>=65535 or n2>max_members or cd_size==0xffffffff or offset==0xffffffff or offset+cd_size!=eocd or eocd+22+clen!=len(data):
        fail("zip_envelope_invalid_or_unsupported")
    n=0;pos=offset
    while pos<eocd:
        if pos+46>eocd or data[pos:pos+4]!=b"PK\x01\x02":fail("zip_directory_invalid")
        n+=1
        if n>max_members:fail("member_count_limit")
        a,b,c=struct.unpack_from("<HHH",data,pos+28)
        if not a or pos+46+a+b+c>eocd or b"\0" in data[pos+46:pos+46+a]:fail("zip_directory_invalid")
        pos+=46+a+b+c
    if n!=n2 or pos!=eocd:fail("zip_directory_invalid")

def _part(target, parent):
    # No network, relationship decoding, fragments, traversal, or path aliases.
    if not target or any(c in target for c in "\\:%?#\x00") or target.startswith("//"):
        fail("ambiguous_relationship_target")
    if target.startswith("/"):
        name=target[1:]
    else:
        name=posixpath.join(posixpath.dirname(parent),target)
    if not name or any(s in {"",".",".."} for s in name.split("/")):
        fail("ambiguous_relationship_target")
    return name

def _one(root, tag, optional=False):
    out=[e for e in root if e.tag==tag]
    if len(out)>1 or not out and not optional:fail("ambiguous_xml_structure")
    return out[0] if out else None

def _text(el):
    # Accept canonical plain string or rich text. Never copy ruby/phonetic metadata,
    # formatting, extension payloads, tag names or attributes.
    pieces=[]; plain=False;rich=False
    for c in el:
        if c.tag==Q("t"):
            if plain or rich or len(c):fail("ambiguous_string_structure")
            plain=True;pieces.append(c.text or "")
        elif c.tag==Q("r"):
            if plain:fail("ambiguous_string_structure")
            rich=True;t=_one(c,Q("t"))
            if len(t) or any(q.tag not in {Q("rPr"),Q("t")} for q in c):fail("ambiguous_string_structure")
            pieces.append(t.text or "")
        elif c.tag in {Q("rPh"),Q("phoneticPr")}:
            continue # explicitly ignored metadata
        else:fail("unsupported_string_structure")
        if len(pieces)>32767:fail("string_resource_limit")
    t="".join(pieces)
    if len(t)>32767:fail("string_resource_limit")
    return t

class Extract:
    def __init__(self, z, explicit, columns, cap):
        self.z=z; self.explicit=explicit; self.columns=columns; self.cap=cap
        self.begin=time.monotonic();self.count=Counter();self.read_parts=set()
        self.byte_budget=[0];self.sheets=[];self.strings=None
        self.names={}
        keys=set();declared=0
        for i in z.infolist():
            name=i.orig_filename
            key=name.encode("utf8","surrogatepass").lower()
            if key in keys or info_bad(name):fail("unsafe_or_duplicate_part_name")
            keys.add(key)
            declared+=i.file_size
            if declared>self.cap["max_total_bytes"] or (i.file_size>self.cap["ratio_floor_bytes"] and i.file_size>self.cap["max_ratio"]*max(1,i.compress_size)):
                fail("source_archive_size_or_ratio_limit")
            if i.flag_bits&1:fail("encrypted_source_member")
            if not i.is_dir():self.names[name]=i
        fatal,_=local_layout(z)
        if fatal:fail("zip_local_layout_invalid")
        self.count["source_parts"]=len(self.names)
        self.count["source_archive_comment_omitted"]=bool(z.comment)
        self.count["source_member_metadata_omitted"]=sum(bool(i.extra or i.comment) for i in z.infolist())

    def tick(self):
        if time.monotonic()-self.begin>self.cap["seconds"]:fail("extraction_time_limit")

    def xml(self,name,root_tag):
        self.tick()
        if name not in self.names or name in self.read_parts:fail("missing_or_reused_required_part")
        lim={**DEFAULT_LIMITS,**{k:v for k,v in self.cap.items() if k in DEFAULT_LIMITS}}
        data,why=_read_member(self.z,self.names[name],lim,self.byte_budget)
        if why:fail("required_part_read_limit")
        rem=self.cap["max_xml_elements"]-self.count["xml_elements"]
        if rem<=0:fail("xml_element_limit")
        extras=[]
        try:root=safe_parse(data,rem,extras)
        except (UnsafeXML,UnicodeError,ValueError,LookupError,RecursionError):fail("required_xml_unreadable")
        self.count["xml_elements"]+=sum(1 for _ in root.iter())+len(extras)
        if self.count["xml_elements"]>self.cap["max_xml_elements"]:fail("xml_element_limit")
        if root.tag!=root_tag:fail("required_xml_type_mismatch")
        self.read_parts.add(name)
        return root

    def rels(self,name,parent):
        root=self.xml(name,P("Relationships"))
        out={}
        for x in root:
            if x.tag!=P("Relationship"):fail("relationship_structure_invalid")
            rid=x.get("Id");ty=x.get("Type");mode=x.get("TargetMode")
            if not rid or rid in out or not ty or mode not in {None,"Internal","External"}:fail("ambiguous_relationship")
            if mode=="External":
                out[rid]=(ty,None)
                self.count["external_relationships_omitted"]+=1
            else:
                # Only resolve relationships needed to reconstruct the visible grid.
                if ty in {RT+"officeDocument",RT+"worksheet",RT+"sharedStrings",RT+"styles",RT+"chartsheet"}:
                    out[rid]=(ty,_part(x.get("Target"),parent))
                else:
                    out[rid]=(ty,None)
        return out

    def parse(self):
        ct=self.xml("[Content_Types].xml",C("Types"))
        defaults={};over={}
        for e in ct:
            if e.tag==C("Default"):k=e.get("Extension");table=defaults
            elif e.tag==C("Override"):k=e.get("PartName");table=over
            else:fail("ambiguous_content_types")
            v=e.get("ContentType")
            if not k or not v:fail("ambiguous_content_types")
            if table is over and (not k.startswith("/") or info_bad(k[1:])):fail("ambiguous_content_types")
            k=k.encode("utf8","surrogatepass").lower().decode("utf8","surrogatepass")
            if k in table:fail("ambiguous_content_types")
            table[k]=v
        def ctype(n):
            return over.get("/"+n.lower()) or defaults.get(n.rsplit(".",1)[-1].lower())
        rr=self.rels("_rels/.rels","")
        main=[n for t,n in rr.values() if t==RT+"officeDocument"]
        if len(main)!=1 or main[0] is None or ctype(main[0]) not in {CT_WORKBOOK,MACRO_WB}:
            fail("ambiguous_workbook")
        wbname=main[0]
        wb=self.xml(wbname,Q("workbook"))
        rels=self.rels(rels_part_for(wbname),wbname)
        if any(e.tag.rsplit("}",1)[-1]=="AlternateContent" for e in wb):fail("alternate_workbook_content")
        sheets=_one(wb,Q("sheets"))
        if not len(sheets) or len(sheets)>self.cap["sheets"]:fail("sheet_count_limit")
        if any(idx<1 or idx>len(sheets) for idx in self.columns):fail("selected_sheet_not_found")
        ss=[n for t,n in rels.values() if t==RT+"sharedStrings"]
        if len(ss)>1:fail("ambiguous_shared_string_table")
        if ss:
            if ss[0] is None or ctype(ss[0])!=CT_SST:fail("shared_string_type_mismatch")
            st=self.xml(ss[0],Q("sst"))
            self.strings=[]
            for e in st:
                if e.tag==Q("si"):
                    t=_text(e)
                    self.count["decoded_shared_chars"]+=len(t)
                    if self.count["decoded_shared_chars"]>self.cap["text_chars"]:fail("decoded_text_limit")
                    self.strings.append(t)
                elif e.tag!=Q("extLst"):fail("ambiguous_shared_string_table")
            if st.get("uniqueCount") is not None and uint(st.get("uniqueCount"),self.cap["max_xml_elements"])!=len(self.strings):
                fail("ambiguous_shared_string_table")
        # Require a conventional default style if styles exist; other cells with
        # any non-default explicit/inherited style will be deliberately omitted.
        sty=[n for t,n in rels.values() if t==RT+"styles"]
        if len(sty)>1:fail("ambiguous_styles")
        if sty:
            if sty[0] is None or ctype(sty[0])!=STYLE_CT:fail("styles_type_mismatch")
            sr=self.xml(sty[0],Q("styleSheet"))
            xf=_one(sr,Q("cellXfs"))
            if not len(xf) or xf[0].tag!=Q("xf"):fail("default_style_ambiguous")
            for k in ("numFmtId","fontId","fillId","borderId","xfId"):
                if xf[0].get(k,"0")!="0":fail("default_style_may_hide_data")
        used_ids=set();used_parts=set();sheetids=set();snames=set()
        for idx,s in enumerate(sheets,1):
            self.tick()
            if s.tag!=Q("sheet"):fail("ambiguous_sheet_entry")
            rid=s.get(R("id"));sid=uint(s.get("sheetId"),2147483647,1);name=s.get("name")
            if not rid or rid in used_ids or rid not in rels or not sid or sid in sheetids or not name or name.casefold() in snames:
                fail("ambiguous_sheet_mapping")
            used_ids.add(rid);sheetids.add(sid);snames.add(name.casefold())
            state=s.get("state","visible")
            if state not in {"visible","hidden","veryHidden"}:fail("ambiguous_sheet_visibility")
            ty,n=rels[rid]
            if ty not in {RT+"worksheet",RT+"chartsheet"} or not n or n in used_parts or n not in self.names:
                fail("ambiguous_sheet_mapping")
            used_parts.add(n)
            if state!="visible":
                self.count["hidden_sheets_omitted"]+=1;continue
            if ty==RT+"chartsheet":
                if ctype(n)!=CHARTSHEET:fail("chartsheet_type_mismatch")
                self.count["chartsheets_omitted"]+=1;continue
            if ctype(n)!=CT_SHEET:fail("worksheet_type_mismatch")
            self.sheets.append((idx,self.sheet(self.xml(n,Q("worksheet")))))
        if not self.sheets:fail("no_visible_worksheet")
        self.count["unparsed_source_parts_omitted"]=len(self.names)-len(self.read_parts)
        return self.sheets

    def sheet(self, root):
        data=_one(root,Q("sheetData"))
        fmt=_one(root,Q("sheetFormatPr"),True)
        default_hidden=fmt is not None and (truth(fmt.get("zeroHeight")) or zero_number(fmt.get("defaultRowHeight")))
        default_cols_hidden=fmt is not None and zero_number(fmt.get("defaultColWidth"))
        if default_hidden or default_cols_hidden:
            self.count["ambiguous_default_visibility_sheets_emptied"]+=1
            return []
        # Insist on canonical column groups and no overlap.
        coldefs=_one(root,Q("cols"),True);columns=[]
        if coldefs is not None:
            last=0
            for x in coldefs:
                if x.tag!=Q("col"):fail("ambiguous_column_structure")
                lo=uint(x.get("min"),MAX_COL,1);hi=uint(x.get("max"),MAX_COL,1)
                if lo>hi or lo<=last:fail("overlapping_or_unordered_columns")
                last=hi;hidden=truth(x.get("hidden")) or zero_number(x.get("width"))
                style=uint(x.get("style","0"),100000)
                if hidden:self.count["hidden_columns_omitted"]+=hi-lo+1
                columns.append((lo,hi,hidden,style))
        # Use O(MAX_COL) table, bounded by Excel column limit.
        colstatus=[(False,0)]*(MAX_COL+1)
        for lo,hi,h,sty in columns:
            colstatus[lo:hi+1]=[(h,sty)]*(hi-lo+1)
        ranges=[]; merges=[]
        mf=_one(root,Q("mergeCells"),True)
        if mf is not None:
            for m in mf:
                if m.tag!=Q("mergeCell"):fail("ambiguous_merged_range")
                r=rect(m.get("ref"))
                if not r:fail("ambiguous_merged_range")
                merges.append(r)
        af=_one(root,Q("autoFilter"),True)
        if af is not None and any(e.tag==Q("filterColumn") for e in af):
            r=rect(af.get("ref"))
            if not r:fail("ambiguous_filter_range")
            ranges.append((r,"active_filter_cells_omitted"))
        # Conditional formatting and table-filter visibility cannot be reliably
        # interpreted without Excel. Empty such sheet instead of guessing visibility.
        if any(e.tag in {Q("conditionalFormatting"),Q("tableParts"),Q("extLst")} for e in root):
            self.count["visual_or_table_visibility_sheets_emptied"]+=1
            return []
        for child in root:
            # mc:AlternateContent containing shadow sheetData is ambiguous.
            if child.tag.rsplit("}",1)[-1]=="AlternateContent":fail("alternate_sheet_content")
        raw=[];lastrow=0
        for row in data:
            self.tick()
            if row.tag!=Q("row"):fail("ambiguous_sheet_data")
            y=uint(row.get("r"),MAX_ROW,1)
            if y<=lastrow:fail("duplicate_or_unordered_rows")
            lastrow=y;lastcol=0
            rh=truth(row.get("hidden")) or zero_number(row.get("ht"))
            rowstyle=uint(row.get("s","0"),100000)
            if rh:self.count["hidden_rows_omitted"]+=1
            for cell in row:
                self.count["source_grid_cells"]+=1
                if self.count["source_grid_cells"]>self.cap["cells"]:fail("cell_count_limit")
                if cell.tag!=Q("c"):fail("ambiguous_row_content")
                x,cy=coord(cell.get("r"))
                if cy!=y or x<=lastcol:fail("duplicate_or_unordered_cells")
                lastcol=x
                fs=[e for e in cell if e.tag==Q("f")]
                if len(fs)>1:fail("ambiguous_formula")
                if fs and fs[0].get("ref"):
                    ranges.append((rect(fs[0].get("ref")),"formula_range_cells_omitted"))
                if rh or colstatus[x][0]:
                    self.count["hidden_grid_cells_omitted"]+=1;continue
                if fs:
                    self.count["formula_cells_omitted"]+=1;continue
                if cell.get("cm") is not None or cell.get("vm") is not None or any(e.tag==Q("extLst") for e in cell):
                    self.count["metadata_dependent_cells_omitted"]+=1;continue
                # Typed "str" indicates cached formula string; never export it.
                typ=cell.get("t","n")
                if typ in {"str","e","d"}:
                    self.count["cache_error_or_date_cells_omitted"]+=1;continue
                if typ not in {"n","b","s","inlineStr"}:fail("unsupported_cell_type")
                if any(e.tag not in {Q("v"),Q("is"),Q("extLst")} for e in cell):
                    fail("ambiguous_cell_structure")
                v=_one(cell,Q("v"),True);il=_one(cell,Q("is"),True)
                if v is not None and len(v):fail("ambiguous_cell_value")
                if typ=="inlineStr":
                    if v is not None or il is None:fail("ambiguous_inline_string")
                    text=_text(il);kind="text"
                else:
                    if il is not None:fail("ambiguous_cell_value")
                    if v is None or v.text is None:
                        self.count["empty_cells_omitted"]+=1;continue
                    text=v.text
                    if typ=="s":
                        if self.strings is None:fail("missing_shared_string_table")
                        si=uint(text,len(self.strings)-1)
                        text=self.strings[si];kind="text"
                    elif typ=="b":
                        if text not in {"0","1"}:fail("ambiguous_boolean_value")
                        kind="bool"
                    else:
                        if not NUMBER.fullmatch(text):fail("ambiguous_numeric_value")
                        try:d=Decimal(text)
                        except InvalidOperation:fail("ambiguous_numeric_value")
                        if not d.is_finite() or abs(d.adjusted())>308:fail("numeric_value_limit")
                        kind="number"
                self.count["decoded_grid_chars"]+=len(text)
                if self.count["decoded_grid_chars"]>self.cap["text_chars"]:fail("decoded_text_limit")
                style=uint(cell.get("s","0"),100000)
                omit=None
                if rowstyle or style or colstatus[x][1]:
                    omit="formatted_cells_omitted"
                if EXCEL_ESC.search(text) or PCT_TEXT.search(text) or URI_TEXT.search(text):
                    omit="encoded_or_link_text_cells_omitted"
                if len(text)>32767 or any(not xml_char(c) for c in text):
                    omit="unsupported_text_cells_omitted"
                raw.append((x,y,kind,text,omit))
        # Formula/array/spill ranges and merge interiors can hide otherwise
        # ordinary-looking cached cells. Do not leak them as values.
        if len(raw)*(len(ranges)+len(merges))>self.cap["range_work"]:
            fail("range_evaluation_limit")
        out=[]
        for x,y,k,t,omit in raw:
            if not omit:
                for r,why in ranges:
                    if contains(r,x,y):
                        omit=why;break
                if not omit and any(contains(r,x,y) and (x,y)!=(r[0],r[1]) for r in merges):
                    omit="merged_interior_cells_omitted"
            out.append((x,y,k,t,omit))
        return out

def info_bad(n):
    return (not n or n.startswith("/") or "\\" in n or ":" in n or "\x00" in n or
            ".." in n.split("/") or "." in n.split("/") or "//" in n)

def xml_char(c):
    x=ord(c)
    return x in (9,10,13) or 0x20<=x<=0xd7ff or 0xe000<=x<=0xfffd or 0x10000<=x<=0x10ffff

def number_text(n):
    return str(n)

def rebuilt(sheets):
    # Explicit minimal package, all output part names and labels controlled by
    # generator. No original metadata, styling, links, shared strings or relationships
    # copied. All strings are inlineStr with explicit preservation.
    parts={}
    overrides=[]
    rels=[]
    wb=[]
    for i, cells in enumerate(sheets,1):
        n=f"xl/worksheets/sheet{i}.xml"
        overrides.append(f'<Override PartName="/{n}" ContentType="{CT_SHEET}"/>')
        rels.append(f'<Relationship Id="rId{i}" Type="{RT}worksheet" Target="worksheets/sheet{i}.xml"/>')
        wb.append(f'<sheet name="View{i}" sheetId="{i}" r:id="rId{i}"/>')
        last=None; rows=[]
        for x,y,kind,val in cells:
            if y!=last:
                if last is not None:rows.append("</row>")
                rows.append(f'<row r="{y}">');last=y
            ref=col_letters(x)+str(y)
            if kind=="text":
                # Encode CR as a character reference to preserve XML normalization.
                safe=escape(val).replace("\r","&#13;")
                rows.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{safe}</t></is></c>')
            elif kind=="bool":rows.append(f'<c r="{ref}" t="b"><v>{val}</v></c>')
            else:rows.append(f'<c r="{ref}"><v>{val}</v></c>')
        if last is not None:rows.append("</row>")
        parts[n]=(XML_DECL+f'<worksheet xmlns="{NS_MAIN}"><sheetData>'+''.join(rows)+"</sheetData></worksheet>").encode()
    parts["xl/workbook.xml"]=(XML_DECL+f'<workbook xmlns="{NS_MAIN}" xmlns:r="{NS_R}"><sheets>'+''.join(wb)+"</sheets></workbook>").encode()
    parts["xl/_rels/workbook.xml.rels"]=(XML_DECL+f'<Relationships xmlns="{NS_PKG_REL}">'+''.join(rels)+"</Relationships>").encode()
    parts["_rels/.rels"]=(XML_DECL+f'<Relationships xmlns="{NS_PKG_REL}"><Relationship Id="rId1" Type="{RT}officeDocument" Target="xl/workbook.xml"/></Relationships>').encode()
    parts["[Content_Types].xml"]=(XML_DECL+f'<Types xmlns="{NS_CT}"><Default Extension="rels" ContentType="{CT_RELS}"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="{CT_WORKBOOK}"/>'+''.join(overrides)+"</Types>").encode()
    return zip_bytes(parts,compress=zipfile.ZIP_DEFLATED)

def _pairs(raws):
    if len(raws)>1000:fail("known_value_budget")
    for _ in range(4):
        try:return check_values((f"v{secrets.token_hex(12)}",v) for v in raws) if raws else []
        except UsageError:continue
    fail("known_value_input_ambiguous")

def _variants(t):
    return tuple(dict.fromkeys(text_variants(t)))

def _is_match(vals,short,t,counter,cap):
    if not t:return False
    for variant in _variants(t):
        counter["match_work"]+=(len(vals)+len(short)+1)*max(1,len(variant))
        if counter["match_work"]>cap["match_work"]:fail("matching_work_limit")
        if normalized(variant).strip().casefold() in short or any(v.match(variant) for v in vals):return True
    return False

def _joined_windows(text,vals,counter,cap):
    """Inspect safely bounded overlapping windows of complete-run variants.

    Normalize/decode once *before* windows so a combining/escape sequence at
    a boundary cannot silently disappear. ASCII without escapes needs no
    whole-run transform. Large non-ASCII/encoded runs are refused rather
    than normalize an unbounded input or guess across an arbitrary boundary.
    """
    window=32768
    # Current recognize() expressions have bounded literal/capture spans
    # (email up to about 600 chars). Values are <=256 input chars, but folded
    # and NFKC forms can expand; include the actual forms in overlap bound.
    require=max([1024]+[max(len(v.norm),len(v.fold),len(v.esc),2*v.ndigits)+8 for v in vals])
    overlap=max(8192,require)
    if overlap>=window//2:
        fail("joined_match_span_limit")
    plain=text.isascii() and "%" not in text and "_x" not in text
    if not plain and len(text)>1<<20:
        fail("joined_transform_limit")
    variants=(text,) if plain else _variants(text)
    for variant in variants:
        if len(variant)>8<<20:
            fail("joined_transformed_size_limit")
        # Normalization/raw processing itself also consumes the shared
        # work budget, in addition to per-window matching below.
        counter["match_work"]+=len(variant)
        if counter["match_work"]>cap["match_work"]:fail("matching_work_limit")
        pos=0
        while pos<len(variant):
            chunk=variant[pos:pos+window]
            counter["joined_windows"]+=1
            yield chunk
            if pos+window>=len(variant):break
            pos+=window-overlap

def _joined_omissions(grid,vals,counter,cap):
    """Conservative preflight on directly adjacent source grid runs.

    Explicit known values and automatic recognizers on joined ordinary text
    (not arbitrary short whole-cell/header candidates) avoid making a user-
    selected column consume unrelated neighboring columns. A hit discards
    the full contiguous run, not just the individually recognized fragment.
    Never joins hidden/discontinuous/already structurally inadmissible cells.
    """
    dropped=set()
    for axis in (0,1):
        ordered=sorted(grid,key=lambda c:(c[1-axis],c[axis]))
        run=[];prev=None
        def assess(run):
            if len(run)<2:return
            # Joined known values may span numeric/text cells; auto patterns
            # require all text to avoid concatenating unrelated numbers.
            alltext=all(c[2]=="text" for c in run)
            # An already complete automatic match adjacent to ordinary
            # data is not itself evidence that the adjacent cell is PII.
            # E.g. user@example.invalid + ordinary forms a longer regex
            # match. Explicit known-value joins are never suppressed.
            individual=set()
            if alltext:
                for c in run:
                    for _,value in recognize(c[3]):
                        n=normalized(value).casefold()
                        if n:individual.add(n)
                    if len(individual)>1000:fail("joined_candidate_budget")
            def automatic_join(chunk):
                if not alltext:return False
                for _,value in recognize(chunk):
                    n=normalized(value).casefold()
                    counter["match_work"]+=(len(individual)+1)*max(1,len(n))
                    if counter["match_work"]>cap["match_work"]:fail("matching_work_limit")
                    # Equal/extended/truncated single-cell candidates alone
                    # are not new split evidence. The independently recognized
                    # cells are omitted below; recheck surviving runs after
                    # that omission. A supplied full value always wins.
                    if n and not any(v in n or n in v for v in individual):return True
                return False
            for sep in (""," "):
                joint=sep.join(c[3] for c in run)
                for chunk in _joined_windows(joint,vals,counter,cap):
                    if _is_match(vals,set(),chunk,counter,cap) or automatic_join(chunk):
                        dropped.update((c[0],c[1]) for c in run);return
        for c in ordered:
            key=(c[1-axis],c[axis])
            if prev is not None and (key[0]!=prev[0] or key[1]!=prev[1]+1):
                assess(run);run=[]
            run.append(c);prev=key
        assess(run)
    return dropped

def _detect(extractor, explicit, columns, output_name, counter):
    # Gather detected candidates in visible cells, including formatted header
    # evidence. Omit whole sensitive columns, even ambiguous headings in first
    # ten populated visible rows (intentional conservative/lossy choice).
    long=set(explicit);short=set();chosen=[]
    def add(v):
        n=normalized(v).strip()
        if not n:return
        if len(n)<3:short.add(n.casefold())
        elif len(n)>256:fail("candidate_length_limit")
        else:long.add(n)
        if len(long)+len(short)>1000:fail("known_value_budget")
    for idx,grid in extractor.sheets:
        extractor.tick()
        sensitive=set(columns.get(idx,()))
        firstrows=[]
        for x,y,k,t,omit in grid:
            if t.strip() and (not firstrows or firstrows[-1]!=y):
                firstrows.append(y)
                if len(firstrows)>10:break
            if y in firstrows and normalized(t).strip().casefold() in HEADER_TOKENS:sensitive.add(x)
        for x,y,k,t,omit in grid:
            extractor.tick()
            if x in sensitive:
                add(t)
            for kind,v in recognize(t):
                if kind == "credential_incomplete":fail("unsupported_credential_syntax")
                add(v)
        chosen.append((grid,sensitive))
        counter["sensitive_columns_omitted"]+=len(sensitive)
    pairs=_pairs(sorted(long))
    vals=[Value(i,v) for i,v in pairs]
    joined_vals=[Value(i,v) for i,v in _pairs(sorted(set(explicit)))]
    if _is_match(vals,short,output_name,counter,extractor.cap) or any(recognize(output_name)):
        fail("output_name_may_disclose_sensitive")
    result=[]
    for grid,sensitive in chosen:
        out=[]
        structurally_admissible=[(x,y,k,t) for x,y,k,t,omit in grid if not omit]
        drops=_joined_omissions(structurally_admissible,joined_vals,counter,extractor.cap)
        counter["adjacent_text_cells_omitted"]+=len(drops)
        for x,y,k,t,omit in grid:
            extractor.tick()
            if x in sensitive:counter["sensitive_column_cells_omitted"]+=1;continue
            if omit:counter[omit]+=1;continue
            if (x,y) in drops:continue
            if _is_match(vals,short,t,counter,extractor.cap) or any(recognize(t)):
                counter["sensitive_cells_omitted"]+=1;continue
            out.append((x,y,k,t))
        # If we omitted ordinary-grid cells individually, a complete PII
        # match in one cell may have masked evidence of a duplicate split
        # candidate elsewhere in its original run. Recheck surviving runs.
        if out and len(out)<len(structurally_admissible):
            later=_joined_omissions(out,joined_vals,counter,extractor.cap)
            counter["adjacent_text_cells_omitted"]+=len(later)
            out=[c for c in out if (c[0],c[1]) not in later]
        result.append(out)
    counter["visible_sheets_exported"]=len(result)
    counter["original_parts_copied"]=0
    counter["retained_visible_cells"]=sum(map(len,result))
    return result,pairs,short

def export_data_only(source,output,explicit=None,*,columns=None,limits=None):
    """Return count-only report. Output installed only after independent checks.

    Source and real values remain private. Always auto-detect in retained
    visible data; caller can supply additional known values and source sheet:column selections.
    """
    report={"verdict":"INCOMPLETE","exit_code":2,"output_created":False,"lossy":True,
            "scope":"Structurally visible ordinary cells only; not an Excel rendering or full-fidelity copy. "
                    "Unknown PII and cross-cell encodings are not proven absent.",
            "counts":{}}
    staged=None;tmpdir=None
    try:
        source,output=Path(source),Path(output)
        cap={**CAPS,**(limits or {})}
        if set(cap)!=set(CAPS) or any(type(v)is not int or not 0<v<=CAPS[k] for k,v in cap.items()):
            fail("invalid_limits")
        if output.exists() or output.is_symlink() or output.suffix.lower()!=".xlsx" or not output.parent.is_dir() or source.resolve()==output.resolve():
            fail("output_must_be_new_xlsx")
        supplied=[v for _,v in check_values(explicit)] if explicit else []
        colsel=columns or {}
        if not isinstance(colsel,dict) or any(type(i)is not int or i<1 or not isinstance(cs,(set,list,tuple)) or any(type(c)is not int or not 1<=c<=MAX_COL for c in cs) for i,cs in colsel.items()):
            fail("invalid_selected_columns")
        input_bytes=snapshot(source,cap["max_file_bytes"]);original=sha(input_bytes)
        _envelope(input_bytes,cap["max_members"])
        with zipfile.ZipFile(io.BytesIO(input_bytes)) as z:
            extractor=Extract(z,supplied,colsel,cap)
            extractor.parse()
            grids,pairs,short=_detect(extractor,supplied,colsel,output.name,extractor.count)
        report["counts"]=dict(sorted(extractor.count.items()))
        candidate=rebuilt(grids)
        if len(candidate)>cap["max_file_bytes"]:fail("output_size_limit")
        if validate_package(candidate):fail("output_structure_invalid")
        tmpdir=tempfile.TemporaryDirectory(prefix="leakbench-data-private-")
        tmp=Path(tmpdir.name)/"candidate.xlsx"
        tmp.write_bytes(candidate)
        # Separate strict known-value and complete automatic-discovery passes.
        post=_known(tmp,pairs)
        if post.findings or post.fatal or post.not_inspected or post.gaps or post.limits_hit or post.problems:
            fail("output_known_verification_failed")
        if pairs and verify(tmp,pairs,strict=True)["verdict"]!="CLEAN":fail("legacy_residual_verification_failed")
        auto_report=analyze(tmp,inferred_columns=True).finish()
        if not auto_report["coverage_complete"] or auto_report["verdict"]!="CLEAN":fail("output_automatic_verification_failed")
        # Independent round-trip parse, allow only our minimal package, exact
        # ordinary values/types, no named/source-controlled envelope fields.
        with zipfile.ZipFile(io.BytesIO(candidate)) as outz:
            expected={"[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels"}|{
                f"xl/worksheets/sheet{i}.xml" for i in range(1,len(grids)+1)}
            if set(outz.namelist())!=expected or outz.comment or any(i.comment or i.extra for i in outz.infolist()):
                fail("output_unexpected_parts")
            for idx,grid in enumerate(grids,1):
                rt=safe_parse(outz.read(f"xl/worksheets/sheet{idx}.xml"),CAPS["max_xml_elements"])
                observed=[]
                for row in _one(rt,Q("sheetData")):
                    for c in row:
                        x,y=coord(c.get("r"))
                        if any(ch.tag==Q("f") for ch in c):fail("output_contains_formula")
                        typ=c.get("t","n")
                        if typ=="inlineStr":k="text";v=_text(_one(c,Q("is")))
                        elif typ=="b":k="bool";v=_one(c,Q("v")).text
                        elif typ=="n":k="number";v=_one(c,Q("v")).text
                        else:fail("output_unexpected_cell")
                        if normalized(v).strip().casefold() in short:fail("output_short_candidate_remains")
                        observed.append((x,y,k,v))
                if observed!=grid:fail("output_visible_values_mismatch")
        if sha(snapshot(source,cap["max_file_bytes"]))!=original:fail("source_changed")
        # Same-directory atomic no-overwrite installation; never overwrite source.
        fd,stage=tempfile.mkstemp(prefix=".leakbench-data-verified-",suffix=".xlsx",dir=output.parent)
        staged=Path(stage)
        with os.fdopen(fd,"wb") as f:
            f.write(candidate);f.flush();os.fsync(f.fileno())
        if sha(staged.read_bytes())!=sha(candidate):fail("stage_verification_failed")
        os.link(staged,output)
        report.update(verdict="DATA_ONLY_EXPORTED",exit_code=0,output_created=True,known_verification="CLEAN",
                      automatic_verification="CLEAN",ordinary_value_roundtrip=True,empty_export=not any(grids))
    except Blocked as e:
        report["reason"]=str(e)
    except (UsageError,UnsafeXML,OSError,ValueError,OverflowError,RuntimeError,zipfile.BadZipFile,UnicodeError,TypeError,KeyError,RecursionError,zlib.error):
        report["reason"]="data_only_export_failed"
    finally:
        if staged is not None:
            try:staged.unlink(missing_ok=True)
            except OSError:report["temporary_cleanup_failed"]=True
        if tmpdir is not None:
            try:tmpdir.cleanup()
            except OSError:report["temporary_cleanup_failed"]=True
    return report

class PrivateParser(argparse.ArgumentParser):
    def error(self,message):
        self.exit(2,"invalid argument(s); use --help\n")

def main():
    p=PrivateParser(description="Explicitly lossy XLSX data-only reconstruction, no overwrites.")
    p.add_argument("source");p.add_argument("output");p.add_argument("--values")
    p.add_argument("--column",action="append",default=[],help="omit sensitive source sheet index:column, e.g. 2:B")
    a=p.parse_args()
    try:r=export_data_only(a.source,a.output,load_values(a.values) if a.values else None,columns=parse_columns(a.column))
    except Exception:r={"verdict":"INCOMPLETE","exit_code":2,"output_created":False,"reason":"invalid_input_or_config"}
    print(json.dumps(r,sort_keys=True))
    return r["exit_code"]

if __name__=="__main__":
    raise SystemExit(main())
