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
import types
from datetime import datetime, timedelta

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
import httpx
import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.bot_engine as be
from app.kalender import xetra_offen

spec = importlib.util.spec_from_file_location("uebung_plan", WURZEL / "server" / "uebung_plan.py")
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)
ECHT, ECHTE_UHR = dict(vars(plan)), be.datetime


def um(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=plan.BERLIN)


@contextlib.contextmanager
def server(uhr: str = "2027-01-04 08:00"):
    """Ein leerer Ordner statt des Servers und eine Uhr, die nur der Test stellt. Danach ist alles wie vorher."""
    ordner = pathlib.Path(tempfile.mkdtemp())
    plan.BASIS, plan.BOT, plan.ERLEDIGT, plan.PLAN = ordner, ordner / "uebungsbot", ordner / "erledigt.csv", ordner / "plan.csv"
    (plan.BOT / "data").mkdir(parents=True)
    (plan.BOT / "app" / "strategy").mkdir(parents=True)
    (plan.BOT / "app" / "strategy" / "etf_ziel.py").write_text('    key = "h1_bremse"\n', encoding="utf-8")
    stand = {"jetzt": um(uhr)}
    plan.jetzt = lambda: stand["jetzt"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield stand
    finally:
        alles_wie_vorher()


def alles_wie_vorher():
    for name, wert in ECHT.items():
        setattr(plan, name, wert)
    be.datetime = ECHTE_UHR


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
    werte = [10] + [int(p.wert) for p in punkte if p.art == "Einsatz"]
    assert len(werte) == 8 and all(a != b for a, b in zip(werte, werte[1:])), werte
    # Egal an welchem Tag nach dem 14. Januar der Mensch verkauft: Am nächsten Handelsmorgen ist die Sperre weg, vor 9:15 Uhr
    frei = {p.zeit.date() for p in punkte if p.art == "Freigeben" and p.zeit.hour == 8}
    morgen = [um("2027-01-15 08:25") + timedelta(days=i) for i in range(15)]
    assert frei == {m.date() for m in morgen if xetra_offen(m.date())} and len(frei) == 11, frei
    print("OK 1: Der Plan im Repo ist in Ordnung")


def test_1b_der_plan_mit_ersatztaktik():
    """Für den Fall, dass die echte Taktik 0 % will: Der Bot handelt trotzdem jeden Tag, und zehn der zwanzig Tage gehören der echten Taktik."""
    punkte = plan.lesen((WURZEL / "server" / "uebung_plan_halten.csv").read_text(encoding="utf-8"))
    with server():
        assert "kennt" in plan.maengel(punkte, um("2027-01-03 18:00"), xetra_offen)[0]                    # ein Bot ohne „Halten“ lehnt ihn ab
        (plan.BOT / "app" / "strategy" / "etf_ziel.py").write_text('    key = "h1_bremse"\n    key = "halten_nasdaq"\n', encoding="utf-8")
        assert plan.maengel(punkte, um("2027-01-03 18:00"), xetra_offen) == []
    tage = [um("2027-01-04 09:00") + timedelta(days=i) for i in range(26)]
    tage = [t for t in tage if xetra_offen(t.date())]                         # die zwanzig gezählten Handelstage bis zum 29. Januar
    assert len(tage) == 20

    def gilt(art: str, vorher: str, morgen: datetime) -> str:                 # was zuletzt umgestellt wurde, bevor an diesem Tag gehandelt wird
        return ([vorher] + [p.wert for p in punkte if p.art == art and p.zeit < morgen])[-1]
    taktik = {t.date().day: gilt("Taktik", "h1_bremse", t) for t in tage}
    einsatz = {t.date().day: int(gilt("Einsatz", "10", t)) for t in tage}
    halten = [tag for tag in taktik if taktik[tag] == "halten_nasdaq"]
    assert halten == [5, 6, 7, 8, 11, 12, 13, 14, 15, 18] and len(taktik) - len(halten) == 10, taktik
    # Vom 5. bis zum 13. wechselt der Einsatz jeden Tag zwischen 50 und 10 %, also handelt der Bot jeden Tag. Mit dem 4. sind das acht Orders
    assert [einsatz[tag] for tag in halten[:7]] == [50, 10, 50, 10, 50, 10, 50] and {einsatz[tag] for tag in taktik if tag >= 13} == {50}
    # Neustart und „Netz weg“ treffen Tage, an denen er kauft, und der Kill-Switch kommt, wenn er etwas hat
    stoerung = {p.zeit.date().day: p.art for p in punkte if p.art in plan.STOERUNGEN}
    assert stoerung == {7: "Neustart", 11: "Netz weg", 13: "Kill-Switch"} and all(einsatz[tag] == 50 for tag in stoerung)
    # Verkauft der Mensch am 14., 15. oder 18., ist die Sperre am nächsten Handelsmorgen weg. An allen dreien besitzt der Bot etwas
    frei = {p.zeit.date().day for p in punkte if p.art == "Freigeben" and p.zeit.hour == 8}
    assert frei == {tag for tag in taktik if tag >= 15} and {14, 15, 18} <= set(halten)
    print("OK 1b: Auch wenn die echte Taktik 0 % will, kommen mit dem zweiten Plan alle Orders und Störungen zusammen")


def test_2_was_ein_plan_nicht_darf():
    for zeilen, grund in (("morgen;Einsatz 10", "nicht lesbar"), ("2027-01-04 25:00;Start", "nicht lesbar"), ("2027-01-04 18:10;Einsatz", "nicht lesbar"),
                          ("2027-01-04 18:10;Verkaufen", "nicht lesbar"), ("2027-01-04 18:10;Einsatz 10;x", "nicht lesbar"),
                          ("2027-01-04 18:10;Taktik swing", "nicht lesbar"), ("2027-01-04 18:10;Freigeben 3", "nicht lesbar")):
        assert grund in gescheitert(plan.lesen, zeilen), zeilen
    for zeilen, grund in (("", "Zukunft"), ("2027-01-03 18:10;Einsatz 10", "Zukunft"), ("2027-01-05 18:10;Einsatz 60", "10 bis 50"),
                          ("2027-01-05 18:10;Einsatz 9", "10 bis 50"), ("2027-01-05 09:00;Einsatz 10", "Da handelt der Bot"),
                          ("2027-01-05 17:04;Einsatz 10", "Da handelt der Bot"), ("2027-01-05 09:05;Netz weg 0", "1 bis 60"),
                          ("2027-01-05 09:05;Netz weg 61", "1 bis 60"), ("2027-01-09 09:05;Neustart", "kein Handel"),
                          ("2027-01-05 08:59;Neustart", "kein Handel"), ("2027-01-05 20:00;Netz weg 5", "kein Handel"),
                          ("2027-01-05 18:10;Taktik h1_bremse", "kennt die Taktik nicht"),
                          ("2027-01-05 09:05;Neustart\n2027-01-05 11:00;Netz weg 5", "eine Störung am Tag"),
                          ("2027-01-05 11:00;Kill-Switch", "fehlt ein Start"), ("2027-01-05 08:00;Start\n2027-01-05 11:00;Kill-Switch", "fehlt ein Start"),
                          ("2027-01-05 08:30;Start\n2027-01-05 08:30;Freigeben", "zur selben Zeit")):
        m = plan.maengel(plan.lesen(zeilen), um("2027-01-04 08:00"), xetra_offen)
        assert len(m) == 1 and grund in m[0], (zeilen, m)
    gut = "﻿# Kommentar\r\n\r\n2027-01-05 08:59;Einsatz 10\r\n2027-01-05 17:05;Einsatz 50\n 2027-01-09 12:00;Einsatz 10 \n2027-01-06 11:00;Kill-Switch\n2027-01-07 08:30;Start"
    assert plan.maengel(plan.lesen(gut), um("2027-01-04 08:00"), xetra_offen) == []
    alt = "2026-01-05 11:00;Einsatz 99\n2027-01-05 18:10;Einsatz 10"           # was vorbei ist, stört nicht mehr
    assert plan.maengel(plan.lesen(alt), um("2027-01-04 08:00"), xetra_offen) == []
    with server():
        assert plan.maengel(plan.lesen("2027-01-05 18:10;Taktik h1_bremse"), um("2027-01-04 08:00"), xetra_offen) == []
        assert "Da handelt der Bot" in plan.maengel(plan.lesen("2027-01-05 10:00;Taktik h1_bremse"), um("2027-01-04 08:00"), xetra_offen)[0]
        assert "kennt" in plan.maengel(plan.lesen("2027-01-05 18:10;Taktik halten_nasdaq"), um("2027-01-04 08:00"), xetra_offen)[0]
    # Der alte Plan hat den Bot ausgeschaltet: Ein neuer ohne Start ließe ihn aus, und niemand merkte es
    assert "fehlt der Start" in plan.maengel(plan.lesen(alt), um("2027-01-04 08:00"), xetra_offen, True)[0]
    assert plan.maengel(plan.lesen("2027-01-05 08:30;Start"), um("2027-01-04 08:00"), xetra_offen, True) == []
    print("OK 2: Ein falscher Plan wird abgelehnt, mit dem richtigen Grund")


def test_3_zeitgeber():
    punkte = plan.lesen("2027-01-04 07:59;Freigeben\n2027-01-04 18:10;Einsatz 50\n2027-07-05 09:05;Neustart")
    datei = plan.zeitgeber(punkte, um("2027-01-04 08:00")).splitlines()
    assert {"Persistent=true", "AccuracySec=1s", "WantedBy=timers.target"} <= set(datei), datei      # „Persistent“: Er holt nach, was er verschlafen hat
    zeiten = [z for z in datei if z.startswith("OnCalendar")]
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


def test_6_umstellen():
    with server():
        datei, zettel = plan.BOT / "settings.local.json", plan.BOT / "data" / "stoerungen.csv"

        def bot_hat(**werte):
            datei.write_text(json.dumps({"strategy_mode": "etf", "auto_start": True, **werte}), encoding="utf-8")

        def stelle(neu, uhr, art="Einsatz"):
            return plan.umstellen(art, str(neu), um(uhr), xetra_offen)

        bot_hat(etf_einsatz_pct=50.0)
        assert "gilt ab 05.01.2027" in stelle(10, "2027-01-04 18:10")
        assert json.loads(datei.read_text(encoding="utf-8")) == {"strategy_mode": "etf", "etf_einsatz_pct": 10.0, "auto_start": True}
        assert "galt schon" in stelle(10, "2027-01-04 18:11")
        stelle(20, "2027-01-04 18:12")                        # am selben Abend noch einmal: Nur der letzte Wert steht da
        with open(zettel, "a", encoding="utf-8") as f:
            f.write("2027-01-06;Neustart;ja\n")
        stelle(50, "2027-01-08 18:10")                        # Freitag: gilt ab Montag
        stelle(10, "2027-01-12 08:59")                        # morgens vor dem Handel: gilt noch heute
        stelle(50, "2027-03-25 18:10")                        # Gründonnerstag: gilt ab Dienstag nach Ostern
        zeilen = ["Datum;was;richtig gemeldet", "2027-01-05;Einsatz 20;ja", "2027-01-06;Neustart;ja", "2027-01-11;Einsatz 50;ja",
                  "2027-01-12;Einsatz 10;ja", "2027-03-30;Einsatz 50;ja"]
        assert zettel.read_text(encoding="utf-8").splitlines() == zeilen
        vorher = datei.read_bytes(), zettel.read_bytes()
        for wert, uhr, grund in ((10, "2027-01-12 09:00", "handelt gerade"), (10, "2027-01-12 17:04", "handelt gerade"),
                                 (51, "2027-01-12 18:10", "10 bis 50"), (0, "2027-01-12 18:10", "10 bis 50")):
            assert grund in gescheitert(stelle, wert, uhr)
        assert "kennt die Taktik halten_nasdaq nicht" in gescheitert(stelle, "halten_nasdaq", "2027-03-30 18:10", "Taktik")
        assert (datei.read_bytes(), zettel.read_bytes()) == vorher

        (plan.BOT / "app" / "strategy" / "etf_ziel.py").write_text('key = "h1_bremse"\nkey = "halten_nasdaq"\n', encoding="utf-8")
        assert "gilt ab 31.03.2027" in stelle("halten_nasdaq", "2027-03-30 18:10", "Taktik")
        assert "gilt ab 31.03.2027" in stelle(10, "2027-03-30 18:11")                  # für denselben Morgen: beide Zeilen bleiben stehen
        stelle(50, "2027-03-31 18:10")
        assert "gilt ab 05.04.2027" in stelle("h1_bremse", "2027-04-02 18:10", "Taktik")
        assert json.loads(datei.read_text(encoding="utf-8")) == {"strategy_mode": "etf", "etf_einsatz_pct": 50.0, "auto_start": True, "etf_taktik": "h1_bremse"}
        assert zettel.read_text(encoding="utf-8").splitlines() == zeilen + ["2027-03-31;Taktik halten_nasdaq;ja", "2027-03-31;Einsatz 10;ja",
                                                                            "2027-04-01;Einsatz 50;ja", "2027-04-05;Taktik h1_bremse;ja"]

        # Ein Mensch stellt um und schreibt es nicht auf: Dann ändert der Plan nichts mehr, bis er die Zeile nachträgt
        vorher = zettel.read_bytes()
        for von_hand in (0, 0.0, 30.0, 50.5):
            bot_hat(etf_einsatz_pct=von_hand)
            assert "von Hand" in gescheitert(stelle, 10, "2027-04-06 18:10") and json.loads(datei.read_text(encoding="utf-8"))["etf_einsatz_pct"] == von_hand
        bot_hat(etf_einsatz_pct=50, etf_taktik="h1_nasdaq")
        assert "von Hand" in gescheitert(stelle, "halten_nasdaq", "2027-04-06 18:10", "Taktik") and zettel.read_bytes() == vorher
        zettel.write_text("2027-04-07;Einsatz 30;ja\n", encoding="utf-8")
        bot_hat(etf_einsatz_pct=30.0)
        assert "Einsatz neu: 10" in stelle(10, "2027-04-07 18:10")
        zettel.unlink()                                       # noch nie umgestellt: Es gelten die Standardwerte des Bots
        bot_hat()
        assert "Einsatz neu: 10" in stelle(10, "2027-04-07 18:10")
        bot_hat(strategy_mode="swing")
        assert "ETF-Modus" in gescheitert(stelle, 10, "2027-04-07 18:10")
    print("OK 6: Umgestellt wird nur außerhalb des Handels, höchstens auf 50 %, nie gegen einen Menschen, und es steht auf dem Zettel")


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


class Bot:
    """Der Bot, soweit der Plan ihn sieht. Welcher Knopf zuletzt gedrückt wurde, schreibt der echte Code des Bots auf."""
    def __init__(self, stand):
        self.stand, self.lage, self.knoepfe, self.stumm, self.stirbt = stand, "RUNNING", [], 0, False
        be.JOURNAL_DB_FILE = plan.BOT / "data" / "journal.db"
        be.datetime = type("Uhr", (datetime,), {"now": classmethod(lambda cls, tz=None: stand["jetzt"])})
        plan.bot, plan.prozess, plan.als_bot = self.frage, lambda: "4711", lambda *befehl: {"knopf": plan.knopf}[befehl[0]]()
        plan.time = types.SimpleNamespace(monotonic=lambda: stand["jetzt"].timestamp(), sleep=self.schlafen)

    def schlafen(self, sekunden):
        self.stand["jetzt"] += timedelta(seconds=sekunden)

    def druecke(self, knopf, lage):                           # von wem auch immer
        be.BotEngine._schalter_merken(types.SimpleNamespace(_schalter_datei=be.BotEngine._schalter_datei), knopf)
        self.lage = lage

    def frage(self, weg, inhalt=None, hoechstens_s=15):
        if self.stumm > 0:                                    # der Server ging eben erst an
            self.stumm -= 1
            raise ConnectionRefusedError
        if inhalt is not None:
            self.knoepfe.append((weg, inhalt))
            self.druecke(*{"/api/kill": ("kill", "STOPPED"), "/api/start": ("start", "RUNNING")}[weg])
            if self.stirbt:
                raise KeyboardInterrupt                       # Stromausfall, bevor der Plan das Ergebnis notieren kann
            self.schlafen(180)                                # so lange kann ein Notverkauf dauern
        return {"status": self.lage, "engine_thread_alive": self.lage != "STOPPED", "closed_positions": ["SXRVd_EQ"], "errors": []}


def test_8_kill_switch_und_start():
    punkte = plan.lesen("2027-01-20 11:00;Kill-Switch\n2027-01-21 08:30;Start\n2027-01-22 08:30;Start")
    kill, start = ("/api/kill", {"liquidate_all": False}), ("/api/start", {})        # verkauft nur, was dem Bot gehört

    with server("2027-01-20 11:00") as stand:
        b = Bot(stand)
        assert plan.faellig(punkte) == 0 and b.knoepfe == [kill], b.knoepfe
        assert "Notverkauf: SXRVd_EQ. Fehler: 0" in plan.erledigt()[punkte[0].name] and plan.plan_hat_ausgeschaltet(plan.knopf())
        stand["jetzt"] = um("2027-01-21 08:30")
        assert plan.faellig(punkte) == 0 and b.knoepfe == [kill, start] and not plan.plan_hat_ausgeschaltet(plan.knopf())
        b.druecke("kill", "STOPPED")                          # das war ein Mensch
        stand["jetzt"] = um("2027-01-22 08:30")
        assert plan.faellig(punkte) == 1 and len(b.knoepfe) == 2 and "nicht gemacht" in plan.erledigt()[punkte[2].name]

    # Nach dem Kill-Switch des Plans drückt ein Mensch: Dann bleibt es so, wie der Mensch es wollte
    for eingriff in ([("kill", "STOPPED")], [("start", "RUNNING"), ("kill", "STOPPED")], [("start", "RUNNING"), ("pause", "PAUSED")], [("start", "RUNNING")]):
        with server("2027-01-20 11:00") as stand:
            b = Bot(stand)
            assert plan.faellig(punkte) == 0
            for i, (knopf, lage) in enumerate(eingriff):
                stand["jetzt"] = um("2027-01-20 15:00") + timedelta(minutes=i)
                b.druecke(knopf, lage)
            stand["jetzt"] = um("2027-01-21 08:30")
            assert plan.faellig(punkte) == 1 and b.knoepfe == [kill] and b.lage == eingriff[-1][1], (eingriff, b.knoepfe)

    # Da hatte schon ein Mensch eingegriffen, und sei es in derselben Minute: kein Kill, und kein Start
    for knopf, vorher, wann in (("kill", "STOPPED", "09:30"), ("pause", "PAUSED", "09:30"), ("kill", "STOPPED", "11:00")):
        with server(f"2027-01-20 {wann}") as stand:
            b = Bot(stand)
            b.druecke(knopf, vorher)
            stand["jetzt"] = um("2027-01-20 11:00")
            assert plan.faellig(punkte) == 1 and f"({vorher})" in plan.erledigt()[punkte[0].name]
            stand["jetzt"] = um("2027-01-21 08:30")
            assert plan.faellig(punkte) == 1 and not b.knoepfe, b.knoepfe

    with server("2027-01-20 11:00") as stand:                 # Stromausfall gleich nach dem Kill-Switch: Es war trotzdem der Plan
        b = Bot(stand)
        b.stirbt = True
        stand["jetzt"] += timedelta(seconds=59)               # und der Bot notiert schon die nächste Minute
        frage = b.frage
        plan.bot = lambda weg, *rest: (b.schlafen(1) if rest else None, frage(weg, *rest))[1]
        with contextlib.suppress(KeyboardInterrupt):
            plan.faellig(punkte)
        assert plan.erledigt()[punkte[0].name].endswith(plan.DRUECKT) and "11:01" in plan.knopf()
        b.stirbt, stand["jetzt"] = False, um("2027-01-21 08:30")
        assert plan.faellig(punkte) == 0 and b.knoepfe == [kill, start]

    with server("2027-01-20 11:00") as stand:                 # Der Bot antwortet erst nach vier Minuten: Es war trotzdem der Plan
        b = Bot(stand)
        b.stumm = 120
        assert plan.faellig(punkte) == 0 and "11:04" in plan.knopf(), plan.knopf()
        stand["jetzt"] = um("2027-01-21 08:30")
        assert plan.faellig(punkte) == 0 and b.knoepfe == [kill, start]
    print("OK 8: Der Plan schaltet den Bot nur ein, wenn er ihn selbst ausgeschaltet hat und seitdem niemand einen Knopf gedrückt hat")


def test_8b_der_bot_antwortet_noch_nicht():
    punkte = plan.lesen("2027-01-20 11:00;Kill-Switch\n2027-01-21 08:30;Start")
    for stumm, klappt in ((30, True), (10_000, False)):       # 30 Fragen ohne Antwort sind eine Minute
        with server("2027-01-20 11:00") as stand:
            b = Bot(stand)
            b.stumm = stumm
            assert plan.faellig(punkte) == (not klappt) and bool(b.knoepfe) == klappt, (stumm, b.knoepfe)
            assert klappt or "keine Antwort" in plan.erledigt()[punkte[0].name]
        with server("2027-01-20 11:00") as stand:
            b = Bot(stand)
            plan.faellig(punkte)
            b.stumm, stand["jetzt"] = stumm, um("2027-01-21 08:41")
            assert plan.faellig(punkte) == (not klappt) and (b.lage == "RUNNING") == klappt, (stumm, b.knoepfe)
            assert klappt or "antwortet nicht" in plan.erledigt()[punkte[1].name]
        assert stand["jetzt"] < um("2027-01-21 08:50"), "irgendwann gibt er auf"

    with server("2027-01-20 11:00") as stand:                 # Er nimmt den Start an, aber der Handel läuft nicht
        b = Bot(stand)
        plan.faellig(punkte)
        b.druecke_echt = b.druecke
        b.druecke = lambda knopf, lage: b.druecke_echt(knopf, "STOPPED")
        stand["jetzt"] = um("2027-01-21 08:30")
        assert plan.faellig(punkte) == 1 and "läuft der Handel nicht" in plan.erledigt()[punkte[1].name]
        # „Läuft wieder“ heißt nach einem Neustart: ein neues Programm, und sein Handel läuft
        b.lage = "RUNNING"
        assert plan.handel_laeuft(10) and plan.handel_laeuft(10, "99") and not plan.handel_laeuft(10, "4711")
        b.lage = "STOPPED"
        assert not plan.handel_laeuft(10)
    print("OK 8b: Kommt der Server gerade erst hoch, wartet der Plan auf den Bot")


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
        assert "nicht wieder" in gescheitert(plan.neustart)
        dienst = (WURZEL / "server" / "tradebot-uebung.service").read_text(encoding="utf-8")
        assert plan.WIEDER_DA_S > int(re.search(r"^RestartMaxDelaySec=(\d+)", dienst, re.M)[1]) + 60, "So lange kann systemd mit dem Start warten"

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
        alles_wie_vorher()
    print("OK 9: Abgewürgt wird nur mitten in einer Order, und das Netz kommt immer wieder")


def test_10_wer_was_macht():
    """Alles im Ordner des Bots läuft als sein Benutzer, nie als root. Und jeder Punkt ruft genau das auf, was er soll."""
    aufrufe, antwort, run = [], {"code": 0}, plan.subprocess.run

    def nachgebaut(befehl, **wie):
        aufrufe.append((befehl, wie))
        return types.SimpleNamespace(returncode=antwort["code"], stdout="erst dies\n", stderr="dann das Ergebnis\n")

    def punkt(was):
        return plan.lesen(f"2027-01-05 18:10;{was}")[0]

    try:
        plan.subprocess.run = nachgebaut
        for was, erwartet in (("Einsatz 10", ["umstellen", "Einsatz", "10"]), ("Einsatz 50", ["umstellen", "Einsatz", "50"]), ("Freigeben", ["freigeben"]),
                              ("Taktik halten_nasdaq", ["umstellen", "Taktik", "halten_nasdaq"])):
            assert plan.machen(punkt(was)) == "dann das Ergebnis"
            (befehl, wie), = aufrufe
            aufrufe.clear()
            assert befehl == [sys.executable, "-I", "-X", "utf8", plan.__file__, *erwartet], befehl
            assert (wie["user"], wie["group"], wie["extra_groups"]) == ("tradebot", "tradebot", []), wie
            antwort["code"] = 1
            assert gescheitert(plan.machen, punkt(was)) == "dann das Ergebnis"
            antwort["code"] = 0
            aufrufe.clear()
        for name in ("netz_weg", "kill_switch", "start", "neustart"):
            setattr(plan, name, lambda *mit, name=name: (name, *mit))
        assert [plan.machen(punkt(was)) for was in ("Netz weg 30", "Kill-Switch", "Start", "Neustart")] == [
            ("netz_weg", 30), ("kill_switch", punkt("Kill-Switch")), ("start",), ("neustart",)] and not aufrufe
    finally:
        plan.subprocess.run = run
        alles_wie_vorher()
    print("OK 10: Jeder Punkt ruft das Richtige auf, im Ordner des Bots nie als root")


def test_11_aufruf_und_anzeige():
    def ruf(*befehl, eingabe=""):
        aus, echte_eingabe, sys.stdin = io.StringIO(), sys.stdin, io.StringIO(eingabe)
        try:
            with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
                code = plan.main(list(befehl))
        finally:
            sys.stdin = echte_eingabe
        return code, aus.getvalue()

    with server("2027-01-05 07:00") as stand:
        plan.PLAN.write_text("\n".join(f"2027-01-{tag:02} 08:25;Freigeben" for tag in range(5, 13)) + "\n2027-01-05 07:00;Netz weg 5\n", encoding="utf-8")

        def schief(p):
            raise RuntimeError("ging schief")

        plan.machen = schief
        assert ruf("faellig")[0] == 1, "systemd muss den Fehler sehen"
        plan.machen = lambda p: f"keine Kaufsperre da, {plan.UNNOETIG}" if p.zeit.day in (6, 9) else "Kaufsperre gelöst"
        for tag in range(5, 11):
            stand["jetzt"] = um(f"2027-01-{tag:02} 08:25")
            assert ruf("faellig")[0] == 0
        code, text = ruf("zeigen")
        assert code == 0 and text.splitlines() == [
            "Fahrplan: 7 von 9 Punkten vorbei", "   05.01. 07:00 Netz weg 5 | 07:00 Uhr: GESCHEITERT: ging schief",       # lange her, bleibt aber stehen
            *(f"   {tag}.01. 08:25 Freigeben | 08:25 Uhr: Kaufsperre gelöst" for tag in ("05", "07", "08", "10")),
            "   11.01. 08:25 Freigeben | geplant", "   12.01. 08:25 Freigeben | geplant"], text

        (plan.BOT / "settings.local.json").write_text('{"strategy_mode": "etf"}', encoding="utf-8")
        assert "gilt ab 11.01.2027" in ruf("umstellen", "Einsatz", "10", "2027-01-08T18:10")[1]
        assert "keine Kaufsperre" in ruf("freigeben")[1] and ruf("knopf")[1].strip() == "unbekannt"
        assert ruf("pruefen", eingabe="2027-01-11 18:10;Einsatz 50") == (0, "") and ruf("pruefen", eingabe="2027-01-11 18:10;Einsatz 60")[0] == 1
        assert "OnCalendar=2027-01-11 18:10:00" in ruf("zeitgeber", eingabe="2027-01-11 18:10;Einsatz 50")[1]

    with server("2027-01-20 11:00") as stand:                 # Der Plan verschwindet, solange der Bot seinetwegen aus ist
        b = Bot(stand)
        assert ruf("abschied") == (0, "")
        plan.faellig(plan.lesen("2027-01-20 11:00;Kill-Switch"))
        assert "ACHTUNG" in ruf("abschied")[1]
        assert "fehlt der Start" in ruf("pruefen", eingabe="2027-01-21 18:10;Einsatz 10")[1] and ruf("pruefen", eingabe="2027-01-21 08:30;Start")[0] == 0
        b.druecke("start", "RUNNING")
        assert ruf("abschied") == (0, "")
    print("OK 11: Fehler kommen bis zu systemd durch, und die Anzeige verschweigt keinen")


if __name__ == "__main__":
    gewaehlt = sys.argv[1:]
    for name, test in list(globals().items()):
        if name.startswith("test_") and (not gewaehlt or name in gewaehlt):
            test()
    print("ALLE TESTS GRÜN")
