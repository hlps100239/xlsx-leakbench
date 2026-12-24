"""Windows portable GUI entry point; synthetic self-test is explicit."""
import sys
if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        from quick_gui_smoke import run
        run(quiet=True)
        run(quiet=True,language="zh-TW",with_known=True)
        raise SystemExit(0)
    from leakbench.gui import main
    raise SystemExit(main())
