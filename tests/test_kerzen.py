"""Tests Kerzen-Archiv (ohne Netz): Speichern, Lesen, Splits, Luecken, Wikipedia-Listen.

Der Hauptteil laesst den Sammler gut zwei Monate lang jeden Abend gegen ein nachgebautes Yahoo laufen, mit Ausfaellen,
Splits und Volumen 0. Danach muss jede Kerze da sein und auf der richtigen Kursbasis stehen.
"""
import math
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd

from sim.kerzen import archiv as ka

UTC = timezone.utc
ka.log = lambda *_: None                                                         # keine Protokollzeilen im Test
ka.PAUSE_S = 0
ordner = Path(tempfile.mkdtemp())

# ------------------------------------------------------------------ 1 Speichern und Lesen
db = ordner / "k.db"
con = ka.verbindung(db)
jetzt = datetime(2026, 12, 18, 15, 0, 30, tzinfo=UTC)
idx = pd.date_range("2026-12-18 14:57", periods=4, freq="1min", tz="UTC")       # 14:57..15:00
df = pd.DataFrame(dict(open=1.0, high=2.0, low=0.5, close=1.5, volume=10.0), index=idx)
assert ka.speichern(con, "X", "1m", df, "yahoo", jetzt) == 3                     # 15:00-Kerze laeuft noch
df2 = df.assign(close=1.6)
assert ka.speichern(con, "X", "1m", df2, "yahoo", jetzt) == 3
assert con.execute("SELECT COUNT(*), MAX(close) FROM kerzen").fetchone() == (3, 1.6)   # ersetzt, nicht doppelt
# Volumen 0 ersetzt kein richtiges Volumen, ein neues Volumen schon
ka.speichern(con, "X", "1m", df2.assign(volume=0.0), "yahoo", jetzt)
assert con.execute("SELECT MIN(volume) FROM kerzen").fetchone()[0] == 10
ka.speichern(con, "X", "1m", df2.assign(volume=12.0), "yahoo", jetzt)
assert con.execute("SELECT MIN(volume) FROM kerzen").fetchone()[0] == 12
# andere Quelle derselben Kerze bleibt getrennt
assert ka.speichern(con, "X", "1m", df, "alpaca", jetzt) == 3
assert con.execute("SELECT COUNT(*) FROM kerzen").fetchone()[0] == 6
# Tageskerze von heute ist noch offen
dd = pd.DataFrame(dict(open=1.0, high=2.0, low=0.5, close=1.5, volume=1.0),
                  index=pd.to_datetime(["2026-12-17", "2026-12-18"]))
assert ka.speichern(con, "X", "1d", dd, "yahoo", jetzt) == 1
assert ka._letzte(con, "1m", ["X", "Y"]) == {"X": int(idx[2].timestamp())}
con.close()
r = ka.lesen(["X"], "1m", db=db)
assert len(r["X"]) == 3 and str(r["X"].index.tz) == "America/New_York" and r["X"]["close"].iloc[-1] == 1.6
assert list(ka.lesen(["X"], "1d", db=db)["X"].index) == [pd.Timestamp("2026-12-17")]
assert ka.lesen([], "1m", db=db) == {} and list(ka.lesen(None, "1m", db=db)) == ["X"]
# Stuecke fuer 1m: hoechstens 7 Tage
st = ka.abschnitte(datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 20, tzinfo=UTC), 7)
assert len(st) == 3 and st[-1][1].day == 20 and all((b - a).days <= 7 for a, b in st)
# Pfad aus der Umgebung; fehlt die Datei, kommt ein Fehler statt einer neuen leeren Datenbank
os.environ["KERZEN_DB"] = str(db)
assert ka.db_pfad() == db
try:
    ka.lesen(["X"], "1d", db=ordner / "gibt-es-nicht.db")
    raise AssertionError("fehlende Datenbank muss auffallen")
except FileNotFoundError as e:
    assert "KERZEN_DB" in str(e)
assert not (ordner / "gibt-es-nicht.db").exists()
# Splits beim Lesen: Kerze vom 10.11. um 15:00, danach 10:1 am 17.11. und eine Abspaltung (1,05) am 20.11.
tage = pd.DataFrame(dict(close=[100.0]), index=pd.to_datetime(["2026-11-10"]))
teilungen = [(int(pd.Timestamp("2026-11-17").timestamp()), 10.0), (int(pd.Timestamp("2026-11-20").timestamp()), 1.05)]
for stand, kurs in (("2026-11-11", 1070.0),        # vor beiden geholt: beide fehlen sicher
                    ("2026-11-18", 107.0),         # 10:1 schon drin, die Abspaltung fehlt
                    ("2026-11-21", 101.9047619),   # alles drin: nichts zu tun, auch wenn der Kurs daneben liegt
                    ("2026-11-21", 1019.047619)):  # 10:1 muesste drin sein, ist es aber sichtbar nicht (Sicherheitsnetz)
    kerze = pd.DataFrame(dict(open=kurs, high=kurs, low=kurs, close=kurs, volume=7.0),
                         index=pd.DatetimeIndex(["2026-11-10 15:00"], tz="UTC").tz_convert("America/New_York"))
    aus = ka.auf_1d_basis(kerze, pd.Series([int(pd.Timestamp(stand).timestamp())]), tage, teilungen)
    assert abs(aus["close"].iloc[0] - 101.9047619) < 1e-6 and abs(aus["volume"].iloc[0] - 73.5) < 1e-9, (stand, kurs, aus)
    assert kerze["close"].iloc[0] == kurs                                        # Eingabe bleibt unveraendert
print("OK 1: Speichern, Volumen 0, Lesen, Splits, fehlende Datenbank")


# ------------------------------------------------------------------ 2 Sammler gegen ein nachgebautes Yahoo
class Yahoo:
    """Verhaelt sich wie Yahoo (gemessen 2026-12-27): 1d immer auf neuester Kursbasis, Intraday-Kurse nur um Splits im
    angefragten Zeitraum umgerechnet, Intraday-Volumen nie. Beginnt der Abruf mitten im Handel, hat die erste Kerze Volumen 0.
    Zu alte Zeitraeume lehnt es ab. Stoerungen: ausfall = Titel fehlt, abbruch = Fehler, loch = ein Stueck mittendrin fehlt."""
    ZEITEN = {"1m": [(14, 30), (14, 31), (17, 0), (20, 59)], "5m": [(14, 30), (17, 0), (20, 55)],
              "1h": [(14, 30), (17, 30), (20, 30)], "1d": [(0, 0)]}

    LETZTE = {(0, 0), (20, 59), (20, 55), (20, 30)}                               # diese Kerzen enden am Tagesschluss

    def __init__(self, splits, ausfall=0.0, abbruch=0.0, loch=0.0, seed=1):
        self.splits = {s: [(pd.Timestamp(t, tz="UTC"), f) for t, f in v] for s, v in splits.items()}
        self.ausfall, self.abbruch, self.loch = ausfall, abbruch, loch
        self.z, self.jetzt, self.abrufe = random.Random(seed), None, []

    @classmethod
    def wahr(cls, s, t):
        """Kurs in heutigen Aktien: Der Tagesschluss laeuft glatt, im Tag schwankt der Kurs um 3 % darum."""
        tage = (t.normalize() - pd.Timestamp("2024-01-01", tz="UTC")).days
        im_tag = 0.0 if (t.hour, t.minute) in cls.LETZTE else 0.03 * (-1) ** (t.minute + t.hour)
        return (50 + 10 * len(s)) * (1 + 0.2 * math.sin(tage / 40)) * (1 + im_tag)

    def faktor(self, s, t, von=None, bis=None):
        """Produkt aller Splits nach dem Tag von t, wahlweise nur im Zeitraum von..bis."""
        p = 1.0
        for tag, f in self.splits.get(s, []):
            if t.normalize() < tag and (von is None or von <= tag) and (bis is None or tag <= bis):
                p *= f
        return p

    def __call__(self, symbols, intervall, start, ende):
        self.abrufe.append((tuple(symbols), intervall, start, ende))
        if self.z.random() < self.abbruch:
            raise RuntimeError("Zeitueberschreitung")
        assert intervall == "1d" or self.jetzt - start < timedelta(days=ka.GRENZE_TAGE[intervall] + 1), "Yahoo: Zeitraum zu alt"
        start, ende, jetzt = pd.Timestamp(start), min(pd.Timestamp(ende), pd.Timestamp(self.jetzt)), pd.Timestamp(self.jetzt)
        daten, splits, div = {}, [], []
        for s in symbols:
            if self.z.random() < self.ausfall:
                continue
            erster = pd.Timestamp("2024-01-01", tz="UTC") if intervall == "1d" else start.normalize()
            zeilen = {}
            for tag in pd.bdate_range(max(erster, start.normalize()), ende.normalize()):
                for h, m in self.ZEITEN[intervall]:
                    t = tag + timedelta(hours=h, minutes=m)
                    if not (start <= t < ende):
                        continue
                    handel = self.wahr(s, t) * self.faktor(s, t)                  # Kurs, wie er damals an der Boerse stand
                    fuer = self.faktor(s, t, bis=jetzt) if intervall == "1d" else self.faktor(s, t, von=start, bis=ende)
                    vol = 1000 / self.faktor(s, t) * (self.faktor(s, t, bis=jetzt) if intervall == "1d" else 1)
                    zeilen[t] = [handel / fuer] * 4 + [vol]
            if not zeilen:
                continue
            k = pd.DataFrame.from_dict(zeilen, orient="index", columns=["open", "high", "low", "close", "volume"])
            if intervall == "1d":
                k.index = k.index.tz_localize(None)
                splits += [(s, int(t.timestamp()), f) for t, f in self.splits.get(s, []) if start <= t <= jetzt]
                div += [(s, int(pd.Timestamp("2026-10-01", tz="UTC").timestamp()), 0.5)] if start <= pd.Timestamp("2026-10-01", tz="UTC") else []
            else:
                if start > start.normalize() + timedelta(hours=14, minutes=30) and k.index[0].normalize() == start.normalize():
                    k.iloc[0, 4] = 0.0
            if self.z.random() < self.loch and len(k) > 3:
                a = self.z.randrange(1, len(k) - 1)                               # Loch mittendrin, erste und letzte Kerze sind da
                k = k.drop(k.index[a:min(a + self.z.randrange(1, 9), len(k) - 1)])
            daten[s] = k
        return daten, splits, div


def lauf(yahoo, db, von, tage, symbols, letzte_ohne_fehler=2):
    """Jeden Tag ein Lauf, meist 22:30 UTC, manchmal mitten im Handel. Die letzten Laeufe (Wochenende) ohne Ausfaelle."""
    con, fehler = ka.verbindung(db), []
    ka._yahoo = yahoo
    for i in range(tage):
        jetzt = datetime.fromisoformat(von).replace(hour=16 if i % 5 == 0 else 22, minute=30, tzinfo=UTC) + timedelta(days=i)
        yahoo.jetzt = jetzt
        if i >= tage - letzte_ohne_fehler:
            yahoo.ausfall = yahoo.abbruch = yahoo.loch = 0.0
        for iv in ("1m", "5m", "1h", "1d"):
            ka.hole_intervall(con, symbols, iv, fehler, jetzt, zurueck=800)
    con.close()
    return fehler, jetzt


def pruefen(yahoo, db, erster_lauf, ende, symbols):
    """Jede Kerze seit dem ersten Lauf muss da sein, Kurs und Volumen muessen stimmen."""
    for iv in ("1m", "5m", "1h", "1d"):
        r = ka.lesen(symbols, iv, db=db)
        for s in symbols:
            k = r[s]
            zeit = k.index.tz_localize("UTC") if iv == "1d" else k.index.tz_convert("UTC")
            beginn = pd.Timestamp("2024-01-01", tz="UTC") if iv == "1d" else erster_lauf - timedelta(days=ka.GRENZE_TAGE[iv] - 1)
            soll = [tag + timedelta(hours=h, minutes=m) for tag in pd.bdate_range(beginn.normalize(), ende.normalize())
                    for h, m in Yahoo.ZEITEN[iv]]
            soll = [t for t in soll if t >= beginn and t + timedelta(seconds=ka.SEKUNDEN[iv]) <= ende]
            fehlend = sorted(set(soll) - set(zeit))
            assert not fehlend, (iv, s, len(fehlend), fehlend[:3])
            for t, preis, vol in zip(zeit, k["close"], k["volume"]):
                assert abs(preis / Yahoo.wahr(s, t) - 1) < 0.003, (iv, s, t, preis, Yahoo.wahr(s, t))
                assert abs(vol - 1000) < 1e-6, (iv, s, t, vol)


titel = ["A", "BB", "CCC"]
splits = {"A": [("2026-11-04", 10.0)], "BB": [("2026-10-20", 2.0), ("2026-11-16", 1.06)]}   # 10:1, 2:1, kleine Abspaltung
# a) ohne Stoerung: keine Fehlermeldung, alles stimmt
y = Yahoo(splits)
fehler, ende = lauf(y, ordner / "a.db", "2026-10-10", 58, titel)
assert ende.weekday() == 6 and not fehler, fehler[:3]                            # letzter Lauf an einem Sonntag
pruefen(y, ordner / "a.db", pd.Timestamp("2026-10-10 22:30", tz="UTC"), pd.Timestamp(ende), titel)
assert list(ka.dividenden("A", ordner / "a.db")) == [0.5]
# b) mit vielen Ausfaellen: Fehler werden gemeldet, nach dem naechsten sauberen Wochenende fehlt nichts
for seed in (2, 3):
    y = Yahoo(splits, ausfall=0.15, abbruch=0.1, loch=0.2, seed=seed)
    fehler, ende = lauf(y, ordner / f"b{seed}.db", "2026-10-10", 58, titel)
    assert any("keine Kurse fuer" in f for f in fehler) and any("Zeitueberschreitung" in f for f in fehler)
    pruefen(y, ordner / f"b{seed}.db", pd.Timestamp("2026-10-10 22:30", tz="UTC"), pd.Timestamp(ende), titel)
print("OK 2: 3 x 58 Tage mit Splits, Ausfaellen und Volumen 0: keine Luecke, keine falsche Kursbasis")

# ------------------------------------------------------------------ 3 Einzelfaelle beim Holen
# Faellt ein Stueck aus, wird dahinter nichts gespeichert (sonst entstuende eine Luecke, die niemand mehr schliesst)
db = ordner / "c.db"
con, fehler = ka.verbindung(db), []
jetzt = datetime(2026, 11, 14, 22, 30, tzinfo=UTC)                               # Samstag


class Zweites(Yahoo):
    """Beim zweiten Abruf fehlt ein Titel (oder der ganze Abruf scheitert), alle anderen klappen."""
    ganz = False

    def __call__(self, symbols, intervall, start, ende):
        zweiter = len(self.abrufe) == 1
        daten, splits, div = super().__call__(symbols, intervall, start, ende)
        if zweiter and self.ganz:
            raise RuntimeError("Zeitueberschreitung")
        return {s: k for s, k in daten.items() if not (zweiter and s == "A")}, splits, div


ka._yahoo = Zweites({})
ka._yahoo.jetzt = jetzt
ka.hole_intervall(con, ["A", "BB"], "1m", fehler, jetzt)
letzte = ka._letzte(con, "1m", ["A", "BB"])
assert len(fehler) == 1 and "keine Kurse fuer A" in fehler[0], fehler
assert letzte["A"] < letzte["BB"] - 15 * 86400                                   # A endet nach dem ersten Stueck
ka._yahoo = Zweites({})
ka._yahoo.ganz, ka._yahoo.jetzt = True, jetzt
ka.hole_intervall(con, ["CCC"], "1m", fehler, jetzt)
assert "Zeitueberschreitung" in fehler.pop() and ka._letzte(con, "1m", ["CCC"])["CCC"] == letzte["A"]
# Sammler stand 40 Tage still: nicht weiter zurueck fragen, als Yahoo liefert (sonst lehnt es den ganzen Abruf ab)
spaeter = jetzt + timedelta(days=40)
ka._yahoo.jetzt = spaeter
ka.hole_intervall(con, ["CCC"], "1m", fehler, spaeter)
assert spaeter.weekday() < 5 and len(fehler) == 1 and ka._letzte(con, "1m", ["CCC"])["CCC"] > spaeter.timestamp() - 86400
con.execute("DELETE FROM kerzen WHERE symbol='CCC'")
# Titel mit altem Stand bekommen eine eigene Gruppe und ziehen die anderen nicht zurueck
g2 = ka._gruppen(con, ["A", "BB", "NEU"], "1m")
assert [namen for namen, _ in g2] == [["BB"], ["A"], ["NEU"]] and g2[2][1] is None
# Split erkannt, aber Historie nicht ladbar: nichts speichern, melden, naechster Lauf holt es nach
ka._yahoo = Yahoo({"A": [("2026-11-12", 4.0)]})
ka._yahoo.jetzt = datetime(2026, 11, 11, 22, 30, tzinfo=UTC)
ka.hole_intervall(con, ["A"], "1d", fehler, ka._yahoo.jetzt)
vorher = con.execute("SELECT COUNT(*), SUM(close) FROM kerzen WHERE symbol='A' AND intervall='1d'").fetchone()
gut = ka._yahoo
gut.jetzt = jetzt
ka._yahoo = lambda s, iv, a, b: gut(s, iv, a, b) if a > ka.ANFANG else ({}, [], [])
ka.hole_intervall(con, ["A"], "1d", fehler, jetzt)
assert "Split erkannt" in fehler[-1]
assert con.execute("SELECT COUNT(*), SUM(close) FROM kerzen WHERE symbol='A' AND intervall='1d'").fetchone() == vorher
assert con.execute("SELECT COUNT(*) FROM splits").fetchone()[0] == 0
ka._yahoo = gut
ka.hole_intervall(con, ["A"], "1d", fehler, jetzt)
con.close()
k = ka.lesen(["A"], "1d", db=db)["A"]
assert k["close"].pct_change().abs().max() < 0.05 and k.index[-1] == pd.Timestamp("2026-11-13")
print("OK 3: ausgefallenes Stueck, alter Stand, Split ohne Historie")

# ------------------------------------------------------------------ 4 Wikipedia-Listen und fruehere Mitglieder
con, fehler = ka.verbindung(ordner / "w.db"), []
try:
    import lxml  # noqa: F401
except ImportError:
    print("UEBERSPRUNGEN 4a: lxml fehlt (pip install -r sim/requirements.txt)")
else:
    navi = "<table><tr><th>Navigation</th></tr><tr><td>Energie</td></tr></table>"
    seiten = {"List_of_S%26P_500_companies": '<table id="constituents"><tr><th>Symbol</th><th>Security</th></tr>'
                                             "<tr><td>BRK.B</td><td>Berkshire</td></tr><tr><td>AAPL</td><td>Apple</td></tr></table>" + navi,
              "Historical_components_of_the_S%26P_500": navi + '<table id="changes"><tr><th>Date</th><th>Added</th><th>Removed</th></tr>'
                                                        "<tr><td>2026-12-21</td><td>LNG</td><td>ARE</td></tr></table>"}
    ka._seite = lambda url: seiten[url.rsplit("/", 1)[1]]
    assert ka.sp500_mitglieder(con, fehler, jetzt) == ["BRK-B", "AAPL"] and not fehler
    inhalt = dict(con.execute("SELECT art, inhalt FROM mitglieder").fetchall())
    assert "ARE" in inhalt["aenderungen"] and "Navigation" not in inhalt["aenderungen"]
    seiten["Historical_components_of_the_S%26P_500"] = navi                      # Tabelle umgezogen: melden, nicht Falsches speichern
    assert ka.sp500_mitglieder(con, fehler, jetzt + timedelta(days=1)) == ["BRK-B", "AAPL"]
    assert len(fehler) == 1 and "aenderungen" in fehler[0]
# Fruehere Mitglieder bleiben im Archiv aktuell, tote Titel werden nach 30 Tagen nicht mehr gefragt
for s, bis in (("RAUS", "2026-11-10"), ("TOT", "2026-08-01")):
    tage = pd.bdate_range(end=bis, periods=5)
    ka.speichern(con, s, "1d", pd.DataFrame(dict(open=1.0, high=1.0, low=1.0, close=1.0, volume=1.0), index=tage), "yahoo", jetzt)
assert ka._fruehere(con, jetzt) == ["RAUS"]
con.close()
print("OK 4: Mitgliederliste, Aenderungsliste, fruehere Mitglieder")

assert "app.trading212_client" not in sys.modules
print("ALLE KERZEN-TESTS BESTANDEN")
