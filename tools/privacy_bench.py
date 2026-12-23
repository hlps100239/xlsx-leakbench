"""Repeatable synthetic local privacy timing benchmark. No sensitive values or paths in output."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from leakbench import __version__
from leakbench.xlsxpkg import build_parts, zip_bytes


def generate(path, rows):
    cells = []
    for i in range(1, rows + 1):
        cells.extend([(f"A{i}",("inline",f"fictional-product-{i:05d}")),
                      (f"B{i}",("n",str(i % 9000 + 10))),
                      (f"C{i}",("inline",f"synthetic-note-{i:05d}"))])
    cells.append((f"D{rows}",("inline","fictional-benchmark@example.invalid")))
    parts=build_parts({"sheets":[{"name":"Data","cells":cells}]})
    path.write_bytes(zip_bytes(parts,compress=zipfile.ZIP_DEFLATED))
    return hashlib.sha256(path.read_bytes()).hexdigest(), len(path.read_bytes()), sum(map(len,parts.values()))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rows",nargs="+",type=int,default=[1000,10000])
    p.add_argument("--repeats",type=int,default=3)
    p.add_argument("--out",required=True)
    a=p.parse_args(argv)
    if not 1<=a.repeats<=10 or any(not 1<=n<=100000 for n in a.rows):
        p.error("rows or repeats outside benchmark bounds")
    result={"tool_version":__version__,"python":sys.version.split()[0],
            "platform":sys.platform,"measures":"CLI process wall time including startup; synthetic inputs, no model/token",
            "rows":[]}
    with tempfile.TemporaryDirectory(prefix="leakbench-synthetic-") as td:
        d=Path(td)
        value_file=d/"known-values.json"
        value_file.write_text(json.dumps({"values":[{"id":"benchmark-1","value":"fictional-benchmark@example.invalid"}]}))
        for n in a.rows:
            src=d/"input.xlsx"
            digest, compressed, uncompressed=generate(src,n)
            row={"rows":n,"cells":3*n+1,"sha256":digest,"compressed_bytes":compressed,
                 "uncompressed_part_bytes":uncompressed,"commands":{}}
            for mode, args, expected in (
                ("verify",["verify",str(src),"--values",str(value_file),"--json","--strict"],1),
                ("discover",["discover",str(src)],1),
                ("sanitize",["sanitize",str(src),"--out",str(d/"output.xlsx")],0),
            ):
                runs=[]
                for _ in range(a.repeats):
                    output=d/"output.xlsx"
                    if output.exists():output.unlink()
                    start=time.perf_counter()
                    proc=subprocess.run([sys.executable,"-B","-m","leakbench",*args],cwd=ROOT,
                                        capture_output=True,check=False)
                    elapsed=round((time.perf_counter()-start)*1000,2)
                    report=json.loads(proc.stdout)
                    if proc.returncode!=expected:
                        raise RuntimeError("benchmark unexpected verdict")
                    runs.append({"ms":elapsed,"exit":proc.returncode,"verdict":report["verdict"]})
                row["commands"][mode]={"median_ms":round(statistics.median(r["ms"] for r in runs),2),"runs":runs}
            result["rows"].append(row)
    target=Path(a.out);target.write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    print(json.dumps(result,indent=2))
    return 0

if __name__=="__main__":
    sys.exit(main())
