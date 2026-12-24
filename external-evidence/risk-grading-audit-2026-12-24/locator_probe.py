"""Additional independent synthetic location invariants against stable candidate."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from unittest.mock import patch
import json,hashlib,sys,shutil
from openpyxl import Workbook
from leakbench import risk
from leakbench.verify import load_values
from leakbench.gui import run_action
root=Path(__file__).resolve().parent
p=root/'fixtures';vals=load_values(p/'values.json')
canaries=['QA-private-sentinel-5729','QA-private-label-8240','QA-private-filename-8831','QA-private-sheet-3910','risk-test@example.invalid','risk-password-not-real']
results=[]
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def coord(r,cat,src='automatic'):
 return [x for g in r['groups'] if g['source']==src and cat in g['categories'] for x in g.get('coordinate_samples',[])]
def add(label,r,ok,original=None,before=None):
 text=json.dumps(r);results.append({'probe':label,'pass':bool(ok),'status':r.get('status'),'coverage':r.get('coverage'),'canary_echo':any(v in text for v in canaries),'source_unchanged':None if original is None else sha(original)==before})
def check_case(c,cat,expected,src='automatic'):
 f=next(iter(p.glob(c+'*.xlsx')));before=sha(f);r=risk.grade(f,vals,locations=True)
 add(c,r,coord(r,cat,src)==expected,f,before)
point=lambda s,r,c:{'sheet_ordinal':s,'row':r,'column':c}
check_case('R02','supplied_value_match',[point(1,1,1)],'known')
check_case('R03','supplied_value_match',[point(1,1,1),point(1,1,2),point(1,1,3),point(2,1,1)],'known')
check_case('R06','email',[point(1,1,1)])
check_case('R08','person_name_column_candidate',[point(1,2,1)])
check_case('R08','account_column_candidate',[point(1,2,2)])
check_case('R08','address_column_candidate',[point(1,2,3)])
check_case('R09','person_name_context',[point(1,1,1)])
check_case('R09','address_context',[point(1,1,1)])
check_case('R15','supplied_value_match',[point(1,1,1)],'known')
f=p/'R06-strong-format.xlsx';before=sha(f);r=risk.grade(f,vals)
add('locations_not_requested',r,all('coordinate_samples' not in g for g in r['groups']),f,before)
with TemporaryDirectory() as t:
 t=Path(t);f=t/'repeat.xlsx';w=Workbook()
 for i in range(1,31):w.active.cell(i,1,'risk-test@example.invalid')
 w.save(f);before=sha(f);r=risk.grade(f,locations=True)
 g=next(g for g in r['groups'] if 'email' in g['categories']);add('repeat_cap',r,len(g['coordinate_samples'])==10 and g['count']==1 and g['evidence_score']==80,f,before)
 # Directly mutate a valid package (before scan) rather than mocking its structure.
 sheetns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
 src=p/'R06-strong-format.xlsx'
 for label,badref in [('invalid_column','XFE1'),('invalid_row','A1048577'),('row_mismatch','A2'),('bad_ref','QA-private-sentinel-5729')]:
  bad=t/(label+'.xlsx')
  with ZipFile(src) as zi,ZipFile(bad,'w') as zo:
   for i in zi.infolist():
    data=zi.read(i.filename)
    if i.filename=='xl/worksheets/sheet1.xml':
     el=ET.fromstring(data);el.find('.//'+sheetns+'c').set('r',badref);data=ET.tostring(el)
    zo.writestr(i,data)
  before=sha(bad);r=risk.grade(bad,locations=True)
  add(label,r,r['release_blocked'] and r['coverage']['structure'] is False and all(not g.get('coordinate_samples') for g in r['groups']),bad,before)
 f=t/'changed.xlsx';shutil.copyfile(src,f);real=risk.analyze
 def changed(*a,**kw):
  r=real(*a,**kw)
  with f.open('ab') as h:h.write(b'changed')
  return r
 with patch.object(risk,'analyze',side_effect=changed):r=risk.grade(f,locations=True)
 add('changed_file',r,r['coverage']['stable_input'] is False and r['release_blocked'] and all(not g.get('coordinate_samples') for g in r['groups']))
r=run_action('risk',str(p/'R06-strong-format.xlsx'))
add('GUI_default_numeric',r,coord(r,'email')==[point(1,1,1)])
r=risk.grade(None,locations=True)
add('invalid_nonpath',r,r['release_blocked'] and r['coverage']['stable_input'] is False)
print(json.dumps(results,indent=2)); assert all(x['pass'] and not x['canary_echo'] and x['source_unchanged'] is not False for x in results)
