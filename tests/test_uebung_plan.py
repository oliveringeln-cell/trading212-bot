"""Der Fahrplan des Übungslaufs (server/uebung_plan.py). Kein Netz, kein Konto, kein systemd: Was er damit täte, wird nur mitgeschrieben.
Auf einem nachgebauten Server spielt ihn server/probe.sh durch.
Start:  python tests/test_uebung_plan.py"""
import contextlib
import importlib.util
import io
import json
import logging
import pathlib
import re
import sys
import tempfile
from datetime import datetime, timedelta

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
import httpx
from app.kalender import xetra_offen

spec = importlib.util.spec_from_file_location("uebung_plan", WURZEL / "server" / "uebung_plan.py")
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)
ECHT = {name: getattr(plan, name) for name in ("jetzt", "machen", "als_bot", "bot", "systemctl", "handel_laeuft", "ORDER")}


def um(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=plan.BERLIN)


@contextlib.contextmanager
def server(uhr: str = "2027-01-04 08:00"):
    """Ein leerer Ordner statt des Servers und eine Uhr, die nur der Test stellt. Danach ist alles wie vorher."""
    ordner = pathlib.Path(tempfile.mkdtemp())
    plan.BASIS, plan.BOT, plan.ERLEDIGT, plan.PLAN = ordner, ordner / "uebungsbot", ordner / "erledigt.csv", ordner / "plan.csv"
    (plan.BOT / "data").mkdir(parents=True)
    stand = {"jetzt": um(uhr)}
    plan.jetzt = lambda: stand["jetzt"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield stand
    finally:
        for name, wert in ECHT.items():
            setattr(plan, name, wert)


def gescheitert(was, *args) -> str:
    try:
        was(*args)
    except (SystemExit, ValueError, RuntimeError) as e:
        return str(e)
    raise AssertionError("hätte scheitern müssen")


def test_1_der_plan_im_repo():
    punkte = plan.lesen((WURZEL / "server" / "uebung_plan.csv").read_text(encoding="utf-8"))
    assert plan.maengel(punkte, um("2026-12-30 18:00"), xetra_offen) == []
    assert {p.art for p in punkte} >= {"Einsatz", *plan.STOERUNGEN}
    # Zu jedem Morgen bis zum 13. Januar gehört ein anderer Einsatz als am Tag davor, sonst handelt der Bot nicht
    werte = [10] + [p.zahl for p in punkte if p.art == "Einsatz"]
    assert len(werte) == 8 and all(a != b for a, b in zip(werte, werte[1:])), werte
    print("OK 1: Der Plan im Repo ist in Ordnung")


def test_2_was_ein_plan_nicht_darf():
    for zeilen, grund in (("morgen;Einsatz 10", "nicht lesbar"), ("2027-01-04 25:00;Start", "nicht lesbar"), ("2027-01-04 18:10;Einsatz", "nicht lesbar"),
                          ("2027-01-04 18:10;Verkaufen", "nicht lesbar"), ("2027-01-04 18:10;Einsatz 10;x", "nicht lesbar")):
        assert grund in gescheitert(plan.lesen, zeilen), zeilen
    for zeilen, grund in (("", "Zukunft"), ("2027-01-03 18:10;Einsatz 10", "Zukunft"), ("2027-01-05 18:10;Einsatz 60", "10 bis 50"),
                          ("2027-01-05 18:10;Einsatz 9", "10 bis 50"), ("2027-01-05 09:00;Einsatz 10", "Da handelt der Bot"),
                          ("2027-01-05 17:04;Einsatz 10", "Da handelt der Bot"), ("2027-01-05 09:05;Netz weg 0", "1 bis 60"),
                          ("2027-01-05 09:05;Netz weg 61", "1 bis 60"), ("2027-01-09 09:05;Neustart", "kein Handel"),
                          ("2027-01-05 09:05;Neustart\n2027-01-05 11:00;Netz weg 5", "eine Störung am Tag"),
                          ("2027-01-05 11:00;Kill-Switch", "fehlt ein Start"), ("2027-01-05 08:00;Start\n2027-01-05 11:00;Kill-Switch", "fehlt ein Start"),
                          ("2027-01-05 08:30;Start\n2027-01-05 08:30;Freigeben", "zur selben Zeit")):
        m = plan.maengel(plan.lesen(zeilen), um("2027-01-04 08:00"), xetra_offen)
        assert len(m) == 1 and grund in m[0], (zeilen, m)
    gut = "﻿# Kommentar\r\n\r\n2027-01-05 08:59;Einsatz 10\r\n2027-01-05 17:05;Einsatz 50\n 2027-01-09 12:00;Einsatz 10 \n2027-01-06 11:00;Kill-Switch\n2027-01-07 08:30;Start"
    assert plan.maengel(plan.lesen(gut), um("2027-01-04 08:00"), xetra_offen) == []
    alt = "2026-01-05 11:00;Einsatz 99\n2027-01-05 18:10;Einsatz 10"           # was vorbei ist, stört nicht mehr
    assert plan.maengel(plan.lesen(alt), um("2027-01-04 08:00"), xetra_offen) == []
    print("OK 2: Ein falscher Plan wird abgelehnt, mit dem richtigen Grund")


def test_3_zeitgeber():
    punkte = plan.lesen("2027-01-04 07:59;Freigeben\n2027-01-04 18:10;Einsatz 50\n2027-07-05 09:05;Neustart")
    zeiten = [z for z in plan.zeitgeber(punkte, um("2027-01-04 08:00")).splitlines() if z.startswith("OnCalendar")]
    assert zeiten == ["OnCalendar=2027-01-04 18:10:00 Europe/Berlin", "OnCalendar=2027-07-05 09:05:00 Europe/Berlin"], zeiten
    print("OK 3: Der Server weckt den Plan zu den richtigen Zeiten, in deutscher Zeit")


def test_4_jeder_punkt_genau_einmal():
    gemacht = []
    with server("2027-01-05 08:59") as stand:
        punkte = plan.lesen("2027-01-05 09:00;Netz weg 30\n2027-01-05 18:10;Einsatz 10\n2027-01-06 08:30;Freigeben\n2027-01-07 09:05;Neustart")
        plan.machen = lambda p: gemacht.append(p.was) or "ging gut; alles\nda"

        def weiter(uhr: str, erwartet: list[str]):
            stand["jetzt"] = um(uhr)
            assert plan.faellig(punkte) == 0
            assert gemacht == erwartet, (uhr, gemacht)
            gemacht.clear()

        weiter("2027-01-05 08:59", [])
        weiter("2027-01-05 09:00", ["Netz weg 30"])
        weiter("2027-01-05 09:00", [])                        # der Zeitgeber weckt zweimal
        weiter("2027-01-06 08:31", ["Einsatz 10", "Freigeben"])      # nachts war der Server aus: beides wird nachgeholt
        weiter("2027-01-07 09:21", [])                        # 16 Minuten zu spät für eine Störung
        notiert = plan.erledigt()
        assert notiert["2027-01-05 09:00;Netz weg 30"] == "09:00 Uhr: ging gut; alles da", notiert
        assert "ausgefallen" in notiert["2027-01-07 09:05;Neustart"]
        weiter("2027-01-07 09:06", [])                        # auch wenn die Uhr zurückgestellt wird
        assert "4 von 4" in plan.zeigen(punkte) and "Neustart | 09:21 Uhr: ausgefallen" in plan.zeigen(punkte), plan.zeigen(punkte)

    with server("2027-01-06 09:11"):                          # 15 Stunden und eine Minute zu spät
        assert plan.faellig(punkte[1:2]) == 0 and not gemacht and "ausgefallen" in plan.erledigt()["2027-01-05 18:10;Einsatz 10"]
    print("OK 4: Jeder Punkt läuft genau einmal. Eine verspätete Störung fällt aus")


def test_5_absturz_und_fehler():
    with server("2027-01-05 18:10"):
        punkte = plan.lesen("2027-01-05 18:09;Freigeben\n2027-01-05 18:10;Einsatz 10")
        gemacht = []

        def stromausfall(p):
            gemacht.append(p.was)
            raise KeyboardInterrupt

        plan.machen = stromausfall
        with contextlib.suppress(KeyboardInterrupt):
            plan.faellig(punkte)
        assert plan.erledigt() == {"2027-01-05 18:09;Freigeben": "18:10 Uhr: begonnen"}

        def fehler(p):
            gemacht.append(p.was)
            raise RuntimeError("ging schief")

        plan.machen = fehler
        assert plan.faellig(punkte) == 1 and gemacht == ["Freigeben", "Einsatz 10"], gemacht      # der begonnene Punkt läuft nicht noch einmal
        assert plan.erledigt()["2027-01-05 18:10;Einsatz 10"] == "18:10 Uhr: GESCHEITERT: ging schief"

    with server("2027-01-05 18:10"):                          # Platte voll: Dann lieber gar nichts machen, sonst liefe der Punkt jedes Mal wieder
        plan.machen = lambda p: gemacht.append("zu viel")
        plan.ERLEDIGT = plan.BASIS / "gibt-es-nicht" / "erledigt.csv"
        with contextlib.suppress(OSError):
            plan.faellig(punkte)
        assert "zu viel" not in gemacht
    print("OK 5: Nach einem Absturz oder Fehler wiederholt sich nichts, und die nächsten Punkte kommen trotzdem dran")


def test_6_einsatz():
    with server():
        datei, zettel = plan.BOT / "settings.local.json", plan.BOT / "data" / "stoerungen.csv"
        datei.write_text(json.dumps({"strategy_mode": "etf", "etf_einsatz_pct": 50.0, "auto_start": True}), encoding="utf-8")

        def stelle(wert, uhr):
            return plan.einsatz(wert, um(uhr), xetra_offen)

        assert "gilt ab 05.01.2027" in stelle(10.0, "2027-01-04 18:10")
        assert json.loads(datei.read_text(encoding="utf-8")) == {"strategy_mode": "etf", "etf_einsatz_pct": 10.0, "auto_start": True}
        assert "galt schon" in stelle(10.0, "2027-01-04 18:11")
        stelle(20.0, "2027-01-04 18:12")                      # am selben Abend noch einmal: Nur der letzte Wert steht da
        with open(zettel, "a", encoding="utf-8") as f:
            f.write("2027-01-06;Neustart;ja\n")
        stelle(50.0, "2027-01-08 18:10")                      # Freitag: gilt ab Montag
        stelle(10.0, "2027-01-12 08:59")                      # morgens vor dem Handel: gilt noch heute
        stelle(50.0, "2027-03-25 18:10")                      # Gründonnerstag: gilt ab Dienstag nach Ostern
        assert zettel.read_text(encoding="utf-8").splitlines() == ["Datum;was;richtig gemeldet", "2027-01-05;Einsatz 20;ja", "2027-01-06;Neustart;ja",
                                                                   "2027-01-11;Einsatz 50;ja", "2027-01-12;Einsatz 10;ja", "2027-03-30;Einsatz 50;ja"]
        vorher = datei.read_bytes(), zettel.read_bytes()
        for wert, uhr, grund in ((10.0, "2027-01-12 09:00", "handelt gerade"), (10.0, "2027-01-12 17:04", "handelt gerade"),
                                 (51.0, "2027-01-12 18:10", "10 bis 50"), (0.0, "2027-01-12 18:10", "10 bis 50")):
            assert grund in gescheitert(stelle, wert, uhr)
        assert (datei.read_bytes(), zettel.read_bytes()) == vorher
        datei.write_text('{"strategy_mode": "swing"}', encoding="utf-8")
        assert "ETF-Modus" in gescheitert(stelle, 10.0, "2027-01-12 18:10")
    print("OK 6: Der Einsatz wechselt nur außerhalb des Handels, höchstens auf 50 %, und steht für das Zeugnis auf dem Zettel")


def test_7_freigeben():
    text = (WURZEL / "app" / "etf_modus.py").read_text(encoding="utf-8")
    assert plan.VON_HAND in text, "Der Bot nennt den Verkauf eines Menschen jetzt anders, dann erkennt der Plan die Sperre nicht mehr"
    with server():
        sperre = plan.BOT / "data" / "order_unklar.json"
        assert "keine Kaufsperre" in plan.freigeben(um("2027-01-15 08:30"))
        for inhalt in ('{"gesperrt": true, "art": "kauf_unklar", "grund": "Kauf unklar"}', '{"art": "etf", "grund": "Bestand unklar"}', "kaputt", "[]",
                       '{"art": "bestand", "grund": "außerhalb des Bots verkauft"}'):
            sperre.write_text(inhalt, encoding="utf-8")
            assert "ein Mensch nachsehen" in gescheitert(plan.freigeben, um("2027-01-15 08:30")) and sperre.exists(), inhalt
        grund = "In SXRVd_EQ wurden 0.4 Stück außerhalb des Bots verkauft. Der Bot kauft erst nach Freigabe wieder."
        sperre.write_text(json.dumps({"gesperrt": True, "art": "etf", "grund": grund}), encoding="utf-8")
        assert "gelöst" in plan.freigeben(um("2027-01-15 08:30")) and not sperre.exists()
        assert grund in json.loads((plan.BASIS / "papierkorb" / "order_unklar-20270115-083000.json").read_text(encoding="utf-8"))["grund"]
    print("OK 7: Der Plan löst nur die Sperre nach dem Verkauf eines Menschen, jede andere bleibt")


def test_8_kill_switch_und_start():
    gedrueckt = []
    with server("2027-01-20 11:00") as stand:
        punkte = plan.lesen("2027-01-20 11:00;Kill-Switch\n2027-01-21 08:30;Start\n2027-01-22 08:30;Start")
        lage = {"status": "RUNNING"}

        def bot(weg, inhalt=None, hoechstens_s=0):
            if inhalt is not None:
                gedrueckt.append((weg, inhalt))
            return {**lage, "closed_positions": ["SXRVd_EQ"], "errors": []}

        plan.bot, plan.handel_laeuft = bot, lambda *a: True
        assert plan.faellig(punkte) == 0 and gedrueckt == [("/api/kill", {"liquidate_all": False})], gedrueckt      # nur, was dem Bot gehört
        assert "Notverkauf: SXRVd_EQ. Fehler: 0" in plan.erledigt()[punkte[0].name]
        stand["jetzt"] = um("2027-01-21 08:30")
        assert plan.faellig(punkte) == 0 and gedrueckt[1:] == [("/api/start", {})]
        stand["jetzt"] = um("2027-01-22 08:30")               # inzwischen kann ihn nur ein Mensch ausgeschaltet haben
        assert plan.faellig(punkte) == 1 and len(gedrueckt) == 2 and "nicht gemacht" in plan.erledigt()[punkte[2].name]

    for vorher in ("STOPPED", "PAUSED"):                      # Da hat schon ein Mensch eingegriffen: kein Kill, und am nächsten Tag kein Start
        with server("2027-01-20 11:00") as stand:
            plan.bot, plan.handel_laeuft, lage["status"] = bot, lambda *a: True, vorher
            gedrueckt.clear()
            assert plan.faellig(punkte) == 1
            stand["jetzt"] = um("2027-01-21 08:30")
            assert plan.faellig(punkte) == 1 and not gedrueckt, gedrueckt
    print("OK 8: Der Plan schaltet den Bot nur ein, wenn er ihn selbst ausgeschaltet hat")


def test_9_neustart_und_netz():
    # Die Zeile, an der er eine Order erkennt, schreibt hier dieselbe Bibliothek wie beim Bot
    zeilen, lauscher = [], logging.Handler()
    lauscher.emit = lambda eintrag: zeilen.append(eintrag.getMessage() + "\n")
    logger, stufe = logging.getLogger("httpx"), logging.getLogger("httpx").level
    logger.addHandler(lauscher)
    logger.setLevel(logging.INFO)
    try:
        with httpx.Client(base_url="https://demo.trading212.com/api/v0", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))) as c:
            for art, weg in (("GET", "/equity/orders"), ("GET", "/equity/portfolio"), ("POST", "/equity/orders/limit"), ("POST", "/equity/orders/market")):
                c.request(art, weg)
    finally:
        logger.removeHandler(lauscher)
        logger.setLevel(stufe)
    assert [bool(re.search(plan.ORDER, z)) for z in zeilen] == [False, False, False, True], zeilen
    assert "/equity/orders/market" in (WURZEL / "app" / "trading212_client.py").read_text(encoding="utf-8")

    befehle, popen, schlaf = [], plan.subprocess.Popen, plan.time.sleep

    class Protokoll:                                          # statt journalctl
        def __init__(self, befehl, **kw):
            assert befehl[:2] == ["timeout", "3600"] and "tradebot-uebung" in befehl, befehl
            self.stdout = iter(protokoll)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            befehle.append("Protokoll zu")

        def terminate(self):
            pass

    def systemctl(*befehl):
        befehle.append(" ".join(befehl))
        return "0.0.0.0/0" if "IPAddressDeny" in befehl else "4711"

    try:
        plan.subprocess.Popen, plan.systemctl, plan.handel_laeuft = Protokoll, systemctl, lambda *a: True
        protokoll = zeilen
        assert "nach 0 Sekunden" in plan.neustart() and "kill -s KILL tradebot-uebung" in befehle, befehle
        befehle.clear()
        protokoll = zeilen[:3]
        assert "nichts getan" in plan.neustart() and not [b for b in befehle if b.startswith("kill")], befehle
        plan.handel_laeuft, protokoll = lambda *a: False, zeilen
        assert "kam in 5 Minuten nicht wieder" in gescheitert(plan.neustart)

        befehle.clear()
        dauer = []
        plan.time.sleep = dauer.append
        plan.bot = lambda weg: {"last_error": "API-Fehler"}
        zu, auf = ("set-property --runtime tradebot-uebung IPAddressAllow=localhost IPAddressDeny=any",
                   "set-property --runtime tradebot-uebung IPAddressAllow= IPAddressDeny=")
        assert "Fehler: ja" in plan.netz_weg(30) and dauer == [1800]
        assert befehle == [zu, "show -p IPAddressDeny --value tradebot-uebung", auf], befehle

        def abbruch(s):
            raise KeyboardInterrupt

        befehle.clear()
        plan.time.sleep = abbruch
        with contextlib.suppress(KeyboardInterrupt):
            plan.netz_weg(30)
        assert befehle[-1] == auf, befehle                    # das Netz kommt auch dann wieder
    finally:
        plan.subprocess.Popen, plan.time.sleep = popen, schlaf
        for name, wert in ECHT.items():
            setattr(plan, name, wert)
    print("OK 9: Abgewürgt wird nur mitten in einer Order, und das Netz kommt immer wieder")


if __name__ == "__main__":
    gewaehlt = sys.argv[1:]
    for name, test in list(globals().items()):
        if name.startswith("test_") and (not gewaehlt or name in gewaehlt):
            test()
    print("ALLE TESTS GRÜN")
