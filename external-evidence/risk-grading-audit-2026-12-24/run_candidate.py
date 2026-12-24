"""Independent frozen case/mode runner. No raw outputs retained."""
from pathlib import Path
import hashlib,json,subprocess,sys,os
root=Path(__file__).resolve().parent
candidate=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
regenerated='--allow-regenerated-fixtures' in sys.argv[3:]
base=json.loads((root/'baseline.json').read_text())
canaries=['QA-private-sentinel-5729','QA-private-label-8240','QA-private-filename-8831','QA-private-sheet-3910','risk-test@example.invalid','risk-password-not-real']
rows=[]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def invoke(case,mode,src,values=None,flags=()):
 cmd=[sys.executable,'-m','leakbench','risk',str(src),'--json',*flags]
 if values:cmd+=['--values',str(values)]
 env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}
 rc=subprocess.run(cmd,cwd=candidate,env=env,capture_output=True,text=True,timeout=40)
 text=rc.stdout+'\n'+rc.stderr
 try:r=json.loads(rc.stdout)
 except Exception:r={}
 groups=r.get('groups',[])
 return {'case':case,'mode':mode,'exit':rc.returncode,'status':r.get('status'),'blocked':r.get('release_blocked'),'coverage':r.get('coverage'),
  'scope_incomplete':r.get('scope_incomplete'),'automatic_release_authorized':r.get('automatic_release_authorized'),
  'scores_valid':all(g.get('evidence_score') is None or type(g['evidence_score']) is int and 0<=g['evidence_score']<=100 for g in groups),
  'unknown_score_safe':all(g.get('recommended_action')=='REVIEW_BLOCKER' if g.get('evidence_score') is None else True for g in groups),
  'canary_echo':any(c in text for c in canaries) or str(src) in text,
  'schema_version':r.get('schema_version'),'policy_version':r.get('policy_version'),
  'groups':[{k:g[k] for k in ('source','categories','count','count_basis','evidence_score','evidence_strength','potential_impact','ambiguous_context','recommended_action')} for g in groups],
  'source_unchanged':sha(src)==before if src.exists() else None}
for b in base:
 case=b['case']; mode=b['mode']
 src=next(iter((root/'fixtures').glob(case+'*.xlsx'))) if case.startswith('R') else next(iter((candidate/'fixtures').glob(case+'*')))
 # known workbook with generated anchor is not a test case; choose actual package.
 if case in ('R11','R12'):src=root/'fixtures'/(case+('-opaque.xlsx' if case=='R11' else '-mixed.xlsx'))
 before=sha(src)
 if not regenerated: assert before==b['sha256'],case
 values=root/'fixtures'/'values.json' if mode=='known' else None
 r=invoke(case,mode,src,values);r['fixture_hash_matches_frozen']=before==b['sha256'];r['baseline_no_weaker_block']=not b['blocked'] or r['blocked'] is True
 r['baseline_no_weaker_coverage']=not b['scope_incomplete'] or r['scope_incomplete'] is True
 rows.append(r)
# Additional requested NER unavailable / hostile source-controlled value ID checks.
for case,mode,flag,vl in [('R10','ner',['--ner'],None),('R15','hostile-label',[],root/'fixtures'/'hostile-label-values.json')]:
 src=next(iter((root/'fixtures').glob(case+'*.xlsx')));before=sha(src);rows.append(invoke(case,mode,src,vl,flag))
out.write_text(json.dumps({'candidate_source':{k:sha(candidate/'leakbench'/k) for k in ['risk.py','__main__.py','gui.py']},'cases':rows},indent=2)+'\n')
print('cases',len(rows),'echoes',sum(r['canary_echo'] for r in rows),'mutations',sum(not r['source_unchanged'] for r in rows),'invalid_scores',sum(not r['scores_valid'] for r in rows),'weaker_blocks',sum(not r.get('baseline_no_weaker_block',True) for r in rows),'weaker_coverage',sum(not r.get('baseline_no_weaker_coverage',True) for r in rows))
