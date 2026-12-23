#!/usr/bin/env python3
"""Independent data-only visible-grid, empty-output and safety probes."""
from pathlib import Path
from openpyxl import Workbook,load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font
from openpyxl.formatting.rule import CellIsRule
from zipfile import ZipFile
import argparse,hashlib,json,os,shutil,sys,io
from run_data_only_qa import command,minimal,sha
from run import all_residue
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();root=a.out.resolve();root.mkdir(exist_ok=False);c=a.candidate.resolve()
common=[sys.executable,'-m','leakbench.data_only'];rows=[]
def run(id,src,out,markers=(),flags=(),validator=lambda v:True):
    t=[{'marker':x,'auto_expected':True} for x in markers];before=sha(src)
    r=command(common+[str(src),str(out),*map(str,flags)],c,t)
    r.update(case=id,source_unchanged=sha(src)==before)
    if out.is_file() and r.get('output_created'):
        ok,N,n,v=minimal(out);res=all_residue(out,t)
        r.update(minimal_package=ok,retained_cells=n,target_residue=None if res is None else len(res),specific_invariant=validator(v))
    else:r['specific_invariant']=not r.get('output_created')
    rows.append(r)
    print(id,r.get('verdict'),r.get('output_created'),r.get('retained_cells'),r.get('target_residue'),r['specific_invariant'])
    return r
def save(w,name):
    f=root/name;w.save(f);return f
def values(name,markers):
    p=root/name;p.write_text(json.dumps({'values':[{'id':f'M{i:03d}','value':x} for i,x in enumerate(markers)]}));return p
secret='fixture-supplement@example.com'
w=Workbook();s=w.active;s.title='SOURCE PRIVATE NAME';s['A1']='Visible control';s['A2']=True;s['B2']=42.5;s['C2']='=1+2';s['C2'].data_type='s';s['D2']='=1+2';s['E2']='https://example.com/qa';s['F2']='Benign link';s['F2'].hyperlink='mailto:'+secret;s['G2']='Benign comment cell';s['G2'].comment=Comment(secret,'QA author')
s['H2']='styled ordinary cell';s['H2'].font=Font(bold=True);s['I2']=secret;s.column_dimensions['I'].hidden=True
s['J2']=secret;s.column_dimensions['J'].width=0;s['A5']=secret;s.row_dimensions[5].hidden=True;s['A6']=secret;s.row_dimensions[6].height=0
h=w.create_sheet('Hidden');h.sheet_state='hidden';h['A1']=secret
h=w.create_sheet('VeryHidden');h.sheet_state='veryHidden';h['A1']=secret
f=save(w,'mixed-grid.xlsx');vals=values('mixed-values.json',[secret])
expected={(1,'A1'):('text','Visible control'),(1,'A2'):('bool','1'),(1,'B2'):('number','42.5'),(1,'C2'):('text','=1+2'),(1,'F2'):('text','Benign link'),(1,'G2'):('text','Benign comment cell')}
# openpyxl auto-styles hyperlink cell on save? If so it must be omitted, not changed; accept omission only for style-bearing F2.
def mixed_expected(v):
    return all(v.get(k)==x for k,x in expected.items() if k not in ((1,'F2'),)) and (v.get((1,'F2')) in (None,expected[(1,'F2')])) and set(v)<=set(expected)
run('D01-visible-hidden-types',f,root/'D01-data.xlsx',[secret],['--values',vals],mixed_expected)
# Required worksheet malformed vs irrelevant optional malformed parts.
bad=root/'bad-required.xlsx'
with ZipFile(f) as z,ZipFile(bad,'w') as o:
    for n in z.namelist():o.writestr(n,b'<worksheet><broken>' if n=='xl/worksheets/sheet1.xml' else z.read(n))
run('D02-required-malformed',bad,root/'D02-data.xlsx',[secret],['--values',vals])
w=Workbook();s=w.active;s['A1']='ordinary';s['A2']=12;s.conditional_formatting.add('A2',CellIsRule(operator='greaterThan',formula=['5']))
f3=save(w,'conditional.xlsx')
run('D03-conditional-empty',f3,root/'D03-data.xlsx',validator=lambda v:len(v)==0)
w=Workbook();s=w.active;s['A1']='Visible control';s['D2']='ordinary value';s['E2']='retain';s['D1']='neutral';s['E1']='ordinary'
f4=save(w,'column.xlsx')
run('D04-explicit-column',f4,root/'D04-data.xlsx',flags=['--column','1:D'],validator=lambda v:all(not ref.startswith('D') for i,ref in v) and v.get((1,'E2'))==('text','retain'))
w=Workbook();s=w.active;s['A1']='Visible control';s['D2']='fixture-';s['E2']='split@example.com'
f5=save(w,'split.xlsx');marker='fixture-split@example.com';v5=values('split-values.json',[marker])
run('D05-joined-fragments',f5,root/'D05-data.xlsx',[marker],['--values',v5],validator=lambda v:(1,'D2') not in v and (1,'E2') not in v and v.get((1,'A1'))==('text','Visible control'))
# Safety collision and marker-bearing paths.
collision=root/'collision.xlsx';collision.write_bytes(b'QA original sentinel');old=sha(collision)
r=run('D06-existing-output',f,collision,[secret],['--values',vals]);r['specific_invariant']=not r.get('output_created') and sha(collision)==old
r=run('D07-same-input-output',f,f,[secret],['--values',vals]);r['specific_invariant']=not r.get('output_created') and r['source_unchanged']
hard=root/'hardlink.xlsx';os.link(f,hard)
r=run('D08-hardlink-output',f,hard,[secret],['--values',vals]);r['specific_invariant']=not r.get('output_created') and sha(hard)==sha(f)
try:
    link=root/'symlink.xlsx';link.symlink_to(f)
    r=run('D09-symlink-output',f,link,[secret],['--values',vals]);r['specific_invariant']=not r.get('output_created') and link.is_symlink() and sha(link)==sha(f)
    link2=root/'dangling.xlsx';link2.symlink_to(root/'not-created.xlsx')
    r=run('D10-dangling-output',f,link2,[secret],['--values',vals]);r['specific_invariant']=not r.get('output_created') and link2.is_symlink() and not (root/'not-created.xlsx').exists()
except OSError:pass
out=root/(secret+'.xlsx')
r=run('D11-sensitive-output-filename',f,out,[secret],['--values',vals]);r['specific_invariant']=not out.exists()
src=root/(secret+'-input.xlsx');shutil.copyfile(f,src)
r=run('D12-sensitive-input-filename',src,root/'D12-data.xlsx',[secret],['--values',vals],mixed_expected)
missing=root/(secret+'-missing.xlsx')
# CLI error path that cannot be hashed.
r=command(common+[str(missing),str(root/'missing-out.xlsx')],c,[{'marker':secret}]);r.update(case='D13-missing-input',specific_invariant=not (root/'missing-out.xlsx').exists(),source_unchanged=True);rows.append(r)
(root/'supplemental-report.json').write_text(json.dumps(rows,indent=2)+'\n')
print('invariants passed',sum(x.get('specific_invariant') is True for x in rows),'/',len(rows),'marker echo',sum(x.get('report_secret_echo',False) for x in rows))
