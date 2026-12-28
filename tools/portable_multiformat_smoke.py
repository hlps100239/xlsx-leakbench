"""Synthetic Windows frozen-app smoke for new format adapters and local vault.
No real user files, model providers, external programs or network calls.
"""
from __future__ import annotations
import tempfile
import time
from pathlib import Path
import zipfile
from unittest.mock import patch

TARGET="fixture-smoke@example.invalid"
CONTROL="ordinary control text"


def office_fixture(path):
    from leakbench import office_formats as office
    fmt=path.suffix[1:]
    main,ns,local,ctype=office.MAIN[fmt]
    rel=f'<Relationships xmlns="{office.REL}"><Relationship Id="rId1" Type="{office.RT}officeDocument" Target="{main}"/></Relationships>'
    parts={"_rels/.rels":rel}
    types=f'<Types xmlns="{office.CT}"><Default Extension="xml" ContentType="application/xml"/><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/{main}" ContentType="{ctype}"/>'
    if fmt=="docx":
        parts[main]=(f'<w:document xmlns:w="{office.W}"><w:body><w:p><w:r><w:t>{TARGET}</w:t></w:r></w:p>'
                     f'<w:p><w:r><w:t>{CONTROL}</w:t></w:r></w:p><w:sectPr/></w:body></w:document>')
    else:
        parts[main]=f'<p:presentation xmlns:p="{office.P}" xmlns:r="{office.RT[:-1]}"><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
        parts["ppt/_rels/presentation.xml.rels"]=(f'<Relationships xmlns="{office.REL}"><Relationship Id="rId1" Type="{office.RT}slide" Target="slides/slide1.xml"/></Relationships>')
        parts["ppt/slides/slide1.xml"]=(f'<p:sld xmlns:p="{office.P}" xmlns:a="{office.A}"><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{TARGET}</a:t></a:r></a:p><a:p><a:r><a:t>{CONTROL}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        types+='<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
    parts["[Content_Types].xml"]=types+"</Types>"
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in parts.items():z.writestr(name,data)


def pdf_fixture(path):
    # Independent minimal ASCII PDF writer; does not use LeakBench's reconstruction.
    payload=f"BT /F1 12 Tf 1 0 0 1 40 700 Tm ({TARGET}) Tj 1 0 0 1 40 675 Tm ({CONTROL}) Tj ET\n".encode("ascii")
    objects=[
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 595 842] /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(payload)} >>\nstream\n".encode()+payload+b"endstream",
    ]
    raw=bytearray(b"%PDF-1.4\n")
    offsets=[]
    for i,obj in enumerate(objects,1):
        offsets.append(len(raw));raw+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    start=len(raw);raw+=f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for n in offsets:raw+=f"{n:010d} 00000 n \n".encode()
    raw+=f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    path.write_bytes(raw)


def _widgets(widget):
    yield widget
    for child in widget.winfo_children():yield from _widgets(child)


def run_gui_file(path, fmt, progress=lambda _: None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    from leakbench.quickgui import main
    from leakbench.document_workflow import scan
    original=path.read_bytes()
    root=tk.Tk();root.withdraw()
    state={"phase":0,"ok":False};limit=time.monotonic()+75
    before=set(path.parent.glob("protected-*."+fmt))
    def tick():
        try:
            if time.monotonic()>limit:raise TimeoutError("multi-format GUI smoke deadline")
            buttons={w.winfo_name():w for w in _widgets(root) if isinstance(w,ttk.Button)}
            if not {"choose","protect"}<=buttons.keys():
                root.after(50,tick);return
            if state["phase"]==0:
                progress("GUI_SELECT");buttons["choose"].invoke();state["phase"]=1
            elif state["phase"]==1 and not buttons["protect"].instate(["disabled"]):
                progress("GUI_MASK");buttons["protect"].invoke();state["phase"]=2
            elif state["phase"]==2 and not buttons["protect"].instate(["disabled"]):
                outs=set(path.parent.glob("protected-*."+fmt))-before
                assert len(outs)==1
                out=outs.pop()
                assert original==path.read_bytes()
                assert scan(out,[("synthetic-test",TARGET)]).report["status"]=="NO_MATCHES_IN_SCOPE"
                progress("GUI_VERIFIED");state["ok"]=True;root.destroy();return
            root.after(60,tick)
        except Exception as exc:
            state["error"]=type(exc).__name__;progress("GUI_FAIL_"+type(exc).__name__);root.destroy()
    def callback_failed(exc_type, *_):
        progress("TK_CALLBACK_FAIL_"+exc_type.__name__);root.destroy()
    root.report_callback_exception=callback_failed
    root.after(100,tick)
    with patch("tkinter.Tk",return_value=root),patch.object(filedialog,"askopenfilename",return_value=str(path)),patch.object(messagebox,"askyesno",return_value=True),patch.object(messagebox,"showwarning",side_effect=AssertionError("unexpected synthetic warning")):
        main("zh-TW")
    assert state["ok"],state


def run(*, gui=True, formats=("docx","pptx","pdf"), prompt=True, progress=lambda _: None):
    from leakbench.token_vault import TokenVault,TOKEN_RE
    from leakbench.document_workflow import scan,protect
    from leakbench.prompt_tokens import mask_text
    from leakbench.promptgui import open_prompt
    import gc
    with tempfile.TemporaryDirectory(prefix="leakbench-portable-privacy-") as d:
        directory=Path(d)
        for fmt in formats:
            path=directory/("input."+fmt)
            (pdf_fixture if fmt=="pdf" else office_fixture)(path)
            original=path.read_bytes()
            progress("API_SCAN_"+fmt);preview=scan(path)
            progress("API_TOKENIZE_"+fmt);tokenized=protect(preview,action="tokenize",lossy=fmt=="pdf",output_dir=directory,
                              vault_path=directory/(fmt+".lbvault"),password="synthetic portable smoke passphrase")
            assert tokenized["status"]=="VERIFIED_COPY_CREATED",tokenized
            progress("API_VAULT_LOAD_"+fmt);vault=TokenVault.load(directory/(fmt+".lbvault"),"synthetic portable smoke passphrase")
            assert len(vault)>0
            copy=directory/tokenized["output_name"]
            if fmt=="pdf":
                from pypdf import PdfReader
                text=" ".join(p.extract_text() or "" for p in PdfReader(copy).pages)
            else:
                with zipfile.ZipFile(copy) as z:
                    text=" ".join(z.read(n).decode("UTF-8",errors="replace") for n in z.namelist())
            assert TARGET not in text and CONTROL in text
            assert any(vault.restore(token.group()).text==TARGET for token in TOKEN_RE.finditer(text))
            assert original==path.read_bytes()
            progress("API_VERIFIED_"+fmt)
            if gui: run_gui_file(path,fmt,progress)
            gc.collect()
        if not prompt: return 0
        if not gui:
            vault=TokenVault();masked=mask_text("Contact "+TARGET,vault)
            assert TARGET not in masked.text and vault.restore(masked.text).text=="Contact "+TARGET
            return 0
        import tkinter as tk
        from tkinter import ttk
        root=tk.Tk();root.withdraw()
        progress("PROMPT_GUI_OPEN")
        window=open_prompt(root,language="zh-TW")
        root.update()
        widgets=list(_widgets(window))
        buttons={w.winfo_name():w for w in widgets if isinstance(w,ttk.Button)}
        texts=[w for w in widgets if isinstance(w,tk.Text)]
        assert len(texts)==2
        source,result=texts
        original="Contact "+TARGET
        progress("PROMPT_MASK");source.insert("1.0",original);buttons["promptmask"].invoke()
        masked=result.get("1.0","end-1c")
        assert TOKEN_RE.search(masked) and TARGET not in masked
        progress("PROMPT_RESTORE");source.delete("1.0","end");source.insert("1.0",masked);buttons["promptrestore"].invoke()
        assert result.get("1.0","end-1c")==original
        assert buttons["promptcopy"].instate(["disabled"])
        progress("PROMPT_VERIFIED");window.destroy();root.destroy()
    return 0

if __name__=="__main__":
    import sys
    raise SystemExit(run(gui="--api-only" not in sys.argv))
