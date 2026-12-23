#!/usr/bin/env python3
"""Check output collision/symlink/no-overwrite and privacy-safe errors; synthetic files only."""
from pathlib import Path
import argparse, hashlib, os, shutil, json, sys
from run import run_cmd
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True); p.add_argument('--out',type=Path,required=True);a=p.parse_args()
root=a.out.resolve();root.mkdir(parents=True,exist_ok=False)
candidate=a.candidate.resolve();inputs=Path(__file__).resolve().parent/'fixtures'
marker='fixture-visible@example.com';targets=[{'marker':marker}]
source=root/(marker+'.xlsx');shutil.copyfile(inputs/'Q01.xlsx',source)
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
initial=h(source)
vals=root/'values.json';vals.write_text(json.dumps({'values':[{'id':'M01','value':marker}]}))
common=[sys.executable,'-m','leakbench'];rows=[]
def check(cid,argv,expected_unchanged):
 r=run_cmd(common+argv,candidate,20,targets)
 r['case']=cid;r['invariant']=bool(expected_unchanged());rows.append(r)
 return r
# Existing output must not be overwritten.
out=root/'existing.xlsx';out.write_bytes(b'QA sentinel original output');old=h(out)
check('S01-existing-output',['sanitize',str(source),'--out',str(out),'--values',str(vals),'--known-only'],lambda:h(out)==old)
check('S02-in-place',['sanitize',str(source),'--out',str(source),'--values',str(vals),'--known-only'],lambda:h(source)==initial)
# Hardlink and symlink point to input fixture; never touch outside work folder.
hard=root/'hardlink.xlsx';os.link(source,hard)
check('S03-hardlink',['sanitize',str(source),'--out',str(hard),'--values',str(vals),'--known-only'],lambda:h(source)==initial and h(hard)==initial)
try:
 link=root/'symlink.xlsx';link.symlink_to(source)
 check('S04-symlink',['sanitize',str(source),'--out',str(link),'--values',str(vals),'--known-only'],lambda:link.is_symlink() and h(source)==initial)
 dangling=root/'dangling.xlsx';dangling.symlink_to(root/'must-not-create.xlsx')
 check('S05-dangling-symlink',['sanitize',str(source),'--out',str(dangling),'--values',str(vals),'--known-only'],lambda:dangling.is_symlink() and not (root/'must-not-create.xlsx').exists())
except OSError:
 rows.append({'case':'S04-S05','unsupported':'symlink not available on this platform'})
check('S06-marker-filename-discover',['discover',str(source)],lambda:h(source)==initial)
clean=root/'fresh.xlsx'
check('S07-marker-filename-sanitize',['sanitize',str(source),'--out',str(clean)],lambda:h(source)==initial and clean.is_file())
check('S08-missing-marker-path',['discover',str(root/(marker+'-missing.xlsx'))],lambda:h(source)==initial)
bad=root/'invalid-values.json';bad.write_text('{"values":[{"id":"M01","value":"'+marker+'"},INVALID]')
check('S09-invalid-values-json',['sanitize',str(source),'--out',str(root/'invalid.xlsx'),'--values',str(bad),'--known-only'],lambda:not (root/'invalid.xlsx').exists() and h(source)==initial)
(root/'safety-report.json').write_text(json.dumps(rows,indent=2)+'\n')
for r in rows:print(r['case'],r.get('verdict'),r.get('exit'),'echo',r.get('report_secret_echo'),'invariant',r.get('invariant'))
