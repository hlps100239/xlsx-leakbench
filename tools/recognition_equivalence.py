"""Differential recognition/normalization check against a prior local checkout.
Uses only deterministic invented cases and published checksum/example formats.
No candidate literals or local paths are included in the result.
"""
import argparse
import json
import random
import string
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SCRIPT="""import sys,json,hashlib
from leakbench.discovery import recognize,text_variants
samples=json.load(sys.stdin)
r=[]
for s in samples:
    b=json.dumps([list(text_variants(s)),list(recognize(s))],ensure_ascii=True,separators=(',',':')).encode()
    r.append(hashlib.sha256(b).hexdigest())
json.dump(r,sys.stdout)
"""


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",required=True,help="path to a prior local project checkout")
    p.add_argument("--out",required=True,help="new result JSON")
    a=p.parse_args(argv)
    rng=random.Random(20261223)
    base_samples=[
        "synthetic.user@example.invalid","synthetic.user%40example.invalid","synthetic.user_x0040_example.invalid",
        "ｓｙｎｔｈｅｔｉｃ＠ｅｘａｍｐｌｅ．ｉｎｖａｌｉｄ","A123456789","10458570","(02) 1234-0000",
        "+1 202-555-0100","0900-000-000","4242 4242 4242 4242","phone: (02) 1234-0000",
        "AKIA"+"Z"*16,"ASIA"+"Z"*16,*["gh"+x+"_"+"Z"*36 for x in "pousr"],
        "github_pat_"+"Z"*40,"sk-"+"Z"*30,"AIza"+"Z"*35,"xoxb-"+"Z"*16,
        "sk_test_"+"Z"*16,"rk_live_"+"Z"*16,"eyJ"+"Z"*8+"."+"Z"*8+"."+"Z"*8,
        "密碼=synthetic-value","api_key: fictional-token","Bearer "+"Z"*14,
        "https://synthetic:synthetic@example.invalid","姓名：測試姓名","住址=虛構測試路",
        "-----BEGIN PRIVATE KEY-----",
    ]
    samples=list(base_samples)
    for val in base_samples:
        for pfx,suffix in [("test "," end"),("Ａ "," 測試"),("x","x"),("",""),("("," )")]:
            samples.append(pfx+val+suffix)
    alphabet=string.ascii_letters+string.digits+"-_.@%() :='/!＋ＡＢ１２：測試"
    for _ in range(10000):
        s="".join(rng.choice(alphabet) for i in range(rng.randint(0,120)))
        if rng.random()<0.4:
            idx=rng.randint(0,len(s));s=s[:idx]+rng.choice(base_samples)+s[idx:]
        samples.append(s)
    runs=[]
    for project in (Path(a.baseline),ROOT):
        proc=subprocess.run([sys.executable,"-B","-c",SCRIPT],cwd=project,input=json.dumps(samples),
                            capture_output=True,text=True,check=True,timeout=120)
        runs.append(json.loads(proc.stdout))
    if not all(len(r)==len(samples) for r in runs):
        raise RuntimeError("unexpected comparison result count")
    diffs=sum(x!=y for x,y in zip(*runs))
    result={"synthetic_cases":len(samples),"exact_matches":len(samples)-diffs,"disagreements":diffs,
            "method":"hash comparison of all ordered candidate/variant outputs across deterministic synthetic values and decoys; no raw values included"}
    with open(a.out,"x",encoding="utf8") as f:
        json.dump(result,f,indent=2);f.write("\n")
    print(json.dumps(result,indent=2))
    return int(bool(diffs))

if __name__=="__main__":
    sys.exit(main())
