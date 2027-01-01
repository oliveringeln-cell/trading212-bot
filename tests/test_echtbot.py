"""Die Helfer des echten Bots auf dem Server (server/pruefe_echt.py, echt_status.py, echt_konto.py). Kein Netz, kein Konto, kein Schlüssel:
Trading 212 ist der Nachbau aus nachbau_t212.py. Das Skript drumherum (server/echtbot.sh) spielt server/probe_echt.sh auf einem Wegwerf-Rechner durch.
Start:  python tests/test_echtbot.py"""
import contextlib
import http.server
import io
import json
import logging
import os
import pathlib
import re
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WURZEL), str(WURZEL / "server")]
import nachbau_t212 as nachbau             # zuerst: hält .env, Einstellungen und data/ des echten Bots fern (abschirmen)
import app.bot_engine as be
import pandas as pd
from app.config import DATA_DIR, DEFAULT_SETTINGS, LOCAL_SETTINGS_FILE, load_settings
from app.journal import Journal
from app.state import BotState
from app.strategy.etf_ziel import taktik
from app.trading212_client import Trading212ApiError
import echt_konto
import echt_status
import pruefe_echt

echt_status.DATEN = echt_konto.DATEN = DATA_DIR
ETF, AKTIE = "SXRVd_EQ", "TUI1d_EQ"
SKRIPT = (WURZEL / "server" / "echtbot.sh").read_text(encoding="utf-8")
DIENST = (WURZEL / "server" / "tradebot-echt.service").read_text(encoding="utf-8")
VORLAGE = re.search(r"printf '(\{.*\})\\n'", SKRIPT).group(1)                # so schreibt echtbot.sh die settings.local.json
GUT = "T212_ENVIRONMENT=live\nENABLE_LIVE_TRADING=true\nT212_API_KEY=abc-123\nT212_API_SECRET=def/456=\n"


def gesagt(was, *args) -> tuple[object, str]:
    """(Rückgabewert, Ausgabe)"""
    aus = io.StringIO()
    with contextlib.redirect_stdout(aus):
        r = was(*args)
    return r, aus.getvalue()


def broker(bot: float = 0.0, mensch: dict | None = None):
    """Leeres data/ und ein Konto. bot: so viele Stücke des ETF hat der Bot gekauft (Order 77). mensch: so viele liegen außerdem da."""
    for h in logging.getLogger().handlers[:]:                                        # der Notverkauf schreibt bot.log, und Windows löscht keine offene Datei
        logging.getLogger().removeHandler(h)
        h.close()
    for datei in DATA_DIR.iterdir():
        datei.unlink()
    b = nachbau.T212({ETF: 1200.0, AKTIE: 8.0})
    b.cash = 9000.0
    if bot:
        b.von_hand_kaufen(ETF, bot)
        Journal(DATA_DIR / "journal.db").log_entry(ticker=ETF, yf_symbol="SXRV.DE", quantity=bot, entry_price=1200.0, entry_reason="ETF-Ziel 10%",
                                                   stop_loss=0.0, take_profit=0.0, t212_entry_order_id="77")
        order(b, nr=77)
    for tk, stueck in (mensch or {}).items():
        b.von_hand_kaufen(tk, stueck)
    LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("10", "false"), encoding="utf-8")
    return b


def order(b, herkunft="API", vor_s=60.0, status="FILLED", ticker=ETF, nr=None):
    b.nid += 1
    b.orders.append({"id": nr or b.nid, "ticker": ticker, "quantity": 1.0, "type": "MARKET", "status": status, "side": "BUY", "limitPrice": None, "stopPrice": None,
                     "filledQuantity": 1.0 if status == "FILLED" else 0.0, "createdAt": nachbau.iso(time.time() - vor_s), "_herkunft": herkunft, "_kurs": 1200.0})


def merken(name: str, inhalt) -> None:
    (DATA_DIR / name).write_text(json.dumps(inhalt), encoding="utf-8")


def test_1_zugangsdaten():
    assert pruefe_echt.angaben(GUT)[1] == []
    werte, m = pruefe_echt.angaben('# Kommentar\r\n\r\n T212_ENVIRONMENT = "LIVE" \r\nENABLE_LIVE_TRADING=True\r\nT212_API_KEY=\'a b\'\r\nT212_API_SECRET=x\r\n')
    assert m == ["T212_API_KEY ist leer oder enthält Zeichen, die dort nicht vorkommen dürfen"] and werte["T212_ENVIRONMENT"] == "live", (werte, m)
    for text, grund in ((GUT.replace("live", "practice"), "T212_ENVIRONMENT ist nicht live"), (GUT.replace("true", "false"), "ENABLE_LIVE_TRADING ist nicht true"),
                        (GUT + "T212_API_KEY=noch-einer\n", "T212_API_KEY steht mehrfach"), (GUT + "T212_ENVIRONMENT=live\n", "T212_ENVIRONMENT steht mehrfach"),
                        (GUT.replace("abc-123", ""), "T212_API_KEY ist leer"), (GUT.replace("T212_API_SECRET", "# T212_API_SECRET"), "T212_API_SECRET fehlt"),
                        (GUT + "DASHBOARD_HOST=0.0.0.0\n", "Zeile 5 gehört nicht hierher"), (GUT + "export T212_API_KEY=geheim-9\n", "Zeile 5 gehört nicht hierher"),
                        (GUT + "geheim-9\n", "Zeile 5 gehört nicht hierher"), (GUT + "PUSH_URL=http://x.invalid/a\n", "PUSH_URL fängt nicht mit https")):
        m = pruefe_echt.angaben(text)[1]
        assert len(m) == 1 and grund in m[0], (grund, m)
        assert not any(g in m[0] for g in ("geheim-9", "abc-123", "noch-einer", "0.0.0.0")), "der Inhalt einer Zeile steht nie in einer Meldung"
    assert pruefe_echt.angaben(GUT + "PUSH_URL=https://push.invalid/thema\n") == ({**pruefe_echt.angaben(GUT)[0], "PUSH_URL": "https://push.invalid/thema"}, [])
    print("OK 1: Zugangsdaten gelten nur vollständig, eindeutig und für das echte Konto, und keine Meldung nennt ihren Inhalt")


def test_2_kontrolle_vor_dem_start():
    env = dict(t212_environment="live", enable_live_trading=True, t212_base_url=pruefe_echt.ECHT, t212_api_key="k", t212_api_secret="g",
               dashboard_host="127.0.0.1", dashboard_port=8011, dashboard_username="echtbot", dashboard_password="x" * 48)
    for scharf in ("false", "true"):
        s = {**DEFAULT_SETTINGS, **json.loads(VORLAGE % ("10", scharf))}            # genau das, was echtbot.sh schreibt
        assert pruefe_echt.maengel(SimpleNamespace(**env), s, "10", DEFAULT_SETTINGS["etf_ticker"]) == []
    faelle = [({"t212_environment": "practice"}, {}, "nicht das echte Konto"), ({"enable_live_trading": False}, {}, "nicht das echte Konto"),
              ({"t212_base_url": "https://demo.trading212.com/api/v0"}, {}, "nicht das echte Konto"), ({"t212_api_key": " "}, {}, "T212_API_KEY fehlt"),
              ({"t212_api_secret": "dein_secret"}, {}, "T212_API_SECRET fehlt"), ({"dashboard_host": "0.0.0.0"}, {}, "von außen"),
              ({"dashboard_port": 8010}, {}, "am falschen Ort"), ({"dashboard_username": ""}, {}, "kein Passwort"), ({"dashboard_password": "kurz"}, {}, "kein Passwort"),
              ({}, {"strategy_mode": "swing"}, "strategy_mode"), ({}, {"etf_taktik": "halten_nasdaq"}, "etf_taktik"), ({}, {"etf_ticker": {"SXRV.DE": "AAPL_US_EQ"}}, "etf_ticker"),
              ({}, {"etf_einsatz_pct": 11}, "höchstens 10 %"), ({}, {"etf_einsatz_pct": "10"}, "höchstens 10 %"), ({}, {"etf_einsatz_pct": 0}, "höchstens 10 %"),
              ({}, {"equity_kill_pct": 0}, "Not-Aus"), ({}, {"equity_kill_pct": 25}, "Not-Aus"), ({}, {"etf_echtgeld": "true"}, "weder true noch false"),
              ({}, {"auto_start": False}, "auto_start")]
    for e, s, grund in faelle:
        m = pruefe_echt.maengel(SimpleNamespace(**{**env, **e}), {**DEFAULT_SETTINGS, **json.loads(VORLAGE % ("10", "true")), **s}, "10", DEFAULT_SETTINGS["etf_ticker"])
        assert len(m) == 1 and grund in m[0], (e, s, m)
    for grenze in ("", "abc", "0", "51", "100", "10.5", "-5"):
        m = pruefe_echt.maengel(SimpleNamespace(**env), {**DEFAULT_SETTINGS, **json.loads(VORLAGE % ("1", "true"))}, grenze, DEFAULT_SETTINGS["etf_ticker"])
        assert len(m) == 1 and "Grenze" in m[0], (grenze, m)
    print(f"OK 2: Der Dienst startet mit den Einstellungen aus echtbot.sh, und {len(faelle) + 7} Abweichungen halten ihn auf")


def test_3_dieselben_werte_ueberall():
    """Port, Ordner, Grenze und Einsatz stehen in drei Dateien. Ändert jemand nur eine, fällt es hier auf."""
    assert f"DASHBOARD_PORT={pruefe_echt.PORT}" in DIENST and f"\nPORT={pruefe_echt.PORT}\n" in SKRIPT and echt_status.ADRESSE.endswith(f":{pruefe_echt.PORT}")
    assert "\nETC=/etc/tradebot-echt\n" in SKRIPT and pruefe_echt.GRENZE.as_posix() == "/etc/tradebot-echt/grenze"
    assert "EnvironmentFile=/etc/tradebot-echt/schluessel.env\n" in DIENST and "EnvironmentFile=/etc/tradebot-echt/dashboard.env\n" in DIENST
    assert "ReadWritePaths=/opt/tradebot-echt/bot/data\n" in DIENST and "ExecStartPre=/opt/tradebot-echt/pakete/aktuell/bin/python server/pruefe_echt.py\n" in DIENST
    assert pruefe_echt.HOECHSTENS == 50 and '[ "$1" -le 50 ]' in SKRIPT and json.loads(VORLAGE % ("10", "true"))["etf_taktik"] == pruefe_echt.TAKTIK
    for zeile in ("ProtectSystem=strict", "NoNewPrivileges=yes", "UMask=0077", "LimitCORE=0", "CoredumpFilter=elf-headers", "TimeoutStopSec=90", "Restart=always"):
        assert f"\n{zeile}\n" in DIENST, f"In server/tradebot-echt.service fehlt {zeile}"
    assert 300 <= echt_status.KILL_S < 900 and "timeout --signal=KILL 900 env" in SKRIPT, "der Kill-Switch braucht Zeit, und der Helfer, der auf ihn wartet, noch mehr"
    for zeile in SKRIPT.splitlines():
        assert 'journalctl -u "$DIENST"' not in zeile or "| lesbar" in zeile, "Im Protokoll des Bots stehen Beträge: " + zeile
    print("OK 3: Skript, Dienst und Kontrolle meinen denselben Port, dieselben Ordner und dieselbe Taktik")


def test_4_keine_betraege_in_der_ausgabe():
    for text, soll in (("Eigenkapital 4321.00 (Hoch 4800.00, -10 %). Keine neuen Einstiege.", "Eigenkapital – (Hoch –, -10 %). Keine neuen Einstiege."),
                       ("Bei Trading 212 liegen 5.25 Stück SXR8d_EQ, der Bot kennt 0.", "Bei Trading 212 liegen – Stück SXR8d_EQ, der Bot kennt –."),
                       ("Kontostand: 4.321,00 EUR, x1.5393, 12'345.50", "Kontostand: – EUR, x–, –"),
                       ("2026-12-31 23:05:12,123 [WARNING] t212_client: Fehler 401 bei AAPL_US_EQ (05.01.2027, 09:15 Uhr), SMA50, h1_bremse", None),
                       ('[Errno 111] refused, "HTTP/1.1 200 OK", HTTP Error 502, nach 3 Versuchen, 12.5 %, 7 Tage', None), ("Fehler 4321 und HTTP 98765", "Fehler – und HTTP –")):
        assert echt_status.ohne_zahlen(text) == (soll or text), (echt_status.ohne_zahlen(text), soll or text)
    print("OK 4: Beträge und Stückzahlen fallen weg, Datum, Prozente und Fehlernummern bleiben lesbar")


def test_5_wem_gehoert_was():
    """Rechnet der Helfer anders als der Bot, wäre etwas für ihn geklärt, was den Bot später aufhält."""
    s = {**load_settings(), "strategy_mode": "etf"}
    etf = set(s["etf_ticker"].values())
    assert ETF in etf
    for bot, mensch, eingetragen in ((0, {}, {}), (2.0, {}, {}), (2.0, {ETF: 1.0}, {}), (2.0, {ETF: 1.0}, {ETF: 1.0}), (0, {ETF: 0.0008}, {}), (0, {ETF: 0.0009}, {}),
                                     (0, {ETF: 3.0}, {ETF: 2.0}), (1.5, {ETF: 0.0005}, {})):
        b = broker(bot, mensch)
        if eingetragen:
            merken("eigene_bestaende.json", eingetragen)
        c = b.client()
        engine = be.BotEngine(client=c, state=BotState(), settings_getter=lambda: s, watchlist_getter=lambda: [])
        sagt_der_bot = set(engine._unbekannter_bestand(c.get_portfolio(), s))
        assert set(echt_konto.lage(c)[3]) == sagt_der_bot, (bot, mensch, eingetragen, sagt_der_bot, echt_konto.lage(c)[3])
    b = broker(0, {AKTIE: 5.0})                                                      # in fremden Titeln sieht der Bot nicht nach, der Helfer schon
    assert set(echt_konto.lage(b.client())[3]) == {AKTIE}
    print("OK 5: Der Helfer hält dieselben Stücke für ungeklärt wie der Bot, und dazu alle Titel, mit denen er nie handelt")


def test_6_stuecke_eintragen():
    b = broker(2.0, {ETF: 1.5, AKTIE: 5.0})
    r, text = gesagt(echt_konto.stuecke, b.client(), False)
    assert r == 3 and "gehört dem Bot und UNGEKLÄRT" in text and not (DATA_DIR / "eigene_bestaende.json").exists(), text
    assert not re.search(r"\b(2|1\.5|3\.5|5)\b", text), "Stückzahlen stehen nie in der Ausgabe"
    r, text = gesagt(echt_konto.stuecke, b.client(), True)
    assert r == 0 and "gehört dem Bot und gehört einem Menschen" in text, text
    assert json.loads((DATA_DIR / "eigene_bestaende.json").read_text(encoding="utf-8")) == {ETF: 1.5, AKTIE: 5.0}
    b.von_hand_verkaufen(AKTIE, 5.0)                                                # der Mensch hat verkauft: Neu eintragen räumt auf
    assert gesagt(echt_konto.stuecke, b.client(), False)[0] == 3 and gesagt(echt_konto.stuecke, b.client(), True)[0] == 0
    assert json.loads((DATA_DIR / "eigene_bestaende.json").read_text(encoding="utf-8")) == {ETF: 1.5}
    b.von_hand_verkaufen(ETF, 2.5)                                                  # jetzt fehlen dem Bot Stücke. Das darf kein Eintrag verdecken
    r, text = gesagt(echt_konto.stuecke, b.client(), True)
    assert r == 1 and "fehlen Stücke" in text, text
    b = broker(0, {AKTIE: 5.0})
    merken("etf_modus.json", {"absicht": {"ticker": ETF, "order_id": "9"}})
    r, text = gesagt(echt_konto.stuecke, b.client(), True)
    assert r == 1 and "unterwegs" in text and not (DATA_DIR / "eigene_bestaende.json").exists(), text
    print("OK 6: Eingetragen wird nur, was nicht dem Bot gehört, und nur, wenn feststeht, was das ist")


def test_7_bereit():
    """START ist vor 10 Minuten, bestätigt wurde vor 20 Minuten oder nie."""
    def frage(vorbereiten=lambda b: None, bestaetigt_vor=1200.0, **k):
        b = broker(**k)
        vorbereiten(b)
        jetzt = time.time()
        return gesagt(echt_konto.bereit, b.client(), jetzt - 600, jetzt - bestaetigt_vor if bestaetigt_vor else 0.0)
    def ohne_zeit(b):
        zeile = {"order": {"id": 5, "ticker": ETF, "quantity": 1.0, "filledQuantity": 1.0, "status": "FILLED", "initiatedFrom": "API"},
                 "fill": {"id": 6, "quantity": 1.0, "price": 1200.0}}
        b.bei_get = lambda pfad, n: nachbau.httpx.Response(200, json={"items": [zeile]}) if pfad == "/equity/history/orders" else None
    nie = {"bestaetigt_vor": None}
    faelle = {
        "leeres Konto": (0, "", {}), "nie bestätigt": (3, "keine Order eines Programms", nie),
        "Stücke liegen da": (1, "ungeklärt", {"mensch": {AKTIE: 5.0}}), "Stücke im ETF": (1, "ungeklärt", {"mensch": {ETF: 1.0}}),
        "ein Programm seit dem Start": (1, "ANDERES Programm", {"vorbereiten": lambda b: order(b, vor_s=300)}),
        "ohne Absender seit dem Start": (1, "ANDERES Programm", {"vorbereiten": lambda b: order(b, None, 300)}),
        "ein Programm vor der Bestätigung": (0, "", {"vorbereiten": lambda b: order(b, vor_s=5000)}),
        "ein Programm vor dem Start, nie bestätigt": (3, f"Davor schon: {ETF} vom", {"vorbereiten": lambda b: order(b, vor_s=5000), **nie}),
        "ein Programm zwischen Bestätigung und Start": (3, f"Davor schon: {ETF} vom", {"vorbereiten": lambda b: order(b, vor_s=900)}),
        "ein Programm, aber ohne Zeitangabe": (3, f"Davor schon: {ETF} (Zeit unbekannt)", {"vorbereiten": ohne_zeit}),
        "ein Mensch seit dem Start": (0, "", {"vorbereiten": lambda b: order(b, "IOS", 300, ticker=AKTIE)}),
        "die eigene Order des Bots": (0, "", {"bot": 2.0}),
        "offene Order eines Programms": (1, "ein anderes Programm gegeben", {"vorbereiten": lambda b: order(b, status="NEW", vor_s=9000)}),
        "offene Order ohne Absender": (1, "ein anderes Programm gegeben", {"vorbereiten": lambda b: order(b, None, status="NEW", vor_s=9000)}),
        "offene Order eines Menschen im ETF": (1, "in dem ETF", {"vorbereiten": lambda b: order(b, "WEB", status="NEW")}),
        "offene Order eines Menschen woanders": (0, "Nur zur Info", {"vorbereiten": lambda b: order(b, "ANDROID", status="NEW", ticker=AKTIE)}),
        "kein Geld": (0, "WARNUNG", {"vorbereiten": lambda b: setattr(b, "cash", 0.4)}),
        "Kaufsperre": (1, "Kaufsperre", {"vorbereiten": lambda b: merken("order_unklar.json", {"gesperrt": True})}),
        "Not-Aus": (1, "Not-Aus", {"vorbereiten": lambda b: merken("equity_guard.json", {"halted": True})}),
        "Kill-Switch": (1, "Kill-Switch", {"vorbereiten": lambda b: merken("schalter.json", {"zuletzt": "kill"})}),
        "Pause": (1, "Pause", {"vorbereiten": lambda b: merken("schalter.json", {"zuletzt": "pause"})}),
        "Order des Bots unterwegs": (1, "unterwegs", {"vorbereiten": lambda b: merken("etf_modus.json", {"absicht": None, "notverkauf": [{"order_id": "9"}]})}),
    }
    for name, (soll, text, k) in faelle.items():
        r, sagt = frage(**k)
        assert r == soll and text in sagt, (name, r, sagt)
        assert not re.search(r"\b(9000|1200|5\.0|1\.0)\b", sagt), sagt
    print(f"OK 7: „scharf“ geht nur, wenn alles geklärt ist und kein anderes Programm handelt ({len(faelle)} Fälle)")


def test_8_eigene_nummern():
    """Der Helfer und der Bot müssen dieselben Orders für die eigenen halten, sonst hält „scharf“ den Bot selbst für den zweiten."""
    b = broker(2.0)
    j = Journal(DATA_DIR / "journal.db")
    j.log_exit(j.get_all_open_trades()[0]["id"], exit_price=1200.0, exit_reason="x", t212_exit_order_id="78,79")
    merken("etf_modus.json", {"verworfen": ["80"], "ohne_id": [{"order_id": "81", "zeit": time.time(), "ticker": ETF}], "absicht": None, "notverkauf": []})
    merken("verkauf_unklar.json", {ETF: {"order_id": "82", "zeit": 1.0, "grund": "x", "menge": 1.0}})
    engine = be.BotEngine(client=b.client(), state=BotState(), settings_getter=load_settings, watchlist_getter=lambda: [])
    vom_bot = engine._etf_modus()._bekannte_ids()
    assert vom_bot == {"77", "78", "79", "80", "81"} and echt_konto.eigene_nummern() == vom_bot | {"82"}, (vom_bot, echt_konto.eigene_nummern())
    print("OK 8: Eigene Orders erkennt der Helfer an denselben Nummern wie der Bot")


def test_9_schluessel_pruefen():
    b = broker()
    assert gesagt(echt_konto.schluessel, b.client())[0] == 0
    b.bei_get = lambda pfad, n: nachbau.httpx.Response(401, text="")
    r, text = gesagt(echt_konto.schluessel, b.client())
    assert r == 1 and "nimmt den Schlüssel nicht an" in text, text
    b.bei_get = lambda pfad, n: nachbau.httpx.Response(403, text="") if pfad in ("/equity/history/orders", "/equity/orders", "/equity/metadata/instruments") else None
    r, text = gesagt(echt_konto.schluessel, b.client())
    assert r == 1 and text.rstrip().endswith("der auch das darf: offene Orders, Order-Historie, Titelverzeichnis"), text
    b.bei_get = lambda pfad, n: "502"
    try:
        gesagt(echt_konto.schluessel, b.client())
    except Trading212ApiError as exc:
        assert exc.status_code == 502
    else:
        raise AssertionError("eine Störung ist kein Urteil über den Schlüssel")
    print("OK 9: Ein falscher Schlüssel, ein fehlendes Recht und eine Störung sind dreierlei")


def test_10_notverkauf():
    b = broker(2.0, {ETF: 1.5, AKTIE: 5.0})
    merken("eigene_bestaende.json", {ETF: 1.5, AKTIE: 5.0})
    r, text = gesagt(echt_konto.notverkauf, b.client())
    assert r == 0 and "Verkauft: SXRVd_EQ" in text and b.bestand(ETF) == 1.5 and b.bestand(AKTIE) == 5.0, (r, text, b.pos)
    assert echt_status.stuecke_des_bots() == {} and echt_status.lies("schalter.json")["zuletzt"] == "kill"
    r, text = gesagt(echt_konto.notverkauf, b.client())
    assert r == 0 and "gehörte dem Bot nichts" in text and b.bestand(ETF) == 1.5, text
    b = broker(2.0)
    b.fuellplan = lambda o: []                                                       # Börse zu: Die Order bleibt liegen
    r, text = gesagt(echt_konto.notverkauf, b.client())
    assert r == 2 and "Börse zu?" in text and "2 Stück" not in text and len(b.offen()) == 1, text
    r, text = gesagt(echt_konto.notverkauf, b.client())
    assert r == 2 and len(b.offen()) == 1, "auch beim zweiten Mal liegt nur eine Order da"
    b = broker(2.0)
    b.bei_get = lambda pfad, n: "502"
    r, text = gesagt(echt_konto.notverkauf, b.client())
    assert r == 2 and "NOCH OFFEN" in text and "Verkauft: noch nichts" in text, "ohne Bestätigung von Trading 212 gilt nichts als verkauft: " + text
    print("OK 10: Der Notverkauf ohne laufenden Bot verkauft nur dessen Stücke und nie doppelt")


class Dashboard(http.server.BaseHTTPRequestHandler):
    antwort: dict = {}
    code, gefragt = 200, []

    def do_GET(self):
        self.gefragt.append((self.path, self.headers.get("Authorization"), self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()))
        text = json.dumps(self.antwort).encode()
        self.send_response(self.code if self.path != "/api/health" else 200)
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)

    do_POST = do_GET

    def log_message(self, *a):
        pass


def test_11_status():
    """Die ganze Ausgabe mit einem Kontostand an jeder Stelle, an der er vorkommen kann."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dashboard)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    echt = echt_status.ADRESSE, dict(echt_status.ZUGANG), pruefe_echt.GRENZE, echt_status.ziel_laut_taktik
    echt_status.ADRESSE = f"http://127.0.0.1:{server.server_port}"
    echt_status.ZUGANG.update(DASHBOARD_USERNAME="echtbot", DASHBOARD_PASSWORD="passwort")
    pruefe_echt.GRENZE = DATA_DIR.parent / "grenze"
    pruefe_echt.GRENZE.write_text("10\n", encoding="utf-8")
    echt_status.ziel_laut_taktik = lambda s: "5.0 % des Kontos"
    try:
        broker(2.0)
        merken("eigene_bestaende.json", {AKTIE: 7.77})
        merken("order_unklar.json", {"gesperrt": True, "grund": "Bei Trading 212 liegen 3.33 Stück"})
        merken("equity_guard.json", {"halted": False, "peak": 4321.0, "last_equity": 4321.0})
        merken("notifications.jsonl", {"ts": 1.0, "title": "Kauf SXRVd_EQ", "message": "2 Stück für 4321.00 EUR"})
        Dashboard.antwort = {"status": "RUNNING", "environment": "LIVE (echtes Geld!)", "engine_thread_alive": True, "last_error": None,
                             "last_loop_at": datetime.fromtimestamp(0, timezone.utc).isoformat(), "account_cash": {"free": 4321.0, "total": 8642.0},
                             "positions": [{"ticker": ETF, "quantity": 2.0, "current_price": 1200.0}, {"ticker": AKTIE, "quantity": 9.99, "current_price": 8.0}],
                             "etf": {"tag": "2027-01-08", "grund": "SMA50 drüber", "erledigt": False, "hindernis": "Es fehlen 4321 Euro",
                                     "etfs": [{"ticker": ETF, "ziel_pct": 10.0, "ist_pct": 5.5, "stueck": 2.0}], "unterwegs": [{"art": "KAUF", "ticker": ETF, "stueck": 2.0}]}}
        for vor_min, thread, fehler, soll in ((20, True, None, 1), (0, False, None, 1), (0, True, None, 0), (0, True, "Eigenkapital 4321.00 zu klein", 2)):
            Dashboard.antwort.update(last_loop_at=(datetime.now(timezone.utc) - timedelta(minutes=vor_min)).isoformat(), engine_thread_alive=thread, last_error=fehler)
            r, text = gesagt(echt_status.status)
            assert r == soll, (r, soll, text)
            assert not [z for z in ("4321", "8642", "3.33", "7.77", "9.99", "2.0 ", " 2 ", "passwort") if z in text], text
        assert "Stufe: 1" in text and "50% davon sind freies Geld" in text and "TUI1d_EQ (gehört einem Menschen und UNGEKLÄRT)" in text, text
        assert "Letzter Fehler: Eigenkapital – zu klein" in text and "trägt meine_stuecke ein" in text and "Not-Aus ausgelöst: nein" in text, text
        assert "letzter Durchlauf: vor 0 min" in text, text
        merken("equity_guard.json", {"halted": True, "peak": 4321.0})
        assert "Not-Aus ausgelöst: ja" in gesagt(echt_status.status)[1]
        assert f"{ETF} (gehört dem Bot)" in text and "Kaufsperre: Bei Trading 212 liegen – Stück" in text and "Kauf SXRVd_EQ" in text, text
        LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("10", "true"), encoding="utf-8")
        r, text = gesagt(echt_status.status)
        assert "SCHARF" in text and "Ziel 10 %, jetzt 5.5 %" in text and "Es fehlen – Euro" in text and "Order unterwegs: KAUF" in text, text
        Dashboard.antwort["etf"]["erledigt"] = True
        assert "jetzt 5.5 %, erledigt | SMA50 drüber" in gesagt(echt_status.status)[1]
        assert Dashboard.gefragt[-1][1] == "Basic ZWNodGJvdDpwYXNzd29ydA=="
        Dashboard.antwort["last_error"] = None                                       # sonst wäre der Rückgabewert schon deshalb 2
        LOCAL_SETTINGS_FILE.unlink()                                                 # dann gilt settings.json, und das ist der Swing-Modus
        r, text = gesagt(echt_status.status)
        assert r == 2 and "ALARM" in text and "handelt nicht" not in text, text
        LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("10", "true"), encoding="utf-8")

        Dashboard.antwort = {"ok": True, "closed_positions": [ETF], "errors": []}
        assert gesagt(echt_status.kill) == (0, "Verkauft: SXRVd_EQ\n") and Dashboard.gefragt[-1][::2] == ("/api/kill", '{"liquidate_all": false}')
        assert Dashboard.gefragt[-2][0] == "/api/health", "hängt der Bot, darf der Notverkauf nicht sieben Minuten auf den Kill-Switch warten"
        Dashboard.antwort = {"ok": True, "closed_positions": [], "errors": ["SXRVd_EQ: 2 Stück sind NICHT verkauft"]}
        assert gesagt(echt_status.kill) == (2, "Verkauft: noch nichts\nNOCH OFFEN: SXRVd_EQ: – Stück sind NICHT verkauft\n")
        Dashboard.antwort, Dashboard.code = {"detail": "Start fehlgeschlagen bei 4321 Euro"}, 500
        r, text = gesagt(echt_status.kill)
        assert r == 1 and "fehlgeschlagen bei – Euro" in text, text
        server.shutdown()
        server.server_close()
        r, text = gesagt(echt_status.kill)
        assert r == 1 and "antwortet nicht" in text, text
        assert gesagt(echt_status.status)[0] == 1
    finally:
        echt_status.ADRESSE, pruefe_echt.GRENZE, echt_status.ziel_laut_taktik = echt[0], echt[2], echt[3]
        echt_status.ZUGANG.clear()
    print("OK 11: Der Status nennt keinen Kontostand, keine Stückzahl und kein Passwort, und sein Rückgabewert stimmt")


def test_12_neu_planen():
    """Nach „scharf 10“ darf der Plan von heute früh mit 50 % nicht mehr gelten. Welche Felder zum Plan gehören, sagt der Bot selbst."""
    b = broker()
    s = {**load_settings(), "etf_einsatz_pct": 50}
    m = be.BotEngine(client=b.client(), state=BotState(), settings_getter=lambda: s, watchlist_getter=lambda: [])._etf_modus()
    m._schlusskurse = lambda *a: pd.Series([100.0 + i for i in range(300)], index=pd.bdate_range(end="2027-01-01", periods=300))
    m.st.update(absicht={"ticker": ETF, "order_id": "9"}, bestand={ETF: 2.0})
    vorher = json.loads(json.dumps(m.st))
    assert m._planen(taktik("h1_bremse"), date(2027, 1, 4), s) and m.st["ziel"] == {"SXRV.DE": 0.5} and echt_status.lies("etf_modus.json") == m.st
    assert echt_status.neu_planen() == 0 and echt_status.lies("etf_modus.json") == vorher, "nur der Plan ist weg, die offene Order bleibt vermerkt"
    datei = DATA_DIR / "etf_modus.json"
    datei.write_text("{halb", encoding="utf-8")                                      # unlesbar: Dann sperrt sich der Bot, und das soll so bleiben
    assert echt_status.neu_planen() == 0 and datei.read_text(encoding="utf-8") == "{halb"
    datei.unlink()
    assert echt_status.neu_planen() == 0 and not datei.exists()
    print("OK 12: Ein neuer Einsatz gilt sofort, und eine offene Order geht dabei nicht verloren")


def test_13_programm_gehoert_root():
    """Könnte der Bot sein Programm ändern, könnte er sich auch selbst scharf schalten. Nur data/ gehört ihm."""
    with tempfile.TemporaryDirectory() as ordner:
        bot = pathlib.Path(ordner).resolve()
        for name in ("run.py", "app/main.py", "data/journal.db", "app/data/kurse.csv"):
            (bot / name).parent.mkdir(parents=True, exist_ok=True)
            (bot / name).write_text("x", encoding="utf-8")
        echt = pruefe_echt.BOT, pruefe_echt.nur_root
        pruefe_echt.BOT = bot
        try:
            for nicht_root, erwartet in (((), []), (("main.py",), ["app/main.py"]), (("app",), ["app"]), (("journal.db", "kurse.csv"), ["app/data/kurse.csv"])):
                pruefe_echt.nur_root = lambda p: p.name not in nicht_root
                assert [p.relative_to(bot).as_posix() for p in pruefe_echt.fremd_aenderbar(bot)] == erwartet, (nicht_root, erwartet)
        finally:
            pruefe_echt.BOT, pruefe_echt.nur_root = echt
    broker(2.0)
    assert pruefe_echt.fremde_trades({ETF}) == [] and pruefe_echt.fremde_trades(set()) == [ETF]
    (DATA_DIR / "journal.db").write_bytes(b"kaputt" * 100)
    assert pruefe_echt.fremde_trades({ETF}) == []
    (DATA_DIR / "journal.db").unlink()
    print("OK 13: Die Kontrolle vor dem Start findet jede Datei des Programms, die jemand anderes als root ändern könnte")


def test_14_kontrolle_bei_jedem_durchlauf():
    """Verschwindet settings.local.json im Betrieb, gälte ohne lauf_echt.py der Swing-Modus aus settings.json: Aktien mit echtem Geld, auch in Stufe 1."""
    import app.config
    import lauf_echt
    echt = app.config.env_settings, pruefe_echt.GRENZE
    app.config.env_settings = SimpleNamespace(t212_environment="live", enable_live_trading=True, t212_base_url=pruefe_echt.ECHT, t212_api_key="k", t212_api_secret="g",
                                              dashboard_host="127.0.0.1", dashboard_port=8011, dashboard_username="echtbot", dashboard_password="x" * 48)
    pruefe_echt.GRENZE = DATA_DIR.parent / "grenze"
    pruefe_echt.GRENZE.write_text("10\n", encoding="utf-8")
    try:
        b = broker()
        engine = be.BotEngine(client=b.client(), state=BotState(), settings_getter=lauf_echt.geprueft, watchlist_getter=lambda: [], dry_run=False)
        gut = engine._einstellungen()
        assert gut["strategy_mode"] == "etf" and engine._settings_fehler is None
        LOCAL_SETTINGS_FILE.unlink()
        assert load_settings()["strategy_mode"] == "swing", "sonst prüft dieser Test nichts"
        assert engine._einstellungen() == gut and "strategy_mode ist 'swing'" in engine._settings_fehler, engine._settings_fehler
        LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("50", "true"), encoding="utf-8")      # von Hand über die Grenze
        assert engine._einstellungen() == gut and "höchstens 10 %" in engine._settings_fehler, engine._settings_fehler
        LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("10", "true"), encoding="utf-8")      # so schreibt es „scharf“
        assert engine._einstellungen()["etf_echtgeld"] is True and engine._settings_fehler is None
    finally:
        app.config.env_settings, pruefe_echt.GRENZE = echt
    assert "ExecStart=/opt/tradebot-echt/pakete/aktuell/bin/python server/lauf_echt.py\n" in DIENST
    print("OK 14: Fehlt die Einstellung im Betrieb oder liegt sie über der Grenze, bleibt es beim letzten guten Stand, und der Bot meldet es")


def test_15_nach_dem_notverkauf_zaehlt_das_depot():
    """Ohne Journal „gehörte dem Bot nichts“. Dass seine Stücke trotzdem daliegen, muss jemand sagen."""
    for wie in ("fehlt", "leer", "heil"):
        b = broker(2.0, {ETF: 1.5, AKTIE: 5.0})
        merken("eigene_bestaende.json", {ETF: 1.5, AKTIE: 5.0})
        if wie == "fehlt":
            (DATA_DIR / "journal.db").unlink()
        elif wie == "leer":
            (DATA_DIR / "journal.db").write_bytes(b"")
        assert gesagt(echt_konto.notverkauf, b.client())[0] == 0
        r, text = gesagt(echt_konto.nachsehen, b.client())
        assert (r, b.bestand(ETF)) == ((0, 1.5) if wie == "heil" else (2, 3.5)), (wie, r, text, b.pos)
        assert ("NOCH OFFEN" in text) == (wie != "heil") and not re.search(r"\b(2|1\.5|3\.5|5)\b", text), text
    b = broker(2.0)
    b.verzug = 10.0                                                                 # das Depot zeigt den Verkauf erst nach 10 s
    assert gesagt(echt_konto.notverkauf, b.client())[0] == 0 and gesagt(echt_konto.nachsehen, b.client()) == (0, "")
    print("OK 15: Nach dem Notverkauf zählt das Depot, nicht das Journal")


def test_16_worum_sich_niemand_mehr_kuemmert():
    """Nach „entschaerfen“, „stoppen“ und einem gescheiterten „scharf“ sagt das Skript, was noch daliegt. Auch ein Kauf, der gerade erst unterwegs ist."""
    broker()
    assert echt_status.gehoert() == []
    for absicht, soll in (({"art": "KAUF", "ticker": ETF, "order_id": "9"}, [f"{ETF} (ein Kauf ist noch unterwegs)"]), ({"art": "VERKAUF", "ticker": ETF, "order_id": "9"}, []), (None, [])):
        merken("etf_modus.json", {"absicht": absicht})
        assert echt_status.gehoert() == soll, (absicht, echt_status.gehoert())
    broker(2.0)
    assert echt_status.gehoert() == [ETF]
    (DATA_DIR / "etf_modus.json").write_text("{halb", encoding="utf-8")
    assert echt_status.gehoert() == [ETF]
    print("OK 16: Auch ein Kauf, der noch unterwegs ist, wird genannt")


def test_17_nicht_gestartet_kommt_aufs_handy():
    """Startet der Dienst nicht, gibt es auch keine Tagesmeldung. Dann sagt es die Kontrolle selbst, aber nicht alle zehn Minuten."""
    import app.notifications as meldungen
    echt = pruefe_echt.BOT, meldungen._push, meldungen._push_url
    verschickt = []
    with tempfile.TemporaryDirectory() as ordner:
        pruefe_echt.BOT = pathlib.Path(ordner)
        (pruefe_echt.BOT / "data").mkdir()
        meldungen._push, meldungen._push_url = lambda url, titel: verschickt.append(titel), lambda: "https://push.invalid/x"
        try:
            pruefe_echt.melden()
            pruefe_echt.melden()
            assert len(verschickt) == 1 and "NICHT GESTARTET" in verschickt[0], verschickt
            alt = time.time() - 7 * 3600
            os.utime(pruefe_echt.BOT / "data" / "nicht_gestartet", (alt, alt))
            pruefe_echt.melden()
            assert len(verschickt) == 2, verschickt
            meldungen._push_url = lambda: ""
            os.utime(pruefe_echt.BOT / "data" / "nicht_gestartet", (alt, alt))
            pruefe_echt.melden()
            assert len(verschickt) == 2, "ohne PUSH_URL geht nichts raus"
        finally:
            pruefe_echt.BOT, meldungen._push, meldungen._push_url = echt
    print("OK 17: Hält die Kontrolle den Start auf, kommt das aufs Handy, höchstens alle sechs Stunden")


def test_18_meldungen_sagen_echtes_geld():
    """Übungs-Bot und echter Bot melden sich mit denselben Überschriften. Wer „NOT-AUS“ liest, muss sofort wissen, um welches Konto es geht."""
    import app.notifications as meldungen
    import lauf_echt
    echt = meldungen._push, lauf_echt.verschicken, be.notify
    verschickt = []
    lauf_echt.verschicken = lambda url, titel: (nachbau.ECHTES_SLEEP(0.5), verschickt.append(titel))      # ein langsames Netz
    be.notify = lambda titel, *a, **k: threading.Thread(target=meldungen._push, args=("https://push.invalid/x", titel), daemon=True).start()      # wie notify()
    try:
        assert gesagt(echt_konto.notverkauf, broker(2.0).client())[0] == 0
        assert sorted(verschickt) == ["ECHTES GELD: KILL-SWITCH ausgelöst", "ECHTES GELD: Verkauf SXRVd_EQ"], ("Er ist fertig, bevor die Meldung draußen ist", verschickt)
    finally:
        meldungen._push, lauf_echt.verschicken, be.notify = echt
    quelle = (WURZEL / "server" / "lauf_echt.py").read_text(encoding="utf-8")
    assert quelle.index("app.notifications._push = mit_namen") < quelle.index("runpy.run_path("), "auch der laufende Bot"
    print("OK 18: Auf dem Handy steht, dass es um echtes Geld geht")


def test_19_ein_anderes_programm_nach_scharf():
    """„scharf“ sucht nur einmal nach einem zweiten Bot. Kommt er später dazu, sagt es pruefen."""
    def sagt(vorbereiten, **k):
        b = broker(**k)
        vorbereiten(b)
        return gesagt(echt_konto.andere, b.client(), time.time() - 600)
    for name, soll, vorbereiten, k in (
            ("leeres Konto", "keins", lambda b: None, {}), ("nur der Bot selbst", "keins", lambda b: None, {"bot": 2.0}),
            ("ein Mensch", "keins", lambda b: order(b, "IOS"), {}), ("vor dem Start", "keins", lambda b: order(b, vor_s=5000), {}),
            ("ein Programm", "JA!", lambda b: order(b), {"bot": 2.0}), ("ohne Absender", "JA!", lambda b: order(b, None), {}),
            ("noch offen", "JA!", lambda b: order(b, status="NEW"), {}),
            ("eigene Order unterwegs", "gerade nicht", lambda b: (order(b), merken("etf_modus.json", {"absicht": {"order_id": None}})), {})):
        r, text = sagt(vorbereiten, **k)
        assert r == 0 and f"Anderes Programm am Konto: {soll}" in text, (name, r, text)
        assert not re.search(r"\b(9000|1200|2\.0|1\.0)\b", text), text
    print("OK 19: Handelt nach „scharf“ ein anderes Programm am selben Konto, sagt es pruefen")


def test_20_notverkauf_trotz_kaputter_einstellungen():
    """Ist settings.json oder settings.local.json nicht lesbar, verkauft er trotzdem, was dem Bot gehört, und sonst nichts."""
    import app.config
    def kaputt(*_):
        raise ValueError("Expecting value: line 1 column 95 (char 94)")
    vorher, app.config.load_settings = app.config.load_settings, kaputt
    try:
        b = broker(2.0, {ETF: 1.5, AKTIE: 5.0})
        merken("eigene_bestaende.json", {ETF: 1.5, AKTIE: 5.0})
        r, text = gesagt(echt_konto.notverkauf, b.client())
        assert (r, b.bestand(ETF), b.bestand(AKTIE)) == (0, 1.5, 5.0), (r, text, b.pos)
        assert gesagt(echt_konto.nachsehen, b.client()) == (0, "")
    finally:
        app.config.load_settings = vorher
    print("OK 20: Kaputte Einstellungen halten den Notverkauf nicht auf")


def test_21_volle_platte():
    """Lässt sich bot.log nicht mehr schreiben, zeigt Python zu jeder Zeile einen Fehlerbericht. Im Notverkauf waren das 1.700 Zeilen mit Stückzahlen darin, und
    das Ergebnis stand ganz unten."""
    def voll(*_):
        raise OSError(28, "No space left on device")
    b, fehler = broker(2.0), io.StringIO()
    logging.raiseExceptions = True
    log = logging.StreamHandler(SimpleNamespace(write=voll, flush=lambda: None))
    logging.getLogger().addHandler(log)
    logging.disable(logging.NOTSET)                     # nachbau_t212 schaltet das Log sonst ab
    try:
        with contextlib.redirect_stderr(fehler):
            logging.getLogger("probe").warning("so sieht es sonst aus")
            assert "Logging error" in fehler.getvalue(), "sonst sagt dieser Test nichts"
            fehler.seek(0), fehler.truncate()
            assert (gesagt(echt_konto.notverkauf, b.client())[0], b.bestand(ETF)) == (0, 0), b.pos
    finally:
        logging.disable(logging.CRITICAL)
        logging.getLogger().removeHandler(log)
        logging.raiseExceptions = True
    assert "Logging error" not in fehler.getvalue(), fehler.getvalue()[:600]
    print("OK 21: Auf einer vollen Platte steht beim Notverkauf nur das Ergebnis da")


def test_22_der_status_antwortet_trotzdem():
    """Fehlen im Betrieb die Einstellungen, arbeitet der Bot weiter. Antwortete er im Status mit „Fehler 500“, hielte ihn der Wächter für tot. Und wer ihn
    deshalb neu startet, macht aus einem lebenden Bot einen toten: Ohne Einstellungen startet er nicht."""
    import app.config
    import app.notifications as meldungen
    import lauf_echt
    import waechter
    from fastapi.testclient import TestClient
    env, zugang = app.config.env_settings, ("echtbot", "x" * 48)
    neu = dict(t212_environment="live", enable_live_trading=True, t212_api_key="k", t212_api_secret="g", dashboard_host="127.0.0.1", dashboard_port=8011,
               dashboard_username=zugang[0], dashboard_password=zugang[1])
    alt, echt, geladen = {k: getattr(env, k) for k in neu}, (pruefe_echt.GRENZE, app.config.load_settings, be.BotEngine, meldungen._push), sys.modules.pop("app.main", None)
    pruefe_echt.GRENZE = DATA_DIR.parent / "grenze"
    pruefe_echt.GRENZE.write_text("10\n", encoding="utf-8")
    try:
        for k, w in neu.items():
            setattr(env, k, w)
        b = broker()
        LOCAL_SETTINGS_FILE.write_text(VORLAGE % ("10", "true"), encoding="utf-8")
        lauf_echt.einhaengen()                                                       # genau so startet ihn der Dienst
        import app.main as haupt
        haupt._client = b.client()
        engine = haupt.get_engine()
        engine.is_running = lambda: True
        engine._einstellungen()                                                      # der erste Durchlauf, da war noch alles gut
        for text, fehler in ((None, "strategy_mode ist 'swing'"), ("{halb", "fehlerhaft"), (VORLAGE % ("50", "true"), "höchstens 10 %"), (VORLAGE % ("10", "true"), None)):
            LOCAL_SETTINGS_FILE.unlink(missing_ok=True)
            if text:
                LOCAL_SETTINGS_FILE.write_text(text, encoding="utf-8")
            engine._einstellungen()
            haupt.state.touch_loop(engine._settings_fehler)
            antwort = TestClient(haupt.app, raise_server_exceptions=False).get("/api/status", auth=zugang)
            assert antwort.status_code == 200, (text, antwort.status_code)
            stand = antwort.json()
            assert waechter.lebenszeichen(stand, waechter.jetzt()) and "etf" in stand, (text, stand)
            assert fehler in stand["last_error"] if fehler else stand["last_error"] is None, (text, stand["last_error"])      # verschwiegen wird er nicht
            s = haupt._waechter.settings()
            assert s["tagesbericht_enabled"] is s["etf_echtgeld"] is True and s["etf_einsatz_pct"] == 10, "auch die Tagesmeldung geht weiter raus"
        LOCAL_SETTINGS_FILE.unlink()
        lauf_echt.letzter_guter = {}
        try:
            haupt.load_settings()
        except ValueError:
            pass
        else:
            raise AssertionError("Gab es noch nie einen guten Stand, ist das ein Fehler. Leere Einstellungen hießen: Er startet still nicht")
    finally:
        pruefe_echt.GRENZE, app.config.load_settings, be.BotEngine, meldungen._push = echt
        for k, w in alt.items():
            setattr(env, k, w)
        sys.modules.pop("app.main", None)
        if geladen:
            sys.modules["app.main"] = geladen
    print("OK 22: Fehlen im Betrieb die Einstellungen, antwortet der Status trotzdem und nennt den Fehler, und die Tagesmeldung kommt")


if __name__ == "__main__":
    test_1_zugangsdaten()
    test_2_kontrolle_vor_dem_start()
    test_3_dieselben_werte_ueberall()
    test_4_keine_betraege_in_der_ausgabe()
    test_5_wem_gehoert_was()
    test_6_stuecke_eintragen()
    test_7_bereit()
    test_8_eigene_nummern()
    test_9_schluessel_pruefen()
    test_10_notverkauf()
    test_11_status()
    test_12_neu_planen()
    test_13_programm_gehoert_root()
    test_14_kontrolle_bei_jedem_durchlauf()
    test_15_nach_dem_notverkauf_zaehlt_das_depot()
    test_16_worum_sich_niemand_mehr_kuemmert()
    test_17_nicht_gestartet_kommt_aufs_handy()
    test_18_meldungen_sagen_echtes_geld()
    test_19_ein_anderes_programm_nach_scharf()
    test_20_notverkauf_trotz_kaputter_einstellungen()
    test_21_volle_platte()
    test_22_der_status_antwortet_trotzdem()
    print("ALLE TESTS BESTANDEN")
