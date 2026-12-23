"""Run on the existing synthetic LeakBench fixture sets; outputs never persisted."""
import collections,json,tempfile
from pathlib import Path
import sys
# Support direct invocation from tools/ as well as the isolated patch root.
_repo=Path(__file__).resolve().parents[1]
if (_repo/'leakbench').is_dir():sys.path.insert(0,str(_repo))
import openpyxl
from leakbench.data_only import export_data_only
from leakbench.verify import load_values, verify
from leakbench.discovery import discover
root=Path(sys.argv[1])
summary={};details=[]
for setname in ("fixtures","heldout","excel"):
    d=root/setname;mf=json.loads((d/"manifest.json").read_text(encoding="utf8"));vals=load_values(d/"values.json")
    counts=collections.Counter();blocked=collections.Counter();loss=collections.Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for i,entry in enumerate(mf["fixtures"],1):
            inp=d/entry["file"];out=Path(tmp)/f"view-{i}.xlsx";before=inp.read_bytes()
            r=export_data_only(inp,out,vals)
            assert inp.read_bytes()==before
            valid=entry.get("valid_xlsx",True)
            counts["inputs"]+=1
            if r["output_created"]:
                assert out.is_file()
                counts["exported"]+=1
                counts["exported_manifest_valid" if valid else "exported_manifest_invalid"]+=1
                assert verify(out,vals,strict=True)["verdict"]=="CLEAN"
                assert discover(out)["verdict"]=="CLEAN"
                w=openpyxl.load_workbook(out,data_only=False)
                assert not any(c.data_type=="f" for sheet in w for c in sheet._cells.values())
                counts["independent_reader_verified"]+=1
                counts["empty_exports"]+=bool(r.get("empty_export"))
                loss.update({k:v for k,v in r["counts"].items() if k.endswith("_omitted") and isinstance(v,int)})
            else:
                assert not out.exists()
                counts["blocked"]+=1
                counts["blocked_manifest_valid" if valid else "blocked_manifest_invalid"]+=1
                blocked[r.get("reason","unknown")]+=1
                if valid:details.append({"set":setname,"synthetic_id":entry["id"],"reason":r.get("reason","unknown")})
    summary[setname]={"counts":dict(counts),"blocked_reasons":dict(blocked),"omitted_counts":dict(loss)}
print(json.dumps({"run":"synthetic existing fixture sets only; count-only; no outputs retained","summary":summary,"valid_cases_blocked":details},indent=2))
