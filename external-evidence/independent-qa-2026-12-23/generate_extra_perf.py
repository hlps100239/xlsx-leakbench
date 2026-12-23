#!/usr/bin/env python3
import argparse,json,hashlib,re
from pathlib import Path
from openpyxl import Workbook
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
root=a.out.resolve();root.mkdir(exist_ok=False);(root/'fixtures').mkdir()
w=Workbook();w.properties.creator='QA Synthetic Lab';w.properties.title='QA Synthetic Workbook';w.properties.description='QA Synthetic Description'
s=w.active;s.title='Data';s['A1']='QA-FIXTURE-CONTROL';s['A2']='=SUM(B2:B3)';s['B2']=11;s['B2'].number_format='0.00';s['B3']=13;s.column_dimensions['B'].width=21;s.freeze_panes='B2';s['C2']='QA-KEEP-CONTROL'
N=34000
for i in range(10,10+N):
 s.cell(i,1,f'QA-row-{i:06d}');s.cell(i,2,i%997);s.cell(i,3,'QA benign inventory description')
marker='fixture-performance-p04@example.com';s.cell(9+N,4,marker)
b=BytesIO();w.save(b)
f=root/'fixtures'/'P04.xlsx'
with ZipFile(b) as zin, ZipFile(f,'w') as zout:
 for n in sorted(zin.namelist()):
  content=zin.read(n)
  if n=='docProps/core.xml':
   content=re.sub(rb'(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)',lambda m:m.group(1)+b'2026-12-23T12:04:07Z'+m.group(2),content)
  i=ZipInfo(n,(2020,1,1,0,0,0));i.compress_type=ZIP_DEFLATED;zout.writestr(i,content)
case={'id':'P04','file':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'bytes':f.stat().st_size,'description':'34,000 rows, 102,000 non-empty data cells plus control cells','targets':[{'part':'xl/worksheets/sheet1.xml','marker':marker,'oracle':'literal','auto_expected':True}],'expected_policy':'sanitize','validity':'reader-valid','groups':['performance','extra-100k'],'allowed_changed_parts':['xl/worksheets/sheet1.xml'],'performance_rows':N}
(root/'manifest.json').write_text(json.dumps({'format':1,'generator':'additional 100k cell stress probe, separate from frozen holdout','cases':[case]},indent=2)+'\n')
print('Created P04 sheet cells',N*3,'file bytes',f.stat().st_size)
