"""Der echte Fahrplan (server/uebung_plan.py) in der Welt des Zeitraffers.

Auf dem Server weckt systemd das Skript zu jeder Zeile des Plans, hier weckt es die künstliche Uhr. Alles, was nur Dateien anfasst (Einsatz und
Taktik umstellen, Freigeben, Notizen), läuft unverändert. Ersetzt wird, was es hier nicht gibt: systemd, der zweite Benutzer, das Netz
des Dienstes und das Dashboard über HTTP. „Neustart“ und „Netz weg“ warten auf dem Server bis zu einer Stunde. Hier merken sie sich nur
etwas vor, und lauf.py lässt es geschehen, wenn es so weit ist."""
from __future__ import annotations

import importlib.util
import re
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from sim.etf_papier import xetra_offen

WURZEL = Path(__file__).resolve().parents[2]
PLAENE = {"echt": WURZEL / "server" / "uebung_plan.csv", "halten": WURZEL / "server" / "uebung_plan_halten.csv"}
TAGE = 20                       # so viele Handelstage dauert der Übungslauf


def lade():
    """Das Skript gehört zu keinem Paket, auf dem Server liegt es als einzelne Datei."""
    spec = importlib.util.spec_from_file_location("uebung_plan", WURZEL / "server" / "uebung_plan.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def plantage(text: str) -> list[date]:
    """Die 20 Handelstage, für die der Plan geschrieben ist, ab seinem ersten Datum."""
    tag, tage = min(date.fromisoformat(z) for z in re.findall(r"^(\d{4}-\d\d-\d\d) ", text, re.M)), []
    while len(tage) < TAGE:
        if xetra_offen(tag):
            tage.append(tag)
        tag += timedelta(days=1)
    return tage


def verschieben(text: str, tage: list[date]) -> str:
    """Derselbe Plan für andere Tage: Aus Handelstag n des Plans wird tage[n - 1], die Uhrzeit bleibt. Ein Punkt an einem Tag ohne Handel
    ist ein Fehler im Plan."""
    neu = {str(alt): str(tag) for alt, tag in zip(plantage(text), tage, strict=True)}

    def tausche(treffer: re.Match) -> str:
        if treffer[0] not in neu:
            raise ValueError(f"Der Plan hat einen Punkt am {treffer[0]}, das ist keiner seiner {TAGE} Handelstage")
        return neu[treffer[0]]
    return re.sub(r"^\d{4}-\d\d-\d\d(?= )", tausche, text, flags=re.M)


@contextmanager
def in_der_nachgebauten_welt(plan, lauf):
    """Setzt die Ersatzteile ein und nimmt sie danach wieder heraus. lauf: der Zeitraffer aus lauf.py."""
    def als_bot(befehl: str, *rest: str) -> str:
        """Auf dem Server ruft sich das Skript hier noch einmal selbst auf, als Benutzer des Bots. Die Antwort ist dieselbe."""
        try:
            return {"umstellen": lambda: plan.umstellen(*rest, plan.jetzt(), xetra_offen), "freigeben": lambda: plan.freigeben(plan.jetzt()),
                    "knopf": plan.knopf}[befehl]()
        except SystemExit as exc:
            raise RuntimeError(str(exc)) from None

    def bot(weg: str, inhalt: dict | None = None, hoechstens_s: float = 15) -> dict:
        return lauf.dashboard(weg, inhalt)

    ersatz = dict(BASIS=lauf.basis, BOT=lauf.bot_ordner, ERLEDIGT=lauf.basis / "erledigt.csv", jetzt=lauf.berlin, als_bot=als_bot, bot=bot,
                  prozess=lambda: "1", time=SimpleNamespace(monotonic=lauf.uhr.monotonic, sleep=lauf.uhr.sleep),
                  neustart=lauf.neustart_vormerken, netz_weg=lauf.netz_ausschalten)
    alt = {name: getattr(plan, name) for name in ersatz}
    for name, neu in ersatz.items():
        setattr(plan, name, neu)
    try:
        yield plan
    finally:
        for name, wert in alt.items():
            setattr(plan, name, wert)
