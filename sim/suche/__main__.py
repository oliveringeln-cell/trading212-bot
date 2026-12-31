"""Befehle der Taktik-Suche. Start im Repo-Ordner:

  python -m sim.suche daten [--neu]                 Reihen abrufen (nur fehlende), Güte prüfen, H1 nachrechnen
  python -m sim.suche suche <familie>               Varianten auf „Lernen“ rechnen, Zukunftsblick-Test
  python -m sim.suche pruefen <familie>             Gates auf „Prüfen“, Kandidat wählen
  python -m sim.suche zufall <familie> [--n 500] [--zusatzprobe] [--prozesse 10]   dieselbe Suche auf Zufallsmärkten, p-Wert
                                                    F, G, H zusätzlich --verschiebung (zählt mit) und --vertauschung (nur zur Information)
                                                    J, K zusätzlich --zufallswahl (zählt mit) und --lossuche (nur zur Information)
  python -m sim.suche siegel                        Stand aller Siegel
  python -m sim.suche siegel festschreiben <familie>
  python -m sim.suche siegel öffnen <familie>       einmal je Familie, erst nach Commit des Kandidaten
  python -m sim.suche bericht [<familie>] [--platz 1]   alles zu einer Familie als Markdown (--platz: zu einer der 20 besten statt zum Kandidaten)
  python -m sim.suche bericht --grenze              Obergrenze im Rückblick: beste aller gerechneten Varianten je Markt

Familien liegen in sim/suche/familien/. Regeln: gemeinsam/wissen/suchregeln.md
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

from sim.suche import bericht, branchen, daten, protokoll, pruefung, rechner, runde3, runde4, siegel, suche, vergleich, warner, zufall, zukunft
from sim.suche.bausteine import aus_json, kurz

H1_SOLL = [("^NDX", "2012-01-01", "2020-12-31", 0.96, -19.1), ("^NDX", "2021-01-01", "2026-12-24", 0.98, -14.7),
           ("SXRV.DE", "2012-01-01", "2020-12-31", 1.06, -20.8), ("SXRV.DE", "2021-01-01", "2026-12-24", 1.20, -15.0),
           ("^NDX", "2000-01-01", "2011-12-31", 0.00, -56.3)]


def familien() -> list[str]:
    return sorted(p.stem for p in (Path(__file__).parent / "familien").glob("*.py") if p.stem != "__init__")


def _daten(a):
    from sim.suche import quellen
    b = quellen.holen(neu=a.neu)
    print(f"{len(b)} Reihen in {quellen.ordner()}")
    print("\nGüte bis 2020 (Spalten: Beginn, Tage, Lücken über 7 Tage, korrigierte Tage, Sprünge über 15 %, Jahre ohne echte Eröffnung)")
    for x in daten.pruefbericht():
        if "fehler" in x:
            print(f"  {x['reihe']:18s} FEHLER {x['fehler']}")
        else:
            print(f"  {x['reihe']:18s} {x['von']}  {x['tage']:6d}  {x['luecken_ueber_7_tage']:3d}  {x['korrigiert']:2d}  "
                  f"{', '.join(x.get('spruenge', [])) or '-'}  |  {x.get('ohne_eroeffnung') or '-'}")
    print("\nTechnik der versiegelten Zeit (keine Kurse)")
    for x in daten.technik_nach_siegel():
        print("  " + "  ".join(f"{k} {v}" for k, v in x.items()))
    print("\nGegenprobe H1 (Soll aus h1-nachrechnung-2026-12-27.md)")
    d = daten.h1_gegenprobe()
    gut = True
    for markt, von, bis, monat, dd in H1_SOLL:
        k = rechner.h1_woertlich(d["^NDX"], d[markt], von, bis)
        ok = abs(k["monat"] - monat) < 0.006 and abs(k["dd"] - dd) < 0.1
        gut &= ok
        print(f"  {markt:8s} {von[:4]} bis {bis}: {k['monat']:.3f} %/Monat, {k['dd']:.2f} %  (Soll {monat:.2f} / {dd:.1f})  {'ok' if ok else 'FALSCH'}")
    return 0 if gut else 1


def _suche(a):
    f = suche.lade_familie(a.familie)
    R = daten.reihen()
    t0 = time.time()
    e = suche.durchlauf(f, R, np.random.default_rng([suche.SAAT, 0]),
                        melde=lambda g_, w, t: print(f"  Generation {g_}: bester Wert {w:.2f}  {kurz(t)}", flush=True))
    protokoll.aufschreiben(f.name, "suche", e["alle"], e["lernen"], e["gesamt"])
    print(f"{f.titel}: {e['varianten']} Varianten in {time.time() - t0:.0f} s (gezählt bisher: {protokoll.zaehle(f.name)})", flush=True)
    fehler = zukunft.pruefe(e["alle"], f.welten, R, stichtage=zukunft.STICHTAGE[2:3])
    fehler += zukunft.pruefe([t["taktik"] for t in e["top"]], f.welten, R)
    fehler += zukunft.pruefe([t["taktik"] for t in e["top"]], lambda X: [f.handel(X)], R, stichtage=zukunft.STICHTAGE[3:])
    stand = "bestanden" if not fehler else "DURCHGEFALLEN: " + "; ".join(fehler)
    print(f"Zukunftsblick-Test für alle {e['varianten']} Varianten: {stand}")
    protokoll.speichere(f.name, "suche", dict(varianten=e["varianten"], statistik=e["statistik"], zukunftsblick=stand, zellen=e["zellen"], top=e["top"],
                                              wert_lernen=dict(bester=float(e["lernen"].max()), median=float(np.median(e["lernen"])),
                                                               positiv=int((e["lernen"] > 0).sum()))))
    print(f"\nDie {len(e['top'])} besten nach glattem Wert auf „Lernen“ (%-Punkte pro Jahr über Halten mit gleichem Rücksetzer, robust):")
    for i, t in enumerate(e["top"], 1):
        print(f"  {i:2d}. {t['glatt_lernen']:6.2f}  (bis 2020: {t['glatt_gesamt']:6.2f})  {kurz(t['taktik'])}")
    return 1 if fehler else 0


def _pruefen(a):
    f = suche.lade_familie(a.familie)
    e = protokoll.lade(f.name, "suche")
    if e is None:
        print(f"Erst suchen: python -m sim.suche suche {f.name}")
        return 1
    korb = f.handel(daten.reihen())
    liste = []
    for t in e["top"]:
        x = pruefung.gates(f, aus_json(t["taktik"]), korb, *pruefung.PRUEFEN)
        liste.append(dict(x, glatt_lernen=t["glatt_lernen"], glatt_gesamt=t["glatt_gesamt"]))
        r = x["ergebnis"]
        print(f"  {'BESTANDEN ' if x['bestanden'] else 'verfehlt  '} {r['monat']:.2f} %/Monat  {r['dd']:.1f} %  Calmar {r['calmar']:.2f}  "
              f"[{' '.join(k if ok else k.upper() + '!' for k, ok in x['gates'].items())}]  {x['kurz']}")
    gut = [x for x in liste if x["bestanden"]]
    wahl = max(gut or liste, key=lambda x: x["glatt_gesamt"])
    protokoll.speichere(f.name, "pruefen", dict(bestanden=bool(gut), zahl_bestanden=len(gut), gewaehlt=wahl["taktik"], glatt_lernen=wahl["glatt_lernen"],
                                                glatt_gesamt=wahl["glatt_gesamt"], gates=wahl, liste=liste))
    m = {n: f"Calmar {x['calmar']:.2f}" for n, x in wahl["massstab"].items()}
    print(f"\n{len(gut)} von {len(liste)} bestehen alle Gates. {'Kandidat' if gut else 'Kein Kandidat. Beste Variante'}: {wahl['kurz']}  gegen {m}")
    return 0


def _zufall(a):
    f, name = suche.lade_familie(a.familie), a.art
    if name in ("verschiebung", "vertauschung") and f.name not in zufall.MIT_WARNER:
        print(f"{f.titel} hat keinen Frühwarner, den man verschieben könnte.")
        return 1
    if name in zufall.AUSWAHL_ART and f.name not in zufall.MIT_AUSWAHL:
        print(f"{f.titel} wählt nicht unter Branchen aus, da gibt es nichts zu losen.")
        return 1
    pr = protokoll.lade(f.name, "pruefen")
    if pr is None:
        print(f"Erst prüfen: python -m sim.suche pruefen {f.name}")
        return 1
    if name == "zufallswahl":
        x = f.wahl(aus_json(pr["gewaehlt"]), daten.reihen(), a.n)
        alle = {**(protokoll.lade(f.name, "zufall") or {}), name: x}
        protokoll.speichere(f.name, "zufall", alle)
        for fassung, y in x["fassungen"].items():
            print(f"{f.titel}, zufällig gewählte Branchen, {fassung}: echt {y['echt']:.2f}, Zufall Mitte {y['mitte']:.2f}, 95-%-Marke {y['p95']:.2f}, "
                  f"höchster {y['hoechster']:.2f}, p = {100 * y['p']:.2f} % aus {x['n']} Ziehungen")
        print(_urteil(f.name, alle))
        return 0
    # Zwischenstand in eigener Datei: Nach einem Abbruch geht es dort weiter, ein halber Vergleich sieht aber nie fertig aus
    teil = protokoll.lade(f.name, "zufall_teil") or {}
    da = max((protokoll.lade(f.name, "zufall") or {}).get(name, {}).get("laeufe", []), teil.get(name, []), key=len)
    t0 = time.time()
    if len(da) < a.n:
        if da:
            print(f"  {len(da)} Suchen sind schon gerechnet, es fehlen {a.n - len(da)}", flush=True)
        da = da + zufall.laeufe(f.name, a.n - len(da), name, a.prozesse, ab=len(da), melde=lambda s: print(s, f"({time.time() - t0:.0f} s)", flush=True),
                                sichern=lambda neu: protokoll.speichere(f.name, "zufall_teil", {**teil, name: da + neu}))
    s = np.array([x["statistik"] for x in da])
    p = zufall.p_wert(pr["glatt_gesamt"], s)
    alle = protokoll.lade(f.name, "zufall") or {}
    alle[name] = dict(p=p, n=len(s), echt=pr["glatt_gesamt"], mitte=float(np.median(s)), p95=float(np.quantile(s, 0.95)), hoechster=float(s.max()),
                      laeufe=da)
    protokoll.speichere(f.name, "zufall", alle)
    print(f"{f.titel}, {name}: echt {pr['glatt_gesamt']:.2f}, Zufall Mitte {np.median(s):.2f}, 95-%-Marke {np.quantile(s, 0.95):.2f}, "
          f"höchster {s.max():.2f}, p = {100 * p:.2f} % aus {len(s)} Suchen")
    print(_urteil(f.name, alle))
    return 0


def _urteil(familie: str, alle: dict) -> str:
    """Stand des Zufallsvergleichs nach der Regel, die für diese Familie gilt."""
    regel, gut = zufall.regel(familie), zufall.urteil(familie, alle)
    teile = [f"{art}: " + (f"p = {100 * alle[art]['p']:.2f} % aus {alle[art]['n']}" if art in alle else "fehlt noch")
             + f" (nötig p <= {100 * g['p']:.0f} %{', mindestens ' + str(g['suchen']) + ' Suchen' if g['suchen'] else ''}) {'ja' if gut[art] else 'NEIN'}" for art, g in regel.items()]
    return "; ".join(teile) + f"  ->  {'BESTANDEN' if all(gut.values()) else 'NICHT BESTANDEN'}"


def oeffne(f):
    """Die eine Rechnung hinter dem Siegel."""
    def rechne(taktik, schluessel):
        R = daten.reihen(schluessel)
        fehler = zukunft.pruefe([taktik], lambda X: [f.handel(X)], R, stichtage=("2023-06-30",))
        d = dict(pruefung.vollbild(f, taktik, R, *pruefung.VERSIEGELT), zukunftsblick="bestanden" if not fehler else fehler)
        if "geteilt" in taktik:                     # alles, was der Bericht zu D braucht, in derselben einen Rechnung: ein zweites Mal gibt es nicht
            k, (von, bis) = f.handel(R), pruefung.VERSIEGELT
            d["vergleich"] = vergleich.fenster(R, taktik, von, bis)
            d["startmonate"] = vergleich.startmonate(k, taktik, "2021-01", "2024-01", bis)
            d["anderer_tag"] = {str(n + 1): pruefung.ohne_verlauf(x) for (_, n), x in vergleich.anderer_tag(R, taktik, zeiten={"neu": (k, von, bis)}).items()}
        if f.name in zufall.MIT_AUSWAHL:            # Vergleichszeilen, Startmonate, Handelszeit, anderer Tag und Auswahl für den Bericht zu Suche 4
            d.update(runde4.versiegelt(f, taktik, R))
        return d
    return rechne


def _siegel(a):
    if not a.schritt:
        for n in familien():
            s = siegel.lies(n)
            print(f"  {n:20s} " + ("zu, kein Kandidat" if s is None else f"Kandidat vom {s['festgeschrieben']}, geöffnet: {s['geoeffnet'] or 'nein'}  {s['kurz']}"))
        return 0
    if not a.familie:
        print("Familie fehlt")
        return 1
    f = suche.lade_familie(a.familie)
    if a.schritt == "festschreiben":
        pr, zu = protokoll.lade(f.name, "pruefen"), protokoll.lade(f.name, "zufall") or {}
        p, regel = zu.get("zufall", {}).get("p", 1.0), zufall.regel(f.name)
        r = pr["gates"]["ergebnis"]
        beleg = dict(varianten=protokoll.zaehle(f.name), gates_bestanden=pr["bestanden"], p=p, p_grenze=regel["zufall"]["p"], zufalls_suchen=zu.get("zufall", {}).get("n", 0),
                     p_zusatzprobe=zu.get("zusatzprobe", {}).get("p"), zusatzprobe_suchen=zu.get("zusatzprobe", {}).get("n", 0),
                     **{k: v for d in ("verschiebung", "zufallswahl") if d in regel for k, v in ((f"p_{d}", zu.get(d, {}).get("p")), (f"{d}_suchen", zu.get(d, {}).get("n", 0)))},
                     zufall_bestanden=all(zufall.urteil(f.name, zu).values()), zufall_regel=regel, glatt_lernen=pr["glatt_lernen"], glatt_gesamt=pr["glatt_gesamt"],
                     pruefen=dict(monat=r["monat"], dd=r["dd"], calmar=r["calmar"], massstab={n: x["calmar"] for n, x in pr["gates"]["massstab"].items()}))
        ort = siegel.festschreiben(f.name, aus_json(pr["gewaehlt"]), beleg)
        print(f"Festgeschrieben: {ort}\nJetzt committen und pushen, dann: python -m sim.suche siegel öffnen {f.name}")
        return 0
    if f.name in zufall.MIT_WARNER:
        warner.bereit(f.name)
    if f.name in zufall.MIT_AUSWAHL:
        branchen.bereit()
    d = siegel.oeffnen(f.name, oeffne(f))
    v = d["ergebnis"]
    r = v["gates"]["ergebnis"]
    print(f"Siegel geöffnet: {d['kurz']}\n  2021 bis {v['bis']}: {r['monat']:.2f} %/Monat, Rücksetzer {r['dd']:.1f} %, Calmar {r['calmar']:.2f}, "
          f"Gates {'BESTANDEN' if v['gates']['bestanden'] else 'NICHT BESTANDEN'} {v['gates']['gates']}")
    return 0


def _bericht(a):
    if a.grenze:
        t = bericht.alle_varianten([n for n in familien() if n not in zufall.MIT_WARNER + zufall.MIT_AUSWAHL])     # die übrigen brauchen eigene Daten
        liste = bericht.grenze(daten.reihen(), t)
        protokoll.speichere("alle", "grenze", liste)
        print(bericht.grenze_text(liste))
        return 0
    for n in [a.familie] if a.familie else familien():
        print((runde3 if n in zufall.MIT_WARNER else runde4 if n in zufall.MIT_AUSWAHL else bericht).text(suche.lade_familie(n), platz=a.platz) + "\n")
    return 0


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m sim.suche", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    u = p.add_subparsers(dest="befehl", required=True)
    x = u.add_parser("daten")
    x.add_argument("--neu", action="store_true", help="alle Reihen neu abrufen (alte Dateien wandern nach alt/)")
    for n in ("suche", "pruefen"):
        u.add_parser(n).add_argument("familie", choices=familien())
    x = u.add_parser("zufall")
    x.add_argument("familie", choices=familien())
    x.add_argument("--n", type=int, default=500)
    for art, hilfe in (("zusatzprobe", "12-Wochen-Stücke, lässt kurze Trends stehen (entscheidet mit ab Familie D)"),
                       ("verschiebung", "Kurse echt, Frühwarner um Jahre verschoben (nur F, G, H, entscheidet mit)"),
                       ("vertauschung", "Kurse echt, Frühwarner in Zweijahres-Stücken vertauscht (nur F, G, H, nur zur Information)"),
                       ("zufallswahl", "dieselbe Regel mit zufällig gewählten statt der stärksten Branchen (nur J, K, entscheidet mit)"),
                       ("lossuche", "die ganze Suche mit Los statt Stärke (nur J, K, nur zur Information)")):
        x.add_argument("--" + art, dest="art", action="store_const", const=art, default="zufall", help=hilfe)
    x.add_argument("--prozesse", type=int, default=10)
    x = u.add_parser("siegel")
    x.add_argument("schritt", nargs="?", choices=["festschreiben", "öffnen", "oeffnen"])
    x.add_argument("familie", nargs="?", choices=familien())
    x = u.add_parser("bericht")
    x.add_argument("familie", nargs="?", choices=familien())
    x.add_argument("--platz", type=int, choices=range(1, suche.TOP + 1), metavar=f"1..{suche.TOP}")
    x.add_argument("--grenze", action="store_true")
    a = p.parse_args(argv)
    try:
        return {"daten": _daten, "suche": _suche, "pruefen": _pruefen, "zufall": _zufall, "siegel": _siegel, "bericht": _bericht}[a.befehl](a)
    except siegel.SiegelFehler as e:
        print("Abgelehnt:", e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
