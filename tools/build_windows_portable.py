"""Build a Windows x64 one-folder PyInstaller ZIP in an isolated directory.

The caller installs only hash-pinned build requirements. No global installs,
administrator access, signing claims, UPX, or bundled third-party cloud services.
"""
import argparse
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from leakbench import __version__
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True);a=parser.parse_args()
    if sys.platform!="win32" or platform.machine().lower() not in {"amd64","x86_64"}:
        raise SystemExit("Windows x64 build host required.")
    output=Path(a.out).absolute();output.mkdir(parents=True,exist_ok=True)
    archive=output/f"XLSX-LeakBench-{__version__}-windows-x64.zip"
    if archive.exists():raise SystemExit("Output already exists")
    with tempfile.TemporaryDirectory(prefix="leakbench-portable-") as td:
        work=Path(td);env={**os.environ,"PYINSTALLER_CONFIG_DIR":str(work/"cache")}
        subprocess.run([sys.executable,"-m","PyInstaller","--onedir","--windowed","--noupx","--name","XLSX-LeakBench",
                        "--paths",str(ROOT),"--distpath",str(work/"dist"),"--workpath",str(work/"build"),
                        "--specpath",str(work),"--exclude-module","spacy",str(ROOT/"tools/portable_entry.py")],check=True,cwd=ROOT,env=env)
        bundle=work/"dist"/"XLSX-LeakBench";exe=bundle/"XLSX-LeakBench.exe"
        if not exe.is_file():raise SystemExit("Portable executable missing")
        notices=bundle/"licenses";notices.mkdir()
        shutil.copyfile(ROOT/"LICENSE",notices/"XLSX-LeakBench-MIT.txt")
        base=Path(sys.base_prefix)
        shutil.copyfile(base/"LICENSE.txt",notices/"CPython-LICENSE.txt")
        import tkinter
        tcl=tkinter.Tcl().eval("info patchlevel")
        if not tcl.startswith("8.6."):raise SystemExit("Review Tcl license for this runtime")
        lic=ROOT/"docs/third-party/tcl-8.6.12-license.terms"
        if hashlib.sha256(lic.read_bytes()).hexdigest()!="c0a69a2bfd757361ec7e6143973b103c90409316b49e9c88db26ad6388e79f16":
            raise SystemExit("Tcl license checksum mismatch")
        shutil.copyfile(lic,notices/"Tcl-license.terms")
        shutil.copyfile(base/"tcl/tk8.6/license.terms",notices/"Tk-license.terms")
        # Retain all declared license notices from the pinned build wheels.
        for package in ("altgraph","packaging","pefile","pyinstaller","pyinstaller-hooks-contrib","pywin32-ctypes","setuptools"):
            dist=importlib.metadata.distribution(package);target=notices/package;target.mkdir()
            for index,part in enumerate(dist.files or ()):
                name=part.name.lower()
                if ".dist-info/" in str(part).replace(chr(92),"/") and name.startswith(("license","copying","notice")):
                    src=dist.locate_file(part)
                    if src.is_file():shutil.copyfile(src,target/f"{index}-{part.name}")
        # Do not redistribute Microsoft Visual C++ binaries; rely on supported Windows
        # or Microsoft's official x64 runtime installer if the runtime is missing.
        omitted=[]
        for path in bundle.rglob("*.dll"):
            if path.name.lower().startswith(("vcruntime","msvcp","concrt","ucrtbase","api-ms-win-crt")):
                omitted.append(path.name);path.unlink()
        readme=bundle/"START-HERE.txt"
        readme.write_text(
            "XLSX-LeakBench "+__version__+" (experimental unsigned portable build; Windows x64)\n"
            "Extract the entire ZIP into a local folder, then double-click XLSX-LeakBench.exe.\n"
            "No Python installation or administrator access needed on tested hosts.\n"
            "Windows may require the official Microsoft Visual C++ x64 runtime: https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist\n"
            "Do not bypass security warnings. Use official Python and the checksum-verified wheel if blocked. Verify published SHA256.\n"
            "Local application; OS cloud-sync folders can still sync files. No guarantee of complete anonymization.\n"
            "Source, documentation and issues: https://github.com/hlps100239/xlsx-leakbench\n"
            "Bundler: https://pyinstaller.org/en/stable/license.html (GPL exception; application stays MIT).\n"
            "CPython bundled runtime: "+platform.python_version()+"; Tcl "+tcl+". Licensing notices in licenses/.\n"
            "Microsoft runtime files omitted: "+", ".join(sorted(set(omitted)))+".\n",
            encoding="utf-8")
        # Test the actual frozen binary with its own bundled Tcl/Tk, after removal
        # of redistributable DLLs. No system Python executable is on this test PATH.
        test_env={**os.environ,"PATH":str(Path(os.environ["SystemRoot"])/"System32")}
        proc=subprocess.run([str(exe),"--self-test"],cwd=bundle,env=test_env,timeout=90)
        if proc.returncode:raise SystemExit(f"Frozen synthetic GUI test failed: {proc.returncode}")
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for file in sorted(bundle.rglob("*")):
                if file.is_file():z.write(file,(Path("XLSX-LeakBench")/file.relative_to(bundle)).as_posix())
        print("Portable frozen GUI self-test passed;",archive.name,archive.stat().st_size)
    return 0
if __name__=="__main__":raise SystemExit(main())
