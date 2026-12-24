"""Default three-step desktop experience; advanced tools remain available."""
from __future__ import annotations

import queue
import threading
from .quick import scan, protect_all

def main():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog
        root = tk.Tk()
    except Exception:
        print("Desktop UI unavailable. Use python -m leakbench --help.")
        return 2
    root.title("XLSX-LeakBench | Protect a workbook")
    root.geometry("920x660"); root.minsize(760, 590)
    f = ttk.Frame(root, padding=20); f.pack(fill="both", expand=True)
    ttk.Label(f, text="XLSX-LeakBench", font=("TkDefaultFont", 22, "bold")).pack(anchor="w")
    ttk.Label(f, text="1 Select  →  2 Review  →  3 Protect", font=("TkDefaultFont", 13, "bold")).pack(anchor="w", pady=(4, 6))
    ttk.Label(f, text="Local only. Original unchanged. Never uploads or automatically shares a file.").pack(anchor="w")
    controls = ttk.Frame(f); controls.pack(fill="x", pady=12)
    status = tk.StringVar(value="Choose an Excel workbook to scan automatically.")
    banner = ttk.Label(f, textvariable=status, wraplength=820, font=("TkDefaultFont", 11, "bold"))
    banner.pack(anchor="w", pady=(2, 8))
    table_frame=ttk.Frame(f); table_frame.pack(fill="both", expand=True)
    cols=("score","category","count","impact","sample")
    table=ttk.Treeview(table_frame,columns=cols,show="headings",height=12)
    for col,label,width in zip(cols,("Evidence /100","Detected type","Count*","Impact","Sample cell"),(100,245,65,100,210)):
        table.heading(col,text=label);table.column(col,width=width,minwidth=45,stretch=(col in {"category","sample"}))
    sb=ttk.Scrollbar(table_frame,orient="vertical",command=table.yview);table.configure(yscrollcommand=sb.set)
    table.pack(side="left",fill="both",expand=True);sb.pack(side="right",fill="y")
    table.tag_configure("strong", foreground="#a31a22")
    table.tag_configure("weak", foreground="#8a5800")
    table.tag_configure("unknown", foreground="#a31a22")
    ttk.Label(f,text="* Counts can overlap. Scores are evidence, not probabilities. Samples are partial.\nAll detected includes uncertain candidates; review first. Unknown content is not a low score.",wraplength=820).pack(anchor="w",pady=8)
    state={"review":None,"busy":False}
    pending=queue.Queue()
    def busy(on):
        state["busy"]=on
        choose.configure(state="disabled" if on else "normal")
        enabled="normal" if not on and state["review"] is not None and state["review"].identity is not None else "disabled"
        protect.configure(state=enabled); data.configure(state=enabled)
    def launch(action, worker):
        busy(True)
        def run():
            try: pending.put((action,worker()))
            except Exception: pending.put((action,None))
        threading.Thread(target=run,daemon=False).start()
        root.after(100,poll)
    def poll():
        try: action,result=pending.get_nowait()
        except queue.Empty: root.after(100,poll);return
        if action=="scan":
            state["review"]=result
            if result is None:
                status.set("Scan failed. Select another workbook; no changes made.")
            else:
                report=result.report
                for row in sorted(report.get("groups",[]),key=lambda g: -(g["evidence_score"] if g["evidence_score"] is not None else 101)):
                    score=row["evidence_score"]
                    coords=row.get("coordinate_samples",[])
                    sample="; ".join("S%d R%d C%d"%(x["sheet_ordinal"],x["row"],x["column"]) for x in coords[:3])
                    tags=("unknown",) if score is None else ("strong",) if score>=85 else ("weak",) if score<60 else ()
                    table.insert("","end",values=("Unknown" if score is None else score,", ".join(row["categories"]),row["count"],row["potential_impact"],sample),tags=tags)
                if report["scope_incomplete"]:
                    status.set("Coverage incomplete. A full copy may be refused; explicit visible-data export may be possible.")
                elif report["groups"]:
                    status.set("Review detected types, then press Mask all detected to create a verified copy.")
                else:
                    status.set("No matches in checked scope. This is not a privacy guarantee.")
        elif result and result.get("output_created"):
            kind="Visible-data-only (lossy)" if result.get("lossy") else "Verified masked copy"
            status.set(kind+" created beside the original: "+result["output_name"]+". No matches in checked scope; review before sharing.")
        else:
            reason=(result or {}).get("reason")
            if reason=="SOURCE_CHANGED_RESCAN":status.set("Workbook changed. Re-select it to review again. No copy created.");state["review"]=None
            else:status.set("No verified copy created. The original is unchanged. Review the blocked content or explicitly choose visible-data-only export.")
        busy(False)
    def select():
        path=filedialog.askopenfilename(filetypes=[("Excel workbooks","*.xlsx")])
        if not path:return
        state["review"]=None
        for item in table.get_children():table.delete(item)
        status.set("Scanning locally…");launch("scan",lambda:scan(path))
    def act(lossy=False):
        review=state["review"]
        if state["busy"] or review is None:return
        status.set("Masking and independently verifying a new copy…")
        launch("protect",lambda:protect_all(review,lossy=lossy))
    choose=ttk.Button(controls,text="1  Select workbook…",command=select);choose.pack(side="left",padx=(0,8))
    protect=ttk.Button(controls,text="3  Mask ALL detected (including weak)",command=act,state="disabled");protect.pack(side="left",padx=(0,8))
    data=ttk.Button(controls,text="Export visible data only (lossy)",command=lambda:act(True),state="disabled");data.pack(side="left")
    ttk.Label(f,text="Mask ALL can remove legitimate matching values. Lossy export discards formulas, layout, hidden sheets and objects. Neither edits the original.",wraplength=820).pack(anchor="w")
    def close():
        if state["busy"]:status.set("Please wait for the local operation to finish.")
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    root.mainloop();return 0
