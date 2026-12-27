"""Tests Kerzen-Archiv (ohne Netz): Speichern, Lesen, Splits, Luecken, Wikipedia-Listen.

Der Hauptteil laesst den ganzen Sammler (`holen`) gut zwei Monate lang jeden Abend gegen ein nachgebautes Yahoo laufen, mit
Ausfaellen, Splits, Volumen 0 und falschem Volumen. Danach muss jede Kerze da sein und auf der richtigen Kursbasis stehen.
"""
import json
import math
import os
import random
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd

from sim.kerzen import archiv as ka

UTC = timezone.utc
ka.log = lambda *_: None                                                         # keine Protokollzeilen im Test
ka.PAUSE_S = 0
echtes_yahoo = ka._yahoo                                                         # wird unten durch einen Nachbau ersetzt
echte_verbindung = ka.verbindung
ordner = Path(tempfile.mkdtemp())


def schnelle_verbindung(db=None):
    con = echte_verbindung(db)
    con.execute("PRAGMA synchronous=OFF")                                        # nicht auf die Platte warten, sonst dauert der Test Minuten
    return con


ka.verbindung = schnelle_verbindung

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
# Volumen 0 ersetzt kein richtiges Volumen, ein richtiges ersetzt aber die 0
for volumen in (0.0, 7.0):
    ka.speichern(con, "NULL", "1m", df.assign(volume=volumen), "yahoo", jetzt)
assert con.execute("SELECT MIN(volume) FROM kerzen WHERE symbol='NULL'").fetchone()[0] == 7
con.execute("DELETE FROM kerzen WHERE symbol='NULL'")
ka.speichern(con, "X", "1m", df2.assign(volume=0.0), "yahoo", jetzt)
assert con.execute("SELECT MIN(volume) FROM kerzen").fetchone()[0] == 10
ka.speichern(con, "X", "1m", df2.assign(volume=12.0), "yahoo", jetzt)
assert con.execute("SELECT MIN(volume) FROM kerzen").fetchone()[0] == 12
# Yahoo meldet bei aelteren Intraday-Kerzen manchmal das aufgelaufene Tagesvolumen: ersetzt nichts. Die Kurse schon.
ka.speichern(con, "X", "1m", df2.assign(volume=[5000.0, 36.0, 36.1, 36.0], close=1.7), "yahoo", jetzt)
assert con.execute("SELECT volume, close FROM kerzen ORDER BY ts").fetchall() == [(12.0, 1.7), (36.0, 1.7), (12.0, 1.7)]
ka.speichern(con, "X", "1m", df2.assign(volume=12.0), "yahoo", jetzt)            # kleiner gewinnt immer: eine Spitze heilt so
assert con.execute("SELECT MAX(volume) FROM kerzen").fetchone()[0] == 12
# andere Quelle derselben Kerze bleibt getrennt
assert ka.speichern(con, "X", "1m", df, "alpaca", jetzt) == 3
assert con.execute("SELECT COUNT(*) FROM kerzen").fetchone()[0] == 6
# Tageskerze von heute ist noch offen
dd = pd.DataFrame(dict(open=1.0, high=2.0, low=0.5, close=1.5, volume=1.0),
                  index=pd.to_datetime(["2026-12-17", "2026-12-18"]))
assert ka.speichern(con, "X", "1d", dd, "yahoo", jetzt) == 1
ka.speichern(con, "X", "1d", dd.assign(volume=99.0), "yahoo", jetzt)             # 1d: nach einem Split ist auch das Volumen neu
assert con.execute("SELECT volume FROM kerzen WHERE intervall='1d'").fetchall() == [(99.0,)]
assert ka._letzte(con, "1m", ["X", "Y"]) == {"X": int(idx[2].timestamp())}
con.close()
r = ka.lesen(["X"], "1m", db=db)
assert len(r["X"]) == 3 and str(r["X"].index.tz) == "America/New_York" and r["X"]["close"].iloc[-1] == 1.6
assert list(ka.lesen(["X"], "1d", db=db)["X"].index) == [pd.Timestamp("2026-12-17")]
assert ka.lesen([], "1m", db=db) == {} and list(ka.lesen(None, "1m", db=db)) == ["X"]
assert len(ka.lesen(["X"], "1m", von="2026-12-18 14:58", db=db)["X"]) == 2        # von zaehlt mit, bis nicht
assert len(ka.lesen(["X"], "1m", bis="2026-12-18 14:58", db=db)["X"]) == 1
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
                    ("2026-11-17", 1070.0),        # Abruf endet genau am Split-Tag: Yahoo rechnet ihn dann nicht ein
                    ("2026-11-18", 107.0),         # 10:1 schon drin, die Abspaltung fehlt
                    ("2026-11-20", 107.0),         # ebenso bei der kleinen Abspaltung (dort greift kein Sicherheitsnetz)
                    ("2026-11-21", 101.9047619),   # alles drin: nichts zu tun, auch wenn der Kurs daneben liegt
                    ("2026-11-21", 1019.047619)):  # 10:1 muesste drin sein, ist es aber sichtbar nicht (Sicherheitsnetz)
    kerze = pd.DataFrame(dict(open=kurs, high=kurs, low=kurs, close=kurs, volume=7.0),
                         index=pd.DatetimeIndex(["2026-11-10 15:00"], tz="UTC").tz_convert("America/New_York"))
    aus = ka.auf_1d_basis(kerze, pd.Series([int(pd.Timestamp(stand).timestamp())]), tage, teilungen)
    assert abs(aus["close"].iloc[0] - 101.9047619) < 1e-6 and abs(aus["volume"].iloc[0] - 73.5) < 1e-9, (stand, kurs, aus)
    assert kerze["close"].iloc[0] == kurs                                        # Eingabe bleibt unveraendert
# Zwei grosse Splits, beide muessten drin sein, der juengere fehlt aber sichtbar: nur der wird herausgerechnet
kerze = pd.DataFrame(dict(open=400.0, high=400.0, low=400.0, close=400.0, volume=1.0), index=kerze.index)
aus = ka.auf_1d_basis(kerze, pd.Series([int(pd.Timestamp("2026-11-21").timestamp())]), tage, [teilungen[0], (teilungen[1][0], 4.0)])
assert aus["close"].iloc[0] == 100.0 and aus["volume"].iloc[0] == 40.0
print("OK 1: Speichern, Volumen 0, Lesen, Splits, fehlende Datenbank")


# ------------------------------------------------------------------ 2 Sammler gegen ein nachgebautes Yahoo
class Yahoo:
    """Verhaelt sich wie Yahoo (gemessen 2026-12-27): 1d immer auf neuester Kursbasis, Intraday-Kurse nur um Splits im
    angefragten Zeitraum umgerechnet, Intraday-Volumen nie. Beginnt der Abruf mitten im Handel, hat die erste Kerze Volumen 0.
    Das Ende des Zeitraums gehoert nicht dazu. Zu alte Zeitraeume lehnt es ab. Stoerungen: ausfall = Titel fehlt, abbruch =
    Fehler, loch = ein Stueck mittendrin fehlt, spitze = eine Intraday-Kerze meldet das ganze Tagesvolumen."""
    ZEITEN = {"1m": [(14, 30), (14, 31), (17, 0), (20, 59)], "5m": [(14, 30), (17, 0), (20, 55)],
              "1h": [(14, 30), (17, 30), (20, 30)], "1d": [(0, 0)]}

    LETZTE = {(0, 0), (20, 59), (20, 55), (20, 30)}                               # diese Kerzen enden am Tagesschluss

    def __init__(self, splits, ausfall=0.0, abbruch=0.0, loch=0.0, spitze=0.0, seed=1):
        self.splits = {s: [(pd.Timestamp(t, tz="UTC"), f) for t, f in v] for s, v in splits.items()}
        self.ausfall, self.abbruch, self.loch, self.spitze = ausfall, abbruch, loch, spitze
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
            if t.normalize() < tag and (von is None or von <= tag) and (bis is None or tag < bis):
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
                tag = pd.Timestamp("2026-10-01", tz="UTC")                        # 2,00 je Aktie, auf heutige Aktien umgerechnet
                div += [(s, int(tag.timestamp()), 2.0 / self.faktor(s, tag, bis=jetzt + timedelta(seconds=1)))] if start <= tag else []
            else:
                if start > start.normalize() + timedelta(hours=14, minutes=30) and k.index[0].normalize() == start.normalize():
                    k.iloc[0, 4] = 0.0
            if self.z.random() < self.loch and len(k) > 3:
                a = self.z.randrange(1, len(k) - 1)                               # Loch mittendrin, erste und letzte Kerze sind da
                k = k.drop(k.index[a:min(a + self.z.randrange(1, 9), len(k) - 1)])
            alt = [i for i, t in enumerate(k.index) if intervall != "1d" and jetzt - t > timedelta(days=3)]
            if alt and self.z.random() < self.spitze:                             # nur aeltere Kerzen, die sind schon einmal richtig da
                k.iloc[self.z.choice(alt), 4] *= 400
            daten[s] = k
        return daten, splits, div


def lauf(yahoo, db, von, tage, letzte_ohne_fehler=2):
    """Jeden Tag ein Lauf, meist 22:30 UTC, manchmal mitten im Handel. Der erste und die letzten Laeufe sind ungestoert."""
    fehler, stoerung = [], (yahoo.ausfall, yahoo.abbruch, yahoo.loch, yahoo.spitze)
    ka._yahoo = yahoo
    for i in range(tage):
        jetzt = datetime.fromisoformat(von).replace(hour=16 if i % 5 == 0 else 22, minute=30, tzinfo=UTC) + timedelta(days=i)
        yahoo.jetzt = jetzt
        ruhig = i == 0 or i >= tage - letzte_ohne_fehler
        yahoo.ausfall, yahoo.abbruch, yahoo.loch, yahoo.spitze = (0.0,) * 4 if ruhig else stoerung
        fehler += ka.holen(db, jetzt=jetzt)["fehler"]
    con = ka.verbindung(db)
    gemerkt = [f for z, in con.execute("SELECT fehler FROM laeufe ORDER BY id") for f in json.loads(z)]
    con.close()
    assert gemerkt == fehler                                                      # jede Meldung steht auch in der Datenbank
    return fehler, jetzt


def pruefen(yahoo, db, erster_lauf, ende):
    """Jede Kerze seit dem ersten Lauf muss da sein, Kurs und Volumen muessen stimmen."""
    for iv in ("1m", "5m", "1h", "1d"):
        titel = KERN + NUR_SP500 if iv == "1d" else KERN
        r = ka.lesen(titel, iv, db=db)
        for s in titel:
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


KERN, NUR_SP500 = ["A", "BB", "CCC"], ["DDDD"]
ka.md.us_universe, ka.KERN_EXTRA = (lambda: KERN[:2]), KERN[2:]
echte_mitglieder, ka.sp500_mitglieder = ka.sp500_mitglieder, lambda con, fehler, jetzt=None: ["A"] + NUR_SP500
splits = {"A": [("2026-11-04", 10.0)], "BB": [("2026-10-20", 2.0), ("2026-11-16", 1.06)],   # 10:1, 2:1, kleine Abspaltung
          "DDDD": [("2026-10-28", 3.0), ("2026-11-20", 1.04)]}                              # nur 1d, mit kurzer Ueberlappung
# a) ohne Stoerung: keine Fehlermeldung, alles stimmt
y = Yahoo(splits)
fehler, ende = lauf(y, ordner / "a.db", "2026-10-10", 58)
assert ende.weekday() == 6 and not fehler, fehler[:3]                            # letzter Lauf an einem Sonntag
pruefen(y, ordner / "a.db", pd.Timestamp("2026-10-10 22:30", tz="UTC"), pd.Timestamp(ende))
# Der erste Lauf im Monat holt die ganze Tageshistorie, die anderen nicht: der Kern 800 Tage, der Rest des S&P 500 zehn
def tage_zurueck(s, lauftag):
    """Wie weit reichte der Abruf der Tageskerzen von `s` an diesem Tag zurueck?"""
    morgen = (pd.Timestamp(lauftag) + timedelta(days=1)).date()                   # 1d fragt immer bis morgen
    return max((b - a).days for syms, iv, a, b in y.abrufe if iv == "1d" and s in syms and b.date() == morgen)


assert {iv: (b - a).days for _, iv, a, b in y.abrufe[:7][::-1] if iv != "1d"}["1h"] == 729        # erster Lauf: alles, was Yahoo hat
assert tage_zurueck("A", "2026-11-01") > 13000 and tage_zurueck("DDDD", "2026-11-01") > 13000
assert 800 <= tage_zurueck("A", "2026-11-12") < 810 and 10 <= tage_zurueck("DDDD", "2026-11-12") < 20
assert list(ka.dividenden("A", ordner / "a.db")) == [0.2] and list(ka.dividenden("CCC", ordner / "a.db")) == [2.0]
# b) mit vielen Ausfaellen: Fehler werden gemeldet, nach dem naechsten sauberen Wochenende fehlt nichts
for seed in (2, 3):
    y = Yahoo(splits, ausfall=0.15, abbruch=0.1, loch=0.2, spitze=0.3, seed=seed)
    fehler, ende = lauf(y, ordner / f"b{seed}.db", "2026-10-10", 58)
    assert any("keine Kurse fuer" in f for f in fehler) and any("Zeitueberschreitung" in f for f in fehler)
    pruefen(y, ordner / f"b{seed}.db", pd.Timestamp("2026-10-10 22:30", tz="UTC"), pd.Timestamp(ende))
print("OK 2: 3 x 58 Tage mit Splits, Ausfaellen und falschem Volumen: keine Luecke, keine falsche Kursbasis")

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
assert "Luecke vom 2026-10-2" in fehler.pop() and len(fehler) == 1                # die Luecke wird gemeldet
assert spaeter.weekday() < 5 and ka._letzte(con, "1m", ["CCC"])["CCC"] > spaeter.timestamp() - 86400
# Dienstag bis Freitag ab der letzten Kerze, Montag wieder alles (der PC war am Wochenende vielleicht aus)
ka._yahoo = Yahoo({})
for tage_spaeter, voll in ((1, False), (4, True), (5, False)):                    # spaeter = Donnerstag: Freitag, Montag, Dienstag
    ka._yahoo.jetzt, ka._yahoo.abrufe = spaeter + timedelta(days=tage_spaeter), []
    ka.hole_intervall(con, ["CCC"], "1m", fehler, ka._yahoo.jetzt)
    zurueck = (ka._yahoo.jetzt - ka._yahoo.abrufe[0][2]).days
    assert zurueck == 29 if voll else zurueck <= 4, (tage_spaeter, zurueck)
assert len(fehler) == 1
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
# Nach dem Split laesst Yahoo in der neuen Historie Tage aus: Die alten Kerzen werden umgerechnet, nicht vergessen
db = ordner / "h.db"
con, fehler, y = ka.verbindung(db), [], Yahoo({"A": [("2026-11-12", 4.0)]})
y.jetzt = datetime(2026, 11, 11, 22, 30, tzinfo=UTC)
ka._yahoo = y
ka.hole_intervall(con, ["A"], "1d", fehler, y.jetzt)
y.jetzt = jetzt


def mit_loch(s, iv, a, b):
    daten, sp, di = y(s, iv, a, b)
    return ({t: k.drop(k.index[100:105]) for t, k in daten.items()} if a == ka.ANFANG else daten), sp, di


ka._yahoo = mit_loch
ka.hole_intervall(con, ["A"], "1d", fehler, jetzt)
con.close()
assert len(fehler) == 1 and "5 Tage fehlen in der neuen Historie" in fehler[0], fehler
k = ka.lesen(["A"], "1d", db=db)["A"]
assert len(k) == len(pd.bdate_range("2024-01-01", "2026-11-13"))
assert list(ka.dividenden("A", db)) == [0.5]                                     # auch alte Dividenden stehen auf der neuen Basis
assert all(abs(c / Yahoo.wahr("A", t.tz_localize("UTC")) - 1) < 1e-6 for t, c in k["close"].items()) and k["volume"].sub(1000).abs().max() < 1e-6
print("OK 3: ausgefallenes Stueck, alter Stand, Luecke gemeldet, Vollabruf am Montag, Split mit Loch und ohne Historie")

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
    ka.sp500_mitglieder = echte_mitglieder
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
con.execute("INSERT INTO laeufe(start) VALUES (?)", (jetzt.isoformat(timespec="seconds"),))
assert ka._fruehere(con, jetzt + timedelta(days=60)) == ["RAUS"]                 # Sammler stand 60 Tage still: weiter abfragen
con.close()
print("OK 4: Mitgliederliste, Aenderungsliste, fruehere Mitglieder")

# ------------------------------------------------------------------ 5 Der echte Abruf (yfinance nachgebaut)
anfragen = []


def download(symbols, **kw):
    anfragen.append(kw)
    felder = ["Open", "High", "Low", "Close", "Volume"] + (["Stock Splits", "Dividends"] if kw["actions"] else [])
    tage = pd.to_datetime(["2026-11-10", "2026-11-11"])
    werte = {(s, f): [0.0, {"Stock Splits": 4.0, "Dividends": 0.25}[f]] if f in ("Stock Splits", "Dividends") else [2.0, 3.0]
             for s in symbols for f in felder}
    return pd.DataFrame(werte, index=tage)


sys.modules["yfinance"] = types.SimpleNamespace(download=download)
daten, sp, di = echtes_yahoo(["A", "BB"], "1d", jetzt - timedelta(days=9), jetzt)
tag = int(pd.Timestamp("2026-11-11").timestamp())
assert sp == [("A", tag, 4.0), ("BB", tag, 4.0)] and di == [("A", tag, 0.25), ("BB", tag, 0.25)]
assert set(daten) == {"A", "BB"} and list(daten["A"]["close"]) == [2.0, 3.0]
daten, sp, di = echtes_yahoo(["A"], "1m", jetzt - timedelta(days=5), jetzt)
assert sp == di == [] and [a["interval"] for a in anfragen] == ["1d", "1m"]
# Kurse so, wie sie gehandelt wurden (nicht dividendenbereinigt), nur regulaere Handelszeit
assert all(a["auto_adjust"] is False and a["prepost"] is False and a["group_by"] == "ticker" for a in anfragen)
print("OK 5: Abruf bei Yahoo")

assert "app.trading212_client" not in sys.modules
print("ALLE KERZEN-TESTS BESTANDEN")
