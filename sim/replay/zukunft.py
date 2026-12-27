"""Zukunftsblick-Test auf echten Kursen: Der Bot darf nichts wissen, was erst später passiert.

Drei Läufe mit demselben Beginn. Bis zum Stichtag müssen alle Orders gleich sein:
  1. normal, mit Kursen bis nach dem Stichtag
  2. die Kurse enden mit dem Stichtag
  3. ab Stichtag 12:00 New York laufen alle Kurse völlig anders weiter (jeder Titel springt um -40 bis +40 %)
"""
from __future__ import annotations

import datetime as dt

from sim.replay.kurse import NY
from sim.replay.lauf import Plan, parallel, plan_kopie


def orders_bis(erg: dict, ts: float) -> list[tuple]:
    return [(o["ts"], o["titel"], o["art"], o["menge"], o["limit"], o["stop"]) for o in erg["orders"] if o["ts"] < ts]


def pruefe(grund: Plan, stichtag: str, prozesse: int = 3) -> tuple[bool, str]:
    tag = dt.date.fromisoformat(stichtag)
    mittag = dt.datetime(tag.year, tag.month, tag.day, 12, tzinfo=NY).timestamp()
    abend = dt.datetime(tag.year, tag.month, tag.day, 17, tzinfo=NY).timestamp()
    plaene = [plan_kopie(grund, name="normal", ordner=grund.ordner + "/normal"),
              plan_kopie(grund, name="abgeschnitten", bis=stichtag, ordner=grund.ordner + "/abgeschnitten"),
              plan_kopie(grund, name="zukunft_anders", zukunft_anders_ab=mittag, ordner=grund.ordner + "/zukunft_anders")]
    erg = parallel(plaene, prozesse)
    for e in erg:
        if e.get("fehler"):
            raise RuntimeError(f"{e['name']}: {e['fehler']}\n{e['spur']}")
    normal, kurz, anders = erg
    a, b = orders_bis(normal, abend), orders_bis(kurz, abend)
    c, d = orders_bis(normal, mittag), orders_bis(anders, mittag)
    danach = orders_bis(normal, 9e18)[len(c):] != orders_bis(anders, 9e18)[len(d):]
    ok = a == b and c == d and len(a) > 0
    z = [f"# Zukunftsblick-Test, Stichtag {stichtag}", "", f"Lauf von {grund.von} bis {grund.bis}.", "",
         "| Probe | Orders davor | gleich |", "|---|---|---|",
         f"| Kurse enden mit dem Stichtag | {len(a)} / {len(b)} | {'ja' if a == b else 'NEIN'} |",
         f"| Kurse laufen ab 12:00 New York anders weiter | {len(c)} / {len(d)} | {'ja' if c == d else 'NEIN'} |", "",
         f"Gegenprobe: Nach dem Stichtag sind die Orders {'verschieden, wie erwartet' if danach else 'trotzdem gleich (Stichtag ohne Aussage)'}."]
    if not a:
        z.append("Vor dem Stichtag gab es keine Order: anderen Stichtag wählen.")
    z.append(f"\n**{'Bestanden' if ok else 'NICHT bestanden'}.**")
    return ok, "\n".join(z) + "\n"
