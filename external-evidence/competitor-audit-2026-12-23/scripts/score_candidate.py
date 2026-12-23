"""Score a candidate CLI on the same synthetic known-value input and optional output files.

Example: python scripts/score_candidate.py /path/to/checkout --outputs /path/to/synthetic/output
Prepare original fixture bytes with scripts/generate.py first. Run in an isolated scratch workspace.
Do NOT point this script at private workbooks or a directory of real identifiers.
"""
import argparse, collections, hashlib, json, os
from pathlib import Path
import subprocess, sys, time
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("checkout",type=Path)
parser.add_argument("--outputs",type=Path,help="synthetic sanitizer outputs with <suite>/<fixture file> layout")
parser.add_argument("--report",type=Path,default=ROOT/"candidate-results.json")
args=parser.parse_args()
checkout=args.checkout.resolve()
assert (checkout/"leakbench").is_dir(), "checkout must contain leakbench package"
def cli(path,values,strict):
    cmd=[sys.executable,"-B","-m","leakbench","verify",str(path),"--values",str(values),"--json"]
    if strict:cmd.append("--strict")
    start=time.perf_counter()
    p=subprocess.run(cmd,cwd=checkout,check=False,capture_output=True,text=True,timeout=90)
    elapsed=round((time.perf_counter()-start)*1000,3)
    try:
        result=json.loads(p.stdout)
        return {"verdict":result["verdict"],"exit_code":p.returncode,"coverage_complete":result.get("coverage",{}).get("complete"),"coverage_gap_count":len(result.get("coverage",{}).get("coverage_gaps",[])),"findings":len(result.get("findings",[])),"elapsed_process_ms":elapsed}
    except (ValueError,KeyError,TypeError):
        return {"verdict":"ERROR","exit_code":p.returncode,"elapsed_process_ms":elapsed}
rows=[]
for suite in ("fixtures","heldout","excel","independent"):
    d=ROOT/"inputs"/suite
    values=d/"values.json"
    for f in json.loads((d/"manifest.json").read_text())["fixtures"]:
        source=d/f["file"]
        assert hashlib.sha256(source.read_bytes()).hexdigest()==f["sha256"],f["id"]
        row={"suite":suite,"id":f["id"],"expected":f["expected"]["verdict"],"source_sha256":f["sha256"]}
        row["default_input"]=cli(source,values,False)
        row["strict_input"]=cli(source,values,True)
        if args.outputs:
            out=args.outputs/suite/f["file"]
            if out.is_file():
                row["output_sha256"]=hashlib.sha256(out.read_bytes()).hexdigest()
                row["output_default"]=cli(out,values,False)
                row["output_strict"]=cli(out,values,True)
            else:
                row["output_strict"]={"verdict":"NO_OUTPUT"}
        rows.append(row)
summary={"default_input_binary_agreement":sum(x["default_input"]["verdict"]==x["expected"] for x in rows),"count":len(rows)}
if args.outputs:
    summary["output_strict_counts"]=dict(collections.Counter(x["output_strict"]["verdict"] for x in rows))
    summary["positive_output_strict_counts"]=dict(collections.Counter(x["output_strict"]["verdict"] for x in rows if x["expected"]=="LEAK"))
    summary["clean_control_output_strict_counts"]=dict(collections.Counter(x["output_strict"]["verdict"] for x in rows if x["expected"]=="CLEAN"))
args.report.write_text(json.dumps({"summary":summary,"rows":rows},indent=2)+"\n")
print(json.dumps(summary))
