"""Use source-level public APIs pinned by commit, synthetic data only."""
import os, pathlib, sys, json, time, zipfile, re, hashlib, resource, io, ctypes, errno, socket, types, warnings
# Network namespace not available here. Deny new sockets/connect for process and
# descendants using libseccomp before any upstream code executes.
def disable_network():
    lib=ctypes.CDLL('libseccomp.so.2',use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int
    lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000); assert ctx
    for name in (b'socket',b'connect'):
        assert lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,lib.seccomp_syscall_resolve_name(name),0)==0
    assert lib.seccomp_load(ctx)==0;lib.seccomp_release(ctx)
    try: socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    except PermissionError: pass
    else: raise RuntimeError('network guard failed')
disable_network()
mode=sys.argv[1]
from openpyxl import load_workbook
from leakbench.verify import verify,load_values
if mode.startswith('xlsx-tools'):
 # Uninstalled source package: only __init__ reads installed dist metadata.
 mod=types.ModuleType('xlsx_tools_mcp');mod.__path__=['/mcp-src/xlsx_tools_mcp'];sys.modules['xlsx_tools_mcp']=mod
 from xlsx_tools_mcp.io.sharing import inspect_for_sharing,sanitize_copy,SANITIZABLE
else:
 # noirdoc.__init__ normally imports full unrelated SDK. Load only documented
 # XLSX component and mapper unchanged via namespace shells to avoid model
 # downloads. The detector protocol is intentionally injected with an exact
 # synthetic oracle, NOT upstream default PII recognition.
 for p in ('noirdoc','noirdoc.file_analysis'):
    mod=types.ModuleType(p);mod.__path__=['/noirdocsrc/'+p.replace('.','/')];sys.modules[p]=mod
 from noirdoc.file_analysis.xlsx_inference import pseudonymize_xlsx_smart
 from noirdoc.pseudonymization.mapper import PseudonymMapper
 from noirdoc.detection.base import DetectedEntity
 import asyncio
 class ExactSyntheticDetector:
    def __init__(self,known):self.known=known
    async def detect(self,text,language='de'):
        matches=[]
        for known in self.known:
            for m in re.finditer(re.escape(known), text, flags=re.IGNORECASE):
                matches.append(DetectedEntity(entity_type='EMAIL' if '@' in known else 'CUSTOM',text=m.group(),start=m.start(),end=m.end(),score=1.0,source='synthetic-test-oracle'))
        return matches
rows=[]
inputs=pathlib.Path('/inputs'); dest=pathlib.Path('/out')/mode;dest.mkdir(exist_ok=True)
for suite in ('fixtures','heldout','excel','independent'):
 d=inputs/suite; out=dest/suite;out.mkdir(exist_ok=True)
 v=load_values(d/'values.json'); known=[x['value'] for x in json.loads((d/'values.json').read_text())['values']]
 for f in json.loads((d/'manifest.json').read_text())['fixtures']:
    p=d/f['file']; q=out/p.name
    data=p.read_bytes(); assert hashlib.sha256(data).hexdigest()==f['sha256']
    raw_in=verify(str(p),v)
    row={'suite':suite,'id':f['id'],'expected':f['expected']['verdict'],'known_value_input_verdict':raw_in['verdict'],'source_sha256':f['sha256']}
    try:
        start=time.perf_counter()
        if mode.startswith('xlsx-tools'):
            report=inspect_for_sharing(str(p)); row['inspection_categories']=sorted({x['category'] for x in report['findings']})
            row['reports_raw_marker']=any(x.lower() in json.dumps(report,ensure_ascii=False).lower() for x in known)
            r=sanitize_copy(str(p),str(q),remove=list(SANITIZABLE) if mode.endswith('max') else None)
            row['remaining_categories']=sorted({x['category'] for x in r['remaining_findings']})
            row['reports_raw_marker']=row['reports_raw_marker'] or any(x.lower() in json.dumps(r,ensure_ascii=False).lower() for x in known)
        else:
            import contextlib
            detector=ExactSyntheticDetector(known)
            with contextlib.redirect_stdout(io.StringIO()) as o:
                r=asyncio.run(pseudonymize_xlsx_smart(data,detector,PseudonymMapper(),language='en'))
            q.write_bytes(r.new_bytes if r.new_bytes is not None else data)
            row['detected_entities']=r.entity_count
            row['reports_raw_marker']=any(x.lower() in (json.dumps(r.column_classifications,ensure_ascii=False)+o.getvalue()).lower() for x in known)
        row['tool_elapsed_ms']=round((time.perf_counter()-start)*1000,3)
        report=verify(str(q),v)
        row['residual_verdict']=report['verdict']
        row['residual_kinds']=sorted({x['kind'] for x in report['findings']})
        row['coverage_gaps']=len(report['coverage']['coverage_gaps'])
        row['output_sha256']=hashlib.sha256(q.read_bytes()).hexdigest()
        assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256']
        wb=load_workbook(q,read_only=False,data_only=False);row['readable_openpyxl']=True
        if suite=='independent':
            sheet=wb.active
            row['benign_control_preserved']=sheet['B2'].value=='neutral-value' and sheet['B3'].value=='=1+1'
            if f['id']=='I10_formula_literal':
                row['original_formula_preserved']=sheet['A2'].data_type=='f'
        wb.close()
    except Exception as ex:
        row['error_type']=type(ex).__name__
        row['output_exists']=q.exists()
    rows.append(row)
result={'tool':mode,'isolation':'read-only selected input/source/runtime mounts; only output/temp writable; empty env; libseccomp denied socket/connect before import; network namespace unavailable','scope':'source-level API; all repository fixtures that prior native Excel workflow accepted plus 12 independent synthetic workbooks; no unsafe fixtures. Mask-engine uses exact synthetic detector injection to measure serialization/rewriter coverage, not default recognition model. xlsx-tools-mcp is structural sanitizer not PII detector, so residuals reflect scope not necessarily defects. Timing includes inspection+sanitization for xlsx-tools; only pseudonymization for noirdoc, not directly comparable.','peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'rows':rows}
(dest/'results.json').write_text(json.dumps(result,indent=2)+'\n')
print(mode,len(rows),'rows',sum('error_type' in x for x in rows),'errors')

