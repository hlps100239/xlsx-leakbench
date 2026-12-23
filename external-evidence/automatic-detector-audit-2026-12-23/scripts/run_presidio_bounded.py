"""Run real Presidio English small-model engine on frozen independent synthetic XLSX holdout.
Uses the same pii-guard XLSX extraction adapter solely for comparative text detection; not official Presidio XLSX handling. Threshold fixed to 0.5 before observing results.
Also measures detector component on independent generic OOXML lexical text units.
No raw markers, input text, paths or spans are emitted.
"""
import pathlib, sys, hashlib, json, zipfile, unicodedata, time, ctypes, errno, socket, collections, resource, warnings, os, logging, statistics
from urllib.parse import unquote
from pathlib import Path
def disable_network():
    lib=ctypes.CDLL('libseccomp.so.2',use_errno=True)
    lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
    lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
    lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int;lib.seccomp_release.argtypes=[ctypes.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000);assert ctx
    for name in (b'socket',b'connect'):
        assert lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,lib.seccomp_syscall_resolve_name(name),0)==0
    assert lib.seccomp_load(ctx)==0;lib.seccomp_release(ctx)
    try:socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    except PermissionError: pass
    else:raise RuntimeError('network guard failed')
disable_network()
# All dependencies are pinned and hash-verified. Never allow lazy model downloading.
logging.disable(logging.CRITICAL)
warnings.filterwarnings('ignore')
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import SpacyNlpEngine
from pii_guard.file_handlers import _parse_excel_bytes
from lxml import etree
manifest=Path('/qa/manifest.json')
assert hashlib.sha256(manifest.read_bytes()).hexdigest()=='d3407c8427b6462066956feb124557dabf82a28b0aa6597c149425357c7edcd3'
cases=json.loads(manifest.read_text())['cases']
t=time.perf_counter()
class PresidioDetector:
    def __init__(self):
        self.analyzer=AnalyzerEngine(nlp_engine=SpacyNlpEngine(models=[{'lang_code':'en','model_name':'en_core_web_sm'}]),supported_languages=['en'])
    def detect(self,text):
        return self.analyzer.analyze(text=text,language='en',score_threshold=0.5)
engine=PresidioDetector(); cold_ms=round((time.perf_counter()-t)*1000,3)
def normalize(s):return unicodedata.normalize('NFKC',s).casefold()
def hit(marker,unit,spans):
    key=normalize(marker)
    present=key in normalize(unit)
    matched=[r.entity_type for r in spans if 0<=r.start<r.end<=len(unit) and key in normalize(unit[r.start:r.end])]
    return present,sorted(set(matched))
def parse_ooxml_lexical(path):
    """Independent lexical text extraction, not claimed as upstream parser behavior.
    Never inspect opaque/binary or nested packages; flags are reflected as not extracted.
    Preserve per-unit boundaries; rich text joins XML t-runs inside is/si only.
    URL-decode relationship target values as explicit adapter preprocessing. 
    """
    with zipfile.ZipFile(path) as z:
        for zi in z.infolist():
            if not zi.filename.endswith(('.xml','.rels','.vml','.svg')):continue
            if zi.file_size>5_000_000 or zi.file_size/max(1,zi.compress_size)>200:continue
            b=z.read(zi)
            if b'<!DOCTYPE' in b.upper() or b'<!ENTITY' in b.upper():continue
            try:q=etree.fromstring(b,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False,huge_tree=False))
            except etree.XMLSyntaxError:continue
            for el in q.iter():
                tag=el.tag.rsplit('}',1)[-1] if isinstance(el.tag,str) else ''
                if el.text and el.text.strip():yield el.text
                if tag in ('is','si'):
                    joined=''.join(e.text or '' for e in el.iter() if isinstance(e.tag,str) and e.tag.rsplit('}',1)[-1]=='t')
                    if joined:yield joined
                for k,v in el.attrib.items():
                    # Exclude obvious structural attributes only from this diagnostic adapter.
                    attr=k.rsplit('}',1)[-1]
                    if attr in ('r','s','t','count','uniqueCount','sheetId','id','numFmtId','xfId') and (v.isdigit() or attr in ('r','id','t')):continue
                    if v and v.strip():
                        yield v
                        if '%' in v and attr in ('Target','target','href'):
                            decoded=unquote(v)
                            if decoded!=v:yield decoded
rows=[]; targets=[]; errors=[]
for case in cases:
    cid=case['id']; state=case['validity']
    if cid=='P03':
        rows.append({'id':cid,'validity':state,'skipped':'separate bounded run excluding largest case; full run evaluated independently'}); continue
    if state not in ('reader-valid','excel-derived','package-probe'):
        rows.append({'id':cid,'validity':state,'skipped':'hostile/malformed inputs deliberately not passed to upstream parser'})
        continue
    p=Path('/qa/fixtures')/case['file']; data=p.read_bytes()
    assert hashlib.sha256(data).hexdigest()==case['sha256']
    ts=case['targets']; row={'id':cid,'validity':state,'expected_policy':case['expected_policy'],'sha256':case['sha256'],'targets':len(ts)}
    records=[{'case':cid,'target_index':i,'expected_auto':t['auto_expected'],'oracle':t['oracle']} for i,t in enumerate(ts)]
    try:
        t=time.perf_counter(); text,cells=_parse_excel_bytes(data); row['parse_ms']=round((time.perf_counter()-t)*1000,3)
        for rec,tgt in zip(records,ts): rec['upstream_text_present']=normalize(tgt['marker']) in normalize(text)
        row['upstream_extracted_units']=len(cells); row['upstream_extracted_chars']=len(text)
        t=time.perf_counter(); results=engine.detect(text); row['detect_ms']=round((time.perf_counter()-t)*1000,3)
        row['upstream_entities']=dict(collections.Counter(x.entity_type for x in results))
        for rec,tgt in zip(records,ts):
            present,matched=hit(tgt['marker'],text,results)
            rec['upstream_detected_types']=matched
            rec['upstream_full_target_hit']=bool(matched)
    except Exception as ex:
        row['upstream_error_type']=type(ex).__name__
    if not cid.startswith('P'):
        # Diagnostic exact lexical adapter: each independent text unit presented
        # to the actual upstream engine; no known values supplied to detector.
        seen=set(); units=[]; found_types=collections.Counter()
        t=time.perf_counter()
        try:
            for unit in parse_ooxml_lexical(p):
                if not unit.strip() or len(unit)>100_000 or unit in seen: continue
                seen.add(unit); units.append(unit)
            for rec in records:
                rec['lexical_text_present']=False; rec['lexical_detected_types']=[]
            for unit in units:
                rr=engine.detect(unit); found_types.update(r.entity_type for r in rr)
                for rec,tgt in zip(records,ts):
                    present,matched=hit(tgt['marker'],unit,rr)
                    rec['lexical_text_present'] |= present
                    rec['lexical_detected_types']=sorted(set(rec['lexical_detected_types'])|set(matched))
            for rec in records:rec['lexical_full_target_hit']=bool(rec['lexical_detected_types'])
            row['lexical_units']=len(units);row['lexical_entities']=dict(found_types);row['lexical_detect_ms']=round((time.perf_counter()-t)*1000,3)
        except Exception as ex:row['lexical_error_type']=type(ex).__name__
    targets.extend(records); rows.append(row)
    print(cid,'done',flush=True)
out={'tool':'data-privacy-stack/presidio','version':'2.2.363','model':'en_core_web_sm 3.8.0','presidio_version':'2.2.363','mode':'actual Presidio AnalyzerEngine with default English recognizer registry, en_core_web_sm 3.8.0 small model (not default large model), threshold fixed 0.5, explicit offline; same pii-guard _parse_excel_bytes component as a common input adapter only, not Presidio XLSX support; independent XML lexical detector-only adapter separately scored; no known target strings supplied','holdout_manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),'security':'only frozen synthetic QA files, source and verified dependency mounts read-only; no home/env; socket/connect denied by seccomp before upstream import; hostile/malformed workbooks not processed by upstream; no raw source text/results/spans/values emitted','cold_start_ms':cold_ms,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'rows':rows,'targets':targets}
Path('/out/presidio-small-qa-bounded-results.json').write_text(json.dumps(out,indent=2)+'\n')
expected=[v for v in targets if v['expected_auto']]
for prefix in ('upstream','lexical'):
 scored=[v for v in expected if prefix+'_full_target_hit' in v]
 exposed=[v for v in scored if v[prefix+'_text_present']]
 found=sum(v[prefix+'_full_target_hit'] for v in scored)
 print(prefix,'targets evaluated',len(scored),'full hit',found,'exposed',len(exposed),'detector_only_hit',sum(v[prefix+'_full_target_hit'] for v in exposed))
print('done',len(rows),'fixture rows; no raw values')

