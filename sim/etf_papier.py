"""Papierhandel fuer Taktiken mit Zielgewicht (ETF), z. B. „H1 mit Schwankungs-Bremse“. Nur virtuelles Geld.

  python -m sim.etf_papier backtest [--ab 2021-01-01]   Taktiken ueber alte Kurse (gleicher Code wie der Papierhandel)
  python -m sim.etf_papier abgleich                     Papierkonto gegen Nachrechnung seit dem Start
  python -m sim.etf_papier bericht                      Tabelle fuer den Bericht

Laeuft im Dienst `tradebot-sim` mit (sim/paper.py ruft EtfPapier.lauf auf). Kein Broker, keine Schluessel.

ABLAUF EINES TAGES
  1. Abends nach US-Schluss (+90 Min., vorher aendert Yahoo den Nasdaq-Schluss noch) sind beide Tageskerzen fertig:
     ETF an Xetra und Nasdaq-100.
  2. Der Auftrag vom Vorabend wird abgerechnet: gehandelt zur Xetra-EROEFFNUNG dieses Tages.
  3. Das Konto wird mit dem Xetra-Schluss bewertet.
  4. Aus dem neuen Nasdaq-Schluss folgt das Ziel fuer den naechsten Xetra-Tag. Es wird gespeichert, BEVOR der
     naechste Kurs bekannt ist. Deshalb zaehlt dieser Papierhandel als echter Test. War der Dienst aus und das Ziel
     entstand erst nach der Eroeffnung, steht die Order in orders.csv als „nachgeholt“ und zaehlt nicht als Test.
Gehandelt wird nur, wenn das Konto um mehr als die Schwelle der Taktik (10 Punkte bei vollem Einsatz) vom Ziel
abweicht. Ist das Ziel 0, wird immer alles verkauft.

STOERUNGEN
  - Xetra-Tageskerze fehlt bei Yahoo (kam 2026-12-18 und 12-21 vor): wird aus 5-Minuten-Kerzen gebaut (Eroeffnung
    exakt, Schluss im Mittel 0,07 % daneben, weil die Schlussauktion fehlt).
  - Kurssprung ueber 20 %: nichts abrechnen, melden, spaeter noch einmal. Yahoo stellt Aktiensplits oft erst Stunden
    spaeter um. Geprueft werden auch die letzten Schlusskurse des Nasdaq-100: Die Bremse rechnet mit den letzten 21, ein
    einziger falscher wuerde fast alles verkaufen und kurz darauf zurueckkaufen (groesster echter Sprung seit 1990: 18,8 %).
  - Keine Eroeffnung an Xetra: Yahoo setzt dann als Eroeffnung den Vortagesschluss ein, gerechnet wird damit. Der Unterschied
    zum Schlusskurs desselben Tages ist winzig (2013 bis 2020: 1,083 statt 1,081 % im Monat).
  - konto.json kaputt: es gilt der Stand vom Vortag (konto.alt.json), der fehlende Tag wird nachgerechnet.

Kosten: 0,05 % je Richtung (halber Spread eines grossen EUR-ETF, Annahme). Keine Waehrungsgebuehr, weil der ETF in
EUR gehandelt wird. Bargeld ohne Zinsen. Steuern nicht gerechnet.
"""
from __future__ import annotations

import copy
import csv
import json
import os
import shutil
import sys
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from sim import marketdata as md
from sim.zielgewichte import TAKTIKEN, ZuWenigDaten

BERLIN = ZoneInfo("Europe/Berlin")
DATA = Path(__file__).resolve().parent / "data"
START_CAPITAL = 1000.0
KOSTEN = 0.0005          # je Richtung
HISTORIE = "2y"
NACH_US_SCHLUSS_MIN = 90 # so lange nach US-Schluss warten, bis der Schlusskurs des Nasdaq-100 endgueltig ist
SPRUNG = 0.20            # groesserer Kurssprung von Tag zu Tag: Split oder Datenfehler, nicht abrechnen
ORDER_FELDER = ["datum", "etf", "seite", "stueck", "kurs", "betrag_eur", "kosten_eur", "anteil_vorher", "anteil_nachher",
                "gewinn_eur", "nachgeholt", "grund"]


# ---------------------------------------------------------------------------
# Xetra-Kalender: noetig, um „Boerse zu“ von „Yahoo liefert noch nicht“ zu unterscheiden
def _ostern(jahr: int) -> date:
    """Ostersonntag (Formel nach Gauss/Lichtenberg)."""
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
    """Handelstag an Xetra? Zu: Wochenende, Neujahr, Karfreitag, Ostermontag, 1. Mai, 24.-26. und 31. Dezember."""
    if d.weekday() >= 5 or (d.month, d.day) in ((1, 1), (5, 1), (12, 24), (12, 25), (12, 26), (12, 31)):
        return False
    o = _ostern(d.year)
    return d not in (o - timedelta(days=2), o + timedelta(days=1))


def _utc(zeit: datetime) -> str:
    """Uhrzeit als Text in UTC, damit man zwei Zeiten einfach vergleichen kann."""
    return zeit.astimezone(timezone.utc).isoformat(timespec="seconds")


def eroeffnung_nach(d: date) -> datetime:
    """Naechste Xetra-Eroeffnung nach dem Tag d (9 Uhr Berlin)."""
    d += timedelta(days=1)
    while not xetra_offen(d):
        d += timedelta(days=1)
    return datetime.combine(d, dtime(9, 0), BERLIN)


def tage_aus_5m(minuten: pd.DataFrame) -> pd.DataFrame:
    """Xetra-Tageskerzen aus 5-Minuten-Kerzen. Tage, an denen Anfang oder Ende fehlt, werden weggelassen."""
    b = minuten.tz_convert(BERLIN)
    tag = b.index.tz_localize(None).normalize()
    t = b.groupby(tag).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
                           volume=("volume", "sum"))
    zeit = pd.Series(b.index.tz_localize(None), index=b.index).groupby(tag)
    ende = [dtime(13, 30) if (d.month, d.day) == (12, 30) else dtime(17, 0) for d in t.index]     # 30.12.: Schluss 14 Uhr
    ganz = [a.time() <= dtime(9, 30) and z.time() >= e for a, z, e in zip(zeit.first(), zeit.last(), ende)]
    return t[ganz]


# ---------------------------------------------------------------------------
class Depot:
    """Konto mit Bargeld und ETF-Stuecken. Rechnet Umschichtungen und den Gewinn je Verkauf (Durchschnittskurs)."""

    def __init__(self, bargeld: float = START_CAPITAL):
        self.bargeld = float(bargeld)
        self.stueck: dict[str, float] = {}
        self.einstand: dict[str, float] = {}      # Durchschnittskurs inkl. Kosten je ETF
        self.kurs: dict[str, float] = {}          # letzter Schluss je ETF
        self.kurs_tag: dict[str, str] = {}

    def wert(self, kurse: dict[str, float] | None = None) -> float:
        k = {**self.kurs, **(kurse or {})}
        return self.bargeld + sum(n * k[s] for s, n in self.stueck.items() if n)

    def anteil(self, etf: str, kurse: dict[str, float] | None = None) -> float:
        k = {**self.kurs, **(kurse or {})}
        w = self.wert(kurse)
        return self.stueck.get(etf, 0.0) * k[etf] / w if self.stueck.get(etf) and w > 0 else 0.0

    def umschichten(self, tag: str, ziel: dict[str, float], eroeffnung: dict[str, float], grund: str) -> list[dict]:
        """Stellt das Depot zur Eroeffnung auf die Zielanteile. Erst verkaufen, dann kaufen."""
        if any(z < 0 for z in ziel.values()) or sum(ziel.values()) > 1 + 1e-9:
            raise ValueError(f"Zielanteile ungueltig (nur Long, kein Hebel): {ziel}")
        gesamt = self.wert(eroeffnung)
        orders = []
        diff = {s: ziel.get(s, 0.0) * gesamt - self.stueck.get(s, 0.0) * eroeffnung[s]
                for s in set(ziel) | {s for s, n in self.stueck.items() if n}}
        for s, d in sorted(diff.items(), key=lambda x: x[1]):      # negativ (Verkauf) zuerst
            px, vorher = eroeffnung[s], self.anteil(s, eroeffnung)
            alles_raus = ziel.get(s, 0.0) == 0.0
            if d < 0 or (alles_raus and self.stueck.get(s)):
                n = self.stueck[s] if alles_raus else min(-d / px, self.stueck[s])
                erloes, kosten = n * px * (1 - KOSTEN), n * px * KOSTEN
                gewinn = erloes - n * self.einstand[s]
                self.bargeld += erloes
                self.stueck[s] = 0.0 if alles_raus else self.stueck[s] - n
                orders.append(dict(datum=tag, etf=s, seite="VERKAUF", stueck=n, kurs=px, betrag_eur=n * px,
                                   kosten_eur=kosten, anteil_vorher=vorher, anteil_nachher=self.anteil(s, eroeffnung),
                                   gewinn_eur=gewinn, grund=grund))
            elif d > 0:
                betrag = min(d, self.bargeld / (1 + KOSTEN))       # nie mehr ausgeben als da ist
                if betrag <= 0:
                    continue
                n, alt = betrag / px, self.stueck.get(s, 0.0)
                self.einstand[s] = (alt * self.einstand.get(s, 0.0) + betrag * (1 + KOSTEN)) / (alt + n)
                self.stueck[s] = alt + n
                self.bargeld -= betrag * (1 + KOSTEN)
                orders.append(dict(datum=tag, etf=s, seite="KAUF", stueck=n, kurs=px, betrag_eur=betrag,
                                   kosten_eur=betrag * KOSTEN, anteil_vorher=vorher,
                                   anteil_nachher=self.anteil(s, eroeffnung), gewinn_eur=None, grund=grund))
        return orders

    def als_dict(self) -> dict:
        return dict(bargeld=self.bargeld, stueck=self.stueck, einstand=self.einstand, kurs=self.kurs,
                    kurs_tag=self.kurs_tag)

    @classmethod
    def aus_dict(cls, d: dict) -> "Depot":
        x = cls(d["bargeld"])
        x.stueck, x.einstand, x.kurs, x.kurs_tag = (dict(d.get(k, {})) for k in ("stueck", "einstand", "kurs", "kurs_tag"))
        return x


# ---------------------------------------------------------------------------
class Konto:
    """Eine Taktik mit eigenem Depot. `tag_verarbeiten` ist der einzige Weg, wie Zeit vergeht:
    im Backtest fuer jeden alten Tag, im Papierhandel jeden Abend einmal."""

    def __init__(self, taktik, bargeld: float = START_CAPITAL):
        self.t = taktik
        self.depot = Depot(bargeld)
        self.auftrag: dict | None = None      # Ziel fuer den naechsten Xetra-Tag
        self.orders: list[dict] = []
        self.verlauf: list[tuple[str, float]] = []
        self.start = ""
        self.letzter_tag = ""

    def tag_verarbeiten(self, tag: pd.Timestamp, kerzen: dict[str, pd.DataFrame], jetzt: str = "") -> list[dict]:
        """kerzen: Tageskerzen je Symbol. Benutzt werden nur Zeilen bis einschliesslich `tag`.
        jetzt: Uhrzeit des Laufs (siehe _utc), nur im Papierhandel. Daran erkennt man nachgeholte Orders."""
        neu: list[dict] = []
        t = str(tag.date())
        if self.letzter_tag and t <= self.letzter_tag:
            return neu
        etf_da = all(tag in kerzen[s].index for s in self.t.etfs)
        if etf_da:
            # 1. Auftrag von gestern zur heutigen Eroeffnung
            if self.auftrag is not None:
                auf = {s: float(kerzen[s].at[tag, "open"]) for s in self.t.etfs}
                ziel = self.auftrag["ziel"]
                if any(abs(ziel.get(s, 0.0) - self.depot.anteil(s, auf)) > self.t.schwelle
                       or (ziel.get(s, 0.0) == 0 and self.depot.stueck.get(s)) for s in self.t.etfs):
                    neu = self.depot.umschichten(t, ziel, auf, self.auftrag["grund"])
                    zu_spaet = bool(jetzt) and self.auftrag["erstellt"] >= _utc(eroeffnung_nach(tag.date() - timedelta(days=1)))
                    for o in neu:
                        o["nachgeholt"] = "ja" if zu_spaet else ""
                    self.orders += neu
            # 2. Bewertung zum Xetra-Schluss
            for s in self.t.etfs:
                self.depot.kurs[s], self.depot.kurs_tag[s] = float(kerzen[s].at[tag, "close"]), t
            self.verlauf.append((t, self.depot.wert()))
        # 3. Neues Ziel, sobald alle Signal-Kerzen dieses Tages da sind
        if all(tag in kerzen[s].index for s in self.t.signale):
            try:
                ziel, grund = self.t.ziel({s: kerzen[s]["close"].loc[:tag] for s in self.t.signale})
                self.auftrag = dict(ziel=ziel, grund=grund, signal_tag=t, erstellt=jetzt)
            except ZuWenigDaten:
                self.auftrag = None
        self.letzter_tag = t
        return neu

    def kurs_korrektur(self, kerzen: dict[str, pd.DataFrame]) -> list[str]:
        """Yahoo rechnet alte Kurse nach einem Aktiensplit um. Dann muss auch die Stueckzahl umgerechnet werden."""
        meldungen = []
        for s, tag in self.depot.kurs_tag.items():
            d, alt = kerzen.get(s), self.depot.kurs[s]
            if d is None or pd.Timestamp(tag) not in d.index:
                continue
            neu = float(d.at[pd.Timestamp(tag), "close"])
            f = alt / neu
            if abs(f - 1) > 0.2:
                self.depot.stueck[s] = self.depot.stueck.get(s, 0.0) * f
                self.depot.einstand[s] = self.depot.einstand.get(s, 0.0) / f
                self.depot.kurs[s] = neu
                meldungen.append(f"{s}: Split erkannt (Faktor {f:.4g}), Stueckzahl umgerechnet")
            elif abs(f - 1) > 0.002:
                meldungen.append(f"{s}: Yahoo hat den Schluss vom {tag} geaendert ({alt:.2f} -> {neu:.2f})")
        return meldungen


def tage(kerzen: dict[str, pd.DataFrame], nach: str, bis: date) -> list[pd.Timestamp]:
    """Alle Tage, an denen irgendein Symbol eine Kerze hat, aufsteigend."""
    alle = sorted(set().union(*[set(g.index) for g in kerzen.values()]))
    return [d for d in alle if str(d.date()) > nach and d.date() <= bis]


def rechnen(taktik, kerzen: dict[str, pd.DataFrame], ab: str, bis: str = "2099-12-31") -> Konto:
    """Backtest mit genau dem Code des Papierhandels. Vor `ab` wird nur das Ziel gebildet, nicht gehandelt."""
    k = Konto(taktik)
    kz = {s: kerzen[s] for s in (*taktik.signale, *taktik.etfs)}
    vor = [d for d in tage(kz, "", date.fromisoformat(bis)) if str(d.date()) < ab
           and all(d in kz[s].index for s in taktik.signale)]
    if vor:                                                   # Ziel vom letzten Signaltag vor dem Start
        try:
            ziel, grund = taktik.ziel({s: kz[s]["close"].loc[:vor[-1]] for s in taktik.signale})
            k.auftrag = dict(ziel=ziel, grund=grund, signal_tag=str(vor[-1].date()))
        except ZuWenigDaten:
            pass
    k.start = ab
    for d in tage(kz, (date.fromisoformat(ab) - timedelta(days=1)).isoformat(), date.fromisoformat(bis)):
        k.tag_verarbeiten(d, kz)
    return k


def kennzahlen(verlauf: list[tuple[str, float]], start: float = START_CAPITAL) -> dict:
    if not verlauf:
        return dict(tage=0, rendite_pct=0.0, max_dd_pct=0.0, monat_pct=None, calmar=None)
    s = pd.Series({pd.Timestamp(t): v for t, v in verlauf}, dtype=float)
    jahre = (s.index[-1] - s.index[0]).days / 365.25
    dd = float((s / s.cummax().clip(lower=start) - 1).min())
    end = float(s.iloc[-1] / start)
    jahr = end ** (1 / jahre) - 1 if jahre > 0.25 else None     # unter 3 Monaten nicht hochrechnen
    return dict(tage=len(s), rendite_pct=(end - 1) * 100, max_dd_pct=dd * 100,
                monat_pct=None if jahr is None else ((1 + jahr) ** (1 / 12) - 1) * 100,
                calmar=None if jahr is None or dd >= 0 else jahr / -dd)


# ---------------------------------------------------------------------------
def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


class EtfPapier:
    """Alle Zielgewicht-Taktiken im Papierhandel, je Taktik ein Ordner sim/data/<key>/ (konto.json, orders.csv, equity.csv)."""

    def __init__(self, taktiken: list | None = None, ordner: Path | None = None, log=print, holen=None, holen_5m=None):
        self.ordner = ordner or DATA
        self.log = log
        self.holen = holen or (lambda syms, start=None: md.download(syms, "1d", **(dict(start=start) if start else dict(period=HISTORIE))))
        self.holen_5m = holen_5m or (lambda syms: md.download(syms, "5m", period="60d"))
        self.konten = []
        for t in (taktiken if taktiken is not None else TAKTIKEN()):
            try:
                self.konten.append(self._laden(Konto(t)))
            except Exception as e:       # ein kaputtes Konto darf den Dienst nicht aufhalten
                self.log(f"FEHLER {t.key}: konto.json und Reserve unlesbar ({type(e).__name__}: {e}). Taktik ruht, Dateien bleiben liegen.")
        self.naechster_versuch = 0.0
        self.pause = 60.0

    # -- Dateien -------------------------------------------------------------
    def _pfad(self, k: Konto) -> Path:
        return self.ordner / k.t.key / "konto.json"

    def _laden(self, k: Konto) -> Konto:
        p = self._pfad(k)
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                k.depot = Depot.aus_dict(d["depot"])
            except Exception as e:
                d = json.loads(p.with_name("konto.alt.json").read_text(encoding="utf-8"))
                k.depot = Depot.aus_dict(d["depot"])
                self.log(f"FEHLER {k.t.key}: konto.json unlesbar ({type(e).__name__}). Weiter mit der Reserve, Stand {d['letzter_tag']}")
            k.auftrag, k.orders, k.verlauf = d["auftrag"], d["orders"], [tuple(x) for x in d["verlauf"]]
            k.start, k.letzter_tag = d["start"], d["letzter_tag"]
        return k

    def _speichern(self, k: Konto) -> None:
        if self._pfad(k).exists():
            shutil.copyfile(self._pfad(k), self._pfad(k).with_name("konto.alt.json"))      # Reserve, siehe _laden
        _write_json(self._pfad(k), dict(
            taktik=k.t.key, titel=k.t.titel, art="zielgewicht", aktualisiert=datetime.now(timezone.utc).isoformat(),
            konto_eur=round(k.depot.wert(), 2), start=k.start, letzter_tag=k.letzter_tag, auftrag=k.auftrag,
            depot=k.depot.als_dict(), orders=k.orders, verlauf=k.verlauf))
        ordner = self._pfad(k).parent
        with (ordner / "orders.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=ORDER_FELDER, delimiter=";", extrasaction="ignore")
            w.writeheader()
            w.writerows(k.orders)
        with (ordner / "equity.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["zeit", "konto_eur"])
            w.writerows((t, round(v, 4)) for t, v in k.verlauf)

    # -- Takt ------------------------------------------------------------------
    def lauf(self, now_utc: datetime | None = None) -> bool:
        """Vom Dauerlauf alle paar Sekunden aufgerufen. Tut nur etwas, wenn ein US-Handelstag neu abgeschlossen ist.
        Rueckgabe: True, wenn mindestens eine Taktik abgerechnet wurde."""
        now_utc = now_utc or datetime.now(timezone.utc)
        fd = md.last_final_day(now_utc, NACH_US_SCHLUSS_MIN)
        offen = [k for k in self.konten if k.letzter_tag < str(fd)]
        if now_utc >= eroeffnung_nach(fd):
            offen = [k for k in offen if k.letzter_tag]       # Erststart erst heute Abend: Der Kaufkurs waere schon bekannt
        if not offen or now_utc.timestamp() < self.naechster_versuch:
            return False
        try:
            kerzen = md.drop_unfinished_daily(self.holen(sorted({s for k in offen for s in (*k.t.signale, *k.t.etfs)})), fd)
        except Exception as e:
            self._spaeter(now_utc, f"FEHLER Abruf ETF-Taktiken: {type(e).__name__}: {e}")
            return False
        fertig, fehler, minuten = 0, [], {}
        for k in offen:
            try:                         # jede Taktik fuer sich: eine kaputte oder ein fehlender Titel haelt die anderen nicht auf
                neu = copy.deepcopy(k)   # erst wenn alles geklappt hat und gespeichert ist, gilt der neue Stand
                self._abrechnen(neu, self._kerzen(k, kerzen, minuten, fd, now_utc), fd, now_utc)
                self.konten[self.konten.index(k)] = neu
                fertig += 1
            except Exception as e:
                fehler.append(f"FEHLER {k.t.key}: {type(e).__name__}: {e}")
        if fehler:
            self._spaeter(now_utc, " | ".join(fehler))
        else:
            self.pause, self.naechster_versuch = 60.0, 0.0
        return fertig > 0

    def _spaeter(self, now_utc: datetime, grund: str) -> None:
        """Nicht in jedem Takt neu bei Yahoo fragen: Pause verdoppeln, hoechstens 30 Minuten."""
        self.log(f"{grund} | neuer Versuch in {self.pause:.0f} s")
        self.naechster_versuch = now_utc.timestamp() + self.pause
        self.pause = min(self.pause * 2, 1800.0)

    def _kerzen(self, k: Konto, kerzen: dict, minuten: dict, fd: date, now_utc: datetime) -> dict[str, pd.DataFrame]:
        """Kerzen fuer eine Taktik, geprueft. Fehlt eine, die es geben muesste: Fehler, dann spaeter noch einmal."""
        kz = {}
        for s in k.t.signale:
            if s not in kerzen or pd.Timestamp(fd) not in kerzen[s].index:
                raise RuntimeError(f"Tageskerze {fd} fuer {s} noch nicht bei Yahoo")
            if len(kerzen[s]) < k.t.historie:                 # abgeschnittene Antwort, nicht als „kein Signal“ verbuchen
                raise RuntimeError(f"nur {len(kerzen[s])} Kerzen fuer {s}, {k.t.historie} noetig")
            kz[s] = kerzen[s]
        spaet = now_utc.astimezone(BERLIN) >= datetime.combine(fd + timedelta(days=1), dtime(8, 0), BERLIN)
        ab = date.fromisoformat(k.letzter_tag) + timedelta(days=1) if k.letzter_tag else fd
        for s in k.t.etfs:
            if s not in kerzen:
                raise RuntimeError(f"keine Kurse fuer {s}")
            d1 = kerzen[s]
            fehlt = [d for d in pd.date_range(ab, fd) if xetra_offen(d.date()) and d not in d1.index]
            if fehlt:
                if s not in minuten:                          # hoechstens ein Zusatzabruf je Lauf
                    try:
                        minuten[s] = tage_aus_5m(self.holen_5m([s])[s])
                    except Exception as e:
                        minuten[s] = d1.iloc[:0]
                        self.log(f"{s}: 5-Minuten-Kerzen nicht geladen ({type(e).__name__}: {e})")
                ersatz = minuten[s][minuten[s].index.isin(fehlt)]
                d1 = pd.concat([d1, ersatz]).sort_index()
                if len(ersatz):
                    self.log(f"{s}: Tageskerze fehlt bei Yahoo, aus 5-Minuten-Kerzen gebaut: {', '.join(str(d.date()) for d in ersatz.index)}")
                if pd.Timestamp(fd) in fehlt and pd.Timestamp(fd) not in d1.index:
                    if not spaet:
                        raise RuntimeError(f"Xetra-Kerze {fd} fuer {s} noch nicht bei Yahoo")
                    self.log(f"{s}: keine Xetra-Kerze fuer {fd} bei Yahoo, der Auftrag gilt am naechsten Handelstag")
            kz[s] = d1
        return kz

    def _abrechnen(self, k: Konto, kz: dict, fd: date, now_utc: datetime) -> None:
        jetzt = _utc(now_utc)
        if not k.letzter_tag:
            # Erster Lauf: nichts nachspielen, nur das Ziel fuer den naechsten Xetra-Tag bilden
            ziel, grund = k.t.ziel({s: kz[s]["close"] for s in k.t.signale})
            k.auftrag = dict(ziel=ziel, grund=grund, signal_tag=str(fd), erstellt=jetzt)
            k.start = k.letzter_tag = str(fd)
            for s in k.t.etfs:
                k.depot.kurs[s], k.depot.kurs_tag[s] = float(kz[s]["close"].iloc[-1]), str(kz[s].index[-1].date())
            meldungen = [f"gestartet mit {k.depot.wert():.0f} EUR, Ziel ab naechstem Handelstag: {_ziel_text(ziel)} ({grund})"]
        else:
            meldungen = k.kurs_korrektur(kz)
            self._sprung_pruefen(k, kz, fd)
            for d in tage(kz, k.letzter_tag, fd):
                meldungen += [f"{o['seite']} {o['stueck']:.4f} {o['etf']} zu {o['kurs']:.2f} am {o['datum']}"
                              f"{' (nachgeholt)' if o['nachgeholt'] else ''}, Anteil {o['anteil_vorher']:.0%} -> "
                              f"{o['anteil_nachher']:.0%} ({o['grund']})" for o in k.tag_verarbeiten(d, kz, jetzt)]
            k.letzter_tag = max(k.letzter_tag, str(fd))
            meldungen.append(f"bis {fd} abgerechnet, Konto {k.depot.wert():.2f} EUR, Ziel "
                             f"{_ziel_text(k.auftrag['ziel']) if k.auftrag else 'keins (zu wenig Daten)'}")
        self._speichern(k)
        for m in meldungen:
            self.log(f"{k.t.key}: {m}")

    @staticmethod
    def _sprung_pruefen(k: Konto, kz: dict, fd: date) -> None:
        """Springt ein ETF um mehr als 20 %, ist das ein Split, den Yahoo noch nicht ueberall eingerechnet hat, oder ein
        Datenfehler. Dann nicht abrechnen, sondern warten, bis die Kurse zusammenpassen. Dasselbe gilt fuer die Schlusskurse,
        aus denen die Taktik ihr Ziel bildet: geprueft ab 25 Boersentagen vor dem letzten abgerechneten Tag."""
        for s in k.t.signale:
            c = kz[s]["close"].dropna()
            c = c[c.index <= pd.Timestamp(fd)]
            c = c.iloc[max(0, int((c.index <= pd.Timestamp(k.letzter_tag)).sum()) - 25):]
            sprung = c.pct_change().abs()
            if (c <= 0).any() or (sprung > SPRUNG).any():
                tag = c.index[c <= 0][0] if (c <= 0).any() else sprung.idxmax()
                raise RuntimeError(f"{s}: Schlusskurs {c[tag]:.2f} am {tag.date()} passt nicht zum Vortag: Datenfehler, nicht abgerechnet")
        for s in k.t.etfs:
            alt = k.depot.kurs.get(s)
            for d in tage({s: kz[s]}, k.depot.kurs_tag.get(s, ""), fd) if alt else []:
                for feld in ("open", "close"):
                    neu = float(kz[s].at[d, feld])
                    if abs(neu / alt - 1) > SPRUNG:
                        raise RuntimeError(f"{s} springt am {d.date()} von {alt:.2f} auf {neu:.2f}: Split oder Datenfehler, nicht abgerechnet")
                    alt = neu

    def lebenszeichen(self) -> list[str]:
        return [f"{k.t.key} {k.depot.wert():.2f}" + "".join(f" [{s} {k.depot.anteil(s):.0%}]" for s in k.t.etfs
                if k.depot.stueck.get(s)) for k in self.konten]


def _ziel_text(ziel: dict[str, float]) -> str:
    return ", ".join(f"{s} {z:.0%}" for s, z in ziel.items()) or "alles Bargeld"


# ---------------------------------------------------------------------------
def bericht_zeilen(ordner: Path | None = None) -> list[str]:
    """Abschnitt fuer den gemeinsamen Bericht (sim/paper.py report)."""
    from sim.metrics import fmt
    L = ["## ETF-Taktiken mit Zielgewicht (Papier)", "",
         "Je 1.000 € Start, Kosten 0,05 % je Richtung, Handel zur Xetra-Eröffnung nach dem Signal. Messlatte ist die letzte Zeile.", "",
         "| Taktik | Start | Konto | seit Start | Max-DD | investiert | Ziel nächster Tag | Orders | Signal |",
         "|---|---|---|---|---|---|---|---|---|"]
    for t in TAKTIKEN():
        p = (ordner or DATA) / t.key / "konto.json"
        if not p.exists():
            L.append(f"| {t.titel} | noch nicht gestartet | | | | | | | |")
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            dep = Depot.aus_dict(d["depot"])
        except Exception as e:
            L.append(f"| {t.titel} | konto.json unlesbar ({type(e).__name__}) | | | | | | | |")
            continue
        z = kennzahlen([tuple(x) for x in d.get("verlauf", [])])
        a = d.get("auftrag") or {}
        L.append(f"| {t.titel} | {d.get('start', '–')} | {fmt(dep.wert())} € | {fmt(z['rendite_pct'], 2, ' %')} | "
                 f"{fmt(z['max_dd_pct'], 1, ' %')} | {fmt(sum(dep.anteil(s) for s in t.etfs) * 100, 0, ' %')} | "
                 f"{_ziel_text(a.get('ziel', {})) if a else '–'} | {len(d.get('orders', []))} | {a.get('grund', '–')} |")
    return L + ["", "Das Ziel ändert sich fast täglich, gehandelt wird erst ab 10 Punkten Abstand (bei halbem Einsatz 5) oder bei Ziel 0."]


def _laden_lang(ab: str) -> dict[str, pd.DataFrame]:
    """Lange Historie fuer den Backtest: zuerst Kerzen-Archiv auf diesem Rechner, sonst Yahoo."""
    syms = sorted({s for t in TAKTIKEN() for s in (*t.signale, *t.etfs)})
    db = Path(os.environ.get("KERZEN_DB") or Path.home() / "trading212-daten" / "kerzen.db")
    if db.exists():
        import sqlite3
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        out = {}
        for s in syms:
            g = pd.read_sql("select ts, open, high, low, close, volume from kerzen where symbol=? and intervall='1d' "
                            "order by ts", con, params=(s,))
            g.index = pd.to_datetime(g.pop("ts"), unit="s").dt.normalize()
            g = g.dropna(subset=["open", "close"])
            out[s] = g[~g.index.duplicated(keep="last")]
        con.close()
        if all(len(g) for g in out.values()):
            return out
    start = (date.fromisoformat(ab) - timedelta(days=400)).isoformat()
    return md.download(syms, "1d", start=start)


def backtest(ab: str) -> str:
    from sim.metrics import fmt
    kerzen = _laden_lang(ab)
    L = [f"# ETF-Taktiken, Backtest ab {ab} (gleicher Code wie der Papierhandel)", "",
         "| Taktik | Ø Monat | Max-DD | Calmar | Rendite gesamt | Orders |", "|---|---|---|---|---|---|"]
    for t in TAKTIKEN():
        k = rechnen(t, kerzen, ab)
        z = kennzahlen(k.verlauf)
        L.append(f"| {t.titel} | {fmt(z['monat_pct'], 2, ' %')} | {fmt(z['max_dd_pct'], 1, ' %')} | {fmt(z['calmar'])} | "
                 f"{fmt(z['rendite_pct'], 1, ' %')} | {len(k.orders)} |")
    return "\n".join(L)


def abgleich(ordner: Path | None = None, holen=None, holen_5m=None) -> str:
    """Rechnet das Papierkonto seit dem Start nach. Weicht es ab, stimmt etwas mit Kursen oder Code nicht."""
    ep = EtfPapier(ordner=ordner, log=lambda m: None, holen=holen, holen_5m=holen_5m)
    aktiv = [k for k in ep.konten if k.start]
    if not aktiv:
        return "Noch kein Papierkonto gestartet."
    von = date.fromisoformat(min(k.start for k in aktiv)) - timedelta(days=400)       # genug fuer den 200-Tage-Durchschnitt
    kerzen = ep.holen(sorted({s for k in aktiv for s in (*k.t.signale, *k.t.etfs)}), von.isoformat())
    for s in {s for k in aktiv for s in k.t.etfs}:                                     # fehlende Tage fuellen wie im Papierhandel
        ersatz = tage_aus_5m(ep.holen_5m([s])[s])
        kerzen[s] = pd.concat([kerzen[s], ersatz[~ersatz.index.isin(kerzen[s].index)]]).sort_index()
    L = []
    for k in aktiv:
        ab = (date.fromisoformat(k.start) + timedelta(days=1)).isoformat()
        soll = rechnen(k.t, kerzen, ab, k.letzter_tag).depot.wert() if k.verlauf else START_CAPITAL
        ist = k.depot.wert()
        ok = abs(ist / soll - 1) < 0.002
        L.append(f"{'OK      ' if ok else 'PRUEFEN '} {k.t.key}: Papier {ist:.2f} EUR, Nachrechnung {soll:.2f} EUR ({(ist / soll - 1) * 100:+.2f} %)")
    return "\n".join(L)


def main(argv: list[str]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "backtest":
        print(backtest(argv[argv.index("--ab") + 1] if "--ab" in argv else "2021-01-01"))
    elif cmd == "abgleich":
        print(abgleich())
    elif cmd == "bericht":
        print("\n".join(bericht_zeilen()))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
