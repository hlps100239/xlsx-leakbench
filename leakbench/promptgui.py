"""Local-only, explicit prompt + AI reply exchange, with optional encrypted vault."""
from __future__ import annotations

def open_prompt(parent, language="en"):
    import tkinter as tk
    from tkinter import ttk, filedialog, simpledialog, messagebox
    from .prompt_tokens import mask_text
    from .token_vault import TokenVault
    def T(en, zh):
        return zh if language == "zh-TW" else en
    window = tk.Toplevel(parent)
    window.title(T("LeakBench | local prompt and reply", "LeakBench｜本機 Prompt 與回覆"))
    window.geometry("920x680")
    window.minsize(680, 500)
    state = {"vault": TokenVault(), "known": [], "saved": False, "outbound": None}
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=T("1 Paste original → 2 Tokenize → 3 Manually send only the checked result",
                            "1 貼原文 → 2 代碼化 → 3 手動傳送檢查後的結果"), font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
    ttk.Label(frame, text=T("Offline; no provider interception. Do not use passwords/API keys in the reversible flow. Context may identify you; keep vault and restored text private.",
                            "全程本機、不攔截 AI 服務。請勿在可逆流程中使用密碼或 API 金鑰。上下文仍可能揭露身分；對照檔及還原文字不可上傳。"),
              wraplength=820).pack(anchor="w", pady=(4,7))
    input_label=ttk.Label(frame,text=T("Original prompt, or pasted AI reply for restoration","原始 Prompt，或等待還原的 AI 回覆"))
    input_label.pack(anchor="w")
    source=tk.Text(frame,height=7,wrap="word",undo=False);source.pack(fill="both",expand=True)
    ttk.Label(frame,text=T("Local result (copy only the pseudonymized outbound result to your AI)", "本機結果（只把已代碼化的外送文字複製到 AI）")).pack(anchor="w",pady=(6,0))
    result=tk.Text(frame,height=7,wrap="word",undo=False,state="disabled");result.pack(fill="both",expand=True)
    banner=tk.StringVar(value=T("A fresh in-memory session is ready. Save a vault to restore after closing.", "新的記憶體工作階段已建立；若關閉後仍要還原，請保存對照檔。"))
    ttk.Label(frame,textvariable=banner,wraplength=820).pack(anchor="w",pady=(5,4))
    first=ttk.Frame(frame);first.pack(fill="x",pady=3)
    second=ttk.Frame(frame);second.pack(fill="x",pady=3)
    def show_output(text, *, outbound=False):
        state["outbound"]=text if outbound else None
        result.configure(state="normal");result.delete("1.0","end");result.insert("1.0",text);result.configure(state="disabled")
        copy_out.configure(state="normal" if outbound else "disabled")
    def add_target():
        value=simpledialog.askstring(window.title(),T("Exact known value to include (not shown in the report)","補充確切已知值（不出現在報告）"),show="*",parent=window)
        if value and value not in state["known"]:
            state["known"].append(value)
            banner.set(T("Exact target added. Total: ","已補充已知值，數量：")+str(len(state["known"])))
    def mask():
        show_output("")
        try:
            masked=mask_text(source.get("1.0","end-1c"),state["vault"],state["known"])
            show_output(masked.text,outbound=True)
            state["saved"]=False if masked.masked_occurrences else state["saved"]
            banner.set(T(f"Tokenized {masked.masked_occurrences} detected occurrences. Review remaining content before sharing. Save vault for future restore.",
                         f"已代碼化 {masked.masked_occurrences} 個偵測位置；分享前請人工審查剩餘文字，之後需還原請先保存對照檔。"))
        except Exception:
            banner.set(T("Refused: unsupported, ambiguous, malformed or remaining candidate. No outbound text shown.",
                         "已拒絕：不支援、歧義、格式異常或仍有殘留候選。沒有顯示外送文字。"))
    def restore():
        show_output("")
        try:
            restored=state["vault"].restore(source.get("1.0","end-1c"))
            if not restored.complete:
                risky=getattr(restored,"risky_count",0);unused=getattr(restored,"unused_count",0)
                banner.set(T(f"Unresolved: {restored.unknown_count} unknown, {restored.malformed_count} malformed, {risky} risky; {unused} unused. No local restored copy shown.",
                             f"無法完整還原：未知 {restored.unknown_count}、異常 {restored.malformed_count}、高風險 {risky}、未使用 {unused}。未顯示還原副本。"))
                return
            show_output(restored.text)
            summary=restored.summary()
            repeated=summary.get("repeated_count",summary.get("duplicate_count",0)); unused=summary.get("unused_count",0)
            banner.set(T(f"PRIVATE RESULT: restored {restored.restored_count} exact tokens; {repeated} repeated, {unused} unused. Contains original private values — do NOT upload.",
                         f"私密結果：還原 {restored.restored_count} 個完整代碼，重複 {repeated}、未使用 {unused}。含原始個資，不得上傳。"))
        except Exception:
            banner.set(T("Restore refused. Confirm the correct local vault and intact token syntax.","還原被拒絕。請確認使用正確對照檔且代碼完整。"))
    def save():
        from pathlib import Path
        path=filedialog.asksaveasfilename(parent=window,title=T("New local non-synced vault (never upload)","新增本機非同步對照檔（不可上傳）"),initialdir=str(Path.home()),defaultextension=".lbvault",filetypes=[("Encrypted vault","*.lbvault")])
        if not path:return
        pwd=simpledialog.askstring(window.title(),T("Vault passphrase (at least 12 characters)","對照檔密碼（至少 12 個字元）"),show="*",parent=window)
        if pwd is None:return
        again=simpledialog.askstring(window.title(),T("Repeat passphrase","再輸入一次密碼"),show="*",parent=window)
        if not pwd or len(pwd)<12 or pwd!=again:
            banner.set(T("Passphrases must match and have at least 12 characters.","密碼須一致且至少 12 字元。"));return
        try:
            state["vault"].save(path,pwd);state["saved"]=True
            banner.set(T("Encrypted vault saved. Keep it separate; save to a new file after adding more mappings.",
                         "加密對照檔已儲存。請分開私存；新增代碼後請另存新檔。"))
        except Exception:
            banner.set(T("Vault not saved. Check new path, passphrase and optional crypto dependency.","未儲存對照檔。檢查新路徑、密碼及選用加密套件。"))
    def load():
        path=filedialog.askopenfilename(parent=window,title=T("Open private encrypted vault","開啟私密加密對照檔"),filetypes=[("Encrypted vault","*.lbvault")])
        if not path:return
        if not messagebox.askyesno(window.title(),T("Replace current in-memory mapping only? Unsaved mapping will be lost.","替換目前記憶體中的對照資料？未儲存的對照資料將遺失。"),parent=window):return
        pwd=simpledialog.askstring(window.title(),T("Vault passphrase","對照檔密碼"),show="*",parent=window)
        if pwd is None:return
        try:
            state["vault"]=TokenVault.load(path,pwd);state["known"]=[];state["saved"]=True
            show_output("")
            banner.set(T("Local vault loaded. Paste an AI reply, then choose restore.","本機對照檔已開啟。貼上 AI 回覆後按還原。"))
        except Exception:
            banner.set(T("Vault could not be opened. Wrong passphrase, invalid file or unavailable crypto.","無法開啟對照檔。請確認密碼、檔案與加密套件。"))
    def clear():
        if not messagebox.askyesno(window.title(),T("Clear this local session? Unsaved mapping will be lost.","清除本機工作階段？未儲存的對照資料將遺失。"),parent=window):return
        source.delete("1.0","end");show_output("");state.update(vault=TokenVault(),known=[],saved=False)
        banner.set(T("Visible fields and session reference cleared; no guarantee of memory zeroization.","已清除畫面及工作階段參照；不保證記憶體完全抹除。"))
    def copy_outbound():
        if state["outbound"] is None:return
        if not messagebox.askyesno(window.title(),T("Copy the pseudonymized outbound text? Clipboard history/sync and remaining context are outside this app’s control.","複製代碼化外送文字？剪貼簿歷史、同步及剩餘上下文不在程式控制之內。"),parent=window):return
        window.clipboard_clear()
        window.clipboard_append(state["outbound"])
        banner.set(T("Pseudonymized text copied. Review it before sending to any AI.","已複製代碼化文字。傳給 AI 前請人工審查。"))
    def close():
        if len(state["vault"]) and not state["saved"] and not messagebox.askyesno(window.title(),T("This session contains unsaved mappings. Closing loses them and prevents future restoration. Close anyway?","本工作階段含未儲存的對照資料。關閉將遺失對照且無法還原。確定關閉？"),parent=window):return
        window.destroy()
    window.protocol("WM_DELETE_WINDOW",close)
    ttk.Button(first,name="promptmask",text=T("Tokenize prompt","代碼化 Prompt"),command=mask).pack(side="left",padx=(0,6))
    ttk.Button(first,name="prompttarget",text=T("Add exact target","補充已知值"),command=add_target).pack(side="left",padx=(0,6))
    ttk.Button(first,name="promptrestore",text=T("Restore reply locally","本機還原回覆"),command=restore).pack(side="left")
    copy_out=ttk.Button(first,name="promptcopy",text=T("Copy outbound…","複製外送文字…"),command=copy_outbound,state="disabled");copy_out.pack(side="right")
    ttk.Button(second,name="vaultsave",text=T("Save encrypted vault…","儲存加密對照檔…"),command=save).pack(side="left",padx=(0,6))
    ttk.Button(second,name="vaultload",text=T("Load encrypted vault…","開啟加密對照檔…"),command=load).pack(side="left",padx=(0,6))
    ttk.Button(second,name="promptclear",text=T("Clear session…","清除工作階段…"),command=clear).pack(side="right")
    return window
