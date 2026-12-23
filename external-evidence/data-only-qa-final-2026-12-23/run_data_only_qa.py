#!/usr/bin/env python3
"""Independent lossy data-only QA, separate from full-fidelity acceptance."""
from pathlib import Path
import argparse, collections, hashlib, io, json, os, re, subprocess, sys, tempfile, time, warnings, zipfile, posixpath
from decimal import Decimal
from xml.etree import ElementTree as ET
from openpyxl import load_workbook, Workbook
from openpyxl.utils.cell import get_column_letter
try:import psutil
except ImportError:psutil=None

ROOT=Path(__file__).resolve().parent
QA=Path(os.environ.get('QA_ORACLE_DIR',str(ROOT.parent/'qa'))).resolve()
sys.path.insert(0,str(QA))
from run import all_residue,matches,safe_zip_members,ground_truth,sha,parse_xml
S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
Q=lambda n:f'{{{S}}}{n}'

def command(cmd,cwd,targets,timeout=40):
    start=time.perf_counter();peak=0
    with tempfile.TemporaryDirectory() as td:
        o=Path(td)/'stdout';e=Path(td)/'stderr'
        env={**os.environ,'PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1'}
        for k in list(env):
            if any(x in k.upper() for x in ('API_KEY','TOKEN','SECRET','PASSWORD','PROXY','AWS_','AZURE_','ANTHROPIC_','OPENAI_')):env.pop(k)
        with o.open('wb') as so,e.open('wb') as se:
            pr=subprocess.Popen(cmd,cwd=cwd,stdout=so,stderr=se,env=env)
            while pr.poll() is None:
                if psutil:
                    try:
                        p=psutil.Process(pr.pid);peak=max(peak,sum(x.memory_info().rss for x in [p]+p.children(recursive=True)))
                    except (psutil.NoSuchProcess,psutil.AccessDenied):pass
                if time.perf_counter()-start>timeout:pr.kill();pr.wait();break
                time.sleep(.01)
        rc=pr.wait();raw=o.read_bytes();err=e.read_bytes()
    text=(raw+b'\n'+err).decode('utf8','replace')
    try:r=json.loads(raw)
    except Exception:r={}
    fields={k:r[k] for k in ('verdict','output_created','lossy','empty_export','exit_code','known_verification','automatic_verification','ordinary_value_roundtrip','reason') if k in r and isinstance(r[k],(str,bool,int))}
    # Counters only; no source-controlled names.
    fields['counts']={k:v for k,v in r.get('counts',{}).items() if re.fullmatch(r'[a-z][a-z_]+',k) and type(v) in (int,bool)}
    return {'process_exit':rc,'time_ms':round((time.perf_counter()-start)*1000,2),'rss_peak_mib':round(peak/2**20,2) if peak else None,'report_secret_echo':any(matches(t,text) for t in targets),**fields}

def minimal(out):
    """Independent exact allowlist and XML shape check (NOT candidate validator)."""
    parts=safe_zip_members(out)
    if parts is None:return False,0,0,{}
    try:
        with zipfile.ZipFile(out) as z:
            if z.comment or any(i.comment or i.extra for i in z.infolist()):return False,0,0,{}
        wb=ET.fromstring(parts['xl/workbook.xml'])
        if wb.tag!=Q('workbook') or set(x.tag for x in wb)!={Q('sheets')}:return False,0,0,{}
        sheets=wb.find(Q('sheets'));N=len(sheets)
        expected={'[Content_Types].xml','_rels/.rels','xl/workbook.xml','xl/_rels/workbook.xml.rels'}|{f'xl/worksheets/sheet{i}.xml' for i in range(1,N+1)}
        if not N or expected!=set(parts):return False,N,0,{}
        # OPC relationships may only link fresh workbook/sheets; no external mode.
        for n in ('_rels/.rels','xl/_rels/workbook.xml.rels'):
            root=ET.fromstring(parts[n])
            for el in root:
                if el.get('TargetMode') is not None:return False,N,0,{}
                target=el.get('Target','').lstrip('/')
                target=posixpath.normpath(posixpath.join('xl' if n.startswith('xl/') and not target.startswith('xl/') else '',target))
                if target not in expected:return False,N,0,{}
        values={}
        for i,s in enumerate(sheets,1):
            if s.tag!=Q('sheet') or s.attrib!={'name':f'View{i}','sheetId':str(i),f'{{{R}}}id':f'rId{i}'}:return False,N,0,{}
            ws=ET.fromstring(parts[f'xl/worksheets/sheet{i}.xml'])
            if ws.tag!=Q('worksheet') or ws.attrib or len(ws)!=1 or ws[0].tag!=Q('sheetData'):return False,N,0,{}
            for row in ws[0]:
                if row.tag!=Q('row') or set(row.attrib)!={'r'}:return False,N,0,{}
                for c in row:
                    if c.tag!=Q('c') or set(c.attrib)-{'r','t'} or not re.fullmatch(r'[A-Z]{1,3}[1-9][0-9]{0,6}',c.get('r','')):return False,N,0,{}
                    typ=c.get('t','n')
                    if typ=='inlineStr':
                        if len(c)!=1 or c[0].tag!=Q('is') or len(c[0])!=1 or c[0][0].tag!=Q('t'):return False,N,0,{}
                        val=c[0][0].text or '';kind='text'
                    elif typ in ('n','b'):
                        if len(c)!=1 or c[0].tag!=Q('v'):return False,N,0,{}
                        val=c[0].text;kind='bool' if typ=='b' else 'number'
                        if kind=='number' and not Decimal(val).is_finite():return False,N,0,{}
                        if kind=='bool' and val not in ('0','1'):return False,N,0,{}
                    else:return False,N,0,{}
                    if (i,c.get('r')) in values:return False,N,0,{}
                    values[(i,c.get('r'))]=(kind,val)
        return True,N,len(values),values
    except Exception:return False,0,0,{}

def source_subset(inp,out,c,values,N):
    """Openpyxl independent subset + visibility check. Does not require fidelity."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            wi=load_workbook(inp,data_only=False);wo=load_workbook(out,data_only=False)
        vis=[s for s in wi.worksheets if s.sheet_state=='visible']
        if len(vis)!=N:
            # A workbook can contain no visible grid (e.g. chart-only). Fresh empty view is okay.
            if len(vis)==0 and N==1 and not values:pass
            else:return False,True,False
        # Explicit style/visibility must be read from source XML, not openpyxl's
        # synthesized default style IDs (native Excel can report default style as nonzero).
        # Keep openpyxl as independent cell content/type and output reader.
        with zipfile.ZipFile(inp) as z:
            wb=ET.fromstring(z.read('xl/workbook.xml')); rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
            sheetmap={x.get('Id'):x.get('Target') for x in rels if (x.get('Type') or '').endswith('/worksheet')}
            raw=[]
            for sh in wb.find(Q('sheets')):
                rid=sh.get(f'{{{R}}}id')
                if sh.get('state','visible')!='visible' or rid not in sheetmap:continue
                n=sheetmap[rid];n=n.lstrip('/') if n.startswith('/') else posixpath.normpath(posixpath.join('xl',n))
                sr=ET.fromstring(z.read(n));raw.append(sr)
        row_indexes=[{rr.get('r'):rr for rr in rt.iter(Q('row'))} for rt in raw]
        col_indexes=[list(rt.iter(Q('col'))) for rt in raw]
        valid=True
        def nonzero(x):return x not in (None,'','0')
        def hidden(x):return x in ('1','true')
        for (i,ref),(kind,val) in values.items():
            s=vis[i-1];cell=s[ref];rt=raw[i-1]
            xr=row_indexes[i-1].get(str(cell.row))
            xc=next((cc for cc in xr if cc.tag==Q('c') and cc.get('r')==ref),None) if xr is not None else None
            if xr is None or xc is None:valid=False;break
            columns=[d for d in col_indexes[i-1] if int(d.get('min','0'))<=cell.column<=int(d.get('max','0'))]
            colhidden=any(hidden(d.get('hidden')) or d.get('width')=='0' for d in columns)
            colstyled=any(nonzero(d.get('style')) for d in columns)
            if cell.data_type in ('f','e','d') or hidden(xr.get('hidden')) or xr.get('ht')=='0' or colhidden or nonzero(xc.get('s')) or nonzero(xr.get('s')) or colstyled:
                valid=False;break
            if kind=='text':ok=isinstance(cell.value,str) and cell.value==val
            elif kind=='bool':ok=type(cell.value)is bool and cell.value==(val=='1')
            else:
                ok=type(cell.value)in(int,float) and Decimal(str(cell.value))==Decimal(val)
            if not ok:valid=False;break
        # Independent open of output must agree with XML and contain no formulas.
        for (i,ref),(kind,val) in values.items():
            cell=wo.worksheets[i-1][ref]
            if cell.data_type=='f':valid=False
            if kind=='text' and cell.value!=val:valid=False
            if kind=='bool' and cell.value!=(val=='1'):valid=False
            if kind=='number' and Decimal(str(cell.value))!=Decimal(val):valid=False
        controls=None
        # Standard fixture controls independent from rewrite and intentional style/formula exclusion.
        if c['id'].startswith(('Q','P')) and c['validity']=='reader-valid' and c['id'] not in ('Q17','Q18','Q19'):
            controls=values.get((1,'A1'))==('text','QA-FIXTURE-CONTROL') and values.get((1,'C2'))==('text','QA-KEEP-CONTROL') and values.get((1,'B3'))==('number','13') and (1,'A2') not in values and (1,'B2') not in values
        wi.close();wo.close();return valid,True,controls
    except Exception:
        # Reader-valid input should always open; package probes may be reader-incomplete.
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore');w=load_workbook(out,data_only=False);w.close()
            reader=True
        except Exception:reader=False
        return None,reader,None

def assess(inp,out,c,mode,result):
    if not out.exists():
        return {'classification':'safe_refusal' if result.get('process_exit')!=0 else 'false_success_missing'}
    valid,N,cells,vals=minimal(out);allr=all_residue(out,c['targets'])
    subset,reader,controls=source_subset(inp,out,c,vals,N) if valid else (False,False,False)
    auto_rem=None if allr is None else sum(c['targets'][j].get('auto_expected',True) for j in allr)
    bad=(not valid or not reader or subset is False or controls is False or result.get('process_exit')!=0 or not result.get('output_created') or result.get('empty_export')!= (cells==0) or result.get('counts',{}).get('retained_visible_cells')!=cells or result.get('counts',{}).get('original_parts_copied')!=0)
    if bad:classification='unsafe_output'
    elif allr is None:classification='unverified_residue'
    elif len(allr) and (mode=='known-auto' or auto_rem):classification='residual_leak'
    elif len(allr):classification='manual_unknown_retained'
    elif cells==0:classification='verified_empty'
    else:classification='verified_nonempty'
    return {'classification':classification,'minimal_package':valid,'reader_reopen':reader,'source_value_subset':subset,'standard_controls':controls,'sheets':N,'retained_cells':cells,
            'target_residual_count':None if allr is None else len(allr),'auto_expected_residual_count':auto_rem}
def run_suite(candidate,manifest_path,resultroot,name):
    m=json.loads(manifest_path.read_text());rows=[];truth_count=0
    for c in m['cases']:
        inp=(manifest_path.parent/'fixtures'/c['file']).resolve()
        truth=ground_truth(c,inp);truth_count+=truth
        if not truth:rows.append({'case':c['id'],'error':'fixture truth failed'});continue
        original=sha(inp)
        for mode in ('auto','known-auto'):
            folder=resultroot/f'{c["id"]}-{mode}';folder.mkdir()
            vals=folder/'values.json';markers=list(dict.fromkeys(t['marker'] for t in c['targets'])) or ['SYNTHETIC_ABSENT_CONTROL_ONLY']
            vals.write_text(json.dumps({'values':[{'id':f'M{i:03d}','value':v} for i,v in enumerate(markers)]}))
            out=folder/'data-view.xlsx'
            cmd=[sys.executable,'-m','leakbench.data_only',str(inp),str(out)]
            if mode=='known-auto':cmd+=['--values',str(vals)]
            r=command(cmd,candidate,c['targets'])
            row={'case':c['id'],'mode':mode,'validity':c['validity'],'target_count':len(c['targets']),'source_unchanged':sha(inp)==original,**r,**assess(inp,out,c,mode,r)}
            rows.append(row)
            with (resultroot/'cases.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
            print(name,c['id'],mode,row['classification'],row.get('reason',''),flush=True)
    summary={'fixture_ground_truth':truth_count,'fixture_count':len(m['cases']),'modes':{}}
    for mode in ('auto','known-auto'):
        rr=[x for x in rows if x.get('mode')==mode];ct=collections.Counter(x['classification'] for x in rr)
        summary['modes'][mode]={'count':len(rr),'classifications':dict(ct),'all_target_zero_verified_nonempty':ct['verified_nonempty'],'all_target_zero_verified_empty':ct['verified_empty'],
            'manual_unknown_retained':ct['manual_unknown_retained'],'safe_refusals':ct['safe_refusal'],'unsafe_output':ct['unsafe_output']+ct['residual_leak']+ct['unverified_residue']+ct['false_success_missing'],
            'report_echoes':sum(x['report_secret_echo'] for x in rr),'input_mutations':sum(not x['source_unchanged'] for x in rr),
            'standard_controls_failed':sum(x.get('standard_controls') is False for x in rr),'source_subset_failed':sum(x.get('source_value_subset') is False for x in rr)}
    report={'suite':name,'manifest_sha256':sha(manifest_path),'candidate_source':{f.name:sha(f) for f in sorted((candidate/'leakbench').glob('*.py'))},'summary':summary,'cases':rows}
    (resultroot/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(summary,indent=2),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--name',default='independent-data-only');a=p.parse_args()
    out=a.out.resolve();out.mkdir(exist_ok=False,parents=True)
    run_suite(a.candidate.resolve(),a.manifest.resolve(),out,a.name)
if __name__=='__main__':main()
