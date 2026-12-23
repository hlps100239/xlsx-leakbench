"""Exact-function comparative audit of PySanitize v0.2.0 (pinned commit).
Run inside filesystem isolation; only synthetic fixed inputs are mounted.
The upstream function and matcher run unchanged; unrelated optional imports are not loaded.
"""
import ast, json, re, zipfile, hashlib, time, collections, sys
from pathlib import Path
import importlib.util
source=Path(sys.argv[1]); root=Path(sys.argv[2]); out=Path(sys.argv[3])
spec=importlib.util.spec_from_file_location("upstream_grams",source/"_grams.py")
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
tree=ast.parse((source/"xlsx.py").read_text(encoding="utf-8"))
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name=="verify_redaction_xlsx") or (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {"_TEXT_SUFFIXES","_WORDY_RE"} for t in n.targets))]
assert len(nodes)==3
env={"Path":Path,"zipfile":zipfile,"re":re,"ValueMatcher":mod.ValueMatcher}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"PySanitize pinned xlsx.py", "exec"),env)
fn=env["verify_redaction_xlsx"]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]; excluded=[]
for s in ('fixtures','heldout'):
 d=root/s; manifest=json.loads((d/'manifest.json').read_text(encoding='utf-8')); values=json.loads((d/'values.json').read_text(encoding='utf-8'))['values']; vmap={v['value']:v['id'] for v in values}
 for f in manifest['fixtures']:
  expected=f['expected']['verdict']
  if not f['valid_xlsx'] or expected not in {'CLEAN','LEAK'}:
   excluded.append({'set':s,'id':f['id'],'expected':expected,'reason':'not structurally valid or not binary decision'})
   continue
  p=d/f['file']; assert sha(p)==f['sha256']
  start=time.perf_counter(); matches=fn(p,list(vmap)); elapsed=(time.perf_counter()-start)*1000
  got='FOUND' if matches else 'NO_MATCH'
  truth=expected=='LEAK'
  matched_ids={vmap[v] for v,_ in matches}
  expected_ids={h['value_id'] for h in f['expected']['findings']}
  rows.append({'set':s,'id':f['id'],'file_sha256':sha(p),'expected':expected,'manual_result':got,
               'matches':[{'value_id':vmap[v],'part':m} for v,m in matches],
               'expected_value_ids':sorted(expected_ids),'found_value_ids':sorted(matched_ids),
               'all_expected_ids_found':expected_ids<=matched_ids,
               'binary_agreement':truth==bool(matches),'elapsed_ms':round(elapsed,3)})
summary=dict(collections.Counter(('TP' if r['expected']=='LEAK' else 'FP') if r['manual_result']=='FOUND' else ('FN' if r['expected']=='LEAK' else 'TN') for r in rows))
result={'upstream':'https://github.com/LyoAI/PySanitize','commit':'3c7d91be0475d4364b7d148a002e475cad6d5239','mode':'exact AST-extracted documented manual verifier and unmodified ValueMatcher; not cleaner, full package or UI','python':sys.version.split()[0],'source_sha256':{p.name:sha(p) for p in (source/'xlsx.py',source/'_grams.py')},'summary':summary,'n':len(rows),'excluded':excluded,'rows':rows}
(out/'pysanitize-manual-results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(summary,'n=',len(rows),'excluded=',len(excluded))
print('FN:',[r['id'] for r in rows if r['expected']=='LEAK' and r['manual_result']=='NO_MATCH'])
print('FP:',[r['id'] for r in rows if r['expected']=='CLEAN' and r['manual_result']=='FOUND'])
