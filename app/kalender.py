"""
Boersenkalender: Handelstage an Xetra (Frankfurt) und an der US-Boerse (NYSE/Nasdaq).

Alles wird aus Regeln berechnet, es gibt keine Liste, die jedes Jahr gepflegt werden muss.
Nicht enthalten sind ausserordentliche Schliessungen (z. B. Staatstrauer in den USA). Der ETF-Modus
wartet an so einem Tag vergeblich auf neue Kurse und handelt dann einfach nicht.
"""
from __future__ import annotations

from datetime import date, timedelta


def ostersonntag(jahr: int) -> date:
    """Ostersonntag (gregorianische Osterformel)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    monat, tag = divmod(h + m - 7 * n + 114, 31)
    return date(jahr, monat, tag + 1)


def xetra_offen(d: date) -> bool:
    """Handelstag an Xetra? Zu: Wochenende, Neujahr, Karfreitag, Ostermontag, 1. Mai, 24. bis 26. und 31. Dezember.
    Gilt seit 2022. Davor blieb Xetra auch an Pfingstmontag und am 3. Oktober zu (nur fuer alte Rueckrechnungen wichtig)."""
    if d.weekday() >= 5 or (d.month, d.day) in ((1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31)):
        return False
    ostern = ostersonntag(d.year)
    return d not in (ostern - timedelta(days=2), ostern + timedelta(days=1))


def xetra_schluss(d: date) -> int:
    """Handelsschluss an Xetra in Minuten seit Mitternacht (deutsche Zeit). Am letzten Handelstag des Jahres ist um 14 Uhr
    Schluss (meist 30. Dezember), sonst um 17:30."""
    if d.month == 12 and not any(xetra_offen(d + timedelta(days=i)) for i in range(1, 32 - d.day)):
        return 14 * 60
    return 17 * 60 + 30


def _n_ter(jahr: int, monat: int, wochentag: int, n: int) -> date:
    """n-ter Wochentag im Monat (n = -1: der letzte). Montag = 0."""
    if n > 0:
        erster = date(jahr, monat, 1)
        return erster + timedelta(days=(wochentag - erster.weekday()) % 7 + 7 * (n - 1))
    letzter = date(jahr + (monat == 12), monat % 12 + 1, 1) - timedelta(days=1)
    return letzter - timedelta(days=(letzter.weekday() - wochentag) % 7)


def _verschoben(d: date) -> date:
    """Faellt ein US-Feiertag auf Samstag, ist Freitag frei. Faellt er auf Sonntag, ist Montag frei."""
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


def us_feiertage(jahr: int) -> set[date]:
    """Tage, an denen NYSE und Nasdaq ganz geschlossen sind."""
    frei = {
        _n_ter(jahr, 1, 0, 3),                                # Martin Luther King Day
        _n_ter(jahr, 2, 0, 3),                                # Presidents' Day
        ostersonntag(jahr) - timedelta(days=2),               # Karfreitag
        _n_ter(jahr, 5, 0, -1),                               # Memorial Day
        _verschoben(date(jahr, 7, 4)),                        # Independence Day
        _n_ter(jahr, 9, 0, 1),                                # Labor Day
        _n_ter(jahr, 11, 3, 4),                               # Thanksgiving
        _verschoben(date(jahr, 12, 25)),                      # Weihnachten
    }
    if jahr >= 2022:
        frei.add(_verschoben(date(jahr, 6, 19)))              # Juneteenth
    if date(jahr, 1, 1).weekday() != 5:                       # Neujahr am Samstag wird NICHT vorgezogen
        frei.add(_verschoben(date(jahr, 1, 1)))
    return frei


def us_offen(d: date) -> bool:
    return d.weekday() < 5 and d not in us_feiertage(d.year)


def us_schluss(d: date) -> int:
    """Handelsschluss von NYSE und Nasdaq in Minuten seit Mitternacht (New Yorker Zeit). An halben Tagen um 13 statt um 16 Uhr: am Tag
    nach Thanksgiving, an Heiligabend und am 3. Juli, wenn der 4. Juli auf Dienstag bis Freitag faellt."""
    halb = (d == _n_ter(d.year, 11, 3, 4) + timedelta(days=1) or (d.month, d.day) == (12, 24)
            or ((d.month, d.day) == (7, 3) and d.weekday() < 4))
    return 13 * 60 if halb else 16 * 60


def vorheriger_handelstag(d: date, offen) -> date:
    """Letzter Handelstag VOR dem Tag d. `offen` ist der Kalender: xetra_offen oder us_offen."""
    t = d - timedelta(days=1)
    while not offen(t):
        t -= timedelta(days=1)
    return t


def _boerse(symbol: str):
    """Kalender zum Yahoo-Symbol: ".DE" = Xetra, sonst USA."""
    return xetra_offen if symbol.endswith(".DE") else us_offen


def letzter_handelstag_vor(d: date, symbol: str) -> date:
    """Letzter Handelstag VOR dem Tag d an der Boerse des Yahoo-Symbols. Dessen Schlusskurs steht fest, wenn Xetra am Morgen
    von d oeffnet."""
    return vorheriger_handelstag(d, _boerse(symbol))


def handelstage(von: date, bis: date, symbol: str) -> int:
    """Zahl der Handelstage von `von` bis `bis` (beide mitgezaehlt) an der Boerse des Yahoo-Symbols."""
    offen = _boerse(symbol)
    return sum(offen(von + timedelta(days=i)) for i in range((bis - von).days + 1))
