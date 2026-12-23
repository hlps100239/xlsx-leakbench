"""Compare exact upstream _literal_residual implementation to same known values."""
import ast, bisect, collections, ctypes, errno, hashlib, importlib.util, io, json, os, pathlib, re, resource, socket, sys, time, zipfile
from pathlib import Path
from lxml import etree
# Reuse existing sandbox seccomp implementation via AST extraction without executing runner.
runner=ast.parse(Path('/scripts/runner.py').read_text())
exec(compile(ast.Module([next(n for n in runner.body if isinstance(n,ast.FunctionDef) and n.name=='disable_network')],type_ignores=[]),'<local seccomp guard>','exec'))
disable_network()
path=Path('/upstream/anonymizer/pipeline.py')
spec=importlib.util.spec_from_file_location('xmlsafe','/upstream/anonymizer/xmlsafe.py'); xmlsafe=importlib.util.module_from_spec(spec);spec.loader.exec_module(xmlsafe)
tree=ast.parse(path.read_text())
funcs={'_is_rsid_attr','_ooxml_text_with_boundaries','_output_text_blob','_is_plumbing_part','_ooxml_zip_blob','_token_inner_spans','_is_phantom','_strip_whitespace_with_map','_column_header_texts','_literal_residual'}
const={'_OOXML_EXTS','_OOXML_VALUE_BOUNDARY','_MACHINE_NUMBER_RE','_RSID_ATTR_PREFIX','_EMBEDDED_PACKAGE_RE','_MAX_EMBED_DEPTH','_PLUMBING_BASENAMES','_THEME_PART_RE','_TOKEN_RUN_RE'}
nodes=[]
for n in tree.body:
 if isinstance(n,ast.FunctionDef) and n.name in funcs: nodes.append(n)
 elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in const for t in n.targets): nodes.append(n)
assert len(nodes)==len(funcs)+len(const)
exec(compile(ast.Module(nodes,type_ignores=[]),str(path),'exec'))
from leakbench.verify import verify,load_values
rows=[]
for suite in ('fixtures','heldout','excel','independent'):
 d=Path('/inputs')/suite; v=load_values(d/'values.json'); known=[x['value'] for x in json.loads((d/'values.json').read_text())['values']]
 for f in json.loads((d/'manifest.json').read_text())['fixtures']:
  p=d/f['file']; raw=verify(str(p),v)
  assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256']
  row={'suite':suite,'id':f['id'],'expected':f['expected']['verdict'],'known_value_input_verdict':raw['verdict'],'sha256':f['sha256']}
  try:
   t=time.perf_counter(); val=_literal_residual(p,known,always_check=known)
   row['explicit_deny_list_detected']=bool(val); row['elapsed_ms']=round((time.perf_counter()-t)*1000,3)
   row['default_detected']=bool(_literal_residual(p,known))
  except Exception as e:row['error_type']=type(e).__name__
  rows.append(row)
out={'tool':'TheMoMatthias/Anonymizer','commit':'bf4ae651446faebb63e4d7170641b5578f63f642','source_sha256':{str(p.name):hashlib.sha256(p.read_bytes()).hexdigest() for p in [path,Path('/upstream/anonymizer/xmlsafe.py')]},'scope':'AST-extracted exact upstream documented independent literal-residual helpers; NOT full GUI, recognition pipeline or sanitizer. Explicit user-known values provided to both removed_values and always_check. Same original known-value and independent synthetic corpus. Known source markers are scored against expected fixture verdicts and previous verified LeakBench baseline.','peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'rows':rows}
Path('/out/anonymizer-literal.json').write_text(json.dumps(out,indent=2)+'\n')
print('anonymizer-literal',len(rows),sum('error_type' in x for x in rows),'errors')

