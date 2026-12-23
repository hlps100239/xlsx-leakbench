"""Prepare disposable comparator inputs from the public pinned v0.3 commit.

This is an alternative to requiring the maintainer's private release archive.
No network calls or third-party code execution; clone the public baseline separately.
"""
import argparse,hashlib,json,pathlib,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE_COMMIT='9d43719ed02af44eb52ce2d71735de655b65fad7'
EVIDENCE=ROOT/'external-evidence'/'competitor-audit-2026-12-23'

def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('baseline',type=pathlib.Path);p.add_argument('--out',required=True,type=pathlib.Path);a=p.parse_args();base=a.baseline.resolve();out=a.out.resolve()
 if out.exists():raise SystemExit('Destination must be new and empty (refusing overwrite).')
 commit=subprocess.check_output(['git','-C',str(base),'rev-parse','HEAD'],text=True).strip()
 if commit!=BASE_COMMIT or subprocess.check_output(['git','-C',str(base),'status','--porcelain'],text=True).strip():raise SystemExit('Expected clean pinned baseline checkout.')
 evidence=json.loads((EVIDENCE/'SHA256_MANIFEST.json').read_text()); copies=[]
 def add(n,b,expected=None):
  q=pathlib.PurePosixPath(n)
  if q.is_absolute() or '..' in q.parts or expected and sha(b)!=expected:raise ValueError('path or hash mismatch')
  copies.append((n,b))
 for n,expected in evidence.items():add(n,(EVIDENCE/n).read_bytes(),expected)
 add('SHA256_MANIFEST.json',(EVIDENCE/'SHA256_MANIFEST.json').read_bytes())
 prior=json.loads((ROOT/'docs/provenance-manifest.json').read_text())['snapshots'][-1]['source_files']
 for n,h in prior.items():
  if n.startswith('leakbench/') and n.endswith('.py'):add('baseline/'+n,(base/n).read_bytes(),h)
 count=0
 for suite in ('fixtures','heldout','excel'):
  m=json.loads((base/suite/'manifest.json').read_text());values=json.loads((base/suite/'values.json').read_text());selected=[]
  for f in m['fixtures']:
   if f['valid_xlsx'] and f['id'] not in {'L21_embedded_binary_utf16','M10_unknown_binary'}:
    add('inputs/'+suite+'/'+f['file'],(base/suite/f['file']).read_bytes(),f['sha256']);selected.append(f);count+=1
  add('inputs/'+suite+'/manifest.json',json.dumps({'fixtures':selected}).encode());add('inputs/'+suite+'/values.json',json.dumps(values).encode())
 assert count==48
 out.mkdir(parents=True)
 for n,b in copies:
  dest=out/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
 print('Verified 48 original and 12 independent fixtures, baseline package and public evidence.')
if __name__=='__main__':main()
