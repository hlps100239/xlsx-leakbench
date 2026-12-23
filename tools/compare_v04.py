"""Reproduce known-only safe-copy scores on the 60-case comparator audit.

Supply the original sealed v0.3 archive OR a clean checkout at the published
v0.3 baseline commit. Only synthetic fixtures verified by SHA-256 are accepted.
This evaluates the current project's known-only sanitizer, not unknown-PII recall.
No third-party competitor code is run by this script.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, pathlib, subprocess, sys, tempfile, time, zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
ARCHIVE_SHA='1b755e9fed232ea9086a6845390e8be55c6733fe44d60ad3081e9854f0bf5fcc'
BASE_COMMIT='9d43719ed02af44eb52ce2d71735de655b65fad7'
ORIG=('fixtures','heldout','excel')
EXTRA=ROOT/'external-evidence'/'competitor-audit-2026-12-23'/'inputs'/'independent'

def sha(b):return hashlib.sha256(b).hexdigest()

def invoke(args):
    start=time.perf_counter()
    p=subprocess.run([sys.executable,'-B','-m','leakbench',*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=120)
    try:r=json.loads(p.stdout)
    except (ValueError,TypeError):r={}
    return r,p.returncode,round((time.perf_counter()-start)*1000,3)

def run(baseline,report):
    from openpyxl import load_workbook
    archive=None
    if baseline.is_dir():
        commit=subprocess.check_output(['git','-C',str(baseline),'rev-parse','HEAD'],text=True).strip()
        if commit!=BASE_COMMIT or subprocess.check_output(['git','-C',str(baseline),'status','--porcelain'],text=True).strip():raise ValueError('baseline checkout not the clean pinned source')
        get=lambda n:(baseline/n).read_bytes()
    else:
        if sha(baseline.read_bytes())!=ARCHIVE_SHA:raise ValueError('archive SHA mismatch')
        archive=zipfile.ZipFile(baseline);get=archive.read
    rows=[]
    try:
        with tempfile.TemporaryDirectory(prefix='xlsx-competitor-check-') as d:
            work=pathlib.Path(d)
            for suite in (*ORIG,'independent'):
                bget=(lambda n:(EXTRA/n).read_bytes()) if suite=='independent' else (lambda n:get(suite+'/'+n))
                m=json.loads(bget('manifest.json'));v=bget('values.json'); folder=work/suite;folder.mkdir()
                values=folder/'values.json';values.write_bytes(v)
                for f in m['fixtures']:
                    if suite!='independent' and (not f['valid_xlsx'] or f['id'] in {'L21_embedded_binary_utf16','M10_unknown_binary'}):continue
                    raw=bget(f['file']);assert sha(raw)==f['sha256'],f['id']
                    p=folder/f['file'];p.write_bytes(raw);out=folder/('clean-'+p.name)
                    v0,code,t=invoke(['verify',p,'--values',values,'--json'])
                    r,ret,elapsed=invoke(['sanitize',p,'--out',out,'--values',values,'--known-only'])
                    row={'suite':suite,'id':f['id'],'expected_input':f['expected']['verdict'],
                         'source_sha256':sha(raw),'input_verdict':v0.get('verdict','ERROR'),
                         'known_verify_ms':t,'sanitize_ms':elapsed,'sanitize_exit':ret,
                         'sanitize_verdict':r.get('verdict','ERROR'),'output_created':out.is_file(),
                         'source_unchanged':p.read_bytes()==raw}
                    if out.is_file():
                        post,rc,_=invoke(['verify',out,'--values',values,'--strict','--json'])
                        row.update(output_sha256=sha(out.read_bytes()),strict_output_verdict=post.get('verdict','ERROR'),reader_ok=False,benign_controls_intact=None)
                        try:
                            w=load_workbook(out,data_only=False);row['reader_ok']=True
                            if suite=='independent':row['benign_controls_intact']=w.active['B2'].value=='neutral-value' and w.active['B3'].value=='=1+1'
                            w.close()
                        except Exception:pass
                    else:row['strict_output_verdict']='NO_OUTPUT'
                    rows.append(row)
            assert len(rows)==60,len(rows)
    finally:
        if archive:archive.close()
    summary={'cases':len(rows),'input_verdict_agreement':sum(r['input_verdict']==r['expected_input'] for r in rows),
             'positive_output_strict_counts':dict(collections.Counter(r['strict_output_verdict'] for r in rows if r['expected_input']=='LEAK')),
             'clean_control_strict_counts':dict(collections.Counter(r['strict_output_verdict'] for r in rows if r['expected_input']=='CLEAN')),
             'output_created':sum(r['output_created'] for r in rows),
             'readable_output_count':sum(r.get('reader_ok',False) for r in rows),
             'source_unchanged_count':sum(r['source_unchanged'] for r in rows),
             'independent_preservation_verified':sum(r.get('benign_controls_intact') is True for r in rows),
             'independent_outputs':sum(r['suite']=='independent' and r['output_created'] for r in rows)}
    report.write_text(json.dumps({'scope':'same 60 known-value fixture inputs; no-output is not clean; no automatic recognition score or native Excel-open claim','summary':summary,'rows':rows},indent=2)+'\n')
    print(json.dumps(summary,sort_keys=True))
    if summary['source_unchanged_count']!=60 or any(r['output_created'] and r['strict_output_verdict']!='CLEAN' for r in rows):return 1
    return 0

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('baseline',type=pathlib.Path);p.add_argument('--report',required=True,type=pathlib.Path);a=p.parse_args();raise SystemExit(run(a.baseline.resolve(),a.report))
