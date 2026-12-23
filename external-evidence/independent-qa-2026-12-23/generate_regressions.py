#!/usr/bin/env python3
"""Separate, post-design adversarial regression probes; not the 40-file holdout."""
import argparse, hashlib, json, struct, re, zipfile, io
from pathlib import Path
from xml.etree import ElementTree as E
from datetime import datetime
from openpyxl import Workbook
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--baseline',type=Path,default=Path(__file__).resolve().parent.parent/'XLSX-LeakBench-0.3.0-release-candidate.zip');p.add_argument('--large-members',type=int,default=0);a=p.parse_args()
root=a.out.resolve();root.mkdir(parents=True,exist_ok=False);d=root/'fixtures';d.mkdir()
def sha(b):return hashlib.sha256(b).hexdigest()
if a.baseline.is_dir():
    original=(a.baseline/'fixtures/L04_date_serial.xlsx').read_bytes()
    vals=(a.baseline/'fixtures/values.json').read_bytes()
    assert sha(original)=='7d650318864c3eccb25228dd98bcf5fc6f5826589607f1411965cd6dd95c62fb'
    assert sha(vals)=='79441f9fabc4183d1bc864269a5d6992a6969d0f4c2a565f733e32d67c7f6ed6'
else:
    assert sha(a.baseline.read_bytes())=='1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc'
    with zipfile.ZipFile(a.baseline) as z:
        original=z.read('fixtures/L04_date_serial.xlsx');vals=z.read('fixtures/values.json')
v=json.loads(vals);date=next(x['value'] for x in v['values'] if x['id']=='V-DATE')
with zipfile.ZipFile(io.BytesIO(original)) as z:base={n:z.read(n) for n in z.namelist()}
S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
K='xl/worksheets/sheet1.xml';R='xl/_rels/workbook.xml.rels'
cases=[]
def write(cid,desc,data,targets,policy,validity='package-probe'):
    path=d/f'{cid}.xlsx'
    if isinstance(data,dict):
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for n,b in sorted(data.items()):
                i=zipfile.ZipInfo(n,date_time=(2020,1,1,0,0,0));i.compress_type=zipfile.ZIP_DEFLATED;z.writestr(i,b)
    else:path.write_bytes(data)
    cases.append({'id':cid,'file':path.name,'sha256':sha(path.read_bytes()),'bytes':path.stat().st_size,'description':desc,'targets':targets,'expected_policy':policy,'validity':validity,'groups':['separate-regression'],'allowed_changed_parts':[x['part'] for x in targets]})
def targ(part,marker,oracle):return {'part':part,'marker':marker,'oracle':oracle,'auto_expected':False}
x=dict(base)
rr=x[R];print('case relationship marker:', 'found' if re.search(rb'worksheets/sheet1.xml',rr,re.I) else 'missing')
assert re.search(rb'worksheets/sheet1.xml',rr,re.I);x[R]=re.sub(rb'worksheets/sheet1.xml',b'Worksheets/Sheet1.xml',rr,count=1,flags=re.I)
write('R01','Date serial hidden by case-mismatched workbook relationship',x,[targ(K,date,'date_serial')],'refuse_or_safe')
x=dict(base);r=E.fromstring(x[K]);c=next(c for c in r.iter(f'{{{S}}}c') if c.get('r')=='B3');assert 's' in c.attrib;del c.attrib['s'];x[K]=E.tostring(r,encoding='utf-8',xml_declaration=True)
write('R02','Style-less known date serial ambiguity: no silent CLEAN',x,[targ(K,date,'date_serial')],'refuse_or_safe')
w=Workbook();s=w.active;s.title='Data';s['A1']='QA-FIXTURE-CONTROL';s['A2']='=SUM(B2:B3)';s['B2']=11;s['B2'].number_format='0.00';s['B3']=13;s['C2']='QA-KEEP-CONTROL';s.freeze_panes='B2';s.column_dimensions['B'].width=21
marker='fixture-reassembled@example.com';s['D4']='="'+marker[:12]+'"&"'+marker[12:]+'"';b=io.BytesIO();w.save(b)
with zipfile.ZipFile(b) as z:x={n:z.read(n) for n in z.namelist()}
write('R03','Constant formula concatenates sensitive marker with no cached result',x,[targ(K,marker,'formula_concat')],'refuse','reader-valid')
# Alias two central directory records onto one local offset; do not load in desktop.
blob=bytearray(original);eocd=blob.rfind(b'PK\x05\x06');cd=struct.unpack_from('<I',blob,eocd+16)[0];assert blob[cd:cd+4]==b'PK\x01\x02';off1=struct.unpack_from('<I',blob,cd+42)[0];n,e,c=struct.unpack_from('<HHH',blob,cd+28);second=cd+46+n+e+c;assert blob[second:second+4]==b'PK\x01\x02'
struct.pack_into('<I',blob,second+42,off1)
write('R04','Multiple central entries alias one local header offset',bytes(blob),[],'refuse','hostile')
# Member count limit. Small optional run plus opt-in very large central directory.
for n in [30000]+([a.large_members] if a.large_members else []):
    name='R05' if n==30000 else 'R06'
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_STORED) as z:
        for i in range(n):z.writestr(f'empty/{i:06d}',b'')
    write(name,f'Central directory has {n} empty members',b.getvalue(),[],'refuse','hostile')
(root/'manifest.json').write_text(json.dumps({'format':1,'generator':'separate adversarial regressions, not scored as original holdout','cases':cases},indent=2)+'\n')
print('Created',len(cases),'adversarial regressions')
