"""Windows portable GUI entry point; synthetic self-test is explicit."""
import os
import sys

def _selftest(stage, marker):
    # New file only. Contains fixed synthetic test phase names and exception type,
    # never input values, paths, mappings, tracebacks or arbitrary exception text.
    with open(marker, "x", encoding="ascii") as log:
        def record(name):
            log.write(name+"\n");log.flush()
        try:
            record("BEGIN "+stage)
            if stage in {"xlsx-en", "xlsx-zh"}:
                from quick_gui_smoke import run
                run(quiet=True, language="zh-TW" if stage=="xlsx-zh" else "en",
                    with_known=stage=="xlsx-zh", progress=record)
            elif stage in {"docx", "pptx", "pdf", "prompt"}:
                from portable_multiformat_smoke import run
                run(formats=() if stage=="prompt" else (stage,),
                    prompt=stage=="prompt", progress=record)
            else:
                raise ValueError("Unknown synthetic stage")
            record("PASS "+stage)
        except BaseException as exc:
            record("FAIL "+type(exc).__name__)
            # A failed GUI smoke can leave a non-daemon worker alive. Do not let
            # PyInstaller open an unhandled exception dialog or hang cleanup.
            os._exit(1)
    return 0

if __name__ == "__main__":
    if sys.argv[1:] == ["--pdf-worker"]:
        from leakbench.pdf_format import _worker
        _worker()
        raise SystemExit(0)
    if len(sys.argv)==4 and sys.argv[1]=="--self-test" and sys.argv[2] in {"xlsx-en","xlsx-zh","docx","pptx","pdf","prompt"}:
        raise SystemExit(_selftest(sys.argv[2],sys.argv[3]))
    from leakbench.gui import main
    raise SystemExit(main())
