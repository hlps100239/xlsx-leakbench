import ast, bisect, hashlib, ctypes, errno, importlib.util, io, json, pathlib, random, re, resource, socket, statistics, sys, time, zipfile
from pathlib import Path
from lxml import etree
# Use prior reviewed benchmark setup, then both exact matcher APIs in same process.
source=ast.parse(Path('/scripts/anonymizer_literal.py').read_text())
prefix=[]
for n in source.body:
 if isinstance(n, ast.Assign) and any(isinstance(t,ast.Name) and t.id=='rows' for t in n.targets):break
 prefix.append(n)
exec(compile(ast.Module(prefix,type_ignores=[]),'<comparator setup>','exec'))
data=[]
for suite in ('fixtures','heldout','excel','independent'):
 d=Path('/inputs')/suite
 vals=load_values(d/'values.json')
 known=[x['value'] for x in json.loads((d/'values.json').read_text())['values']]
 for f in json.loads((d/'manifest.json').read_text())['fixtures']:
  p=d/f['file']; data.append((p,vals,known))
random.Random(17).shuffle(data)
methods={'leakbench_v03':lambda p,v,k:verify(str(p),v),'anonymizer_literal':lambda p,v,k:_literal_residual(p,k,always_check=k)}
# warm exact path once on each fixture then alternate order across 5 iterations.
for p,v,k in data:
 for f in methods.values():f(p,v,k)
measurements={n:[] for n in methods}
for i in range(5):
 for p,v,k in data:
  order=list(methods) if i%2==0 else list(reversed(methods))
  for method in order:
   t=time.perf_counter_ns(); methods[method](p,v,k); measurements[method].append((time.perf_counter_ns()-t)/1e6)
r={'measurements':{n:{'n':len(v),'median_ms':round(statistics.median(v),6),'p95_ms':round(sorted(v)[int(len(v)*.95)-1],6),'sum_ms':round(sum(v),3)} for n,v in measurements.items()},'scope':'same 60 small synthetic workbooks x5, warmed both once, alternating order across iterations; both supplied explicit known values. LeakBench performs package bounds, parser and location reporting; Anonymizer _literal_residual performs independent literal backstop with header parsing. No large-workbook or desktop timing claim. Same process includes both modules, so no tool-specific RSS comparison.'}
Path('/out/verify-performance.json').write_text(json.dumps(r,indent=2)+'\n'); print(r['measurements'])
