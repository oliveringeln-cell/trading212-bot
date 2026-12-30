"""Zeigt, wie es dem Übungs-Bot geht. Liest nur, ändert nichts, nennt keinen Kontostand und keinen Schlüssel.

Aufruf aus dem Ordner des Bots:   python server/uebung_status.py [Zahl der letzten Meldungen]
Rückgabewert 0 = der Bot antwortet und arbeitet, 1 = antwortet nicht oder steht, 2 = läuft, meldet aber einen Fehler.
"""
import json
import os
import pathlib
import re
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone

BOT = pathlib.Path(__file__).resolve().parents[1]
DATEN = BOT / "data"
PORT = os.environ.get("DASHBOARD_PORT", "8010")
STILL_MIN = 15                                          # so lange darf der letzte Durchlauf höchstens her sein


ZAHL = r"\d(?:[\d.,]*\d)?"


def ohne_kontostand(text) -> str:
    """Manche Meldungen nennen den Kontostand („Eigenkapital 4321.00 (Hoch 4800.00 ...“), und der Kaufgrund einer Aktie nennt Zahlen,
    aus denen er folgt („Risiko=0.75% von 4321.00 = 32.41 ... Cash-Grenze 7.9956“). Hier steht dafür nur ein Strich."""
    text = str(text)
    for muster, ersatz in ((rf"(?i)\b(eigenkapital|kontostand|konto|kapital|bargeld|hoch|startwert)(\s*(?:von|jetzt|bei|:|=)?\s*){ZAHL}", r"\1\2–"),
                           (rf"(%\s*von\s+){ZAHL}(\s*=\s*){ZAHL}", r"\1–\2–"),
                           (rf"((?:Cash|Positions)-Grenze\s+){ZAHL}", r"\1–")):
        text = re.sub(muster, ersatz, text)
    return text


def ohne_bargeld(x):
    """Dasselbe für den Plan des Tages: „bargeld“ steht dort auch in jeder gesendeten Order."""
    if isinstance(x, dict):
        return {k: ohne_bargeld(v) for k, v in x.items() if k != "bargeld"}
    return [ohne_bargeld(v) for v in x] if isinstance(x, list) else x


def als_text(x) -> str:
    """Der Inhalt einer Datei aus data/ in einer Zeile. In order_unklar.json steht auch der Kaufgrund einer Aktie, also mit Kontostand."""
    return ohne_kontostand(json.dumps(ohne_bargeld(x), ensure_ascii=False))


def lies(name: str):
    try:
        return json.loads((DATEN / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception as exc:
        return f"unlesbar ({exc})"


def bot() -> int:
    try:
        s = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/status", timeout=10))
    except Exception as exc:
        print("Bot antwortet nicht:", exc)
        return 1
    letzter = s.get("last_loop_at")
    alter = None
    if letzter:
        t = datetime.fromisoformat(str(letzter))
        alter = (datetime.now(timezone.utc) - (t if t.tzinfo else t.replace(tzinfo=timezone.utc))).total_seconds() / 60
    print("Bot:", s.get("status"), "| Umgebung:", s.get("environment"), "| Handel läuft:", s.get("engine_thread_alive"),
          "| letzter Durchlauf:", "noch keiner" if alter is None else f"vor {alter:.0f} min")
    if s.get("last_error"):
        print("Letzter Fehler:", ohne_kontostand(s["last_error"]))
    for t, z in (s.get("last_signals") or {}).items():
        print(f"Signal {t}: {z.get('action')} – {ohne_kontostand(z.get('reason'))} ({str(z.get('time'))[:19]} UTC)")
    if not s.get("engine_thread_alive") or alter is None or alter > STILL_MIN:
        return 1
    return 2 if s.get("last_error") else 0


def daten(zeilen_meldungen: int):
    plan, sperre, guard = lies("etf_modus.json"), lies("order_unklar.json"), lies("equity_guard.json")
    print("Plan des Tages:", als_text(plan))
    print("Kaufsperre:", als_text(sperre) if sperre else "keine", "| Not-Aus:", guard.get("halted") if isinstance(guard, dict) else guard)
    if (DATEN / "journal.db").exists():
        db = sqlite3.connect(f"file:{(DATEN / 'journal.db').as_posix()}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        zeilen = [dict(z) for z in db.execute("select * from trades order by id desc limit 12")]
        db.close()
        print("Journal, letzte", len(zeilen), "Einträge:")
        for z in zeilen:
            print("  ", z["id"], z["ticker"], z.get("quantity"), "| Kauf", str(z.get("entry_time"))[:16], z.get("entry_price"),
                  "| Verkauf", str(z.get("exit_time"))[:16], z.get("exit_price"), "|", ohne_kontostand(z.get("entry_reason"))[:90])
    meldungen = DATEN / "notifications.jsonl"
    if meldungen.exists() and zeilen_meldungen > 0:
        print("Letzte Meldungen:")
        for z in meldungen.read_text(encoding="utf-8", errors="replace").splitlines()[-zeilen_meldungen:]:
            try:
                m = json.loads(z)
                print("  ", datetime.fromtimestamp(m["ts"]).strftime("%d.%m. %H:%M"), m["title"], "|", ohne_kontostand(m["message"])[:220])
            except Exception:
                print("  ", ohne_kontostand(z)[:220])


if __name__ == "__main__":
    ergebnis = bot()                                    # nur das zählt für den Rückgabewert: Der Bot läuft, auch wenn
    try:                                                # gerade niemand sein Journal lesen kann
        daten(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
    except Exception as exc:
        print("Journal oder Meldungen gerade nicht lesbar:", exc)
    raise SystemExit(ergebnis)
