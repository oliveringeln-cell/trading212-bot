"""Vergleich für den ETF-Modus: der echte Bot im Replay gegen die Rechnung (Taktik aus sim/zielgewichte.py, Konto aus sim/etf_papier.py).

Beide bekommen dieselben Kurse aus dem Archiv und zahlen dieselben Kosten (0,05 % je Richtung). Die Rechnung handelt zur
Eröffnung an Xetra. Woher kommt die Abweichung? Dafür wird die Rechnung in drei Stufen dem Bot angeglichen:
  1. Handel zu der Uhrzeit, zu der der Bot handelt (meist 9:15 Uhr), auf demselben Tagesverlauf
  2. Börse in den USA außer der Reihe zu (Staatstrauer): Der Bot wartet auf einen Schlusskurs, den es nie geben wird
  3. 1 % vom freien Bargeld bleibt immer übrig
Jede Stufe ändert die Rendite ein Stück. Was dann noch zum Bot fehlt, steht unter „Rest“.
"""
from __future__ import annotations

import datetime as dt
from bisect import bisect_left
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from sim.etf_papier import Depot, Konto, kennzahlen, rechnen, tage
from sim.metrics import fmt
from sim.replay import bericht, umgebung
from sim.replay.bericht_etf import jahre
from sim.replay.kurse import BERLIN, SPALTEN, Kurse, lese_tage, oeffne_archiv
from sim.replay.pruefer_etf import TAKTIKEN, minuten
from sim.replay.uhr import Uhr
from sim.zielgewichte import NASDAQ, NASDAQ_ETF

STUFEN = ["9:15 Uhr statt Eröffnung", "USA außer der Reihe zu", "Bargeld-Reserve"]
SEKUNDEN = 16.0                         # so lange braucht der Bot nach 9:15 Uhr, bis die Order ausgeführt ist
VORLAUF_TAGE = 420
VERLAEUFE = 20                          # so viele erzeugte Tagesverläufe zeigen, wie stark die Uhrzeit vom Zufall abhängt


class BotDepot(Depot):
    """Kauft höchstens für das freie Bargeld ohne die Reserve."""
    puffer = 0.0

    def umschichten(self, tag, ziel, eroeffnung, grund):
        frei = (1 - self.puffer) * self.bargeld / self.wert(eroeffnung)
        return super().umschichten(tag, {s: min(z, self.anteil(s, eroeffnung) + frei) for s, z in ziel.items()}, eroeffnung, grund)


class BotKonto(Konto):
    """Die Rechnung aus sim/etf_papier.py, angeglichen an den Bot: An manchen Tagen gibt es keinen Plan, etwas Bargeld bleibt liegen."""

    def __init__(self, taktik, ohne_plan=frozenset(), puffer: float = 0.0):
        super().__init__(taktik)
        self.ohne_plan = ohne_plan
        self.depot = BotDepot()
        self.depot.puffer = puffer

    def tag_verarbeiten(self, tag, kerzen, jetzt=""):
        if tag.date() in self.ohne_plan:
            self.auftrag = None
        return super().tag_verarbeiten(tag, kerzen, jetzt)


class Gemerkt:
    """Dieselbe Taktik, rechnet das Ziel für jeden Tag nur einmal (die Schlusskurse sind in allen Stufen gleich)."""

    def __init__(self, taktik):
        self.t, self._ziele = taktik, {}
        self.signale, self.etfs, self.schwelle = taktik.signale, taktik.etfs, taktik.schwelle

    def ziel(self, schluss):
        tag = schluss[NASDAQ].index[-1]
        if tag not in self._ziele:
            self._ziele[tag] = self.t.ziel(schluss)
        return self._ziele[tag]


def rechne(konto: Konto, kerzen: dict[str, pd.DataFrame], ab: str, bis: str) -> Konto:
    """Wie sim.etf_papier.rechnen, nur mit einem mitgebrachten Konto."""
    letzter, ende = dt.date.fromisoformat(ab) - dt.timedelta(days=1), dt.date.fromisoformat(bis)
    vor = [d for d in tage({NASDAQ: kerzen[NASDAQ]}, "", letzter)]
    ziel, grund = konto.t.ziel({NASDAQ: kerzen[NASDAQ]["close"].loc[:vor[-1]]})
    konto.auftrag = dict(ziel=ziel, grund=grund, signal_tag=str(vor[-1].date()))
    for d in tage(kerzen, letzter.isoformat(), ende):
        konto.tag_verarbeiten(d, kerzen)
    return konto


class VergleichEtf:
    def __init__(self, erg: dict, db: Optional[str], app: Optional[str], kerzen: Optional[dict] = None):
        """kerzen: fertige Kurs-Tabellen statt Archiv (Tests), wie bei Kurse(tage=…)."""
        self.erg, self.etf, self.db = erg, erg["etf"], db
        self.m = umgebung.lade_app(app)
        self.s = {**self.m.config.load_shared_settings(), **(erg.get("einstellungen") or {})}
        self.von, self.bis = dt.date.fromisoformat(erg["von"]), dt.date.fromisoformat(erg["bis"])
        self.taktik = Gemerkt(TAKTIKEN[self.etf["taktik"]](einsatz=self.etf["einsatz"]))
        if kerzen is None:
            con = oeffne_archiv(db)
            try:
                kerzen = lese_tage(con, [NASDAQ, NASDAQ_ETF], self.von - dt.timedelta(days=VORLAUF_TAGE), self.bis)
            finally:
                con.close()
            self.fertig = None
        else:
            self.fertig = kerzen
        self.kerzen = {s: pd.DataFrame(a[:, 1:6], columns=SPALTEN, index=pd.DatetimeIndex([dt.date.fromordinal(int(x)) for x in a[:, 0]]))
                       for s, a in kerzen.items() if s in (NASDAQ, NASDAQ_ETF)}
        self.kurse = self.lade_kurse(erg.get("startwert") or 0)
        self.handel = {u["tag"]: u["ts"] for u in reversed(self.etf["umschichtungen"])}      # Tag -> erste Ausführung
        self.ohne_plan, self.mittags = self._feiertage()

    def lade_kurse(self, startwert: int) -> Kurse:
        """Dieselben Tagesverläufe, auf denen der Bot im Replay gehandelt hat."""
        mehr = dict(index=NASDAQ, startwert=startwert)
        if self.fertig is not None:
            return Kurse(Uhr(0), self.fertig, lauf_ab=self.von, **mehr)
        return Kurse.aus_archiv(Uhr(0), [NASDAQ_ETF], self.von, self.bis, self.db, vorlauf_tage=VORLAUF_TAGE, **mehr)

    def _feiertage(self) -> tuple[frozenset, set]:
        """Tage, an denen die US-Börse laut Kalender des Bots offen war, das Archiv aber keinen Schluss hat. Am nächsten Tag macht der
        Bot keinen Plan, danach wartet er 20 Handelstage lang bis 12 Uhr, ob Yahoo den Schluss nachträgt."""
        da = {d.date() for d in self.kerzen[NASDAQ].index}
        xetra, us = [d.date() for d in self.kerzen[NASDAQ_ETF].index], sorted(da)
        fehlt = [d for d in (self.von + dt.timedelta(days=i) for i in range((self.bis - self.von).days)) if self.m.kalender.us_offen(d) and d not in da]
        ohne, mittags = set(), set()
        for d in fehlt:
            i = bisect_left(us, d)                            # der erste US-Handelstag danach
            ohne |= {x for x in xetra if d < x <= us[i]} if i < len(us) else set()
            mittags |= {x for x in xetra if i < len(us) and us[i] < x <= us[min(i + 19, len(us) - 1)]}
        return frozenset(ohne), mittags

    def zu_bot_kursen(self, kurse: Kurse, feiertage: bool, eigene_zeit: bool = True) -> dict[str, pd.DataFrame]:
        """Die Tageskerzen, aber als Eröffnung steht dort der Kurs in dem Moment, in dem der Bot handelt."""
        etf, T = self.kerzen[NASDAQ_ETF].copy(), kurse.titel[NASDAQ_ETF]
        stelle, spalte = {t: k for k, t in enumerate(T.tage)}, etf.columns.get_loc("open")
        for i, d in enumerate(x.date() for x in etf.index):
            if d < self.von:
                continue
            minute = 725 if feiertage and d in self.mittags else max(minuten(self.s.get("etf_handel_von", "09:15")), 540)
            ts = dt.datetime.combine(d, dt.time(minute // 60, minute % 60), BERLIN).timestamp() + SEKUNDEN
            if eigene_zeit and (feiertage or d not in self.mittags):
                ts = self.handel.get(d.isoformat(), ts)
            etf.iat[i, spalte] = kurse.kurs(NASDAQ_ETF, ts) / T.mult[stelle[d.toordinal()]]
        return {**self.kerzen, NASDAQ_ETF: etf}

    def stufen(self) -> list[Konto]:
        """[Rechnung, nach Stufe 1, nach Stufe 2, nach Stufe 3]"""
        ab, bis = self.von.isoformat(), self.bis.isoformat()
        eins, zwei = self.zu_bot_kursen(self.kurse, False), self.zu_bot_kursen(self.kurse, True)
        puffer = float(self.s.get("cash_safety_buffer_pct", 1.0)) / 100
        return [rechnen(self.taktik.t, self.kerzen, ab, bis), rechne(BotKonto(self.taktik), eins, ab, bis),
                rechne(BotKonto(self.taktik, self.ohne_plan), zwei, ab, bis), rechne(BotKonto(self.taktik, self.ohne_plan, puffer), zwei, ab, bis)]

    def zufall(self, anzahl: int) -> list[dict[str, float]]:
        """Stufe 1 mit anderen erzeugten Tagesverläufen: Rendite je Jahr. Zeigt, wie viel an der Uhrzeit Glück ist."""
        out = []
        for w in range(anzahl):
            k = rechne(BotKonto(self.taktik), self.zu_bot_kursen(self.lade_kurse(w), False, eigene_zeit=False), self.von.isoformat(), self.bis.isoformat())
            out.append({**{j: x["rendite"] for j, x in jahre(k.verlauf, 1000.0).items()}, "monat": kennzahlen(k.verlauf)["monat_pct"]})
        return out

    def einseitig(self, stufen: list[Konto]) -> list[dict]:
        """Tage, an denen nur einer von beiden umschichtet. Grund: die erste Stufe, ab der die Rechnung an dem Tag dasselbe tut wie der Bot."""
        bot, je_stufe = {u["tag"]: u["art"] for u in self.etf["umschichtungen"]}, [{o["datum"]: o["seite"] for o in k.orders} for k in stufen]
        out = []
        for tag in sorted(set(bot) ^ set(je_stufe[0])):
            i = next((i for i in range(1, len(stufen)) if (tag in je_stufe[i]) == (tag in bot)), None)
            grund = STUFEN[i - 1] if i else "Tageslimit" if tag in self.etf["limit_tage"] and tag not in bot else "Rest"
            out.append(dict(tag=tag, nur="Bot" if tag in bot else "Rechnung", art=bot.get(tag) or je_stufe[0][tag], grund=grund))
        return out

    def eroeffnung_probe(self) -> Optional[dict]:
        """Taugen die erzeugten Tagesverläufe? Abstand zwischen Eröffnung und 9:15 Uhr an Tagen mit echten 5-Minuten-Kerzen gegen
        erzeugte Verläufe derselben Tage. In Prozent."""
        from sim.replay.kurse import erzeuge_verlauf
        T, echt, erzeugt = self.kurse.titel[NASDAQ_ETF], [], []
        for k in range(len(T.tage)):
            v = self.kurse.verlauf(NASDAQ_ETF, k)
            if v.echt != "5m":
                continue
            o, h, l, c = (float(x) for x in T.roh[k, :4])
            echt.append(v.preis(v.t0 + 900 + SEKUNDEN) / v.preise[0] - 1)
            for w in range(40):
                erzeugt.append(erzeuge_verlauf(o, h, l, c, v.n, np.random.default_rng([w, T.tage[k]]), xetra=True)[3, 0] / o - 1)
        if len(echt) < 10:
            return None
        return dict(tage=len(echt), echt=100 * float(np.mean(np.abs(echt))), erzeugt=100 * float(np.mean(np.abs(erzeugt))),
                    echt_mittel=100 * float(np.mean(echt)), erzeugt_mittel=100 * float(np.mean(erzeugt)))


def vergleiche(erg: dict, ordner: Path, db: Optional[str] = None, app: Optional[str] = None, kerzen: Optional[dict] = None,
               verlaeufe: int = VERLAEUFE) -> str:
    v = VergleichEtf(erg, db, app, kerzen)
    stufen = v.stufen()
    text = _text(v, stufen, v.zufall(verlaeufe), ordner)
    (ordner / "vergleich.md").write_text(text, encoding="utf-8")
    return text


def _text(v: VergleichEtf, stufen: list[Konto], zufall: list[dict], ordner: Path) -> str:
    erg, bot = v.erg, jahre(v.erg["konto"], v.erg["kapital"])
    werte = [jahre(k.verlauf, 1000.0) for k in stufen]
    zeilen = []
    for j in bot:
        teile = [werte[i + 1][j]["rendite"] - werte[i][j]["rendite"] for i in range(3)] + [bot[j]["rendite"] - werte[3][j]["rendite"]]
        zeilen.append(dict(jahr=j, rechnung=werte[0][j]["rendite"], bot=bot[j]["rendite"], abweichung=bot[j]["rendite"] - werte[0][j]["rendite"],
                           **dict(zip([*STUFEN, "Rest"], teile)), zufall_mittel=float(np.mean([z[j] for z in zufall])) - werte[0][j]["rendite"],
                           zufall=float(np.std([z[j] for z in zufall], ddof=1)) if len(zufall) > 1 else 0.0))
    bericht.schreibe_csv(ordner / "vergleich.csv", [{k: round(x, 3) if isinstance(x, float) else x for k, x in z.items()} for z in zeilen])
    kb, kr = erg["kennzahlen"], [kennzahlen(k.verlauf) for k in stufen]
    punkte = lambda x: "0,00" if abs(x) < 0.005 else f"{x:+.2f}".replace(".", ",").replace("-", "−")      # noqa: E731
    z = [f"# Echter Bot gegen Rechnung, {erg['von']} bis {erg['bis']}, Einsatz {v.etf['einsatz']:.0%}", "",
         f"Rechnung: Taktik `{v.etf['taktik']}` aus `sim/zielgewichte.py`, Handel zur Xetra-Eröffnung (`sim/etf_papier.py`).", "",
         "| | Rechnung | Echter Bot |", "|---|---|---|",
         f"| Rendite | {fmt(kr[0]['rendite_pct'], 1, ' %')} | {fmt(kb['return_pct'], 1, ' %')} |",
         f"| im Monat | {fmt(kr[0]['monat_pct'], 3, ' %')} | {fmt(kb['monat_pct'], 3, ' %')} |",
         f"| größter Rücksetzer | {fmt(kr[0]['max_dd_pct'], 1, ' %')} | {fmt(kb['max_dd_pct'], 1, ' %')} |",
         f"| Umschichtungen | {len(stufen[0].orders)} | {kb['umschichtungen']} |", "",
         "## Rendite je Jahr", "", "Abweichung und Gründe in Prozentpunkten, Minus heißt: Der Bot steht schlechter da. Letzte Spalte: So sieht "
         f"„{STUFEN[0]}“ aus, wenn man den Tagesverlauf {len(zufall)}-mal neu würfelt, im Mittel und wie weit ein Verlauf üblicherweise davon abweicht.",
         "", "| Jahr | Rechnung | Bot | Abweichung | " + " | ".join(STUFEN) + " | Rest | neu gewürfelt |", "|" + "---|" * 9]
    for x in zeilen:
        z.append(f"| {x['jahr']} | {fmt(x['rechnung'], 2, ' %')} | {fmt(x['bot'], 2, ' %')} | **{punkte(x['abweichung'])}** | "
                 + " | ".join(punkte(x[s]) for s in [*STUFEN, "Rest"]) + f" | {punkte(x['zufall_mittel'])} ±{fmt(x['zufall'], 2)} |")
    schnitt = {s: float(np.mean([x[s] for x in zeilen])) for s in ["abweichung", *STUFEN, "Rest", "zufall_mittel"]}
    z.append(f"| Mittel | | | **{punkte(schnitt['abweichung'])}** | " + " | ".join(punkte(schnitt[s]) for s in [*STUFEN, "Rest", "zufall_mittel"]) + " |")
    m = [x["monat"] for x in zufall if x["monat"] is not None]      # kurze Läufe haben keinen Monatswert
    if m:
        z += ["", f"Handel um 9:15 Uhr bringt mit {len(m)} verschiedenen Tagesverläufen im Mittel {fmt(float(np.mean(m)), 3, ' %')} im Monat "
                  f"({fmt(min(m), 3)} bis {fmt(max(m), 3)}), zur Eröffnung {fmt(kr[0]['monat_pct'], 3, ' %')}."]
    probe = v.eroeffnung_probe()
    if probe:
        z += ["", f"Gegenprobe an {probe['tage']} Tagen mit echten 5-Minuten-Kerzen: Zwischen Eröffnung und 9:15 Uhr bewegt sich der ETF im Mittel um "
                  f"{fmt(probe['echt'], 2, ' %')} (Richtung {fmt(probe['echt_mittel'], 3, ' %')}), auf erzeugten Verläufen derselben Tage um "
                  f"{fmt(probe['erzeugt'], 2, ' %')} (Richtung {fmt(probe['erzeugt_mittel'], 3, ' %')})."]
    ein = v.einseitig(stufen)
    bericht.schreibe_csv(ordner / "umschichtungen_nur_auf_einer_seite.csv", ein, ["tag", "nur", "art", "grund"])
    beide = len({u["tag"] for u in v.etf["umschichtungen"]} & {o["datum"] for o in stufen[0].orders})
    z += ["", "## Umschichtungen", "", f"An {beide} Tagen handeln beide, an {len(ein)} nur einer."]
    if ein:
        z += ["Grund: die erste Stufe, ab der die Rechnung an diesem Tag dasselbe tut wie der Bot.", "", "| Grund | nur Rechnung | nur Bot |", "|---|---|---|"]
    for g in dict.fromkeys(x["grund"] for x in ein):
        z.append(f"| {g} | {sum(x['grund'] == g and x['nur'] == 'Rechnung' for x in ein)} | {sum(x['grund'] == g and x['nur'] == 'Bot' for x in ein)} |")
    if v.ohne_plan:
        z += ["", f"Ohne Plan wegen einer außerordentlichen Schließung in den USA: {', '.join(str(d) for d in sorted(v.ohne_plan))}. "
                  f"Danach handelt der Bot vier Wochen lang erst nach 12 Uhr."]
    if v.etf["limit_tage"]:
        z += ["", f"Tageslimit (keine Käufe mehr an diesem Tag): {', '.join(v.etf['limit_tage'])}."]
    return "\n".join(z) + "\n"
