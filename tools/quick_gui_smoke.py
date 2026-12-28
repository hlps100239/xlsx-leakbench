"""Optional real Tk interaction smoke (synthetic; requires usable local Tk)."""
import gc,sys,time,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from leakbench.xlsxpkg import build_parts,zip_bytes
from leakbench.verify import verify
from leakbench.quickgui import main

def run(quiet=False, language="en", with_known=False, progress=lambda _: None):
    gc.collect()
    import tkinter as tk
    from tkinter import ttk,filedialog,simpledialog,messagebox
    with tempfile.TemporaryDirectory(prefix="leakbench-gui-test-") as td:
        src=Path(td)/"input.xlsx"
        targets=[("opaque-target-one","Synthetic Person"),("opaque-target-two","fictional@example.invalid"),("opaque-target-three","ghp_"+"Z"*36)]
        rows=[("A1","name"),("A2",targets[0][1]),("B2",targets[1][1]),("C2",targets[2][1]),("D2","ordinary control")]
        if with_known:
            targets.append(("opaque-target-four","violet-lantern-synthetic"));rows.append(("E2",targets[-1][1]))
        src.write_bytes(zip_bytes(build_parts({"sheets":[{"name":"Sheet1","cells":[(r,("inline",v)) for r,v in rows]}]})))
        original=src.read_bytes();root=tk.Tk();root.withdraw();state={"phase":0,"done":False};deadline=time.monotonic()+20
        def widgets(w):
            yield w
            for child in w.winfo_children():yield from widgets(child)
        def tick():
            try:
                if time.monotonic()>deadline:raise TimeoutError("GUI smoke timed out")
                buttons={w.winfo_name():w for w in widgets(root) if isinstance(w,ttk.Button)}
                if not {"choose","protect","known","data","reveal"}<=buttons.keys():root.after(60,tick);return
                choose,protect=buttons["choose"],buttons["protect"]
                if state["phase"]==0:
                    progress("XLSX_SELECT");choose.invoke();state["phase"]=1
                elif state["phase"]==1 and not protect.instate(["disabled"]):
                    tables=[w for w in widgets(root) if isinstance(w,ttk.Treeview)]
                    assert len(tables)==1
                    table=tables[0];scores={str(table.item(i,"values")[0]) for i in table.get_children()}
                    assert {"49","80","90"}.issubset(scores)
                    assert list(src.parent.iterdir())==[src]
                    if with_known:
                        progress("XLSX_KNOWN");buttons["known"].invoke();state["phase"]=3
                    else:progress("XLSX_MASK");protect.invoke();state["phase"]=2
                elif state["phase"]==3 and not protect.instate(["disabled"]):
                    table=next(w for w in widgets(root) if isinstance(w,ttk.Treeview));scores={str(table.item(i,"values")[0]) for i in table.get_children()}
                    assert "100" in scores
                    progress("XLSX_MASK");protect.invoke();state["phase"]=2
                elif state["phase"]==2 and not protect.instate(["disabled"]):
                    outputs=list(src.parent.glob("protected-*.xlsx"));assert len(outputs)==1
                    assert src.read_bytes()==original
                    assert verify(outputs[0],targets,strict=True)["verdict"]=="CLEAN"
                    assert verify(outputs[0],[("opaque-control","ordinary control")],strict=True)["verdict"]=="LEAK"
                    progress("XLSX_VERIFIED");state["done"]=True;root.destroy();return
                root.after(60,tick)
            except Exception as exc:
                state["error"]=type(exc).__name__;progress("GUI_FAIL_"+type(exc).__name__);root.destroy()
        def callback_failed(exc_type, *_):
            progress("TK_CALLBACK_FAIL_"+exc_type.__name__);root.destroy()
        root.report_callback_exception=callback_failed
        root.after(100,tick)
        with patch("tkinter.Tk",return_value=root),patch.object(filedialog,"askopenfilename",return_value=str(src)),patch.object(simpledialog,"askstring",return_value="violet-lantern-synthetic"),patch.object(messagebox,"showwarning",side_effect=AssertionError("unexpected synthetic warning")):
            main(language)
        assert state["done"],state
        if not quiet: print("PASS: real Tk Select -> automatic graded preview -> Mask ALL -> verified copy; mixed scores and ordinary control checked.")
if __name__=="__main__":
    run()
    run(language="zh-TW",with_known=True)
