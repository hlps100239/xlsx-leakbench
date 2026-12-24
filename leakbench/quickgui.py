"""Three-step desktop workflow. All sensitive input remains local."""
from __future__ import annotations
import gc
import locale
import os
from pathlib import Path
import queue
import secrets
import string
import subprocess
import sys
import threading
from .quick import scan, protect_all
from .verify import check_values

# Friendly source categories without displaying candidate strings.
_LABELS = {
 "email":("Email address","電子郵件"),"tw_personal_id":("Taiwan ID","台灣身分證"),
 "tw_mobile":("Taiwan mobile","台灣手機"),"tw_landline":("Taiwan landline","台灣市話"),
 "tw_business_id_candidate":("Business ID candidate","統編候選"),
 "payment_card_candidate":("Payment-card candidate","付款卡號候選"),
 "github_token":("GitHub credential","GitHub 憑證"),"aws_access_key":("AWS credential","AWS 憑證"),
 "openai_anthropic_key":("AI API credential","AI API 憑證"),"google_api_key":("Google API credential","Google API 憑證"),
 "slack_token":("Slack credential","Slack 憑證"),"stripe_key":("Stripe credential","Stripe 憑證"),
 "jwt":("JWT credential","JWT 憑證"),"credential":("Credential","登入憑證"),
 "private_key_marker":("Private-key marker","私鑰標記"),
 "person_name_context":("Name context","姓名上下文"),"person_name_column_candidate":("Name column candidate","姓名欄位候選"),
 "address_context":("Address context","地址上下文"),"address_column_candidate":("Address column candidate","地址欄位候選"),
 "account_column_candidate":("Account column candidate","帳號欄位候選"),"credential_column_candidate":("Credential column candidate","憑證欄位候選"),
 "phone_column_candidate":("Phone column candidate","電話欄位候選"),"date_of_birth_column_candidate":("Date-of-birth candidate","生日欄位候選"),
 "supplied_value_match":("Exact supplied target","已知指定值"),"generic_candidate":("Other candidate","其他候選"),
 "structural_risk":("Structural risk","檔案結構風險"),"uninspected_content":("Unchecked content","未檢查內容"),
 "unclassified_match":("Unclassified match","未分類結果"),"other_candidate":("Other candidate","其他候選"),
}
def main(language=None):
    # Tcl objects from a previous window must be finalized on its UI thread,
    # never by a later background scanner triggering cyclic garbage collection.
    gc.collect()
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, simpledialog, messagebox
        root = tk.Tk()
    except Exception:
        if sys.stderr is not None: print("Desktop UI unavailable; a graphical Tk session is required. Use python -m leakbench --help.",file=sys.stderr)
        return 2
    if language is None:
        try: loc=(locale.getlocale()[0] or "").lower()
        except Exception: loc=""
        language="zh-TW" if loc.startswith(("zh","chinese")) else "en"
    lang=tk.StringVar(value=language)
    def T(en,zh):return zh if lang.get()=="zh-TW" else en
    root.title("XLSX-LeakBench")
    root.geometry("980x680"); root.minsize(680, 520)
    f=ttk.Frame(root,padding=18);f.pack(fill="both",expand=True)
    header=ttk.Frame(f);header.pack(fill="x")
    ttk.Label(header,text="XLSX-LeakBench",font=("TkDefaultFont",22,"bold")).pack(side="left")
    language_control=ttk.Combobox(header,textvariable=lang,values=("en","zh-TW"),state="readonly",width=8)
    language_control.pack(side="right")
    steps=ttk.Label(f,font=("TkDefaultFont",13,"bold"));steps.pack(anchor="w",pady=(4,3))
    privacy=ttk.Label(f);privacy.pack(anchor="w",pady=(0,8))
    controls=ttk.Frame(f);controls.pack(fill="x",pady=(3,8))
    state={"review":None,"source":None,"values":(),"busy":False,"output":None,"destination":None,"event":"start"}
    selected=tk.StringVar();status=tk.StringVar()
    source_label=ttk.Label(f,textvariable=selected);source_label.pack(anchor="w")
    banner=ttk.Label(f,textvariable=status,wraplength=850,font=("TkDefaultFont",11,"bold"));banner.pack(anchor="w",pady=(5,8))
    tbl=ttk.Frame(f);tbl.pack(fill="both",expand=True)
    cols=("score","category","count","impact","sample")
    table=ttk.Treeview(tbl,columns=cols,show="headings",height=10)
    for col,width in zip(cols,(100,220,65,90,210)):
        table.column(col,width=width,minwidth=45,stretch=(col in {"category","sample"}))
    sb=ttk.Scrollbar(tbl,orient="vertical",command=table.yview);table.configure(yscrollcommand=sb.set)
    table.pack(side="left",fill="both",expand=True);sb.pack(side="right",fill="y")
    table.tag_configure("strong",foreground="#a31a22");table.tag_configure("weak",foreground="#805100");table.tag_configure("unknown",foreground="#a31a22")
    explanation=ttk.Label(f);explanation.pack(anchor="w",pady=(6,5))
    finish=ttk.Frame(f);finish.pack(fill="x")
    progress=ttk.Progressbar(f,mode="indeterminate",length=150)
    progress.pack(fill="x",pady=(8,0))
    def event(key):state["event"]=key;refresh_status()
    def refresh_status():
        review=state["review"];key=state["event"]
        messages={
          "start":T("Choose an Excel workbook. Scanning starts automatically.","選擇 Excel 檔案，即可開始自動掃描。"),
          "scan":T("Scanning locally…","正在本機掃描…"),
          "protect":T("Masking and independently verifying a new copy…","正在遮蔽並獨立驗證新副本…"),
          "failed":T("Scan could not finish. Select another file or use Advanced.","掃描無法完成。請換一份檔案或使用進階模式。"),
          "changed":T("Workbook changed. Select it again to review the latest version.","檔案已變更，請重新選取並檢查最新版。"),
          "refused":T("BLOCKED: no verified copy created. Unsupported content or unresolved match. See advanced review or explicitly choose lossy export.","已阻擋：未產生驗證副本。可能有無法處理的內容或殘留；請使用進階審查，或明確選擇有損匯出。"),
          "postcheck":T("BLOCKED: independent re-check still sees a match or coverage gap. No copy created.","已阻擋：重新驗證仍發現候選或未檢查內容，沒有輸出副本。"),
          "localfail":T("No verified copy created. Check write access/free space and use a local folder supporting hard links.","未產生驗證副本。請檢查寫入權限、剩餘空間及資料夾是否支援硬連結。"),
          "result":T("Checked copy created in selected output folder. No detected matches in checked scope; not a guarantee of anonymity.","已在所選輸出資料夾建立驗證副本。檢查範圍內未發現候選，並不保證完全匿名。"),
          "lossy":T("Visible-data-only copy created; original layout/formulas/hidden objects omitted. Review before sharing.","已產生僅可見資料的有損副本；原版面、公式、隱藏物件已省略。分享前請檢查。"),
        }
        if key=="preview" and review:
            r=review.report
            if r.get("scope_incomplete"): msg=T("BLOCKED: unchecked content. Full masking may be refused. Unknown is not a low score.","已阻擋：有未檢查內容，完整遮蔽可能被拒絕。未知不等於低分。")
            elif r["status"]=="BLOCK":msg=T("BLOCKED: strong evidence or structural risk. Review, then mask all detected items.","已阻擋：存在強證據或結構風險。確認後可一次遮蔽所有偵測項目。")
            elif r["status"]=="REVIEW_REQUIRED":msg=T("REVIEW: possible sensitive values. Mask all if appropriate; false positives may be removed from the copy.","需要審查：可能有敏感資料。適合時可遮蔽全部；副本可能遮蔽誤判的普通資料。")
            else:msg=T("No matches in checked scope. Unknown PII may remain; add exact targets if needed.","檢查範圍內未發現候選。仍可能有未知個資，必要時可補充已知值。")
        else:msg=messages.get(key,messages["start"])
        if state["output"]:msg+=" "+T("Output: ","輸出：")+state["output"]
        status.set(msg)
        src=state["source"]
        # Local UI only: never in public reports or logs. Suppress control characters.
        safe="".join(c if c.isprintable() else " " for c in Path(src).name)[:120] if src else T("No file selected","尚未選取檔案")
        selected.set(T("Workbook: ","檔案：")+safe+"   |   "+T("Exact targets: ","已知值數量：")+str(len(state["values"]))+"   |   "+T("Output folder: ","輸出位置：")+(T("custom","自訂") if state["destination"] else T("beside source","原檔旁")))
    def render():
        steps.configure(text=T("1 Select  →  2 Review  →  3 Protect","1 選取檔案 → 2 審查分級 → 3 一鍵遮蔽"))
        privacy.configure(text=T("Local app; original unchanged. Choose a non-synced output folder for private files.","應用程式只在本機運算，原檔不動。私密檔案請選擇非同步資料夾輸出。"))
        for col,label in zip(cols,(T("Evidence /100","證據分數"),T("Detected type / layer","類型／檢測層"),T("Count*","數量*"),T("Impact","影響"),T("Sample cells","部分位置"))):table.heading(col,text=label)
        choose.configure(text=T("1 Select workbook…","1 選取 Excel…"))
        known.configure(text=T("+ Add exact target","＋補充已知值"))
        advanced.configure(text=T("Advanced…","進階模式…"))
        destination.configure(text=T("Output folder…","輸出資料夾…"))
        protect.configure(text=T("3 Mask ALL detected (including weak)","3 一鍵遮蔽全部（含低分）"))
        data.configure(text=T("Visible data only (lossy)…","僅可見資料（有損）…"))
        reveal.configure(text=T("Open output folder","開啟輸出資料夾"))
        explanation.configure(text=T("* Counts may overlap by layer. Scores are evidence, not probabilities. Only samples of locations are shown.\nMask ALL can remove legitimate matches; unknown content may be refused. Original stays unchanged.","* 不同檢測層的數量可能重疊。分數是證據，不是機率；僅顯示部分位置。\n遮蔽全部可能遮蔽正常匹配值；未知內容可能被拒絕。原檔不動。"))
        for item in table.get_children(): table.delete(item)
        if state["review"]:
            for row in sorted(state["review"].report.get("groups",[]),key=lambda g: -(g["evidence_score"] if g["evidence_score"] is not None else 101)):
                score=row["evidence_score"]; coords=row.get("coordinate_samples",[])
                sample="; ".join("S%d R%d C%d"%(x["sheet_ordinal"],x["row"],x["column"]) for x in coords[:3])
                tags=("unknown",) if score is None else ("strong",) if score>=85 else ("weak",) if score<60 else ()
                category=", ".join(T(*_LABELS.get(k,(k.replace("_"," "),k.replace("_"," ")))) for k in row["categories"])
                layer=T(*{"automatic":("automatic","自動"),"known":("known","已知值"),"opaque":("opaque","隱藏結構"),"ner":("NER","語言辨識")}.get(row["source"],("other","其他")))
                impact=T(*{"HIGH":("High","高"),"CRITICAL":("Critical","嚴重"),"MODERATE":("Moderate","中"),"UNSPECIFIED":("Unspecified","未定")}.get(row["potential_impact"],("Unspecified","未定")))
                table.insert("","end",values=(T("Unknown","未知") if score is None else score,category+" / "+layer,row["count"],impact,sample),tags=tags)
        refresh_status()
    pending=queue.Queue()
    def busy(on):
        state["busy"]=on; status_state="disabled" if on else "normal"
        choose.configure(state=status_state);advanced.configure(state=status_state);destination.configure(state=status_state);known.configure(state="normal" if not on and state["source"] else "disabled")
        enabled="normal" if not on and state["review"] is not None and state["review"].identity is not None else "disabled"
        protect.configure(state=enabled);data.configure(state=enabled);reveal.configure(state="normal" if not on and state["output"] else "disabled")
        if on: progress.start(12)
        else: progress.stop()
    def launch(action,worker):
        busy(True)
        def run():
            try:pending.put((action,worker()))
            except Exception:pending.put((action,None))
        worker_thread=threading.Thread(target=run,daemon=False);state["worker"]=worker_thread;worker_thread.start();root.after(100,poll)
    def poll():
        try:action,result=pending.get_nowait()
        except queue.Empty:root.after(100,poll);return
        state.pop("worker").join()
        if action=="scan":
            state["review"]=result;event("preview" if result else "failed")
        elif result and result.get("output_created"):
            state["output"]=result["output_name"];event("lossy" if result.get("lossy") else "result")
            if result.get("temporary_cleanup_failed"):messagebox.showwarning("XLSX-LeakBench",T("Temporary-copy cleanup failed. Do not share temporary files.","暫存副本清理失敗，請勿分享暫存檔。"))
        else:
            reason=(result or {}).get("reason")
            if reason in {"SOURCE_CHANGED_RESCAN","COPY_OR_SOURCE_CHANGED"}:
                state["review"]=None;event("changed")
            else:event("postcheck" if reason=="POSTCHECK_REFUSED" else "refused" if reason=="SANITIZER_REFUSED" else "localfail")
        render();busy(False)
    def rescan():
        src,values=state["source"],state["values"];state["review"]=None;state["output"]=None;event("scan");render();launch("scan",lambda:scan(src,values))
    def select():
        path=filedialog.askopenfilename(filetypes=[("Excel workbooks","*.xlsx")])
        if not path:return
        state["source"]=path;state["values"]=();state["destination"]=None;rescan()
    def add_known():
        if not state["source"] or state["busy"]:return
        value=simpledialog.askstring("XLSX-LeakBench",T("Enter an exact sensitive value (minimum 3 characters). It stays in memory for this workbook only.","輸入一筆已知敏感資料（至少 3 個字元）。只在此工作簿檢查期間保存在記憶體。"),show="*",parent=root)
        if value is None:return
        try:
            ident="".join(secrets.choice(string.ascii_lowercase) for _ in range(24))
            state["values"]=tuple(check_values((*state["values"],(ident,value))))
        except Exception:
            messagebox.showwarning("XLSX-LeakBench",T("Invalid or unsupported target. No data changed.","已知值格式無效或不支援，未修改任何資料。"));return
        rescan()
    def choose_destination():
        folder=filedialog.askdirectory(title=T("Choose an existing local, non-synced folder","選擇本機非同步資料夾"))
        if folder:state["destination"]=folder;state["output"]=None;refresh_status();busy(False)
    def act(lossy=False):
        review=state["review"]
        if state["busy"] or review is None:return
        if lossy and not messagebox.askyesno("XLSX-LeakBench",T("Discard formulas, layout, hidden data and objects in the new copy? The original is unchanged.","新副本將捨棄公式、版面、隱藏資料與物件。原檔不動。確定繼續？"),parent=root):return
        dest=state["destination"];state["output"]=None;event("protect");launch("protect",lambda:protect_all(review,lossy=lossy,output_dir=dest))
    def open_folder():
        if not state["output"] or not state["source"]:return
        folder=str(Path(state["destination"]).absolute() if state["destination"] else Path(state["source"]).absolute().parent)
        try:
            if os.name=="nt":os.startfile(folder)
            else:subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",folder],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except Exception:messagebox.showwarning("XLSX-LeakBench",T("Could not open folder. The copy is in the chosen output folder.","無法開啟資料夾，副本位於所選輸出資料夾。"))
    def open_advanced():
        if state["busy"]:return
        from .gui import advanced_main
        root.destroy();advanced_main()
    choose=ttk.Button(controls,name="choose",command=select);choose.pack(side="left",padx=(0,7))
    known=ttk.Button(controls,name="known",command=add_known,state="disabled");known.pack(side="left",padx=(0,7))
    destination=ttk.Button(controls,name="destination",command=choose_destination);destination.pack(side="left",padx=(0,7))
    advanced=ttk.Button(controls,name="advanced",command=open_advanced);advanced.pack(side="right")
    protect=ttk.Button(finish,name="protect",command=act,state="disabled");protect.pack(side="left",padx=(0,7))
    data=ttk.Button(finish,name="data",command=lambda:act(True),state="disabled");data.pack(side="left",padx=(0,7))
    reveal=ttk.Button(finish,name="reveal",command=open_folder,state="disabled");reveal.pack(side="right")
    def resize(_=None):
        width=max(320,f.winfo_width()-30);banner.configure(wraplength=width);explanation.configure(wraplength=width)
    f.bind("<Configure>",resize);language_control.bind("<<ComboboxSelected>>",lambda _:render())
    def close():
        if state["busy"]:status.set(T("Please wait for the local operation to finish.","請等待本機作業結束。"))
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    render();busy(False);root.mainloop();return 0
