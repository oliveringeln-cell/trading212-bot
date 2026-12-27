import sys

from sim.tagesziel import __doc__ as HILFE


def main(argv: list[str]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "backtest":
        from sim.tagesziel.backtest import main as bt
        bt(argv)
    elif cmd in ("loop", "probe", "status", "report", "stop"):
        from sim.tagesziel import paper
        paper.main(argv)
    else:
        print(HILFE)


main(sys.argv)
