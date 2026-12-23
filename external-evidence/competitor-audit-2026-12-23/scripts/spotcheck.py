"""Independent ZIP/OOXML spot checks, no LeakBench imports."""
import json, zipfile
from pathlib import Path
from xml.etree import ElementTree as E
root=Path(__file__).resolve().parents[1]
v=json.loads((root/'inputs/independent/values.json').read_text())['values']
check=[]; marker=v[0]['value'].encode(); numeric=str(int(v[1]['value'])); short=v[2]['value'].encode()
for mode in ('input','noirdoc-exact','xlsx-tools-default','xlsx-tools-max'):
 base=root/'inputs' if mode=='input' else root/'outputs'/mode
 for case,surface in [('I01_visible_email','inline-string'),('I02_late_row_email','inline-string'),('I04_comment','comment'),('I05_metadata','metadata'),('I06_hyperlink_url','external-relationship'),('I07_defined_name','defined-name'),('I08_sheet_title','sheet-name'),('I09_header','header'),('I10_formula_literal','formula-literal'),('I11_formula_cache','formula-cache')]:
  p=base/'independent'/(case+'.xlsx')
  with zipfile.ZipFile(p) as z:
   target=short if case=='I08_sheet_title' else marker
   occurrence=[n for n in z.namelist() if target in z.read(n)]
   formula_preserved=None
   if case in ('I10_formula_literal','I11_formula_cache'):
    ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    tree=E.fromstring(z.read('xl/worksheets/sheet1.xml'))
    c=tree.find(".//m:c[@r='A2']",ns); formula_preserved=c is not None and c.find('m:f',ns) is not None
   check.append({'mode':mode,'case':case,'surface':surface,'marker_exact_utf8_present':bool(occurrence),'parts':occurrence,'target_is_formula':formula_preserved})
 p=base/'independent'/'I03_numeric_phone.xlsx'
 with zipfile.ZipFile(p) as z:
  tree=E.fromstring(z.read('xl/worksheets/sheet1.xml'));ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
  c=tree.find(".//m:c[@r='A2']",ns); e=c.find('m:v',ns) if c is not None else None
  check.append({'mode':mode,'case':'I03_numeric_phone','surface':'numeric-cell','numeric_representation_present':e is not None and e.text==numeric})
 p=base/'excel'/'E01_pivot_cache_marker.xlsx';known=json.loads((root/'inputs/excel/values.json').read_text())['values'][0]['value'].encode()
 with zipfile.ZipFile(p) as z:
  check.append({'mode':mode,'case':'E01_pivot_cache_marker','surface':'native-pivot-record','marker_exact_utf8_present':any(known in z.read(n) for n in z.namelist()),'parts':[n for n in z.namelist() if known in z.read(n)]})
(root/'outputs/spotcheck.json').write_text(json.dumps({'scope':'Independent raw ZIP part marker membership and XML checks for fabricated marker values; no LeakBench dependency. Exact ASCII only, numeric representation spot checked as stored and formula type separately checked.','rows':check},indent=2)+'\n')
print(len(check),'spotchecks')
