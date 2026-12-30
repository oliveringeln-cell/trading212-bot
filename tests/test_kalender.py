"""Tests für den Börsenkalender (app/kalender.py): jeder Wochentag gegen die Tage, an denen wirklich gehandelt wurde.
Start:  python tests/test_kalender.py   (aus dem Projektordner, venv aktiv)

Die Listen stammen aus dem Kerzen-Archiv (Tage ohne Kurs, gelesen am 2026-12-28), nicht aus dem Programm selbst."""
import pathlib, sys
from datetime import date, timedelta
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from dateutil.easter import easter

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from app.kalender import (handelstage, letzter_handelstag_vor, ostersonntag, us_feiertage, us_offen, us_schluss, vorheriger_handelstag, xetra_offen,
                          xetra_schluss)

# Wochentage ohne Kurse von S&P 500 und Nasdaq-100: Jahr -> MMTT
US_ZU = {
    2000: "0117 0221 0421 0529 0704 0904 1123 1225", 2001: "0101 0115 0219 0413 0528 0704 0903 0911 0912 0913 0914 1122 1225",
    2002: "0101 0121 0218 0329 0527 0704 0902 1128 1225", 2003: "0101 0120 0217 0418 0526 0704 0901 1127 1225",
    2004: "0101 0119 0216 0409 0531 0611 0705 0906 1125 1224", 2005: "0117 0221 0325 0530 0704 0905 1124 1226",
    2006: "0102 0116 0220 0414 0529 0704 0904 1123 1225", 2007: "0101 0102 0115 0219 0406 0528 0704 0903 1122 1225",
    2008: "0101 0121 0218 0321 0526 0704 0901 1127 1225", 2009: "0101 0119 0216 0410 0525 0703 0907 1126 1225",
    2010: "0101 0118 0215 0402 0531 0705 0906 1125 1224", 2011: "0117 0221 0422 0530 0704 0905 1124 1226",
    2012: "0102 0116 0220 0406 0528 0704 0903 1029 1030 1122 1225", 2013: "0101 0121 0218 0329 0527 0704 0902 1128 1225",
    2014: "0101 0120 0217 0418 0526 0704 0901 1127 1225", 2015: "0101 0119 0216 0403 0525 0703 0907 1126 1225",
    2016: "0101 0118 0215 0325 0530 0704 0905 1124 1226", 2017: "0102 0116 0220 0414 0529 0704 0904 1123 1225",
    2018: "0101 0115 0219 0330 0528 0704 0903 1122 1205 1225", 2019: "0101 0121 0218 0419 0527 0704 0902 1128 1225",
    2020: "0101 0120 0217 0410 0525 0703 0907 1126 1225", 2021: "0101 0118 0215 0402 0531 0705 0906 1125 1224",
    2022: "0117 0221 0415 0530 0620 0704 0905 1124 1226", 2023: "0102 0116 0220 0407 0529 0619 0704 0904 1123 1225",
    2024: "0101 0115 0219 0329 0527 0619 0704 0902 1128 1225", 2025: "0101 0109 0120 0217 0418 0526 0619 0704 0901 1127 1225",
    2026: "0101 0119 0216 0403 0525 0619 0703 0907 1126",
}
# Außerordentlich geschlossen (Staatstrauer, 11. September, Sturm Sandy). Die kennt der Kalender mit Absicht nicht.
US_SONDER = {"20010911", "20010912", "20010913", "20010914", "20040611", "20070102", "20121029", "20121030", "20181205", "20250109"}
# Wochentage ohne Kurse von DAX und zwei ETFs an Xetra
XETRA_ZU = {
    2022: "0415 0418 1226", 2023: "0407 0410 0501 1225 1226", 2024: "0101 0329 0401 0501 1224 1225 1226 1231",
    2025: "0101 0418 0421 0501 1224 1225 1226 1231", 2026: "0101 0403 0406 0501",
}


def tage(von, bis):
    while von <= bis:
        yield von
        von += timedelta(days=1)


def menge(liste):
    return {f"{jahr}{t}" for jahr, ts in liste.items() for t in ts.split()}


def test_01_ostern():
    for jahr in range(1900, 2200):
        assert ostersonntag(jahr) == easter(jahr), jahr
    print("OK 1: Ostersonntag 1900 bis 2199")


def test_02_us_boerse():
    zu = menge(US_ZU)
    assert US_SONDER <= zu
    for d in tage(date(2000, 1, 3), date(2026, 12, 24)):
        erwartet = d.weekday() < 5 and d.strftime("%Y%m%d") not in zu - US_SONDER
        assert us_offen(d) == erwartet, d
    # Neujahr am Samstag wird nicht auf den Freitag vorgezogen (31.12.2021 war offen), am Sonntag auf den Montag verschoben
    assert us_offen(date(2021, 12, 31)) and not us_offen(date(2023, 1, 2)) and date(2022, 1, 1) not in us_feiertage(2022)
    print("OK 2: US-Handelstage 2000 bis 2026, jeder Tag")


def test_03_xetra():
    zu = menge(XETRA_ZU)
    for d in tage(date(2022, 1, 3), date(2026, 12, 23)):
        assert xetra_offen(d) == (d.weekday() < 5 and d.strftime("%Y%m%d") not in zu), d
    print("OK 3: Xetra-Handelstage 2022 bis 2026, jeder Tag")


def test_04_handelsschluss():
    letzte = {2022: 30, 2023: 29, 2024: 30, 2025: 30, 2026: 30, 2027: 30, 2028: 29, 2029: 28, 2030: 30}      # letzter Handelstag im Dezember
    for jahr, tag in letzte.items():
        for d in tage(date(jahr, 1, 1), date(jahr, 12, 31)):
            if xetra_offen(d):
                assert xetra_schluss(d) == (14 * 60 if (d.month, d.day) == (12, tag) else 17 * 60 + 30), d
        assert xetra_offen(date(jahr, 12, tag)), jahr
    # New York: alle halben Tage laut NYSE. 2020, 2021, 2026 und 2027 ist Freitag oder Montag um den 4. Juli ganz frei, kein halber Tag
    halbe = {"2019-07-03", "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24",
             "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24", "2027-11-26"}
    for d in tage(date(2019, 1, 1), date(2027, 12, 31)):
        if us_offen(d):
            assert us_schluss(d) == (13 * 60 if d.isoformat() in halbe else 16 * 60), d
    print("OK 4: Xetra schließt am letzten Handelstag des Jahres um 14:00 Uhr, New York an halben Tagen um 13:00 Uhr")


def test_05_letzter_handelstag():
    for d in tage(date(2024, 1, 1), date(2026, 12, 31)):
        for symbol, offen in (("^NDX", us_offen), ("SXRV.DE", xetra_offen)):
            t = letzter_handelstag_vor(d, symbol)
            assert t == vorheriger_handelstag(d, offen) and t < d and offen(t), (d, symbol)
            assert not any(offen(x) for x in tage(t + timedelta(days=1), d - timedelta(days=1))), (d, symbol)
    print("OK 5: letzter Handelstag vor einem Tag, je Börse")


def test_06_zahl_der_handelstage():
    zu = {"^NDX": menge(US_ZU), "SXRV.DE": menge(XETRA_ZU)}
    for symbol, frei in zu.items():
        for von in tage(date(2025, 12, 15), date(2026, 1, 10)):
            for laenge in (0, 1, 2, 5, 9, 30, 200):
                bis = von + timedelta(days=laenge)
                erwartet = sum(d.weekday() < 5 and d.strftime("%Y%m%d") not in frei for d in tage(von, bis))
                assert handelstage(von, bis, symbol) == erwartet, (symbol, von, bis)
    assert handelstage(date(2026, 12, 24), date(2026, 12, 27), "SXRV.DE") == 0 and handelstage(date(2026, 12, 24), date(2026, 12, 27), "QQQ") == 1
    print("OK 6: Zahl der Handelstage zwischen zwei Tagen, beide mitgezählt")


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
    print("ALLE KALENDER-TESTS OK")
