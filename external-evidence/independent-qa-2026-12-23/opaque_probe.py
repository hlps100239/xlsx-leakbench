#!/usr/bin/env python3
"""Independent integrated guard/opaque verification, using frozen synthetic fixtures."""
import argparse, io, os, subprocess, sys, json, hashlib, time
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from run import matches
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();root=a.out.resolve();root.mkdir(exist_ok=False);c=a.candidate.resolve()
base=Path(__file__).resolve().parent
manifest={x['id']:x for x in json.loads((base/'manifest.json').read_text())['cases']}
regr={x['id']:x for x in json.loads((base/'regression/manifest.json').read_text())['cases']}
rows=[]
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit_cmd(module,path,targets,flags):
 argv=[sys.executable,'-m',module,str(path),*flags]
 env={k:v for k,v in os.environ.items() if not any(x in k.upper() for x in ('API_KEY','TOKEN','SECRET','PASSWORD','PROXY','AWS_','AZURE_','ANTHROPIC_','OPENAI_'))};env['PYTHONDONTWRITEBYTECODE']='1'
 t=time.perf_counter()
 r=subprocess.run(argv,cwd=c,env=env,capture_output=True,timeout=45)
 text=(r.stdout+b'\n'+r.stderr).decode('utf8','replace')
 echo=any(matches(x,text) for x in targets)
 try:obj=json.loads(r.stdout)
 except Exception:obj={}
 # Whitelist counts/status/enum-only fields; do not report raw values/paths.
 out={k:obj[k] for k in ('status','release_blocked','scope_incomplete','match_locations','known_match_locations','opaque_match_locations','candidate_values','gap_count','risk_count','layers','stop_reason','ocr_language') if k in obj}
 if 'events' in obj:out['event_codes']=sorted(set(e.get('code') for e in obj['events'] if isinstance(e,dict) and isinstance(e.get('code'),str)))
 if echo:out={k:v for k,v in out.items() if k not in ('layers','event_codes','stop_reason')}
 return {'module':module,'exit':r.returncode,'time_ms':round((time.perf_counter()-t)*1000,2),'report_secret_echo':echo,**out}
def test(cid,path,targets,ocr=False):
 vals=root/(cid+'-values.json');markers=list(dict.fromkeys(t['marker'] for t in targets)) or ['SYNTHETIC_ABSENT_CONTROL_ONLY']
 vals.write_text(json.dumps({'values':[{'id':f'M{i:03d}','value':t} for i,t in enumerate(markers)]}))
 old=h(path)
 args=[str(vals)]
 for module,flags in [('leakbench.opaque',['--values',*args,'--auto']),('leakbench.guard',['--values',*args]),('leakbench.guard',[])]:
  for ocrflag in ([False,True] if ocr else [False]):
   r=audit_cmd(module,path,targets,flags+(['--ocr'] if ocrflag else []))
   rows.append({'case':cid,'known_values_requested':bool(flags),'ocr_enabled':ocrflag,'source_unchanged':h(path)==old,**r})
for cid in ('Q01','Q23','Q24','Q25','Q26','Q27','Q28','Q29','Q30','Q37'):
 x=manifest[cid];test(cid,base/'fixtures'/x['file'],x['targets'])
x=regr['R06'];test('R06',base/'regression/fixtures'/x['file'],[])
# Pixel-only marker (known and auto) is never stored as text metadata or XML.
marker='fixture.raster@example.com'
im=Image.new('RGB',(950,110),'white');font=ImageFont.truetype('DejaVuSans.ttf',44);draw=ImageDraw.Draw(im);draw.text((15,20),marker,fill='black',font=font)
b=io.BytesIO();im.save(b,format='PNG');assert marker.encode() not in b.getvalue();b.seek(0)
w=Workbook();w.active['A1']='QA Synthetic Raster';w.active.add_image(XLImage(b),'B3')
raster=root/'raster-only.xlsx';w.save(raster)
test('O04-raster',raster,[{'marker':marker}],ocr=True)
(root/'opaque-report.json').write_text(json.dumps(rows,indent=2)+'\n')
for x in rows:print(x['case'],x['module'],('known' if x['known_values_requested'] else 'auto'),('ocr' if x['ocr_enabled'] else 'no-ocr'),x.get('status'),x.get('release_blocked'),x.get('opaque_match_locations',x.get('match_locations')),x.get('gap_count'),'echo',x['report_secret_echo'])
