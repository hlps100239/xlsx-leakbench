import tomllib,hashlib,json,pathlib,concurrent.futures,urllib.request,time,zipfile,sys,os
from packaging.markers import Marker
from packaging.tags import sys_tags
from packaging.utils import parse_wheel_filename
root=pathlib.Path(__file__).resolve().parents[1]
lock_path=pathlib.Path(os.environ.get('PII_GUARD_LOCK',root/'competitors/pii-guard/uv.lock'))
assert hashlib.sha256(lock_path.read_bytes()).hexdigest()=='e0f4309a08d200651d9389ec297a1a6e27a50fd24c9a832ad1956fb47bf377ca'
(root/'wheels').mkdir(exist_ok=True);(root/'deps').mkdir(exist_ok=True)
d=tomllib.loads(lock_path.read_text()); pkg={x['name']:x for x in d['package']}; tags=list(sys_tags()); priority={t:i for i,t in enumerate(tags)}
todo=['presidio-analyzer','presidio-anonymizer','zh-core-web-sm']; selected={}
while todo:
 n=todo.pop()
 if n in selected:continue
 x=pkg[n]; compatible=[]
 for w in x.get('wheels',[]):
  filename=w['url'].split('/')[-1]; t=parse_wheel_filename(filename)[3]; overlap=set(priority)&t
  if overlap:compatible.append((min(priority[v] for v in overlap),w))
 if not compatible:raise RuntimeError('No pinned compatible wheel for '+n)
 w=min(compatible,key=lambda v:v[0])[1]
 selected[n]={'name':n,'version':x['version'],'url':w['url'],'sha256':w['hash'].split(':')[1],'fname':w['url'].split('/')[-1]}
 todo.extend(dep['name'] for dep in x.get('dependencies',[]) if not dep.get('marker') or Marker(dep['marker']).evaluate())
manifest={'upstream_lock_sha256':hashlib.sha256(lock_path.read_bytes()).hexdigest(),'candidate_wheels':sorted(selected.values(),key=lambda x:x['name'])}
(root/'dependency-lock.json').write_text(json.dumps(manifest,indent=2)+'\n')
def get(w):
 f=root/'wheels'/w['fname'];h=w['sha256']
 if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest()==h: return w['name'],'cached'
 for attempt in range(2):
  try:
   req=urllib.request.Request(w['url'],headers={'User-Agent':'reproducible-PII-benchmark'})
   with urllib.request.urlopen(req,timeout=80) as response: b=response.read()
   if hashlib.sha256(b).hexdigest()!=h: raise RuntimeError('sha mismatch')
   f.write_bytes(b); return w['name'],'verified'
  except Exception as e:
   error=type(e).__name__+':'+str(e)[:160]
 return w['name'],error
with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
 result=list(ex.map(get,manifest['candidate_wheels']))
print('\n'.join(f'{k}: {v}' for k,v in result),flush=True)
(root/'download-status.json').write_text(json.dumps(result))
for w in manifest['candidate_wheels']:
 f=root/'wheels'/w['fname']
 if not f.exists(): continue
 assert hashlib.sha256(f.read_bytes()).hexdigest()==w['sha256']
 with zipfile.ZipFile(f) as z:
  for n in z.namelist(): assert not pathlib.PurePosixPath(n).is_absolute() and '..' not in pathlib.PurePosixPath(n).parts
  z.extractall(root/'deps')
print('downloaded',sum(v in ('verified','cached') for _,v in result),'of',len(result),flush=True)
