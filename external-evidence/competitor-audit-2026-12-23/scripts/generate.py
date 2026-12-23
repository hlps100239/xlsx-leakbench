import hashlib, json, pathlib, zipfile, sys
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.workbook.defined_name import DefinedName
ROOT=pathlib.Path(__file__).resolve().parents[1]
S='XLSX-LeakBench-0.3.0-release-candidate.zip'
a=pathlib.Path(sys.argv[1]).resolve() if len(sys.argv)==2 else ROOT.parent/S
assert hashlib.sha256(a.read_bytes()).hexdigest()=='1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc'
with zipfile.ZipFile(a) as z:
 for n in z.namelist():
  if n.startswith('leakbench/') and n.endswith('.py'):
   z.extract(n, ROOT/'baseline')
 for suite in ('fixtures','heldout','excel'):
  m=json.loads(z.read(suite+'/manifest.json')); values=json.loads(z.read(suite+'/values.json'))
  output=ROOT/'inputs'/suite; output.mkdir(parents=True, exist_ok=True)
  (output/'values.json').write_text(json.dumps(values))
  fixtures=[]
  for f in m['fixtures']:
   if f['valid_xlsx'] and f['id'] not in {'L21_embedded_binary_utf16','M10_unknown_binary'}:
    b=z.read(suite+'/'+f['file'])
    assert hashlib.sha256(b).hexdigest()==f['sha256']
    (output/f['file']).write_bytes(b); fixtures.append(f)
  (output/'manifest.json').write_text(json.dumps({'fixtures':fixtures}))
extra=ROOT/'inputs'/'independent'; extra.mkdir(exist_ok=True)
if (extra/'manifest.json').exists():
 for f in json.loads((extra/'manifest.json').read_text())['fixtures']:
  assert hashlib.sha256((extra/f['file']).read_bytes()).hexdigest()==f['sha256'], f['id']
 print('48 original plus 12 published independent fixture bytes checked')
 raise SystemExit(0)
m=[]; values=[{'id':'E01','value':'demo-contact@example.invalid'},{'id':'E02','value':'012345678901'},{'id':'E03','value':'demo@x.invalid'}]
(extra/'values.json').write_text(json.dumps({'values':values}))
def wb():
 w=Workbook(); s=w.active; s['A1']='miscellaneous'; s['B1']='preserve'; s['B2']='neutral-value'; s['B3']='=1+1'; return w,s
def put(case,w,expect='LEAK'):
 p=extra/(case+'.xlsx'); w.save(p)
 m.append({'id':case,'file':p.name,'expected':{'verdict':expect},'valid_xlsx':True,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
w,s=wb(); put('I00_clean',w,'CLEAN')
w,s=wb(); s['A2']=values[0]['value']; put('I01_visible_email',w)
w,s=wb(); 
for n in range(2,8):s[f'A{n}']='benign sample'
s['A8']=values[0]['value']; put('I02_late_row_email',w)
w,s=wb(); s['A1']='phone';s['A2']=12345678901;put('I03_numeric_phone',w)
w,s=wb();s['A2'].comment=Comment(values[0]['value'],'Synthetic Reviewer');put('I04_comment',w)
w,s=wb();w.properties.creator=values[0]['value'];put('I05_metadata',w)
w,s=wb();s['A2']='Click me';s['A2'].hyperlink='https://example.invalid/?contact='+values[0]['value'];put('I06_hyperlink_url',w)
w,s=wb();w.defined_names.add(DefinedName('demoDefined',attr_text='"'+values[0]['value']+'"'));put('I07_defined_name',w)
w,s=wb();s.title=values[2]['value'];put('I08_sheet_title',w)
w,s=wb();s.oddHeader.left.text=values[0]['value'];put('I09_header',w)
w,s=wb();s['A2']='="'+values[0]['value']+'"';put('I10_formula_literal',w)
# Formula cached-result-only case: inject plain cached string into the XML using a
# normal OOXML editable workbook whose formula itself contains no sensitive marker.
w,s=wb();s['A2']='=B2';put('I11_formula_cache',w)
p=extra/'I11_formula_cache.xlsx'; tmp=p.with_suffix('.tmp')
from lxml import etree
ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
with zipfile.ZipFile(p) as zin,zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as zout:
 for item in zin.infolist():
  b=zin.read(item)
  if item.filename=='xl/worksheets/sheet1.xml':
   root=etree.fromstring(b); cell=root.xpath("//m:c[@r='A2']",namespaces=ns)[0]
   cell.set('t','str'); cell.find('m:v',ns).text=values[0]['value']; b=etree.tostring(root)
  zout.writestr(item,b)
tmp.replace(p); m[-1]['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
(extra/'manifest.json').write_text(json.dumps({'fixtures':m}))
print('48 original plus',len(m),'new synthetic cases')

