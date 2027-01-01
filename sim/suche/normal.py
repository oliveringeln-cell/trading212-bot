"""Was ist normal? Wie ein Konto mit Kandidat A nach Wochen, Monaten und Jahren dasteht, und wie lange die Taktik am Stück gar nichts hält.

    python -m sim.suche.normal [EINSATZ]          EINSATZ in Prozent, sonst 50

Wozu: Wer dem Bot zusieht, soll vorher wissen, welcher Verlust schon oft vorkam und nichts über die Taktik sagt. Keine neue Variante und keine
Suche: A rechnet genau so, wie der Bot handelt. Gerechnet wird der Nasdaq in Euro, 1972 bis 2020 aus Indexdaten nachgebaut, und zum Vergleich der
echte ETF 2013 bis 2020. Ohne Zinsen auf freies Geld. Ab 2021 beginnt der versiegelte Zeitraum der Suche, der bleibt draußen.
Ergebnis: gemeinsam/entwuerfe/echtgeld-auf-dem-server.md, Abschnitt „Was ist normal?“.
"""
from __future__ import annotations

import sys

import numpy as np

from sim.suche import daten, pruefung, rechner
from sim.suche.bausteine import gewichte, schwelle
from sim.suche.bericht import EIN_MARKT, z
from sim.suche.geteilt import A
from sim.suche.welten import Korb, anleger_de, handel_einzeln

FRISTEN = ((5, "1 Woche"), (21, "1 Monat"), (63, "3 Monate"), (126, "6 Monate"), (252, "1 Jahr"), (756, "3 Jahre"))       # in Handelstagen


def fenster(konto: np.ndarray, tage: int) -> dict:
    """Wer an irgendeinem Tag einsteigt und `tage` Handelstage später nachsieht: Was findet er vor? Alles in Prozent, gerechnet von jedem Tag aus."""
    r = 100 * (konto[tage:] / konto[:-tage] - 1)
    return dict(minus=100 * float((r < -0.005).mean()), mitte=float(np.median(r)), jedes_20=float(np.quantile(r, 0.05)), schlimmster=float(r.min()))


def strecken(an: np.ndarray) -> np.ndarray:
    """Längen aller Strecken, in denen `an` ohne Lücke wahr ist. Eine Strecke am Ende, die noch läuft, zählt mit."""
    kanten = np.flatnonzero(np.diff(np.concatenate([[False], np.asarray(an, bool), [False]]).astype(int)))
    return kanten[1::2] - kanten[::2]


def rechnen(korb: Korb, von, bis, einsatz: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(Kontostand zu jedem Schluss, Anteil vom Einsatz, den die Taktik an dem Tag will, Tage)"""
    W = gewichte(A, korb)
    k = pruefung.konto(W, korb, von, bis, schwelle(A), rechner.KOSTEN, einsatz)
    return k["_konto"], W[rechner.zeitraum(korb.welt.tage, von, bis)][:, korb.kern], k["_tage"]


def tafel(name: str, konto: np.ndarray, ziel: np.ndarray, tage: np.ndarray) -> list[str]:
    unter = konto / np.maximum.accumulate(konto) - 1
    null, jahre = strecken(ziel == 0), len(ziel) / 252
    zeilen = [f"\n**{name}**, {daten.datum(tage[0]):%Y-%m-%d} bis {daten.datum(tage[-1]):%Y-%m-%d}\n",
              "| Nach | im Minus | in der Mitte | jedes 20. Mal schlechter als | bisher schlimmster Fall |", "|---|---|---|---|---|"]
    for n, text in FRISTEN:
        f = fenster(konto, n)
        zeilen.append(f"| {text} | {z(f['minus'], 0)} % | {z(f['mitte'], 1)} % | {z(f['jedes_20'], 1)} % | {z(f['schlimmster'], 1)} % |")
    zeilen += [f"\n- Mehr als 3 % unter dem Höchststand: an {z(100 * (unter < -0.03).mean(), 0)} % der Tage, mehr als 5 %: {z(100 * (unter < -0.05).mean(), 0)} %. "
               f"Längste Zeit bis zum nächsten Hoch: {z(rechner.kennzahlen(konto, tage)['unter_hoch_monate'], 0)} Monate.",
               f"- Die Taktik will 0 % an {z(100 * (ziel == 0).mean(), 0)} % der Tage. Solche Strecken dauern in der Mitte {z(np.median(null), 0)} Handelstage, "
               f"die längste {null.max()}. Mindestens 20 Tage am Stück: {z((null >= 20).sum() / jahre, 1)}-mal im Jahr."]
    return zeilen


def bericht(einsatz: float) -> str:
    R = daten.reihen()                                   # endet vor 2021: Ohne Schlüssel gibt daten.py den versiegelten Zeitraum nicht heraus
    lang = Korb(anleger_de(R), ohne=EIN_MARKT[0][1])
    teile = [f"Kandidat A mit {z(100 * einsatz, 0)} % Einsatz, gerechnet von jedem Handelstag aus."]
    teile += tafel("Nasdaq in Euro, Nachbau", *rechnen(lang, daten.datum(lang.welt.tage[lang.welt.start]), pruefung.PRUEFEN[1], einsatz))
    teile += tafel("Echter ETF (SXRV.DE)", *rechnen(handel_einzeln(R, "nasdaq"), *pruefung.PRUEFEN, einsatz))
    return "\n".join(teile)


if __name__ == "__main__":
    prozent = float(sys.argv[1]) if sys.argv[1:] else 50.0
    if not 0 < prozent <= 100:
        sys.exit("EINSATZ ist eine Zahl über 0 bis 100 (Prozent).")
    print(bericht(prozent / 100))
