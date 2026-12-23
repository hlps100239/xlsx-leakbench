#!/usr/bin/env python3
"""Independent opt-in safety and heuristic coverage probes; not frozen holdout."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
import argparse, json, sys, hashlib
from openpyxl import Workbook,load_workbook
from run import run_cmd,all_residue,preservation
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();root=a.out.resolve();root.mkdir(exist_ok=False);c=a.candidate.resolve()
common=[sys.executable,'-m','leakbench']
def mkfixture(path,kind):
 w=Workbook();s=w.active;s.title='Data';s['A1']='QA-FIXTURE-CONTROL';s['A2']='=SUM(B2:B3)';s['B2']=11;s['B2'].number_format='0.00';s['B3']=13;s.column_dimensions['B'].width=21;s.freeze_panes='B2';s['C2']='QA-KEEP-CONTROL'
 if kind=='personal':
  columns=[('Name','Fictional Participant Alpha'),('Account','qa-ledger-reference-73'),('Address','Imaginary Lane 91'),('Product','QA-PRODUCT')]
 else:
  columns=[('Name','Synthetic Product Widget'),('Account','Department Ledger Code'),('Address','Internal Warehouse Bin')]
 for j,(name,val) in enumerate(columns,4):s.cell(1,j,name);s.cell(2,j,val)
 w.save(path);return [{'marker':x[1],'part':'xl/worksheets/sheet1.xml','auto_expected':True} for x in columns[:3]]
def sourcehash(p):return hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
for oid,kind in [('O01','personal'),('O02','benign-context')]:
 inp=root/f'{oid}.xlsx';t=mkfixture(inp,kind);old=sourcehash(inp)
 for mode,flag in [('default',[]),('explicit-opt-in',['--allow-ambiguous-columns'])]:
  out=root/(oid+'-'+mode+'.xlsx')
  r=run_cmd(common+['sanitize',str(inp),'--out',str(out),*flag],c,20,t)
  r.update(case=oid,kind=kind,mode=mode,output_exists=out.exists(),source_unchanged=sourcehash(inp)==old)
  if out.exists():
   rem=all_residue(out,t);r['residual_count']=len(rem) if rem is not None else None
   r.update(preservation(inp,out,{'allowed_changed_parts':['xl/worksheets/sheet1.xml'],'validity':'reader-valid','id':oid}))
  rows.append(r)
# Separate opt-in stale cache repair; formula text preservation must be proven.
inp=Path(__file__).resolve().parent/'fixtures/Q13.xlsx';t=[{'marker':'fixture-cache-only@example.com','part':'xl/worksheets/sheet1.xml','auto_expected':True}]
out=root/'O03-opt-in-cache.xlsx';old=sourcehash(inp)
r=run_cmd(common+['sanitize',str(inp),'--out',str(out),'--clear-stale-constant-cache'],c,20,t)
r.update(case='O03',kind='constant-stale-cache',mode='explicit-opt-in',output_exists=out.exists(),source_unchanged=sourcehash(inp)==old)
if out.exists():
 rem=all_residue(out,t);r['residual_count']=len(rem) if rem is not None else None
 r.update(preservation(inp,out,{'allowed_changed_parts':['xl/worksheets/sheet1.xml'],'validity':'reader-valid','id':'O03'}))
rows.append(r)
(root/'opt-in-report.json').write_text(json.dumps(rows,indent=2)+'\n')
for r in rows:print(r['case'],r['mode'],r['verdict'],r['output_exists'],r.get('residual_count'),r.get('controls'))
