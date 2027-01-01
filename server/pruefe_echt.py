"""Letzte Kontrolle vor jedem Start des echten Bots (echtes Geld). Passt etwas nicht, startet er nicht.

    python server/pruefe_echt.py                    macht der Dienst tradebot-echt von selbst vor jedem Start
    python server/pruefe_echt.py angaben < DATEI    prüft neue Zugangsdaten und gibt sie in sauberer Form wieder aus (für echtbot.sh schluessel)

Liest nur. Eine Fehlermeldung nennt nie den Inhalt einer Zeile, nur ihre Nummer: Dort könnte der Schlüssel stehen.
"""
import os
import pathlib
import re
import sys
import time

BOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BOT))
ECHT = "https://live.trading212.com/api/v0"            # nur diese Adresse ist erlaubt
PORT = 8011
TAKTIK = "h1_bremse"                                   # nur sie lief im Übungslauf
GRENZE = pathlib.Path("/etc/tradebot-echt/grenze")     # höchster erlaubter Einsatz in Prozent. Ändern kann das nur root (echtbot.sh grenze)
UMBAU = GRENZE.with_name("umbau")                      # liegt nur da, während echtbot.sh aktualisieren den Ordner umstellt
HOECHSTENS = 50                                        # mehr war nie vereinbart, egal was in der Datei steht
PFLICHT = ("T212_ENVIRONMENT", "ENABLE_LIVE_TRADING", "T212_API_KEY", "T212_API_SECRET")
FREIWILLIG = ("PUSH_URL",)


def angaben(text: str) -> tuple[dict[str, str], list[str]]:
    """Liest NAME=WERT je Zeile. Zurück kommen die Angaben und alles, was daran nicht stimmt.
    Andere Namen sind verboten: Mit DASHBOARD_HOST=0.0.0.0 wäre das Dashboard sonst aus dem Internet erreichbar."""
    werte, m = {}, []
    for nr, zeile in enumerate(text.splitlines(), 1):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        name, gleich, wert = (teil.strip() for teil in zeile.partition("="))
        if len(wert) > 1 and wert[0] == wert[-1] and wert[0] in "\"'":
            wert = wert[1:-1]
        if not gleich or name not in PFLICHT + FREIWILLIG:
            m.append(f"Zeile {nr} gehört nicht hierher. Erlaubt sind nur Zeilen der Form NAME=WERT mit {', '.join(PFLICHT + FREIWILLIG)}")
        elif name in werte:                            # sonst gälte die letzte Zeile, und niemand merkte es
            m.append(f"{name} steht mehrfach darin")
        elif not re.fullmatch(r"[!#-&(-\[\]-~]+", wert):      # sichtbare Zeichen ohne Leerzeichen, Anführungszeichen und Backslash
            m.append(f"{name} ist leer oder enthält Zeichen, die dort nicht vorkommen dürfen")
        else:
            werte[name] = wert
    m += [f"{name} fehlt" for name in PFLICHT if name not in werte and not any(x.startswith(f"{name} ") for x in m)]
    for name, soll in (("T212_ENVIRONMENT", "live"), ("ENABLE_LIVE_TRADING", "true")):
        if name in werte and werte[name].lower() != soll:
            m.append(f"{name} ist nicht {soll}")
        elif name in werte:
            werte[name] = soll
    if not werte.get("PUSH_URL", "https://").startswith("https://"):
        m.append("PUSH_URL fängt nicht mit https:// an")
    return werte, m


def nur_root(pfad: pathlib.Path) -> bool:
    """Gehört die Datei root, und darf niemand sonst sie ändern?"""
    s = pfad.stat()
    return s.st_uid == 0 and not s.st_mode & 0o022


def fremd_aenderbar(*ordner) -> list[pathlib.Path]:
    """Alles in diesen Ordnern, was jemand anderes als root ändern könnte. Nur data/ zählt nicht, das gehört dem Bot."""
    funde = []
    for start in ordner:
        for ort, unter, dateien in os.walk(start):
            if pathlib.Path(ort) == BOT and "data" in unter:
                unter.remove("data")
            funde += [p for p in (pathlib.Path(ort), *(pathlib.Path(ort, name) for name in dateien)) if not p.is_symlink() and not nur_root(p)]
    return funde


def zahl(wert) -> bool:
    return type(wert) in (int, float)


def maengel(env, s: dict, grenze: str, etf_ticker: dict) -> list[str]:
    """Alles, was gegen einen Start spricht. Leere Liste = in Ordnung. s: die wirksamen Einstellungen, grenze: Inhalt der Datei GRENZE,
    etf_ticker: der ETF, mit dem der Übungslauf lief (Standard im Code)."""
    m = []
    if env.t212_environment.strip().lower() != "live" or not env.enable_live_trading or env.t212_base_url != ECHT:
        m.append("das ist nicht das echte Konto (T212_ENVIRONMENT muss live sein und ENABLE_LIVE_TRADING true)")
    for name, wert in (("T212_API_KEY", env.t212_api_key), ("T212_API_SECRET", env.t212_api_secret)):
        if not wert.strip() or wert.startswith("dein_"):
            m.append(f"{name} fehlt")
    if env.dashboard_host != "127.0.0.1" or env.dashboard_port != PORT:
        m.append(f"das Dashboard wäre von außen oder am falschen Ort erreichbar (erlaubt ist nur 127.0.0.1, Port {PORT})")
    if not env.dashboard_username or len(env.dashboard_password) < 16:
        m.append("das Dashboard hat kein Passwort. Jedes Programm auf dem Server könnte dort Knöpfe drücken")
    if s.get("strategy_mode") != "etf":
        m.append(f"strategy_mode ist {s.get('strategy_mode')!r}, erlaubt ist nur 'etf'")
    if s.get("etf_taktik") != TAKTIK:
        m.append(f"etf_taktik ist {s.get('etf_taktik')!r}, erlaubt ist nur {TAKTIK!r}. Übungstaktiken nie mit echtem Geld")
    if s.get("etf_ticker") != etf_ticker:
        m.append("etf_ticker ist nicht der ETF aus dem Übungslauf")
    if not re.fullmatch(r"[1-9]\d?", grenze) or int(grenze) > HOECHSTENS:
        m.append(f"die Grenze für den Einsatz ist keine ganze Zahl von 1 bis {HOECHSTENS} ({GRENZE})")
    elif not zahl(s.get("etf_einsatz_pct")) or not 0 < s["etf_einsatz_pct"] <= int(grenze):
        m.append(f"der Einsatz ist {s.get('etf_einsatz_pct')} %, vereinbart sind höchstens {grenze} %")
    if not zahl(s.get("equity_kill_pct")) or not 0 < s["equity_kill_pct"] <= 10:
        m.append(f"der Not-Aus steht auf {s.get('equity_kill_pct')} %, er muss an sein und bei höchstens 10 % auslösen")
    if type(s.get("etf_echtgeld")) is not bool:
        m.append("etf_echtgeld ist weder true noch false. Es ist unklar, ob der Bot handeln soll")
    if s.get("auto_start") is not True:
        m.append("auto_start ist aus. Nach einem Neustart des Servers passte niemand auf die Stücke des Bots auf")
    return m


def fremde_trades(etf: set[str]) -> list[str]:
    """Offene Trades im Journal in Titeln, mit denen dieser Bot nie handelt. Dann stammt data/ von einem anderen Rechner, und der Bot verwaltete auch diese
    Trades mit echten Orders, sogar in Stufe 1. Mit einem unlesbaren Journal geht er selbst um."""
    try:
        from echt_status import stuecke_des_bots
        return sorted(set(stuecke_des_bots()) - etf)
    except Exception:
        return []


def melden() -> None:
    """Startet der Bot nicht, kommt auch keine Tagesmeldung, und niemand sonst sagt es. Deshalb eine Nachricht aufs Handy, höchstens alle sechs Stunden:
    Der Dienst versucht es alle zehn Minuten wieder. Verschickt wird nur dieser eine Satz."""
    marke = BOT / "data" / "nicht_gestartet"
    try:
        if marke.exists() and time.time() - marke.stat().st_mtime < 6 * 3600:
            return
        from app.notifications import _push, _push_url
        if _push_url():
            _push(_push_url(), "ECHTES GELD: NICHT GESTARTET. Auf dem Server nachsehen: status")
            marke.touch()
    except Exception as exc:                            # die Nachricht darf an der Kontrolle nichts ändern
        print("Keine Nachricht verschickt:", type(exc).__name__)


def pruefen() -> int:
    from app.config import DEFAULT_SETTINGS, env_settings, load_settings
    try:
        s, grenze = load_settings(), GRENZE.read_text(encoding="utf-8").strip()
        m = maengel(env_settings, s, grenze, DEFAULT_SETTINGS["etf_ticker"])
        pakete = pathlib.Path(sys.prefix).resolve()     # seine Python-Umgebung
        fremd = [p for p in (GRENZE, GRENZE.parent, BOT.parent, pakete.parent) if not nur_root(p)] + fremd_aenderbar(BOT, pakete)
        if fremd:                                      # dann könnte sich der Bot selbst scharf schalten oder sein Programm ändern
            m.append(f"{fremd[0]} könnte jemand anderes als root ändern" + (f" (und {len(fremd) - 1} weitere)" if fremd[1:] else ""))
        if fremd := fremde_trades(set(DEFAULT_SETTINGS["etf_ticker"].values())):
            m.append(f"im Journal stehen offene Trades in {', '.join(fremd)}, damit handelt dieser Bot nie. Kommt data/ von einem anderen Rechner? Er muss mit leerem Journal anfangen")
        if UMBAU.exists():
            m.append("das letzte aktualisieren wurde unterbrochen, hier liegt vielleicht alter Code neben neuem. Neu aufbauen: aktualisieren COMMIT")
        if (BOT / ".env").exists():
            m.append("im Ordner des Bots liegt eine .env. Hier gilt nur, was echtbot.sh schluessel eingetragen hat")
    except Exception as exc:
        m = [f"Einstellungen oder Grenze nicht lesbar ({type(exc).__name__}: {exc})"]
    if m:
        print("NICHT GESTARTET: " + "; ".join(m))
        melden()
        return 1
    (BOT / "data" / "nicht_gestartet").unlink(missing_ok=True)
    if not os.environ.get("PUSH_URL"):
        print("WARNUNG: PUSH_URL fehlt, es kommen keine Meldungen aufs Handy")
    print(f"Geprüft: ECHTES KONTO, Taktik {TAKTIK}, Einsatz {s['etf_einsatz_pct']:g} % (Grenze {grenze} %), Not-Aus bei {s['equity_kill_pct']:g} %, "
          + ("SCHARF: Er handelt mit echtem Geld" if s["etf_echtgeld"] else "er handelt nicht (Stufe 1)"))
    return 0


def main() -> int:
    if sys.argv[1:] == ["angaben"]:
        werte, m = angaben(sys.stdin.read())
        if m:
            print("\n".join(m), file=sys.stderr)
            return 1
        print("\n".join(f"{name}={werte[name]}" for name in PFLICHT + FREIWILLIG if name in werte))
        return 0
    return pruefen()


if __name__ == "__main__":
    raise SystemExit(main())
