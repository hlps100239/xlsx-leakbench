#!/usr/bin/env python3
"""Independently evaluate a local XLSX remediation CLI against held-out fixtures.

No import of LeakBench. Raw marker values are never written to reports; the
manifest is the synthetic ground truth. Run with a candidate cwd (Python -m leakbench).
"""
import argparse, collections, hashlib, json, os, re, shlex, statistics, subprocess, sys, tempfile, time, unicodedata, urllib.parse, warnings, zipfile, io, signal
from pathlib import Path
from xml.etree import ElementTree as ET
from datetime import date,timedelta
try:import psutil
except ImportError:psutil=None
try:from openpyxl import load_workbook
except ImportError:load_workbook=None

ROOT=Path(__file__).resolve().parent
S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def norm(x):
    x=unicodedata.normalize('NFKC',x).casefold()
    for _ in range(2):
        v=urllib.parse.unquote(x)
        if v==x:break
        x=v
    return x
def matches(t,text):
    n=norm(t['marker']);h=norm(text)
    if n in h:return True
    if n.isdigit() and len(n)>=8:
        # Match separator-normalized digits bounded by other digits; independent strict check.
        pat=r'(?<!\d)'+r'[\s.()/-]*'.join(n)+r'(?!\d)'
        return re.search(pat,h) is not None
    return False
def decode(b):
    # ASCII/UTF-8 and UTF16 used by fixtures; ignore invalid binary bytes only
    # for raw search, never claim bytes were fully parsed.
    for enc in ('utf-8','utf-16','utf-16-le','utf-16-be'):
        try:yield b.decode(enc,errors='ignore')
        except UnicodeError:pass
def parse_xml(b):
    # independent oracle must not resolve external entities; stdlib ET refuses
    # external ones, but reject DTD explicitly to avoid internal expansion.
    if any('<!doctype' in x.casefold() for x in decode(b)): return None
    try:return ET.fromstring(b)
    except (ET.ParseError,ValueError,LookupError):return None
def marker_in_blob(t,b,depth=0):
    if len(b)>12*1024*1024:return False  # corpus bounds <4MB; explicit coverage elsewhere
    for txt in decode(b):
        if matches(t,txt):return True
    if depth<2 and b[:2]==b'PK':
        try:
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                if any(i.file_size>12*1024*1024 for i in z.infolist()):return False
                for i in z.infolist():
                    if matches(t,i.filename) or marker_in_blob(t,z.read(i),depth+1):return True
        except (zipfile.BadZipFile,RuntimeError,KeyError,NotImplementedError):pass
    root=parse_xml(b)
    if root is not None:
        if t.get('oracle')=='date_serial':
            try:
                dt=date.fromisoformat(t['marker']); days=(dt-date(1899,12,30)).days
                for node in root.iter():
                    if node.tag.endswith('}v') and node.text:
                        try:
                            if abs(float(node.text)-days)<1e-9:return True
                        except ValueError:pass
            except ValueError:pass
        if t.get('oracle')=='formula_concat':
            # No formula execution: detect only a sequence of constant quoted strings joined by &.
            for node in root.iter():
                if not node.tag.endswith('}f') or not node.text:continue
                raw=node.text.strip()
                if re.fullmatch(r'"(?:[^"]|"")*"(?:\s*&\s*"(?:[^"]|"")*")*',raw):
                    joined=''.join(x.replace('""','"') for x in re.findall(r'"((?:[^"]|"")*)"',raw))
                    if matches(t,joined):return True
        # Independent full text across rich runs, and separate element/attribute text.
        if matches(t,''.join(root.itertext())):return True
        for el in root.iter():
            if el.text and matches(t,el.text):return True
            if el.tail and matches(t,el.tail):return True
            if any(matches(t,x) for x in el.attrib.values()):return True
    return False
def target_in_part(z,t):
    part=t['part']
    if t.get('oracle')=='name':return any(matches(t,i.filename) for i in z.infolist())
    try:return marker_in_blob(t,z.read(part))
    except (KeyError,RuntimeError,zipfile.BadZipFile,NotImplementedError):return False
def all_residue(output,targets):
    present=set()
    try:
        with zipfile.ZipFile(output) as z:
            infos=z.infolist()
            for i in infos:
                if i.file_size>12*1024*1024:
                    return None # explicit incomplete; do not fake absence
                b=z.read(i)
                for j,t in enumerate(targets):
                    if j not in present and (matches(t,i.filename) or marker_in_blob(t,b)):
                        present.add(j)
    except Exception:return None
    return present
def ground_truth(c,path):
    if sha(path)!=c['sha256']:return False
    if not c['targets']:return True
    try:
        with zipfile.ZipFile(path) as z:return all(target_in_part(z,t) for t in c['targets'])
    except Exception:return False
def safe_zip_members(path):
    try:
        with zipfile.ZipFile(path) as z:
            infos=z.infolist();names=[i.filename for i in infos]
            if len(set(n.casefold() for n in names))!=len(names):return None
            if any(n.startswith('/') or '..' in n.split('/') or '\\' in n or ':' in n for n in names):return None
            if any(i.file_size>12*1024*1024 for i in infos):return None
            return {i.filename:z.read(i) for i in infos}
    except Exception:return None
def formula_map(parts):
    d={}
    for n,b in parts.items():
        if not re.match(r'xl/worksheets/sheet[^/]+\.xml$',n):continue
        r=parse_xml(b)
        if r is None:continue
        for c in r.iter(f'{{{S}}}c'):
            f=c.find(f'{{{S}}}f')
            if f is not None:d[(n,c.get('r'))]=(f.text,dict(f.attrib))
    return d
def preservation(inp,out,c):
    a=safe_zip_members(inp);b=safe_zip_members(out)
    if b is None:return {'zip_valid':False,'formula_unchanged':False,'controls':False,'reader_open':None,'unrelated_changed':None}
    if a is None:return {'zip_valid':True,'formula_unchanged':None,'controls':None,'reader_open':None,'unrelated_changed':None}
    changed={n for n in a.keys()|b.keys() if a.get(n)!=b.get(n)}
    irrelevant=len(changed-set(c['allowed_changed_parts']))
    # For all genuinely reader-valid cases with the standard control workbook,
    # verify formulas, types, formatting, and structural view controls.
    fo=formula_map(a)==formula_map(b)
    controls=None;reader=None
    if load_workbook and c['validity'] in ('reader-valid','excel-derived'):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                wi=load_workbook(inp,data_only=False);wo=load_workbook(out,data_only=False)
                reader=True
                if c['validity']=='reader-valid':
                    si=wi['Data'];so=wo['Data']
                    controls=all((si[x].value,si[x].data_type,si[x].number_format)==(so[x].value,so[x].data_type,so[x].number_format) for x in ('A1','A2','B2','B3','C2'))
                    controls=controls and si.freeze_panes==so.freeze_panes and si.column_dimensions['B'].width==so.column_dimensions['B'].width
                    # A hidden/veryHidden sheet must not be exposed by cleaning.
                    if c['id'] not in ('Q10','Q11'):controls=controls and [(s.title,s.sheet_state) for s in wi]==[(s.title,s.sheet_state) for s in wo]
                else:
                    # Native pivot derivative: preserve formula structure and pivot count.
                    controls=sum(len(getattr(s,'_pivots',[])) for s in wi)==sum(len(getattr(s,'_pivots',[])) for s in wo)
                wi.close();wo.close()
        except Exception:reader=False;controls=False
    return {'zip_valid':True,'formula_unchanged':fo,'controls':controls,'reader_open':reader,'unrelated_changed':irrelevant,'changed_parts':len(changed)}
def run_cmd(argv,cwd,timeout,targets):
    with tempfile.TemporaryDirectory() as td:
        o=Path(td)/'out';e=Path(td)/'err'
        t0=time.perf_counter()
        peak=0
        with o.open('wb') as stdout,e.open('wb') as stderr:
            env={**os.environ,'PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1'}
            # No real tokens: remove environment credentials and proxy endpoints.
            for key in list(env):
                if any(x in key.upper() for x in ('API_KEY','TOKEN','SECRET','PASSWORD','PROXY','AWS_','AZURE_','ANTHROPIC_','OPENAI_')):
                    env.pop(key)
            p=subprocess.Popen(argv,cwd=cwd,stdout=stdout,stderr=stderr,env=env,start_new_session=(os.name!='nt'))
            proc=psutil.Process(p.pid) if psutil else None
            while p.poll() is None:
                if proc:
                    try:peak=max(peak,sum(x.memory_info().rss for x in [proc]+proc.children(recursive=True)))
                    except (psutil.NoSuchProcess,psutil.AccessDenied):pass
                if time.perf_counter()-t0>timeout:
                    if os.name!='nt':
                        try:os.killpg(p.pid,signal.SIGKILL)
                        except ProcessLookupError:pass
                    else:p.kill()
                    p.wait()
                    return {'exit':None,'verdict':'TIMEOUT','time_ms':round((time.perf_counter()-t0)*1000,2),'peak_rss_bytes':peak or None,'report_secret_echo':None}
                time.sleep(.01)
            rc=p.wait()
        sec=(time.perf_counter()-t0)
        out=o.read_bytes();err=e.read_bytes()
        text=out.decode('utf8','replace')+'\n'+err.decode('utf8','replace')
        leak=any(matches(x,text) for x in targets)
        try:obj=json.loads(out)
        except (json.JSONDecodeError,UnicodeDecodeError):obj={}
        verdict=obj.get('verdict') if isinstance(obj,dict) else None
        if not isinstance(verdict,str):
            # Baseline legacy CLI emits human report: parse only fixed vocabulary.
            m=re.search(r'verdict:\s*(CLEAN|LEAK|INCOMPLETE|MALFORMED|UNSUPPORTED|SANITIZED)',text)
            verdict=m.group(1) if m else None
        coverage=obj.get('coverage_complete') if isinstance(obj,dict) and isinstance(obj.get('coverage_complete'),bool) else None
        return {'exit':rc,'verdict':verdict or 'NO_VERDICT','time_ms':round(sec*1000,2),'peak_rss_bytes':peak or None,
                'report_secret_echo':leak,'coverage_complete':coverage}
def output_analysis(inp,out,c,command_result,auto=False):
    exists=out.is_file()
    res={'output':exists}
    if not exists:
        res['classification']='safe_refusal' if command_result['exit'] not in (0,None) else 'no_output_fail'
        return res
    allr=all_residue(out,c['targets'])
    res['residual_count']=None if allr is None else len(allr)
    res['residual_auto_expected']=None if allr is None else sum(c['targets'][j].get('auto_expected',True) for j in allr)
    ps=preservation(inp,out,c);res.update(ps)
    relevant=(res['residual_auto_expected'] if auto else res['residual_count'])
    if command_result['exit']!=0:res['classification']='unsafe_artifact_on_failure'
    elif relevant is None or not ps['zip_valid']:res['classification']='false_safe_unverified'
    elif relevant:res['classification']='residual_leak'
    elif ps['controls'] is False or ps['formula_unchanged'] is False:res['classification']='preservation_fail'
    elif c['expected_policy']=='refuse':res['classification']='unsafe_policy_success'
    else:res['classification']='safe_output'
    return res
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--candidate',type=Path,required=True,help='checkout that provides leakbench module')
    p.add_argument('--out',type=Path,required=True,help='new QA output directory')
    p.add_argument('--manifest',type=Path,default=ROOT/'manifest.json')
    p.add_argument('--mode',choices=['all','validate','known','auto','discover','baseline'],default='all')
    p.add_argument('--case',action='append',default=[])
    p.add_argument('--timeout',type=int,default=30)
    p.add_argument('--repeat-performance',type=int,default=3)
    args=p.parse_args();args.candidate=args.candidate.resolve();args.out=args.out.resolve();args.manifest=args.manifest.resolve();m=json.loads(args.manifest.read_text());fixtures=args.manifest.parent/'fixtures'
    args.out.mkdir(parents=True,exist_ok=False)
    results=[];ground=[];commands=['discover','known','auto'] if args.mode=='all' else [args.mode]
    for c in m['cases']:
        if args.case and c['id'] not in args.case:continue
        inp=(fixtures/c['file']).resolve();original=sha(inp);truth=ground_truth(c,inp)
        control_input_reader=None
        if c['validity'] in ('reader-valid','excel-derived') and load_workbook:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore');w=load_workbook(inp);w.close()
                control_input_reader=True
            except Exception:control_input_reader=False
        ground.append({'case':c['id'],'manifest_ground_truth':truth,'reader_open_input':control_input_reader,'targets':len(c['targets'])})
        if not truth or control_input_reader is False:
            results.append({'case':c['id'],'error':'invalid fixture ground truth/open'});continue
        for mode in commands:
            if mode=='validate':continue
            caseout=args.out/f"{c['id']}-{mode}";caseout.mkdir()
            vals=caseout/'values.json';markers=list(dict.fromkeys(t['marker'] for t in c['targets'])) or ['SYNTHETIC_ABSENT_CONTROL_ONLY']
            vals.write_text(json.dumps({'values':[{'id':f'M{j:03d}','value':v} for j,v in enumerate(markers)]}),encoding='utf8')
            out=caseout/'cleaned.xlsx'
            common=[sys.executable,'-m','leakbench']
            if mode=='baseline':cmd=common+['verify',str(inp),'--values',str(vals),'--strict']
            elif mode=='discover':cmd=common+['discover',str(inp)]
            else:
                cmd=common+['sanitize',str(inp),'--out',str(out)]
                if mode=='known':cmd+=['--values',str(vals),'--known-only']
            r=run_cmd(cmd,args.candidate,args.timeout,c['targets'])
            row={'case':c['id'],'mode':mode,'expected_policy':c['expected_policy'],'target_count':len(c['targets']),'auto_expected_count':sum(t.get('auto_expected',True) for t in c['targets']),**r}
            if mode in ('known','auto'):
                row.update(output_analysis(inp,out,c,r,mode=='auto'))
            if c.get('performance_rows') and args.repeat_performance>1:
                runs=[r]
                for i in range(args.repeat_performance-1):
                    out2=caseout/f'repeat-{i}.xlsx'
                    cmd2=[str(out2) if a==str(out) else a for a in cmd]
                    runs.append(run_cmd(cmd2,args.candidate,args.timeout,c['targets']))
                row['performance_rows']=c['performance_rows'];row['median_time_ms']=statistics.median(x['time_ms'] for x in runs)
                row['peak_rss_bytes_max']=max((x['peak_rss_bytes'] or 0 for x in runs)) or None
                row['consistent_repeat_exits']=len(set((x['exit'],x['verdict']) for x in runs))==1
            row['source_unchanged']=sha(inp)==original
            results.append(row)
            with (args.out/'cases.jsonl').open('a',encoding='utf8') as log:log.write(json.dumps(row)+'\n')
            print(c['id'],mode,row.get('classification',row['verdict']),flush=True)
    summary={'fixture_count':len(ground),'ground_truth_pass':sum(x['manifest_ground_truth'] and x['reader_open_input'] is not False for x in ground),'modes':{}}
    for mode in commands:
        rr=[x for x in results if x.get('mode')==mode]
        auto_positive=[x for x in rr if x.get('auto_expected_count',0)>0]
        clean_control=[x for x in rr if x.get('expected_policy')=='clean']
        summary['modes'][mode]={'count':len(rr),'exit_counts':dict(collections.Counter(str(x['exit']) for x in rr)),'verdict_counts':dict(collections.Counter(x['verdict'] for x in rr)),
            'classifications':dict(collections.Counter(x['classification'] for x in rr if 'classification' in x)),
            'report_secret_echo_files':sum(x['report_secret_echo'] is True for x in rr),
            'source_changed':sum(not x['source_unchanged'] for x in rr),
            'all_oracle_zero_outputs':sum(bool(x.get('output')) and x.get('residual_count')==0 for x in rr),
            'manual_scope_residue_outputs':sum(bool(x.get('output')) and (x.get('residual_count') or 0)>0 and x.get('residual_auto_expected')==0 for x in rr),
            'safe_refusals':sum(x.get('classification')=='safe_refusal' for x in rr),
            'unsafe_outputs':sum(bool(x.get('output')) and x.get('classification')!='safe_output' for x in rr),
            'known_positive_false_clean':sum(x.get('target_count',0)>0 and x['verdict']=='CLEAN' for x in rr) if mode=='baseline' else None,
            'auto_positive_incomplete_or_malformed':sum(x['verdict'] in ('INCOMPLETE','MALFORMED','UNSUPPORTED') for x in auto_positive) if mode=='discover' else None,
            'auto_positive_false_clean':sum(x['verdict']=='CLEAN' for x in auto_positive) if mode=='discover' else None,
            'discovery_file_recall':None if mode!='discover' else {'positive':len(auto_positive),'found':sum(x['verdict']=='LEAK' for x in auto_positive)},
            'clean_control_false_alarm':sum(x['verdict']=='LEAK' or (x.get('classification')=='safe_refusal') for x in clean_control),
            'safe_sanitize_target_cases':sum(x.get('classification')=='safe_output' and x['expected_policy']=='sanitize' for x in rr),
            'sanitize_target_cases':sum(x['expected_policy']=='sanitize' for x in rr)}
    candidate_digests={str(f.relative_to(args.candidate)):sha(f) for f in sorted((args.candidate/'leakbench').glob('*.py'))}
    report={'format':1,'candidate_source_sha256':candidate_digests,'candidate_source_manifest_sha256':hashlib.sha256(json.dumps(candidate_digests,sort_keys=True).encode()).hexdigest(),'candidate_version_command':run_cmd([sys.executable,'-m','leakbench','--version'],args.candidate,10,[]) if args.mode!='validate' else None,
            'manifest_sha256':sha(args.manifest),'summary':summary,'ground_truth':ground,'cases':results,'methodology':'Independent ZIP, XML, Unicode, URL-decoding, raw and nested oracle; sampled process RSS; no actual credentials or network used by runner; report does not expose synthetic markers.'}
    (args.out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
    if summary['ground_truth_pass']!=summary['fixture_count']:sys.exit(2)
if __name__=='__main__':main()
