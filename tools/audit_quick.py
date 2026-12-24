"""Reproduce automatic-only vs known-target quick workflow on public synthetic fixtures."""
import argparse,collections,hashlib,json,pathlib,shutil,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from leakbench import __version__
from leakbench.quick import scan,protect_all
from leakbench.verify import verify,load_values

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True);q=parser.parse_args()
    out=pathlib.Path(q.out);results=[]
    with tempfile.TemporaryDirectory(prefix="leakbench-quick-audit-") as d:
        base=pathlib.Path(d)
        for name in ("fixtures","heldout","excel"):
            folder=ROOT/name;vals=load_values(folder/"values.json");manifest=json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
            for entry in manifest["fixtures"]:
                fn=entry["file"];assert pathlib.Path(fn).name==fn
                for mode in ("auto","known"):
                    trial=base/(name+"-"+mode+"-"+pathlib.Path(fn).stem);trial.mkdir()
                    source=trial/fn;shutil.copyfile(folder/fn,source);before=hashlib.sha256(source.read_bytes()).digest();start=time.perf_counter()
                    review=scan(source,vals if mode=="known" else None);result=protect_all(review)
                    row={"set":name,"file":fn,"mode":mode,"valid":entry.get("valid_xlsx"),"expected_content_verdict":entry.get("expected",{}).get("verdict"),"preview":review.report["status"],"result":result["status"],"reason":result.get("reason"),"source_unchanged":before==hashlib.sha256(source.read_bytes()).digest(),"elapsed_s":round(time.perf_counter()-start,3)}
                    if result.get("output_created"):
                        checked=verify(trial/result["output_name"],vals,strict=True);row["independent_known_verdict"]=checked["verdict"];row["residual_matches"]=len(checked["findings"])
                    results.append(row)
    summary={}
    for mode in ("auto","known"):
        group=[r for r in results if r["mode"]==mode]
        summary[mode]={"total":len(group),"source_unchanged":sum(x["source_unchanged"] for x in group),"outcomes":dict(sorted(collections.Counter(x["result"]+"/"+x.get("independent_known_verdict","none") for x in group).items()))}
    report={"version":__version__,"note":"Synthetic arbitrary markers deliberately test known-value residual detection, not representative real-world PII detection precision; refusals are not successes.","summary":summary,"rows":results}
    with out.open("x",encoding="utf-8",newline="\n") as f:json.dump(report,f,indent=2);f.write("\n")
    print(json.dumps(summary,indent=2));assert all(x["source_unchanged"] for x in results)
    assert all(x.get("independent_known_verdict")=="CLEAN" for x in results if x["mode"]=="known" and x["result"]=="VERIFIED_COPY_CREATED")
if __name__=="__main__":main()
