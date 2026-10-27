"""python -m datahub [tick|backfill|health|loop|test]"""
import json
import sys
import time

from datahub.hub import Hub


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "loop"
    hub = Hub()
    if cmd == "backfill":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else None
        print(hub.backfill(n))
    elif cmd == "tick":
        print(hub.tick())
    elif cmd == "health":
        print(json.dumps(hub.health(), indent=2, ensure_ascii=False))
    elif cmd == "loop":
        while True:
            try:
                print(time.strftime("%F %T"), hub.tick(), flush=True)
            except Exception as exc:  # nie sterben
                print("tick-fehler:", exc, flush=True)
            time.sleep(60)


main()
