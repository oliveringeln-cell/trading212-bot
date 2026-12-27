"""Kerzen-Archiv. Befehle: holen [--voll] | bestand  (Details in sim/kerzen/archiv.py)"""
from __future__ import annotations

import json
import sys


def main(argv: list[str]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    from sim.kerzen import archiv
    cmd = argv[0] if argv else ""
    if cmd == "holen":
        print(json.dumps(archiv.holen(voll="--voll" in argv), indent=1, ensure_ascii=False))
    elif cmd == "bestand":
        print(json.dumps(archiv.bestand(), indent=1, ensure_ascii=False))
    else:
        print(archiv.__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
