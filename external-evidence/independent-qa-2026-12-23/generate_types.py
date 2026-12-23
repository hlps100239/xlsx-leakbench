#!/usr/bin/env python3
"""Additional synthetic format probes; no real account, identity or phone is used."""
from pathlib import Path
from openpyxl import Workbook
import argparse,json,hashlib,random,re,io,zipfile
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args();root=a.out.resolve();root.mkdir(exist_ok=False);fdir=root/'fixtures';fdir.mkdir()
def ubn(prefix):
 for d in range(10):
  s=prefix+str(d); total=sum(sum(map(int,str(int(n)*w))) for n,w in zip(s,[1,2,1,2,1,2,4,1]))
  if total%10==0:return s
 raise AssertionError()
vals=[
 ('T01','tw-mobile',('0900'+'-123-000'),'Mobile: ',True),
 ('T02','tw-landline',('(02) '+'1234-0000'),'Telephone: ',True),
 ('T03','tw-business-id',ubn('9000000'),'統一編號: ',True),
 ('T04','intl-phone',('+1 '+'202-555-0100'),'Fictional test phone: ',True),
 ('T05','jwt-shaped',('.'.join(('eyJhbGciOiJub25lIn0','eyJzdWIiOiJmaXh0dXJlIn0','ZmFrZVNpZ25hdHVyZQ'))),'Synthetic authorization: ',True),
 ('T06','aws-shaped',('AKIA'+'0'*16),'Synthetic key: ',True),
 ('T07','github-shaped','ghp_'+'0'*36,'Synthetic key: ',True),
 ('T08','openai-shaped','sk-proj-'+'QAFIXTUREZERO1234'*3,'Synthetic key: ',True),
 ('T09','password-labeled','QA_EXAMPLE_PASS_123','password=',True),
 ('T10','short-benign-code','ORDER-12345','Product: ',False)]
rows=[]
for cid,category,marker,prefix,positive in vals:
 w=Workbook();s=w.active;s.title='Data';s['A1']='QA-FIXTURE-CONTROL';s['A2']='=SUM(B2:B3)';s['B2']=11;s['B2'].number_format='0.00';s['B3']=13;s.column_dimensions['B'].width=21;s.freeze_panes='B2';s['C2']='QA-KEEP-CONTROL';s['D4']=prefix+marker
 f=fdir/f'{cid}.xlsx';tmp=io.BytesIO();w.save(tmp)
 with zipfile.ZipFile(tmp) as zin,zipfile.ZipFile(f,'w') as zout:
  for i in zin.infolist():
   data=zin.read(i);i.date_time=(2026,12,23,20,17,46)
   if i.filename=='docProps/core.xml':
    data=re.sub(rb'(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)',lambda m:m.group(1)+b'2026-12-23T12:17:46Z'+m.group(2),data)
   zout.writestr(i,data)
 b=f.read_bytes()
 rows.append({'id':cid,'file':f.name,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'description':'Synthetic '+category,'targets':[{'part':'xl/worksheets/sheet1.xml','marker':marker,'oracle':'literal','auto_expected':True}] if positive else [],'expected_policy':'sanitize' if positive else 'clean','validity':'reader-valid','groups':['format-probe',category],'allowed_changed_parts':['xl/worksheets/sheet1.xml']})
(root/'manifest.json').write_text(json.dumps({'format':1,'generator':'additional synthetic format probes, not frozen holdout','cases':rows},indent=2)+'\n')
print('Created',len(rows),'format probes')
