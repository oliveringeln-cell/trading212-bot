"""Zeigt, wie es dem echten Bot geht, und drückt zwei seiner Knöpfe. Wird benutzt von server/echtbot.sh.

Aufruf aus dem Ordner des Bots. Das Passwort seines Dashboards kommt über die Eingabe, sonst stünde es in der Prozessliste:

    python server/echt_status.py status  < /etc/tradebot-echt/dashboard.env     Stand zeigen
    python server/echt_status.py gesund  < ...                                  dasselbe ohne Ausgabe, nur der Rückgabewert
    python server/echt_status.py start   < ...                                  Knopf „Start“ (nötig nach einem Notverkauf)
    python server/echt_status.py kill    < ...                                  Kill-Switch: verkauft alles, was dem Bot gehört
    python server/echt_status.py gehoert                                        Titel, von denen dem Bot etwas gehört oder die er gerade kauft
    python server/echt_status.py neu_planen                                     verwirft seinen Plan für heute. Nur bei stehendem Dienst
    python server/echt_status.py filtern < LOG                                  gibt einen Text ohne Beträge und Stückzahlen wieder aus

Rückgabewert bei status und gesund: 0 = der Bot arbeitet, 1 = er antwortet nicht oder steht, 2 = er läuft, meldet aber einen Fehler.
Bei kill: 0 = alles verkauft, 1 = keine brauchbare Antwort, 2 = nicht alles verkauft.

Hier geht es um echtes Geld, und die Ausgabe landet in Chats. Deshalb steht darin nie ein Kontostand, eine Stückzahl oder ein Schlüssel, nur
Prozente und Kurse des ETF. Texte aus dem Bot gehen durch ohne_zahlen(), von seinen Meldungen kommt nur die Überschrift.
"""
import base64
import json
import pathlib
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BOT = pathlib.Path(__file__).resolve().parents[1]
DATEN = BOT / "data"
ADRESSE = "http://127.0.0.1:8011"
STILL_MIN = 15                                          # so lange darf der letzte Durchlauf höchstens her sein
KILL_S = 420                                            # so lange darf der Kill-Switch brauchen. Meist ist es eine Minute
KRUEMEL = 1e-4                                          # weniger Stück zählen nicht, wie im Bot (BotEngine._unbekannter_bestand)
BERLIN = ZoneInfo("Europe/Berlin")
ZUGANG: dict[str, str] = {}                             # Name und Passwort des Dashboards

# Diese Zahlen dürfen bleiben: Datum, Uhrzeit, Prozent, Dauer, Fehlernummern und Namen mit Ziffern. Jede andere könnte ein Betrag sein.
ZAHLEN = re.compile(r"""(?P<bleibt>
      \d{4}-\d\d-\d\d (?: [T ]\d\d:\d\d(?::\d\d)?(?:[.,]\d+)?(?:Z|[+-]\d\d:\d\d)? )? (?!\d)
    | (?<![\d.,]) (?:0[1-9]|[12]\d|3[01])\.(?:0[1-9]|1[0-2])\.\d{4} (?!\d)
    | (?<![\d.,]) \d{1,2}:\d\d(?::\d\d)? (?![\d.,]*\d)
    | (?<![\d.,]) \d+(?:[.,]\d+)? \s? (?:%|Minuten?\b|Sekunden?\b|Tagen?\b|Versuchen?\b)
    | \b HTTP/\d\.\d (?:\s\d{3}\b)?
    | \b (?:HTTP|Fehler|Error|Errno) \s -?\d{1,3} (?![\d.,]*\d)
    | \b [A-Z0-9]{1,8}[a-z]?_(?:US_)?EQ\b
    | \b (?i:trading\s?212|t212) (?!\d)
    | \b (?:SMA\d+|[Hh]1) (?!\d)
    ) | \d(?:[\d.,']*\d)?""", re.VERBOSE)


def ohne_zahlen(text) -> str:
    return ZAHLEN.sub(lambda fund: fund["bleibt"] or "–", str(text))


def lies(name: str):
    """Inhalt einer Merk-Datei aus data/. None = gibt es nicht, Text = unlesbar."""
    try:
        return json.loads((DATEN / name).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return None
    except Exception as exc:
        return f"unlesbar ({type(exc).__name__})"


# ---------------------------------------------------------------- Wem gehört was?
def journal(abfrage: str) -> list[dict]:
    """Nur lesend: Der Bot schreibt vielleicht gerade."""
    if not (DATEN / "journal.db").exists():
        return []
    db = sqlite3.connect(f"file:{(DATEN / 'journal.db').as_posix()}?mode=ro", uri=True, timeout=20)
    try:
        db.row_factory = sqlite3.Row
        return [dict(z) for z in db.execute(abfrage)]
    finally:
        db.close()


def stuecke_des_bots() -> dict[str, float]:
    """{Titel: Stück, die laut Journal dem Bot gehören}"""
    summe: dict[str, float] = {}
    for t in journal("select ticker, quantity from trades where status = 'open'"):
        summe[t["ticker"]] = summe.get(t["ticker"], 0.0) + abs(t["quantity"])
    return summe


def gehoert() -> list[str]:
    """Worum sich niemand mehr kümmert, wenn der Bot nicht mehr handelt: was ihm laut Journal gehört, und ein Kauf, dessen Ausgang noch offen ist"""
    stand = lies("etf_modus.json")
    kauf = stand.get("absicht") if isinstance(stand, dict) else None
    titel = {tk: tk for tk in stuecke_des_bots()}
    if kauf and kauf.get("art") == "KAUF":
        titel[str(kauf.get("ticker"))] = f"{kauf.get('ticker')} (ein Kauf ist noch unterwegs)"
    return sorted(titel.values())


def stuecke_des_menschen() -> dict[str, float]:
    """{Titel: Stück}, die ein Mensch als seine eingetragen hat. Die verkauft der Bot nie. Wirft, wenn die Datei unlesbar ist."""
    return {tk: float(menge) for tk, menge in (lies("eigene_bestaende.json") or {}).items()}


def ungeklaert(depot: dict[str, tuple[float, float]], bot: dict[str, float], mensch: dict[str, float], etf: set[str]) -> dict[str, float]:
    """{Titel: Stück im Depot, die niemandem zugeordnet sind}. Minus: Dort liegt weniger, als eingetragen ist. depot: {Titel: (Stück, Kurs)}.
    Im ETF zählen Reste unter 1 Euro nicht: Sie bleiben beim Runden liegen, und dafür nimmt Trading 212 keine Order an (wie im Bot)."""
    offen = {}
    for tk in sorted({*depot, *bot, *mensch}):
        da, kurs = depot.get(tk, (0.0, 0.0))
        rest = da - bot.get(tk, 0.0) - mensch.get(tk, 0.0)
        if abs(rest) > (max(KRUEMEL, 1.0 / kurs) if tk in etf and kurs > 0 else KRUEMEL):
            offen[tk] = rest
    return offen


def wem(tk: str, bot: dict, mensch: dict, offen: dict) -> str:
    return " und ".join(wort for gilt, wort in ((bot.get(tk), "gehört dem Bot"), (mensch.get(tk), "gehört einem Menschen"),
                                                (tk in offen, "UNGEKLÄRT")) if gilt) or "nur ein Krümel"


# ---------------------------------------------------------------- Fragen an das laufende Programm
def frage(pfad: str, senden=None, timeout: float = 10.0) -> dict:
    name = f"{ZUGANG['DASHBOARD_USERNAME']}:{ZUGANG['DASHBOARD_PASSWORD']}"
    kopf = {"Authorization": "Basic " + base64.b64encode(name.encode()).decode(), "Content-Type": "application/json"}
    anfrage = urllib.request.Request(ADRESSE + pfad, headers=kopf, data=None if senden is None else json.dumps(senden).encode())
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(anfrage, timeout=timeout) as antwort:
        return json.load(antwort)


def befund(s: dict) -> tuple[int, str]:
    """(Rückgabewert, Alter des letzten Durchlaufs in Worten) aus der Antwort von /api/status"""
    alter = None
    if s.get("last_loop_at"):
        t = datetime.fromisoformat(str(s["last_loop_at"]))
        alter = (datetime.now(timezone.utc) - (t if t.tzinfo else t.replace(tzinfo=timezone.utc))).total_seconds() / 60
    steht = not s.get("engine_thread_alive") or alter is None or alter > STILL_MIN
    return 1 if steht else 2 if s.get("last_error") else 0, "noch keiner" if alter is None else f"vor {alter:.0f} min"


def ziel_laut_taktik(s: dict) -> str:
    """In Stufe 1 rechnet der Bot kein Ziel aus, er hört vorher auf. Damit man es trotzdem sieht, rechnet hier derselbe Code, nur zur Ansicht:
    ohne die zweite Kursquelle, mit der er seine Zahlen sonst prüft."""
    try:
        from app.etf_modus import EtfModus
        from app.strategy.etf_ziel import taktik
        tak, heute = taktik(s["etf_taktik"]), datetime.now(BERLIN).date()
        schluss = {name: EtfModus._tageskurse(name, "2y", heute, s) for name in tak.signale}
        anteile, grund = tak.ziel(schluss)
        voll = sum(anteile.values())
        return (f"{voll * float(s['etf_einsatz_pct']):.1f} % des Kontos ({voll:.0%} vom Einsatz). {grund}. "
                f"Letzter Kurs vom {max(k.index[-1].date() for k in schluss.values())}")
    except Exception as exc:
        return f"gerade nicht zu berechnen, die Kurse fehlen ({type(exc).__name__})"


# ---------------------------------------------------------------- Stand zeigen
def status() -> int:
    from app.config import load_settings
    from pruefe_echt import GRENZE
    try:
        s, grenze = load_settings(), GRENZE.read_text(encoding="utf-8").strip()
    except Exception as exc:
        s, grenze = {}, "?"
        print("Einstellungen oder Grenze nicht lesbar:", type(exc).__name__)
    scharf = s.get("etf_echtgeld") is True
    falsch = s.get("strategy_mode") != "etf"            # dann fehlen die Werte aus echtbot.sh. Ein laufender Bot hält sich an die letzten guten (lauf_echt.py)
    if falsch:
        print("ALARM: Die Einstellungen aus echtbot.sh fehlen oder sind nicht lesbar. Läuft der Bot noch, arbeitet er mit den letzten guten weiter, vielleicht "
              "auch scharf. Nach einem Neustart bleibt er aus. Jetzt: entschaerfen, das legt sie neu an")
    else:
        print("Stufe:", "2, SCHARF. Er handelt mit echtem Geld" if scharf else "1. Er sieht nur zu und handelt nicht",
              f"| Einsatz höchstens {s.get('etf_einsatz_pct')} %, vereinbarte Grenze {grenze} %")
    ergebnis = 1
    try:
        antwort = frage("/api/status") if ZUGANG else None
    except Exception as exc:
        print("Bot antwortet nicht:", ohne_zahlen(exc))
    else:
        if antwort is None:                             # echtbot.sh gibt das Passwort nur heraus, wenn auf dem Port wirklich der Bot antwortet
            print("Bot antwortet nicht: Der Dienst steht oder startet gerade")
        else:
            ergebnis, alter = befund(antwort)
            print("Bot:", antwort.get("status"), "| Umgebung:", antwort.get("environment"), "| Handel läuft:", antwort.get("engine_thread_alive"),
                  "| letzter Durchlauf:", alter)
            if antwort.get("last_error"):
                print("Letzter Fehler:", ohne_zahlen(antwort["last_error"]))
            zeige(konto, "Konto und Bestand", antwort, s, scharf)
    zeige(daten, "Journal oder Meldungen")
    return ergebnis or (2 if falsch else 0)


def zeige(teil, name: str, *womit) -> None:
    """Nur Anzeige: Der Bot läuft auch, wenn gerade niemand seine Dateien lesen kann."""
    try:
        teil(*womit)
    except Exception as exc:
        print(f"{name} gerade nicht lesbar:", type(exc).__name__)


def konto(antwort: dict, s: dict, scharf: bool) -> None:
    geld, etf = antwort.get("account_cash") or {}, antwort.get("etf") or {}
    depot = {p["ticker"]: (float(p["quantity"]), float(p.get("current_price") or 0.0)) for p in antwort.get("positions") or []}
    bot, mensch = stuecke_des_bots(), stuecke_des_menschen()
    offen = ungeklaert(depot, bot, mensch, set((s.get("etf_ticker") or {}).values()))
    if geld.get("total"):
        print(f"Konto: antwortet, {geld['free'] / geld['total']:.0%} davon sind freies Geld")
    print("Im Depot:", "; ".join(f"{tk} ({wem(tk, bot, mensch, offen)})" for tk in sorted({*depot, *offen})) or "nichts")
    if offen:
        print("UNGEKLÄRTES kauft und verkauft der Bot nicht. Wem es gehört, trägt meine_stuecke ein")
    if scharf:
        for x in etf.get("etfs") or []:
            ziel, ist = ("unbekannt" if x.get(feld) is None else f"{x[feld]:g} %" for feld in ("ziel_pct", "ist_pct"))
            print(f"Plan vom {etf.get('tag') or '– (noch keiner)'}: {x.get('ticker')} Ziel {ziel}, jetzt {ist},",
                  "erledigt" if etf.get("erledigt") else f"offen ({ohne_zahlen(etf.get('hindernis') or 'wartet auf das Handelsfenster')})",
                  f"| {etf['grund']}" if etf.get("grund") else "")
    else:
        print("Ziel laut Taktik, nur zur Ansicht:", ziel_laut_taktik(s))
    for a in etf.get("unterwegs") or []:
        print(f"Order unterwegs: {a.get('art')} {a.get('ticker')}")


def daten() -> None:
    sperre, guard = lies("order_unklar.json"), lies("equity_guard.json")
    print("Kaufsperre:", ohne_zahlen(sperre.get("grund") if isinstance(sperre, dict) else sperre) if sperre else "keine",
          "| Not-Aus ausgelöst:", ("ja" if guard.get("halted") else "nein") if isinstance(guard, dict) else guard or "nein")
    zeilen = journal("select ticker, entry_time, entry_price, exit_time, exit_price from trades order by id desc limit 6")
    print("Journal:", f"die letzten {len(zeilen)} Einträge" if zeilen else "leer")
    for z in zeilen:
        print("  ", z["ticker"], "| Kauf", str(z["entry_time"])[:16], "zu", z["entry_price"],
              "|", f"Verkauf {z['exit_time'][:16]} zu {z['exit_price']}" if z["exit_time"] else "noch da")
    meldungen = DATEN / "notifications.jsonl"
    if meldungen.exists():
        print("Letzte Meldungen (nur die Überschriften, der Text nennt Stückzahlen):")
        for z in meldungen.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]:
            m = json.loads(z)
            print("  ", datetime.fromtimestamp(m["ts"], BERLIN).strftime("%d.%m. %H:%M"), m["title"])


def neu_planen() -> int:
    """Der Bot plant einmal am Handelstag und führt diesen Plan zu Ende, auch wenn der Einsatz inzwischen ein anderer ist. Nach „scharf 10“ kaufte
    er also noch für 50 %, wenn das am Morgen galt. Ohne Plan macht er gleich einen neuen, wie an seinem ersten Tag. Alles andere in der Datei
    bleibt, vor allem eine Order, die noch unterwegs ist: Die klärt er immer zuerst. Ist die Datei unlesbar, sperrt sich der Bot selbst."""
    from app import state_file
    zustand, stand = state_file.lesen(DATEN / "etf_modus.json")
    if zustand == state_file.OK:
        plan = ("tag", "ziel", "grund", "schwelle", "schritte", "erledigt", "versuche", "unsicher")      # siehe EtfModus._planen
        state_file.schreiben(DATEN / "etf_modus.json", {k: w for k, w in stand.items() if k not in plan}, mit_sicherung=False)
    return 0


# ---------------------------------------------------------------- Notverkauf
def kill() -> int:
    """Der Kill-Switch des Bots. Er wartet auf eine laufende Order, verkauft und sieht danach im Depot nach. liquidate_all bleibt aus: Was einem
    Menschen gehört, bleibt liegen."""
    try:
        frage("/api/health")                            # hängt das Programm, soll niemand sieben Minuten auf den Notverkauf warten
        return bericht(frage("/api/kill", {"liquidate_all": False}, KILL_S))
    except urllib.error.HTTPError as exc:               # es lebt, kann aber nicht. Was es dazu sagt, hilft beim Suchen
        print("Der Kill-Switch meldet einen Fehler:", ohne_zahlen(exc.read().decode("utf-8", "replace"))[:400])
    except Exception as exc:
        print("Der Bot antwortet nicht:", ohne_zahlen(exc))
    return 1


def bericht(r: dict) -> int:
    """Antwort von BotEngine.kill() in Worten"""
    verkauft, offen = r.get("closed_positions") or [], r.get("errors") or []
    print("Verkauft:", ohne_zahlen(", ".join(verkauft)) or ("noch nichts" if offen else "nichts. Laut Journal gehörte dem Bot nichts"))
    for text in offen:
        print("NOCH OFFEN:", ohne_zahlen(text))
    return 2 if offen else 0


def main() -> int:
    befehl = sys.argv[1]
    if befehl == "filtern":
        for zeile in sys.stdin:
            print(ohne_zahlen(zeile.rstrip())[:400])
        return 0
    if befehl == "gehoert":
        print(", ".join(gehoert()))
        return 0
    sys.path.insert(0, str(BOT))
    if befehl == "neu_planen":
        return neu_planen()
    ZUGANG.update(zeile.strip().split("=", 1) for zeile in sys.stdin if "=" in zeile)
    if befehl == "status":
        return status()
    if befehl == "gesund":
        try:
            return befund(frage("/api/status"))[0]
        except Exception:
            return 1
    if befehl == "start":
        return 0 if frage("/api/start", {}).get("ok") else 1
    if befehl == "kill":
        return kill()
    print("Unbekannter Befehl", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
