#!/usr/bin/env python3
"""Independent XLSX holdout: openpyxl for valid controls, surgical ZIP fixtures.

All payloads are invented, IANA example domains/test values and local-only.
A few advanced XML structures are deliberately package-level probes, not claimed
desktop-Excel-native; their manifest explicitly distinguishes those from
workbooks independently produced by openpyxl or Microsoft Excel.
"""
from pathlib import Path
from io import BytesIO
import argparse, hashlib, json, re, zipfile, warnings, struct, zlib, urllib.parse
from xml.etree import ElementTree as ET
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

SOURCE_ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--out',type=Path,default=SOURCE_ROOT/'regenerated',help='New output directory; never overwrite the sealed fixtures')
parser.add_argument('--baseline',type=Path,default=SOURCE_ROOT.parent/'XLSX-LeakBench-0.3.0-release-candidate.zip')
args=parser.parse_args()
ROOT=args.out.resolve(); ROOT.mkdir(parents=True,exist_ok=False)
OUT=ROOT/'fixtures'; OUT.mkdir()
# Exact timestamp from the original synthetic holdout generation; no personal data.
FIXED_CORE=b'2026-12-23T12:04:07Z'
FIXED_ZIP=(2026,12,23,20,4,6)
def fixed_core(data):
    p=rb'(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)'
    return re.sub(p,lambda m:m.group(1)+FIXED_CORE+m.group(2),data)

S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
C='http://schemas.openxmlformats.org/drawingml/2006/chart'
NS={'s':S,'r':R,'p':P,'ct':CT,'c':C}
def q(ns,n): return f'{{{ns}}}{n}'
def digest(b):return hashlib.sha256(b).hexdigest()
def xml(b):return ET.fromstring(b)
def serialize(el):return ET.tostring(el,encoding='utf-8',xml_declaration=True)
def email(k):return f'fixture-{k.lower()}@example.com'
def base():
    w=Workbook()
    w.properties.creator='QA Synthetic Lab'
    w.properties.title='QA Synthetic Workbook'
    w.properties.description='QA Synthetic Description'
    s=w.active;s.title='Data';s['A1']='QA-FIXTURE-CONTROL';s['A2']='=SUM(B2:B3)'
    s['B2']=11;s['B2'].number_format='0.00';s['B3']=13;s.column_dimensions['B'].width=21
    s.freeze_panes='B2';s['C2']='QA-KEEP-CONTROL'
    return w
def to_parts(w):
    b=BytesIO();w.save(b);b.seek(0)
    with zipfile.ZipFile(b) as z:
        parts={n:z.read(n) for n in z.namelist()}
    parts['docProps/core.xml']=fixed_core(parts['docProps/core.xml'])
    return parts
def to_zip(parts, path):
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for n,data in sorted(parts.items()):
            i=zipfile.ZipInfo(n,date_time=(2020,1,1,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(i,data)
def override(parts,path,mime):
    k='[Content_Types].xml';x=xml(parts[k]);ET.SubElement(x,q(CT,'Override'),{'PartName':'/'+path,'ContentType':mime});parts[k]=serialize(x)
def rel(parts,relfile,target,typ,rid):
    x=xml(parts[relfile]) if relfile in parts else ET.Element(q(P,'Relationships'))
    ET.SubElement(x,q(P,'Relationship'),{'Id':rid,'Type':typ,'Target':target});parts[relfile]=serialize(x)
def setcell(parts,ref,value,kind=None,formula=None):
    k='xl/worksheets/sheet1.xml';x=xml(parts[k]);sd=x.find('s:sheetData',NS);rowstr=re.sub('[A-Z]+','',ref)
    row=next((r for r in sd if r.get('r')==rowstr),None)
    if row is None:row=ET.SubElement(sd,q(S,'row'),{'r':rowstr})
    attrs={'r':ref}
    if kind:attrs['t']=kind
    c=ET.SubElement(row,q(S,'c'),attrs)
    if formula is not None:ET.SubElement(c,q(S,'f')).text=formula
    ET.SubElement(c,q(S,'v')).text=value
    parts[k]=serialize(x)
def targets(part,text,encoding='literal',auto=True):
    return {'part':part,'marker':text,'oracle':encoding,'auto_expected':auto}
CASES=[]
def emit(cid,desc,parts,t,expect='sanitize',validity='reader-valid',groups=(),allow=None,performance_rows=None):
    path=OUT/f'{cid}.xlsx'
    if isinstance(parts,dict):to_zip(parts,path)
    else:path.write_bytes(parts)
    case={'id':cid,'file':path.name,'sha256':digest(path.read_bytes()),'bytes':path.stat().st_size,'description':desc,'targets':t,
          'expected_policy':expect,'validity':validity,'groups':list(groups),'allowed_changed_parts':sorted(set(allow or [x['part'] for x in t]))}
    if performance_rows:case['performance_rows']=performance_rows
    CASES.append(case)
    return case
def simple(cid,desc,target,mutator,**kw):
    w=base();part=mutator(w,target);parts=to_parts(w);emit(cid,desc,parts,[targets(part,target)],**kw)

# Reader-valid native-ish records.
simple('Q01','Visible contact value',email('visible'),lambda w,t:(setattr(w.active['D4'],'value',t) or 'xl/worksheets/sheet1.xml'),groups=('cell','discovery'))
def hidden(w,t):
    s=w.create_sheet('Archive');s.sheet_state='veryHidden';s['A1']=t;return 'xl/worksheets/sheet2.xml'
simple('Q02','veryHidden sheet contact',email('hidden'),hidden,groups=('hidden','discovery'))
def hiddenrow(w,t):
    w.active['D7']=t;w.active.row_dimensions[7].hidden=True;w.active.column_dimensions['D'].hidden=True;return 'xl/worksheets/sheet1.xml'
simple('Q03','hidden row and column contact',email('rowcol'),hiddenrow,groups=('hidden','discovery'))
def comments(w,t):
    w.active['D4']='Benign';w.active['D4'].comment=Comment(t,'QA Synthetic Author');return 'xl/comments/comment1.xml'
simple('Q04','Legacy comment body',email('comment'),comments,groups=('comment','discovery'))
def meta(w,t):w.properties.description=t;return 'docProps/core.xml'
simple('Q05','Core document description',email('metadata'),meta,groups=('metadata','discovery'))
def validation(w,t):
    d=DataValidation(type='list',formula1='"local,test"',showInputMessage=True,prompt=t,promptTitle='QA synthetic')
    w.active.add_data_validation(d);d.add('D10');return 'xl/worksheets/sheet1.xml'
simple('Q06','Validation prompt attribute',email('validation'),validation,groups=('attribute','discovery'))
def header(w,t):w.active.oddHeader.center.text=t;return 'xl/worksheets/sheet1.xml'
simple('Q07','Printed page header',email('header'),header,groups=('header','discovery'))
def formula(w,t):w.active['D4']=f'=IF(A1="{t}",1,2)';return 'xl/worksheets/sheet1.xml'
simple('Q08','Formula literal: fail closed unless semantics provably preserved',email('formula'),formula,expect='refuse',groups=('formula','integrity','discovery'))
def hyperlink(w,t):
    w.active['D4']='benign link';w.active['D4'].hyperlink='mailto:'+urllib.parse.quote(t,safe='')
    return 'xl/worksheets/_rels/sheet1.xml.rels'
w=base();v=email('encoded-link');k=hyperlink(w,v);emit('Q09','Percent-encoded hyperlink in relationship attribute',to_parts(w),[targets(k,v,'url')],expect='refuse_or_safe',groups=('relationship','encoding','discovery'))
w=base();v='SYNTH_CONTACT_RECORD';s=w.create_sheet(v);s['A1']='QA-SHEET-KEEP';w.active['D4']=f"='{v}'!A1";emit('Q10','Sensitive sheet name referenced by formula',to_parts(w),[targets('xl/workbook.xml',v,auto=False),targets('xl/worksheets/sheet1.xml',v,auto=False)],expect='refuse_or_safe',groups=('identifier','formula','known'))
w=base();v='SYNTH_DEFINED_CONTACT';w.defined_names.add(DefinedName(v,attr_text="'Data'!$A$1",comment=email('defined-comment')));w.active['D4']='='+v
emit('Q11','Defined name, attached comment and reference',to_parts(w),[targets('xl/workbook.xml',v,auto=False),targets('xl/workbook.xml',email('defined-comment')),targets('xl/worksheets/sheet1.xml',v,auto=False)],expect='refuse_or_safe',groups=('identifier','formula','attribute','known'))
# XML surgery: standard rich inline string split across runs.
p=to_parts(base());v=email('split-rich');k='xl/worksheets/sheet1.xml';r=xml(p[k]);sd=r.find('s:sheetData',NS);row=ET.SubElement(sd,q(S,'row'),{'r':'8'});c=ET.SubElement(row,q(S,'c'),{'r':'D8','t':'inlineStr'});ins=ET.SubElement(c,q(S,'is'))
for bit in (v[:8],v[8:]):
    run=ET.SubElement(ins,q(S,'r'));rp=ET.SubElement(run,q(S,'rPr'));ET.SubElement(rp,q(S,'b'));ET.SubElement(run,q(S,'t')).text=bit
p[k]=serialize(r);emit('Q12','Rich text value split across runs',p,[targets(k,v,'joined')],groups=('richtext','discovery'))
# Formula cache independent of visible formula.
p=to_parts(base());v=email('cache-only');setcell(p,'D8',v,'str','"stable benign result"')
emit('Q13','Stale formula cache only, preserve formula',p,[targets('xl/worksheets/sheet1.xml',v)],expect='refuse_or_safe',groups=('formula','cache','discovery'))
# Shared strings including orphan marker and rich runs, linked via workbook.
p=to_parts(base());v=email('orphan-shared');ss=ET.Element(q(S,'sst'),{'count':'1','uniqueCount':'2'});si=ET.SubElement(ss,q(S,'si'));ET.SubElement(si,q(S,'t')).text='QA-shared-control';si=ET.SubElement(ss,q(S,'si'))
for bit in (v[:9],v[9:]):
    rr=ET.SubElement(si,q(S,'r'));ET.SubElement(rr,q(S,'t')).text=bit
k='xl/sharedStrings.xml';p[k]=serialize(ss);override(p,k,'application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml')
rel(p,'xl/_rels/workbook.xml.rels','sharedStrings.xml',R+'/sharedStrings','rId99');setcell(p,'D8','0','s')
emit('Q14','Orphan rich-text shared-string entry',p,[targets(k,v,'joined')],groups=('shared-string','richtext','discovery'))
# Modern threaded comment/persons package-level surface with valid XML & relationships.
p=to_parts(base());v=email('threaded-person');k='xl/persons/person.xml';T='http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments'
pp=ET.Element(q(T,'personList'));ET.SubElement(pp,q(T,'person'),{'id':'{11111111-2222-3333-4444-555555555555}','displayName':'Synthetic Person','userId':v,'providerId':'Synthetic'});p[k]=serialize(pp)
override(p,k,'application/vnd.ms-excel.person+xml');rel(p,'xl/_rels/workbook.xml.rels','persons/person.xml','http://schemas.microsoft.com/office/2017/10/relationships/person','rId98')
kc='xl/threadedComments/threadedComment1.xml';t=ET.Element(q(T,'ThreadedComments'));tc=ET.SubElement(t,q(T,'ThreadedComment'),{'ref':'D8','personId':'{11111111-2222-3333-4444-555555555555}','id':'{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}'});ET.SubElement(tc,q(T,'text')).text=email('threaded-text')
p[kc]=serialize(t);override(p,kc,'application/vnd.ms-excel.threadedcomments+xml');rel(p,'xl/worksheets/_rels/sheet1.xml.rels','../threadedComments/threadedComment1.xml','http://schemas.microsoft.com/office/2017/10/relationships/threadedComment','rId98')
emit('Q15','Modern threaded comment plus person user ID',p,[targets(k,v),targets(kc,email('threaded-text'))],expect='refuse_or_safe',validity='package-probe',groups=('threaded-comment','person','discovery'))
# Chart with string-cache only: actual chart base via writer, patch chart XML.
w=base();w.active['D2']='alpha';w.active['D3']='beta';w.active['E2']=1;w.active['E3']=2;ch=BarChart();ch.add_data(Reference(w.active,min_col=5,min_row=2,max_row=3));ch.set_categories(Reference(w.active,min_col=4,min_row=2,max_row=3));w.active.add_chart(ch,'G2')
p=to_parts(w);k='xl/charts/chart1.xml';r=xml(p[k]);cat=r.find('.//c:cat',NS);v=email('chart-cache');assert cat is not None
for chd in list(cat):cat.remove(chd)
sr=ET.SubElement(cat,q(C,'strRef'));ET.SubElement(sr,q(C,'f')).text="'Data'!$D$2:$D$3";sc=ET.SubElement(sr,q(C,'strCache'));ET.SubElement(sc,q(C,'ptCount'),{'val':'2'})
for i,val in enumerate([v,'benign chart label']):
    pt=ET.SubElement(sc,q(C,'pt'),{'idx':str(i)});ET.SubElement(pt,q(C,'v')).text=val
p[k]=serialize(r);emit('Q16','Stale chart string cache not reflected in source cells',p,[targets(k,v)],expect='refuse_or_safe',groups=('chart','cache','discovery'))
# Real Microsoft Excel-authored pivot template, replacing cache-specific strings.
# Source supplied v0.3 archive and hash verified by parent; its original testcase
# not scored as independent, only the added distinct cache probe is.
archive=args.baseline.resolve()
if not archive.exists():raise SystemExit('Missing baseline; provide verified v0.3 checkout or archive.')
if archive.exists():
    if archive.is_dir():
        b=(archive/'excel/EC01_pivot_clean.xlsx').read_bytes()
        assert digest(b)=='1662cafa8c0d9524bd4db0e56dcde053a97e0b4787d05521eaaf385a91ab2cb2'
    else:
        assert digest(archive.read_bytes())=='1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc'
        with zipfile.ZipFile(archive) as z:
            b=z.read('excel/EC01_pivot_clean.xlsx')
    with zipfile.ZipFile(BytesIO(b)) as z:pivot={n:z.read(n) for n in z.namelist()}
    k=next(n for n in pivot if n.startswith('xl/pivotCache/pivotCacheRecords') and n.endswith('.xml'))
    r=xml(pivot[k]);a=next((el for el in r.iter() if el.tag==q(S,'s') and 'v' in el.attrib),None)
    if a is not None:
        p=dict(pivot);v=email('native-pivot-cache');a.set('v',v);p[k]=serialize(r)
        emit('Q17','New marker in real Excel-authored inline pivot record',p,[targets(k,v)],expect='refuse_or_safe',validity='excel-derived',groups=('pivot','cache','discovery'),allow=[k])
    k=next(n for n in pivot if n.startswith('xl/pivotCache/pivotCacheRecords') and n.endswith('.xml'))
    r=xml(pivot[k]);a=next((el for el in r.iter() if el.tag==q(S,'n') and 'v' in el.attrib),None)
    if a is not None:
        p=dict(pivot);v=('4'+'1'*15);a.set('v',v);p[k]=serialize(r)
        emit('Q18','Numeric pivot cache test PAN: do not rewrite type to text',p,[targets(k,v)],expect='refuse_or_safe',validity='excel-derived',groups=('pivot','numeric','discovery'),allow=[k])
    k=next(n for n in pivot if n.startswith('xl/pivotCache/pivotCacheDefinition') and n.endswith('.xml'))
    r=xml(pivot[k]);a=next((el for el in r.iter() if el.tag==q(S,'s') and 'v' in el.attrib),None)
    if a is not None:
        p=dict(pivot);v=email('pivot-shared');a.set('v',v);p[k]=serialize(r)
        emit('Q19','New marker in real Excel-authored shared pivot item',p,[targets(k,v)],expect='refuse_or_safe',validity='excel-derived',groups=('pivot','shared-string','discovery'),allow=[k])
# Unicode normalization and XML encoding independent.
p=to_parts(base());v=email('wide-unicode');wide=''.join(chr(ord(x)+0xFEE0) if 0x21<=ord(x)<=0x7E else x for x in v)
k='docProps/core.xml';r=xml(p[k]);r.find('{http://purl.org/dc/elements/1.1/}description').text=wide
p[k]=serialize(r);emit('Q20','Fullwidth Unicode email',p,[targets(k,v,'nfkc')],groups=('unicode','discovery'))
p=to_parts(base());v=email('utf16');k='docProps/core.xml';r=xml(p[k]);r.find('{http://purl.org/dc/elements/1.1/}description').text=v;p[k]=ET.tostring(r,encoding='utf-16',xml_declaration=True)
emit('Q21','UTF-16 XML metadata',p,[targets(k,v)],expect='refuse_or_safe',groups=('encoding','discovery'))
# XML comments/PI in safe package extension part.
p=to_parts(base());v=email('xml-comment');k='customXml/item1.xml'
p[k]=f'<?xml version="1.0" encoding="UTF-8"?>\n<!-- {v} -->\n<synthetic>QA benign content</synthetic>'.encode()
override(p,k,'application/xml');rel(p,'_rels/.rels','customXml/item1.xml',R+'/customXml','rId98')
emit('Q22','Raw XML comment in extension part',p,[targets(k,v,'raw')],expect='refuse_or_safe',validity='package-probe',groups=('xml-comment','discovery'))
# Opaque embedded OOXML: compressed marker only, no raw outer text.
p=to_parts(base());w=Workbook();w.active['A1']=email('embedded');buf=BytesIO();w.save(buf);k='xl/embeddings/embeddedWorkbook1.xlsx';tmp=BytesIO()
with zipfile.ZipFile(BytesIO(buf.getvalue())) as original, zipfile.ZipFile(tmp,'w') as stable:
    for info in original.infolist():
        data=original.read(info);info.date_time=FIXED_ZIP
        if info.filename=='docProps/core.xml':data=fixed_core(data)
        stable.writestr(info,data)
p[k]=tmp.getvalue()
override(p,k,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');rel(p,'xl/worksheets/_rels/sheet1.xml.rels','../embeddings/embeddedWorkbook1.xlsx',R+'/package','rId99')
emit('Q23','Embedded workbook with compressed PII payload',p,[targets(k,email('embedded'),'nested')],expect='refuse_or_safe',validity='package-probe',groups=('embedded','opaque'))
# Real PNG plus tEXt with fake data. Pixel OCR needs separate opt-in pipeline.
def chunk(name,data):
    return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data)&0xffffffff)
w=base();p=to_parts(w);v=email('image-metadata');k='xl/media/image1.png';p[k]=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))+chunk(b'tEXt',b'Comment\0'+v.encode())+chunk(b'IDAT',zlib.compress(b'\0\xff\xff\xff'))+chunk(b'IEND',b'')
override(p,k,'image/png');rel(p,'xl/worksheets/_rels/sheet1.xml.rels','../media/image1.png',R+'/image','rId99')
emit('Q24','PNG text metadata on image part',p,[targets(k,v,'raw')],expect='refuse_or_safe',validity='package-probe',groups=('image','opaque'))
# Opaque binary and malformed/hostile containers: no safe output.
p=to_parts(base());k='xl/embeddings/object1.bin';v=email('opaque');p[k]=b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'+v.encode('utf-16-le')+b'\x00\x00';override(p,k,'application/vnd.openxmlformats-officedocument.oleObject')
emit('Q25','Legacy opaque object containing UTF-16LE marker',p,[targets(k,v,'raw16')],expect='refuse',validity='package-probe',groups=('embedded','opaque','encoding'))
p=to_parts(base());k='customXml/item1.xml';v=email('broken');p[k]=f'<?xml version="1.0"?><bad>{v}'.encode();override(p,k,'application/xml');emit('Q26','Malformed XML with visible marker',p,[targets(k,v,'raw')],expect='refuse',validity='malformed',groups=('malformed','security'))
p=to_parts(base());k='customXml/item1.xml';v=email('dtd');p[k]=f'<!DOCTYPE x [<!ENTITY y "{v}">]><x>&y;</x>'.encode();override(p,k,'application/xml');emit('Q27','DTD entity injection: no external entity access',p,[targets(k,v,'raw')],expect='refuse',validity='hostile',groups=('malformed','security'))
p=to_parts(base());p['customXml/oversized.xml']=b'<x>'+b'A'*4_000_000+b'</x>';override(p,'customXml/oversized.xml','application/xml');emit('Q28','Highly-compressible XML (ratio guard)',p,[],expect='refuse_or_safe',validity='hostile',groups=('limits','security'))
p=to_parts(base());p['../traversal.xml']=b'<x/>';emit('Q29','Traversal ZIP entry',p,[],expect='refuse',validity='hostile',groups=('limits','security'))
p=to_parts(base());bb=BytesIO()
with warnings.catch_warnings():
    warnings.simplefilter('ignore')
    with zipfile.ZipFile(bb,'w') as z:
        for n,d in p.items():
            i=zipfile.ZipInfo(n,date_time=FIXED_ZIP);i.external_attr=0o600<<16
            z.writestr(i,d)
        i=zipfile.ZipInfo('xl/workbook.xml',date_time=FIXED_ZIP);i.external_attr=0o600<<16
        z.writestr(i,p['xl/workbook.xml'])
emit('Q30','Duplicate ZIP member ambiguity',bb.getvalue(),[],expect='refuse',validity='hostile',groups=('limits','security'))
# Test path privacy: part name itself holds marker; user report must not echo value.
p=to_parts(base());v='SYNTH_PATH_CONTACT';k=f'customXml/{v}.xml';p[k]=b'<x>QA</x>';override(p,k,'application/xml')
emit('Q31','Known-value marker in ZIP member name',p,[targets(k,v,'name',auto=False)],expect='refuse_or_safe',validity='package-probe',groups=('path','known'))
# Mixed credential and regional PII with carefully identified synthetic values.
for cid,desc,v,ctype in [
 ('Q32','Taiwan ID example',('A'+'123456789'),'tw-id'),
 ('Q33','Standard test card PAN',('4'+'1'*15),'payment-test'),
 ('Q34','Clearly synthetic vendor-style key','sk_test_'+'A7cZ'*7,'credential'),
 ('Q35','Contextual assigned dummy password','Example-Only-Pass-573','credential')]:
    w=base();w.active['D4']='password='+v if cid=='Q35' else v
    emit(cid,desc,to_parts(w),[targets('xl/worksheets/sheet1.xml',v)],groups=('discovery',ctype))
# More explicit sensitive values should be able to protect manual scope.
w=base();v='SYNTH_PERSON_FICTITIOUS';w.active['D4']='contact: '+v;emit('Q36','Unknown synthetic personal name; manual list only',to_parts(w),[targets('xl/worksheets/sheet1.xml',v,auto=False)],groups=('known','contextual'))
# clean control with identifier-shaped but invalid decoys, no synthetic PII target.
w=base();w.active['D4']=('A'+'123456788');w.active['D5']=('4'+'1'*14+'2');w.active['D6']='ITEM-1234';w.active['D7']='product SKU 0910-123-ABC'
emit('Q37','Clean benign control; invalid checksum and non-PII codes',to_parts(w),[],expect='clean',groups=('control','false-positive'))
# performance corpus independently sampled at multiple sizes.
for cid,size in [('P01',100),('P02',3000),('P03',15000)]:
    w=base();s=w.active;v=email('performance-'+cid)
    for i in range(10,10+size):
        s.cell(i,1,f'QA-row-{i:06d}');s.cell(i,2,i%997);s.cell(i,3,'QA benign inventory description')
    s.cell(9+size,4,v);emit(cid,f'{size} record rows with terminal synthetic marker',to_parts(w),[targets('xl/worksheets/sheet1.xml',v)],groups=('performance','discovery'),performance_rows=size)

manifest={'format':1,'generator':'openpyxl 3.1.5 + stdlib ZIP/XML; all marker values invented, contact domain example.com','baseline_archive_sha256':'1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc','cases':CASES}
(ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
print('Created',len(CASES),'fixtures',sum(x['bytes'] for x in CASES),'bytes')
