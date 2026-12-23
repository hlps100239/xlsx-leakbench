#!/usr/bin/env python3
"""Representative runtime Python audit policy; no OS ptrace required."""
from pathlib import Path
import argparse, os, subprocess, json, sys
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True); p.add_argument('--out',type=Path,required=True);a=p.parse_args()
d=a.out.resolve();d.mkdir(exist_ok=False)
env={k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ('API_KEY','TOKEN','SECRET','PASSWORD','PROXY','AWS_','AZURE_','ANTHROPIC_','OPENAI_'))};env['PYTHONDONTWRITEBYTECODE']='1'
candidate=a.candidate.resolve();source=Path(__file__).resolve().parent/'fixtures/Q01.xlsx'
code="""import sys,runpy,json
count=[]
def audit(event,args):
 if event.startswith(('socket.','urllib.')) or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):
  count.append(event);raise RuntimeError('QA network/process audit policy')
sys.addaudithook(audit);sys.argv=['leakbench',*sys.argv[1:]]
try:runpy.run_module('leakbench',run_name='__main__')
except SystemExit as e:rc=e.code if isinstance(e.code,int) else 1
else:rc=0
print(json.dumps({'qa_audit':{'blocked_network_or_subprocess_attempts':len(count),'event_names':sorted(set(count)),'candidate_exit':rc}}))
sys.exit(rc)
"""
rows=[]
for op,args in [('discover',[str(source)]),('sanitize',[str(source),'--out',str(d/'audited-clean.xlsx')])]:
 r=subprocess.run([sys.executable,'-c',code,op,*args],cwd=candidate,env=env,capture_output=True,text=True,timeout=30)
 obj=json.loads(r.stdout.strip().splitlines()[-1])['qa_audit']
 rows.append({'operation':op,**obj,'process_exit':r.returncode})
(d/'python-audit-report.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(rows))
