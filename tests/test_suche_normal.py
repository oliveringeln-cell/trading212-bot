"""Tests für „Was ist normal?“ (sim/suche/normal.py): Fristen und Strecken von Hand nachgerechnet, und Konto und Ziel gehören zum selben Tag.
Künstliche Daten, kein Netzwerk, kein Broker.   Start:  python tests/test_suche_normal.py"""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from sim.suche import daten, normal, rechner
from sim.suche.daten import Reihe, tag
from sim.suche.welten import Korb, einzelmarkt

assert "app.trading212_client" not in sys.modules

# Fristen: Nach einem Tag stehen aus fünf Kontoständen vier Ergebnisse da, −10, +10, 0 und +20 %
f = normal.fenster(np.array([1.0, 0.9, 0.99, 0.99, 1.188]), 1)
assert abs(f["minus"] - 25) < 1e-9 and abs(f["schlimmster"] + 10) < 1e-9 and abs(f["mitte"] - 5) < 1e-9, f
assert abs(f["jedes_20"] - (-10 + 0.15 * 10)) < 1e-9, f                       # zwischen dem schlechtesten und dem zweitschlechtesten, wie numpy es rechnet
f = normal.fenster(np.array([1.0, 0.9, 0.99, 0.99, 1.188]), 2)                # −1, +10 und +20 %
assert abs(f["schlimmster"] + 1) < 1e-9 and abs(f["mitte"] - 10) < 1e-9 and abs(f["minus"] - 100 / 3) < 1e-9, f
print("Fristen: ok")

# Strecken: auch eine am Anfang und eine, die am Ende noch läuft
for an, soll in (([1, 1, 0, 1, 0, 0, 1, 1, 1], [2, 1, 3]), ([0, 0], []), ([1], [1]), ([0, 1, 0], [1])):
    assert normal.strecken(np.array(an) == 1).tolist() == soll, (an, soll)
print("Strecken: ok")

# Ein Markt mit Auf und Ab: Will die Taktik zwei Tage nacheinander 0 %, darf sich das Konto am zweiten nicht bewegen. Wären Ziel und Konto nur um
# einen Tag verschoben, fiele das hier auf
r = np.random.default_rng(7)
tage = np.array([tag(t) for t in pd.bdate_range("2001-01-01", "2012-12-31")])
n = len(tage)
c = 100 * np.exp(np.cumsum(r.normal(0, 0.012, n) + 0.002 * np.sin(np.arange(n) / 90)))
o = np.concatenate([[100.0], c[:-1]]) * np.exp(r.normal(0, 0.004, n))
korb = Korb(einzelmarkt(Reihe("nasdaq", tage, o, c, np.ones(n)), "USA"))
von, bis = daten.datum(tage[400]), daten.datum(tage[-1])
konto, ziel, t = normal.rechnen(korb, von, bis, 0.5)
assert len(konto) == len(ziel) == len(t) == n - 400 and t[0] == tage[400]
null = ziel == 0
ruhe = np.flatnonzero(null[1:] & null[:-1]) + 1
assert len(ruhe) > 50 and 0 <= ziel.min() and ziel.max() <= 1, (len(ruhe), ziel.min(), ziel.max())
assert np.allclose(konto[ruhe], konto[ruhe - 1], rtol=1e-12), "das Konto bewegt sich, obwohl die Taktik nichts hält"
bewegt = np.flatnonzero(~null[1:] & ~null[:-1]) + 1
assert (konto[bewegt] != konto[bewegt - 1]).mean() > 0.99
halb, voll = konto, normal.rechnen(korb, von, bis, 1.0)[0]
assert 1.5 < np.log(voll[-1]) / np.log(halb[-1]) < 2.5, "doppelter Einsatz, ungefähr doppelte Bewegung"
print(f"Konto und Ziel am selben Tag: ok ({len(ruhe)} ruhige Tage)")

# Der Text: jede Frist einmal, deutsches Komma, keine Zahl mit Punkt
text = "\n".join(normal.tafel("Probe", konto, ziel, t))
assert all(f"| {name} |" in text for _, name in normal.FRISTEN) and "in der Mitte" in text
assert not re.search(r"\d\.\d", text), text
print("Text: ok")
# Ziel und Konto mit eigener Regel und eigener Kasse: Bremse, Kosten (0,05 % je Order), Schwelle (5 Punkte bei 50 % Einsatz), Handel am Morgen danach
def regel(s):
    schwankung = np.std(np.diff(np.log(s[-21:])), ddof=1) * 252 ** 0.5 * 100
    return sum(s[-1] > s[-k:].mean() for k in (50, 150, 200)) / 3 * min(1, 20 / schwankung)


bar, stueck, kasse, soll = 1.0, 0.0, [], [regel(c[:i]) for i in range(400, n)]
for i, s in zip(range(400, n), soll):
    wert = bar + stueck * o[i]
    if (s == 0 and stueck) or abs(s / 2 - stueck * o[i] / wert) > 0.05:
        kauf = s / 2 * wert - stueck * o[i]
        bar, stueck = bar - kauf - abs(kauf) * 0.0005, stueck + kauf / o[i] if s else 0.0
    kasse.append(bar + stueck * c[i])
assert np.allclose(ziel, soll, rtol=1e-9) and np.allclose(konto, kasse, rtol=1e-9), "Regel oder Konto weichen ab"
print("Regel und Konto nachgerechnet: ok")

# Jede Zelle der Tafel ohne die Funktionen aus normal.py
de = lambda x, stellen: f"{x:.{stellen}f}".replace("-", "−").replace(".", ",")
assert normal.FRISTEN == ((5, "1 Woche"), (21, "1 Monat"), (63, "3 Monate"), (126, "6 Monate"), (252, "1 Jahr"), (756, "3 Jahre"))
for k, name in normal.FRISTEN:
    e = sorted(100 * (b / a - 1) for a, b in zip(konto, konto[k:]))
    i, rest = divmod(0.05 * (len(e) - 1), 1)
    zellen = (sum(x < -0.005 for x in e) / len(e) * 100, (e[(len(e) - 1) // 2] + e[len(e) // 2]) / 2, e[int(i)] * (1 - rest) + e[int(i) + 1] * rest, e[0])
    assert f"| {name} | " + " | ".join(f"{de(x, min(j, 1))} %" for j, x in enumerate(zellen)) + " |" in text, (name, zellen)
unter = [x / max(konto[:i + 1]) - 1 for i, x in enumerate(konto)]
assert "unter dem Höchststand: an {} % der Tage, mehr als 5 %: {} %".format(*(de(100 * sum(x < -g for x in unter) / len(unter), 0) for g in (0.03, 0.05))) in text
leer = [len(x) for x in "".join("0" if x == 0 else "1" for x in ziel).split("1") if x]
assert f"will 0 % an {de(100 * sum(leer) / len(ziel), 0)} % der Tage" in text and f"die längste {max(leer)}." in text
assert f"Mindestens 20 Tage am Stück: {de(sum(x >= 20 for x in leer) / len(ziel) * 252, 1)}-mal im Jahr" in text
print("Tafel nachgerechnet: ok")

# Der Bericht nimmt den Nasdaq in Euro und den echten Nasdaq-ETF, beide bis Ende 2020
gefragt = []
daten.reihen = lambda: "R"
normal.anleger_de = lambda R: "Euro"
normal.Korb = lambda welt, ohne=(): gefragt.append((welt, *ohne)) or korb
normal.handel_einzeln = lambda R, name: gefragt.append(name) or korb
normal.rechnen = lambda _, von, bis, einsatz: gefragt.append((str(bis)[:10], einsatz)) or (konto, ziel, t)
normal.bericht(0.5)
assert gefragt == [("Euro", "sp500", "dax", "gold", "anleihen"), ("2020-12-31", 0.5), "nasdaq", ("2020-12-31", 0.5)], gefragt
print("Bericht: ok")

print("\nALLE TESTS OK")
