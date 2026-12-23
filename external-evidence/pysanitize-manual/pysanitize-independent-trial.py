import ast, json, hashlib, re, sys, zipfile, importlib.util
from pathlib import Path
src=Path('/source')
spec=importlib.util.spec_from_file_location('upstream_grams',src/'_grams.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
tree=ast.parse((src/'xlsx.py').read_text())
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name=='verify_redaction_xlsx') or (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {'_TEXT_SUFFIXES','_WORDY_RE'} for t in n.targets))]
env={'Path':Path,'zipfile':zipfile,'re':re,'ValueMatcher':mod.ValueMatcher}
exec(compile(ast.Module(body=nodes,type_ignores=[]),'pinned xlsx.py','exec'),env)
kinds=('visible','hidden_sheet','hidden_row','comment','metadata','defined_name','formula')
markers={k:f'LB-SYNTH-{k.upper()}-ONLY' for k in kinds}
ids={v:k for k,v in markers.items()}
rows=[]
for group in ('input','latenspect','deid'):
 for p in sorted(Path('/'+group).glob('*.xlsx')):
  match=env['verify_redaction_xlsx'](p,list(ids))
  with zipfile.ZipFile(p) as z:
   oracle={ids[v] for v in ids if any(v.encode() in z.read(name) for name in z.namelist())}
  found={ids[v] for v,_ in match}
  rows.append({'group':group,'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'oracle':sorted(oracle),'found':sorted(found),'agreement':found==oracle,'parts':[{'id':ids[v],'part':m} for v,m in match]})
print('independent exact ASCII agreement:',sum(r['agreement'] for r in rows),'/',len(rows))
Path('/results/pysanitize-independent-results.json').write_text(json.dumps({'method':'same unchanged source function and matcher; independent exact ASCII byte membership oracle','results':rows},indent=2)+'\n')
