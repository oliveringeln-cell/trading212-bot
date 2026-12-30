"""„Anteil jetzt“ im Dashboard-Feld des ETF-Modus mit dem echten Durchlauf der Engine (Welt aus tests/test_etf_modus.py):
nach dem Kauf, nach einem Neustart am selben Tag und nach einem Durchlauf. Kein Netzwerk, kein Konto.
Start:  python tests/test_dashboard_etf_anteil.py   (aus dem Projektordner)"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import test_etf_modus as t          # nur die nachgebaute Welt; die Tests dort laufen nur als Hauptprogramm
import app.main as m


def anteil(w):
    return m.etf_stand(w.s, w.e)["etfs"][0]


w = t.Welt()
w.tick(5)                                                    # 1000 € x 50 % x 1/3 -> 1,66 Stueck zu 100 €
assert w.orders == [1.66], w.orders
x = anteil(w)
erwartet = round(166.0 / 1000.0 * 100, 1)                    # 166 € im ETF, 834 € frei (Kurs ohne Aufschlag in der Welt)
assert x["ticker"] == t.TK and x["ziel_pct"] == 16.7 and x["stueck"] == 1.66, x
assert x["ist_pct"] is not None and abs(x["ist_pct"] - erwartet) <= 0.2, x
print(f"OK 1: nach dem Kauf {x['ist_pct']} % statt 0 %")

w.neustart()
w.tick(1)
x = anteil(w)
assert x["ist_pct"] is not None and abs(x["ist_pct"] - erwartet) <= 0.2 and x["stueck"] == 1.66, x
print(f"OK 2: nach Neustart und einem Durchlauf {x['ist_pct']} %")

w.am("2027-01-13 10:00", 2)
x = anteil(w)
assert w.orders == [1.66] and abs(x["ist_pct"] - erwartet) <= 0.2, (w.orders, x)
print(f"OK 3: am naechsten Handelstag {x['ist_pct']} %")
print("ALLE TESTS BESTANDEN")
