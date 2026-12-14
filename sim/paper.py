"""Platzhalter fuer die Papier-Simulation.

Laeuft auf dem Server als Dienst `tradebot-sim` mit `python -m sim.paper loop`.
Bis der Head of Simulation die Taktiken liefert, schreibt diese Fassung nur
alle 5 Minuten ein Lebenszeichen nach sim/data/heartbeat.txt.
"""
import sys
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def loop() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    while True:
        (DATA / "heartbeat.txt").write_text(time.strftime("%F %T") + " Platzhalter laeuft, noch keine Taktiken\n")
        print(time.strftime("%F %T"), "sim-platzhalter: warte auf Taktiken", flush=True)
        time.sleep(300)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "loop"
    if cmd == "loop":
        loop()
    else:
        print("Platzhalter: nur 'loop' verfuegbar")
