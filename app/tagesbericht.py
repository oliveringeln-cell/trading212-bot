"""
Tagesmeldung: einmal am Handelstag eine kurze Nachricht, dass der Bot lebt und was er getan hat. Bleibt sie aus, stimmt etwas nicht.

Läuft als eigener kleiner Wächter-Thread (gestartet in app/main.py), NICHT im Handels-Thread: Nur so kann er auch melden, dass der
Handels-Thread hängt oder tot ist. Er liest nur (Status, Journal, ETF-Stand) und verschickt über notify() aus app/notifications.py.

  Wann:   ETF-Modus 17:45 Uhr, Swing-Modus 22:15 Uhr deutscher Zeit, nur an Handelstagen (Xetra bzw. US-Börse, app/kalender.py).
          Startet das Programm erst später am Tag, kommt die Meldung beim Start, bis Mitternacht.
  Wie oft: höchstens einmal am Tag, auch nach einem Neustart (data/tagesbericht.json merkt sich den Tag, VOR dem Versand).
  Schalter: settings "tagesbericht_enabled" (Standard aus).
  Inhalt: keine Eurobeträge, keine Stückzahlen. Die Überschrift geht aufs Handy (PUSH_URL), deshalb steht das Wichtigste dort:
          "Tagesmeldung, alles normal" oder "Tagesmeldung: WARNUNG ...".
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from app import kalender, state_file
from app.notifications import notify

logger = logging.getLogger("tagesbericht")
BERLIN = ZoneInfo("Europe/Berlin")
UHRZEIT = {"etf": (17, 45), "swing": (22, 15)}
VERALTET_MINUTEN = 15          # letzter Durchlauf älter: deutliche Warnung
PRUEF_ABSTAND_S = 60


def faellig(jetzt: datetime, modus: str, zuletzt_tag: Optional[str]) -> bool:
    """Ist die Meldung jetzt dran? jetzt: deutsche Zeit. zuletzt_tag: ISO-Datum der letzten verschickten Meldung."""
    jetzt = jetzt.astimezone(BERLIN)
    heute = jetzt.date()
    if zuletzt_tag == heute.isoformat():
        return False
    offen = kalender.xetra_offen if modus == "etf" else kalender.us_offen
    if not offen(heute):
        return False
    std, minute = UHRZEIT.get(modus, UHRZEIT["swing"])
    return (jetzt.hour, jetzt.minute) >= (std, minute)


_ZAHL_MIT_KOMMA = re.compile(r"\d[\d.,']*[.,]\d+")


def _ohne_betraege(text: str, laenge: int = 200) -> str:
    """Fehlertexte können Beträge enthalten (z. B. "Risiko=12.50 von 4321.00"). Kommazahlen werden ausgeblendet."""
    text = _ZAHL_MIT_KOMMA.sub("…", str(text)).replace("€", "").replace("EUR", "")
    return text if len(text) <= laenge else text[: laenge - 1] + "…"


def _alter_minuten(last_loop_at: Optional[str], jetzt: datetime) -> Optional[float]:
    if not last_loop_at:
        return None
    try:
        t = datetime.fromisoformat(last_loop_at)
    except (TypeError, ValueError):
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return max(0.0, (jetzt - t).total_seconds() / 60)


def _ist_heute(iso: Optional[str], heute) -> bool:
    if not iso:
        return False
    try:
        t = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(BERLIN).date() == heute


def bericht(jetzt: datetime, settings: dict, snap: dict, engine: dict, trades: list[dict], etf: Optional[dict]) -> tuple[str, str]:
    """Titel und Text der Tagesmeldung. Liest nur, was übergeben wird.
    snap:   BotState.snapshot()
    engine: {"angelegt", "thread_lebt", "ruhe_grund", "sperr_text", "kill_fehler", "journal_fehler"}
    trades: Journal-Zeilen als dict (alle oder die letzten paar Hundert)
    etf:    stand() des ETF-Modus oder None"""
    jetzt = jetzt.astimezone(BERLIN)
    heute = jetzt.date()
    warnungen: list[str] = []
    zeilen: list[str] = []

    status = str(snap.get("status") or "?")
    alter = _alter_minuten(snap.get("last_loop_at"), jetzt)
    if not engine.get("angelegt"):
        warnungen.append("Die Bot-Engine ist nicht angelegt, der Bot handelt nicht")
    elif not engine.get("thread_lebt"):
        warnungen.append(f"Der Handels-Thread läuft nicht (Status {status})")
    if alter is None:
        warnungen.append("Noch kein Durchlauf seit dem Programmstart")
    elif alter > VERALTET_MINUTEN:
        warnungen.append(f"Letzter Durchlauf vor {alter:.0f} Minuten, der Bot hängt vielleicht")
    zeilen.append(f"Status {status}, letzter Durchlauf " + ("nie" if alter is None else f"vor {alter:.0f} Min."))

    if status == "PAUSED":
        zeilen.append("Pausiert: keine neuen Käufe.")
    if status == "DAILY_LIMIT_HIT":
        zeilen.append("Tagesverlust-Grenze erreicht: keine neuen Käufe bis morgen.")
    if engine.get("sperr_text"):
        warnungen.append("Käufe gesperrt, ein Mensch muss nachsehen")
        zeilen.append("Gesperrt: " + _ohne_betraege(engine["sperr_text"]))
    elif engine.get("ruhe_grund"):
        zeilen.append("Kein Kauf, weil: " + _ohne_betraege(engine["ruhe_grund"]))
    if engine.get("kill_fehler"):
        warnungen.append("Beim Kill-Switch ging etwas schief")
        zeilen.append("Kill-Switch: " + _ohne_betraege(engine["kill_fehler"]))

    if engine.get("journal_fehler"):
        warnungen.append("Das Journal ist nicht lesbar")
    kaeufe = [t for t in trades if _ist_heute(t.get("entry_time"), heute)]
    verkaeufe = [t for t in trades if _ist_heute(t.get("exit_time"), heute)]
    if kaeufe or verkaeufe:
        teile = [f"Kauf {t.get('ticker')}" for t in kaeufe] + [f"Verkauf {t.get('ticker')} ({t.get('exit_reason') or '?'})" for t in verkaeufe]
        zeilen.append("Heute: " + ", ".join(teile))
    else:
        zeilen.append("Heute keine Orders.")

    if etf is not None:
        ziele = []
        for e in etf.get("etfs") or []:
            z = "?" if e.get("ziel_pct") is None else f"{e['ziel_pct']:g} %"
            i = "?" if e.get("ist_pct") is None else f"{e['ist_pct']:g} %"
            ziele.append(f"{e.get('etf')}: Ziel {z}, jetzt {i}")
        zeilen.append(f"ETF ({etf.get('taktik')}): " + ("; ".join(ziele) if ziele else "noch kein Ziel"))
        if etf.get("grund"):
            zeilen.append("Grund: " + _ohne_betraege(etf["grund"]))
        if etf.get("unterwegs"):
            warnungen.append("Eine ETF-Order ist noch ungeklärt")
        if etf.get("hindernis") and not engine.get("sperr_text"):
            zeilen.append("Im Weg: " + _ohne_betraege(etf["hindernis"]))

    zeilen.append(ergebnis_text(trades, snap))
    if snap.get("last_error"):
        zeilen.append("Letzter Fehler: " + _ohne_betraege(snap["last_error"]))

    if warnungen:
        titel = "Trading212-Bot: Tagesmeldung: WARNUNG, " + warnungen[0]
        zeilen = ["WARNUNG: " + "; ".join(warnungen) + "."] + zeilen
    else:
        titel = "Trading212-Bot: Tagesmeldung, alles normal"
    return titel, "\n".join(zeilen)


def ergebnis_text(trades: list[dict], snap: dict) -> str:
    """Ergebnis seit dem ersten Trade in Prozent, ohne Beträge: Summe der geschlossenen Trades geteilt durch den Kontowert ohne diese
    Summe. Ein- und Auszahlungen verfälschen die Zahl, für die Tagesmeldung genügt sie."""
    gewinn = sum(float(t["pnl_abs"]) for t in trades if t.get("status") == "closed" and t.get("pnl_abs") is not None)
    geschlossen = sum(1 for t in trades if t.get("status") == "closed")
    try:
        konto = float((snap.get("account_cash") or {}).get("total"))
    except (TypeError, ValueError):
        konto = 0.0
    if not geschlossen:
        return "Ergebnis: noch kein Trade abgeschlossen."
    basis = konto - gewinn
    if konto <= 0 or basis <= 0:
        return f"Ergebnis: {geschlossen} Trades abgeschlossen, Kontowert unbekannt."
    return f"Ergebnis seit dem ersten Trade: {gewinn / basis * 100:+.1f} % ({geschlossen} Trades abgeschlossen)."


class Waechter:
    """Prüft jede Minute, ob die Tagesmeldung dran ist. Alle Zugriffe auf den Bot kommen als Funktionen herein, damit der Wächter
    weder eine Engine anlegt noch eine Sperre des Handels-Threads braucht."""

    def __init__(self, datei: Path, settings: Callable[[], dict], daten: Callable[[dict], tuple[dict, dict, list, Optional[dict]]],
                 uhr: Callable[[], datetime] = lambda: datetime.now(BERLIN), senden: Callable[[str, str], None] = None):
        self.datei = Path(datei)
        self.settings = settings
        self.daten = daten
        self.uhr = uhr
        self.senden = senden or (lambda titel, text: notify(titel, text, sound=False))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _zuletzt(self) -> Optional[str]:
        art, inhalt = state_file.lesen(self.datei)
        if art == state_file.KAPUTT:
            # Lieber keine Meldung als jede Minute eine: Ohne lesbare Datei weiss der Waechter nicht, ob heute schon gemeldet wurde.
            return "unlesbar"
        tag = inhalt.get("tag")
        return tag if isinstance(tag, str) else None

    def pruefen(self) -> bool:
        """Ein Prüfschritt. True = Meldung verschickt."""
        settings = self.settings()
        if not settings.get("tagesbericht_enabled"):
            return False
        modus = "etf" if str(settings.get("strategy_mode", "")) == "etf" else "swing"
        jetzt = self.uhr().astimezone(BERLIN)
        zuletzt = self._zuletzt()
        if zuletzt == "unlesbar":
            logger.warning("%s ist unlesbar, Tagesmeldung ausgesetzt. Datei löschen, dann geht es weiter.", self.datei.name)
            return False
        if not faellig(jetzt, modus, zuletzt):
            return False
        # Erst merken, dann senden: lieber einmal keine Meldung als zwei (Absturz zwischen beidem).
        try:
            state_file.schreiben(self.datei, {"tag": jetzt.date().isoformat(), "zeit": jetzt.isoformat(timespec="seconds")},
                                 mit_sicherung=False)
        except Exception:
            logger.exception("%s nicht schreibbar, Tagesmeldung ausgesetzt.", self.datei.name)
            return False
        try:
            snap, engine, trades, etf = self.daten(settings)
            titel, text = bericht(jetzt, settings, snap, engine, trades, etf)
        except Exception as exc:
            logger.exception("Tagesmeldung nicht erstellbar.")
            titel, text = "Trading212-Bot: Tagesmeldung: WARNUNG, Bericht nicht erstellbar", f"{type(exc).__name__}: {_ohne_betraege(exc)}"
        self.senden(titel, text)
        return True

    def _schleife(self) -> None:
        while not self._stop.wait(PRUEF_ABSTAND_S):
            try:
                self.pruefen()
            except Exception:
                logger.exception("Tagesmeldung: Prüfschritt fehlgeschlagen.")

    def starten(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._schleife, name="tagesbericht", daemon=True)
        self._thread.start()

    def anhalten(self) -> None:
        self._stop.set()
