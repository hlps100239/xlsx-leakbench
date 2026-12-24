"""Optional local desktop front-end; no network, telemetry or subprocesses.

The UI deliberately renders a count/status summary rather than any source value,
identifier, input-provided path, exception text or raw OCR output.
"""
from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

_STATUS = {"LEAK", "CLEAN", "INCOMPLETE", "MALFORMED", "UNSUPPORTED",
           "SANITIZED", "REFUSED", "MATCHES_FOUND", "NO_MATCHES_IN_SCOPE",
           "RISKS_PRESENT", "BLOCKED", "DATA_ONLY_EXPORTED"}
_REASONS = {
    "ambiguous_header_candidate_requires_opt_in", "ambiguous_or_unsupported_values",
    "formula_cache_or_formula_requires_review", "formula_requires_review", "input_changed_during_processing",
    "input_has_uninspected_or_unsupported_parts", "input_size_limit", "input_structure_validation_failed",
    "input_read_limit", "known_value_scan_incomplete", "legacy_residual_verification_failed",
    "output_automatic_verification_failed", "output_known_verification_incomplete", "output_structure_validation_failed",
    "private_key_requires_manual_review", "sanitize_match_budget", "sensitive_part_name_requires_review",
    "sensitive_value_remains_in_unsupported_surface", "typed_custom_property_requires_review", "unsafe_xml",
    "unsupported_non_xml_part", "unsupported_xml_encoding", "safe_copy_failed", "TIME_LIMIT", "EVENT_LIMIT",
    "FILE_SIZE_LIMIT", "ZIP_DIRECTORY_LIMIT", "GLOBAL_DECOMPRESSED_LIMIT", "XML_ELEMENT_LIMIT", "TEXT_WORK_LIMIT",
    "INPUT_UNREADABLE", "INVALID_INPUT_OR_CONFIG",
}


def _summary(operation, r):
    status = r.get("verdict", r.get("status"))
    status = status if status in _STATUS else "INCOMPLETE"
    summary = {"operation": operation, "status": status,
               "scope": "Local checks only; no detected match is not a universal privacy guarantee."}
    for k in ("exit_code", "candidate_values", "parts_parsed", "opaque_parts", "selected_values",
              "residual_count", "match_locations", "gap_count", "risk_count", "known_match_locations", "opaque_match_locations"):
        if type(r.get(k)) is int: summary[k] = r[k]
    for k in ("coverage_complete", "scope_incomplete", "release_blocked", "output_created", "temporary_cleanup_failed", "known_values_verification_requested", "lossy", "empty_export", "ordinary_value_roundtrip"):
        if type(r.get(k)) is bool: summary[k] = r[k]
    if isinstance(r.get("findings"), list): summary["known_match_locations"] = len(r["findings"])
    # Only enum-like, engine-owned reason codes; never render arbitrary exception text.
    reason = r.get("reason", r.get("stop_reason"))
    if isinstance(reason, str): summary["reason_code"] = reason if reason in _REASONS else "REVIEW_REQUIRED"
    if operation == "data-only":
        summary["scope"] = "Explicitly lossy data-only view; hidden, styled/ambiguous cells, formulas, caches, charts and metadata are omitted. Unknown PII may remain."
        counts=r.get("counts",{})
        keys={"hidden_sheets_omitted","chartsheets_omitted","unparsed_source_parts_omitted","hidden_columns_omitted","hidden_rows_omitted","hidden_grid_cells_omitted","formula_cells_omitted","metadata_dependent_cells_omitted","cache_error_or_date_cells_omitted","empty_cells_omitted","formatted_cells_omitted","encoded_or_link_text_cells_omitted","unsupported_text_cells_omitted","merged_interior_cells_omitted","active_filter_cells_omitted","formula_range_cells_omitted","sensitive_columns_omitted","adjacent_text_cells_omitted","sensitive_column_cells_omitted","sensitive_cells_omitted","retained_visible_cells","visible_cells_exported","output_cells","visible_sheets_exported","original_parts_copied","ambiguous_default_visibility_sheets_emptied","visual_or_table_visibility_sheets_emptied","external_relationships_omitted"}
        if isinstance(counts,dict):summary["counts"]={k:v for k,v in counts.items() if k in keys and type(v) is int}
    if operation == "sanitize" and not summary.get("output_created", False):
        summary["scope"] = "No verified output was created. Review the reported coverage/unsupported condition; the source was not edited."
    return summary


def run_action(operation, source, *, values_file=None, output=None, known_only=False, ocr=False,
               columns=None, inferred_columns=True, allow_ambiguous=False, clear_stale_constant_cache=False, allow_lossy=False):
    """Headless/testable application controller. Never return source-controlled data."""
    try:
        from .verify import load_values, verify
        from .discovery import discover, parse_columns
        from .sanitize import sanitize_copy
        from .opaque import inspect_opaque, local_auto_detector
        from .guard import guard
        from .data_only import export_data_only
        values = load_values(values_file) if values_file else None
        selected_columns = parse_columns(columns.split(",")) if columns and columns.strip() else None
        if operation == "risk":
            from .risk import grade
            return grade(source, values, ocr=ocr, columns=selected_columns, inferred_columns=inferred_columns, locations=True)
        if operation == "guard": r = guard(source,values,ocr=ocr,columns=selected_columns,inferred_columns=inferred_columns)
        elif operation == "discover": r = discover(source, columns=selected_columns, inferred_columns=inferred_columns)
        elif operation == "verify":
            if not values: raise ValueError("missing values")
            r = verify(source, values, strict=True)
        elif operation == "sanitize":
            if not output or Path(source).resolve() == Path(output).resolve(): raise ValueError("new output required")
            if known_only and not values: raise ValueError("missing values")
            r = sanitize_copy(source, output, values, auto=not known_only, columns=selected_columns,
                             inferred_columns=inferred_columns, allow_ambiguous=allow_ambiguous,
                             clear_stale_constant_cache=clear_stale_constant_cache)
        elif operation == "data-only":
            if not allow_lossy or not output or Path(source).resolve() == Path(output).resolve():
                return {"operation":"data-only","status":"INPUT_ERROR","exit_code":3,"scope":"Choose a new output and explicitly opt in to the lossy data-only export."}
            r=export_data_only(source,output,values,columns=selected_columns)
        elif operation == "opaque":
            r = inspect_opaque(source, values or (), detector=None if known_only else local_auto_detector, ocr=ocr)
        else: raise ValueError("invalid operation")
        return _summary(operation, r)
    except Exception:
        return {"operation": operation if operation in {"guard", "discover", "verify", "sanitize", "opaque", "data-only", "risk"} else "unknown",
                "status": "INPUT_ERROR", "exit_code": 3,
                "scope": "No result available. Check the file, mode, values list, and new output location."}


def advanced_main():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog
        root = tk.Tk()
    except Exception:
        print("Desktop UI unavailable. Use python -m leakbench --help.")
        return 2
    root.title("XLSX-LeakBench | Local privacy review")
    root.geometry("850x700")
    root.minsize(760, 640)
    frame = ttk.Frame(root, padding=18); frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="XLSX-LeakBench", font=("TkDefaultFont", 18, "bold")).pack(anchor="w")
    ttk.Label(frame, text="Offline workbook privacy checks. No upload, telemetry or LLM calls.").pack(anchor="w", pady=(2,12))
    source = tk.StringVar(); values = tk.StringVar(); output = tk.StringVar()
    mode = tk.StringVar(value="guard"); known_only = tk.BooleanVar(value=False); ocr = tk.BooleanVar(value=False)
    columns = tk.StringVar(); inferred=tk.BooleanVar(value=True); ambiguous=tk.BooleanVar(value=False); stale=tk.BooleanVar(value=False); lossy=tk.BooleanVar(value=False)
    selector = ttk.Frame(frame); selector.pack(fill="x"); selector.columnconfigure(1, weight=1)
    def field(i, label, state, chooser):
        ttk.Label(selector, text=label).grid(row=i, column=0, sticky="w", padx=(0,8), pady=5)
        ttk.Entry(selector, textvariable=state, state="readonly").grid(row=i, column=1, sticky="ew", pady=5)
        ttk.Button(selector, text="Choose…", command=chooser).grid(row=i, column=2, padx=(8,0), pady=5)
    def choose_source():
        f = filedialog.askopenfilename(filetypes=[("Excel workbooks", "*.xlsx"), ("All files", "*")]);
        if f: source.set(f); output.set("")
    def choose_values():
        f = filedialog.askopenfilename(filetypes=[("Private values JSON", "*.json")]);
        if f: values.set(f)
    def choose_output():
        f = filedialog.asksaveasfilename(defaultextension=".xlsx",filetypes=[("New Excel workbook", "*.xlsx")]);
        if f: output.set(f)
    field(0,"Workbook",source,choose_source); field(1,"Known values (optional)",values,choose_values); field(2,"New output",output,choose_output)
    options = ttk.Frame(frame); options.pack(fill="x",pady=12)
    ttk.Label(options,text="Mode:").pack(side="left",padx=(0,6))
    ttk.Combobox(options,textvariable=mode,values=("guard","risk","discover","verify","sanitize","opaque","data-only"),state="readonly",width=18).pack(side="left")
    ttk.Label(options,text="guard = combined pre-share check").pack(side="left",padx=10)
    check = ttk.Frame(frame); check.pack(fill="x")
    ttk.Checkbutton(check,text="Known-only (sanitize/opaque)",variable=known_only).pack(side="left",padx=(0,10))
    ttk.Checkbutton(check,text="Optional isolated Linux OCR (guard / opaque)",variable=ocr).pack(side="left")
    advanced = ttk.LabelFrame(frame,text="Optional discovery/sanitization policy",padding=8); advanced.pack(fill="x",pady=(9,0))
    ttk.Label(advanced,text="Explicit sensitive columns (e.g. 1:B,2:C)").grid(row=0,column=0,sticky="w")
    ttk.Entry(advanced,textvariable=columns,width=28).grid(row=0,column=1,sticky="ew",padx=8)
    advanced.columnconfigure(1,weight=1)
    ttk.Checkbutton(advanced,text="Infer recognized header labels",variable=inferred).grid(row=1,column=0,sticky="w")
    ttk.Checkbutton(advanced,text="Opt in: ambiguous name/account headers",variable=ambiguous).grid(row=1,column=1,sticky="w")
    ttk.Checkbutton(advanced,text="Opt in: clear sensitive stale cache only for safe constant formulas",variable=stale).grid(row=2,column=0,columnspan=2,sticky="w")
    ttk.Checkbutton(advanced,text="Opt in: lossy data-only export (no original formulas/layout/hidden objects)",variable=lossy).grid(row=3,column=0,columnspan=2,sticky="w")
    summary=tk.Text(frame,wrap="word",state="disabled",height=12); summary.pack(fill="both",expand=True,pady=10)
    def show(r):
        summary.configure(state="normal"); summary.delete("1.0","end"); summary.insert("end",json.dumps(r,indent=2,ensure_ascii=False)); summary.configure(state="disabled")
    status=ttk.Label(frame,text="Choose a workbook. Reports show only counts and scope.");status.pack(anchor="w")
    controls=ttk.Frame(frame);controls.pack(fill="x",pady=(5,0))
    pending=queue.Queue(); busy=False
    def done_poll():
        nonlocal busy
        try:r=pending.get_nowait()
        except queue.Empty: root.after(150,done_poll);return
        busy=False; launch.configure(state="normal");status.configure(text="Local operation finished.");show(r)
    def start():
        nonlocal busy
        if busy:return
        args=(mode.get(),source.get()); kw=dict(values_file=values.get() or None,output=output.get() or None,known_only=known_only.get(),ocr=ocr.get(),columns=columns.get(),inferred_columns=inferred.get(),allow_ambiguous=ambiguous.get(),clear_stale_constant_cache=stale.get(),allow_lossy=lossy.get())
        if not args[1]:show({"status":"INPUT_ERROR","scope":"Choose a source workbook."});return
        busy=True;launch.configure(state="disabled");status.configure(text="Checking locally; please wait…")
        threading.Thread(target=lambda: pending.put(run_action(*args,**kw)),daemon=False).start();root.after(150,done_poll)
    def close():
        if busy:status.configure(text="Wait for the local scan to finish so temporary files can be cleaned safely.")
        else:root.destroy()
    root.protocol("WM_DELETE_WINDOW",close)
    launch=ttk.Button(controls,text="Run local check",command=start);launch.pack(side="right")
    ttk.Button(controls,text="Clear known values selection",command=lambda: values.set("")).pack(side="left")
    root.mainloop(); return 0

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Local Excel privacy desktop review; a graphical Tk session is required.")
    parser.add_argument("--advanced", action="store_true", help="open advanced review and copy tools")
    parser.add_argument("--lang", choices=("en","zh-TW"), help="quick interface language (default: system locale)")
    args=parser.parse_args()
    if args.advanced: return advanced_main()
    from .quickgui import main as quick_main
    return quick_main(args.lang)

if __name__ == "__main__": raise SystemExit(main())
