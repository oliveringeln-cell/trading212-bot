"""Replay: der echte Bot auf alten Kursen. Kein Netz, kein echter Broker, keine Schlüssel.

  python -m sim.replay lauf --von 2017-01-01 --bis 2026-12-24
  python -m sim.replay stoerung --laeufe 380
  python -m sim.replay vergleich
  python -m sim.replay zukunft --stichtag 2023-06-14
  python -m sim.replay eichung

Alle Befehle kennen --app <Ordner>: prüft den Bot-Code aus einem anderen Checkout, z. B. einem Pull Request.
Mit --etf läuft der Bot im ETF-Modus (strategy_mode = "etf"), sonst im Swing-Modus. eichung gibt es nur für Swing.
Mit --bruchteile kauft der Bot Teile von Aktien wie gedacht. Ohne den Schalter kauft er wie an der echten API von heute nur ganze.
Ausgaben: data/replay/<Name>_<Zeit>/ (liegt nicht im Repo).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from sim.replay import bericht, stoerungen, stoerungen_etf
from sim.replay.umgebung import EIGENER_ORDNER, code_stand, rechner_stand
from sim.replay.lauf import PROZESSE, Plan, dauer_text, jahre, niedrige_prioritaet, parallel, plan_kopie
from sim.replay.pruefer import REGELN
from sim.replay.pruefer_etf import REGELN_ETF
from sim.replay.uhr import echte_uhr

AUSGABE = Path(__file__).resolve().parents[2] / "data" / "replay"
VON, BIS, BIS_STOERUNG = "2017-01-01", "2026-12-24", "2026-11-10"
KOSTEN = {False: (4.0, 5.0), True: (10.0, 0.0)}      # ETF-Modus? -> (Spanne, Rutscher). ETF: 0,05 % je Richtung wie in sim/etf_papier.py


def neuer_ordner(name: str) -> Path:
    """Immer ein neuer Ordner, alte Ergebnisse bleiben liegen."""
    basis = AUSGABE / f"{name}_{dt.datetime.now():%Y-%m-%d_%H%M%S}"
    ordner, n = basis, 1
    while ordner.exists():
        ordner, n = basis.with_name(f"{basis.name}_{n}"), n + 1
    ordner.mkdir(parents=True)
    return ordner


def _gemeinsam(p: argparse.ArgumentParser) -> None:
    p.add_argument("--app", help="Ordner mit dem Bot-Code (Standard: dieses Repo)")
    p.add_argument("--db", help="Kerzen-Archiv (Standard: Umgebungsvariable KERZEN_DB)")
    p.add_argument("--kapital", type=float, default=1000.0)
    p.add_argument("--startwert", type=int, default=0, help="Startwert für alles Zufällige")
    p.add_argument("--prozesse", type=int, default=PROZESSE, help=f"so viele rechnen gleichzeitig (Standard {PROZESSE})")
    p.add_argument("--name", help="Name des Ausgabe-Ordners")
    p.add_argument("--etf", action="store_true", help="ETF-Modus, dasselbe wie --setze strategy_mode=etf. Einsatz: --setze etf_einsatz_pct=100")
    p.add_argument("--spanne", type=float, help="Abstand Geld/Brief in Basispunkten (Standard 4, im ETF-Modus 10)")
    p.add_argument("--rutscher", type=float,
                   help="Jede Ausführung ist um so viele Basispunkte schlechter (Standard 5, gemessen im echten Journal, im ETF-Modus 0)")
    p.add_argument("--setze", action="append", default=[], metavar="NAME=WERT",
                   help="Einstellung nur für diesen Lauf ändern, z. B. --setze swing_entry_delay_min=5 (mehrfach möglich)")
    p.add_argument("--bruchteile", action="store_true",
                   help="minTradeQuantity nennen. In der echten API fehlt es (geprüft 2026-12-27), deshalb kauft der Bot von heute "
                        "nur ganze Aktien. Mit diesem Schalter kauft er auch Teile, so wie es gedacht ist")


def _zeitraum(p: argparse.ArgumentParser) -> None:
    p.add_argument("--von", default=VON)
    p.add_argument("--bis", default=BIS)


def _lauf_optionen(p: argparse.ArgumentParser) -> None:
    p.add_argument("--am-stueck", action="store_true",
                   help="ein durchgehender Lauf (rund 25 Minuten) statt je Jahr ein eigener mit frischem Konto. Im ETF-Modus immer so")
    p.add_argument("--kill", choices=["wie-eingestellt", "aus"], default="wie-eingestellt", help="Kill-Switch 10 %% unter dem Hoch")
    p.add_argument("--freigabe-tage", type=int, help="ein Mensch gibt den Kill-Switch nach so vielen Tagen frei")
    p.add_argument("--vorsichtig", action="store_true", help="nach jedem Kauf kommt zuerst das Tagestief")
    p.add_argument("--nur-tageskerzen", action="store_true",
                   help="echte 5m- und 1h-Kerzen weglassen (Gegenprobe: taugen die erzeugten Tagesverläufe?)")
    p.add_argument("--durchgehend-wach", action="store_true", help="auch nachts jede Minute ein Durchlauf (sehr langsam)")
    p.add_argument("--ohne-gedaechtnis", action="store_true", help="jede Bewertung neu rechnen (langsam, nur zur Kontrolle)")


def ist_etf(a) -> bool:
    """ETF-Modus? Weil es so in der Befehlszeile steht, sonst wie in settings.json des Bots."""
    gesetzt = [x.partition("=")[2].strip().strip('"') for x in a.setze if x.partition("=")[0].strip() == "strategy_mode"]
    if a.etf or gesetzt:
        return a.etf or gesetzt[-1] == "etf"
    datei = Path(a.app or EIGENER_ORDNER) / "settings.json"
    return datei.exists() and json.loads(datei.read_text(encoding="utf-8")).get("strategy_mode") == "etf"


def grundplan(a, ordner: Path) -> Plan:
    neu = {"strategy_mode": "etf"} if getattr(a, "etf", False) else {}
    if getattr(a, "kill", "") == "aus":
        neu["equity_kill_pct"] = 0
    for x in a.setze:
        name, _, wert = x.partition("=")
        try:
            neu[name.strip()] = json.loads(wert)
        except ValueError:
            neu[name.strip()] = wert
    def an(name: str) -> bool:
        return bool(getattr(a, name, False))
    return Plan(von=a.von, bis=a.bis, ordner=str(ordner), app=a.app, db=a.db, kapital=a.kapital, startwert=a.startwert,
                vorsichtig=an("vorsichtig"), fein=not an("nur_tageskerzen"), springen=not an("durchgehend_wach"),
                gedaechtnis=not an("ohne_gedaechtnis"), spanne_bp=a.spanne, rutscher_bp=a.rutscher, bruchteile=a.bruchteile,
                kill_freigabe_tage=getattr(a, "freigabe_tage", None), einstellungen=neu)


def schalter(a) -> str:
    """Was bei einem Störungslauf vom Standard abweicht: So rechnet der Befehl zum Nachstellen wirklich dasselbe."""
    etf = getattr(a, "etf", False)
    z = [f'--app "{a.app}"'] if a.app else []
    z += ["--etf"] if etf else []
    z += ["--bruchteile"] if a.bruchteile else []
    z += [f"--{n} {getattr(a, n)}" for n, standard in (("von", VON), ("bis", BIS_STOERUNG), ("kapital", 1000.0), ("spanne", KOSTEN[etf][0]),
                                                       ("rutscher", KOSTEN[etf][1])) if getattr(a, n) != standard]
    return "".join(" " + x for x in z + [f"--setze {x}" for x in a.setze])


def _pruefe_fehler(ergebnisse: list[dict]) -> None:
    kaputt = [e for e in ergebnisse if e.get("fehler")]
    if kaputt:
        for e in kaputt[:3]:
            print(f"\nFEHLER im Replay selbst ({e['name']}): {e['fehler']}\n{e['spur']}")
        raise SystemExit(f"{len(kaputt)} von {len(ergebnisse)} Läufen sind abgestürzt")


# ---------------------------------------------------------------------------
def rechne_lauf(a, ordner: Path, zweimal: bool = False) -> list[dict]:
    """Rechnet den Zeitraum, je Jahr ein Prozess oder am Stück. Ein Ergebnis je Startwert (Standard: nur einer).
    zweimal: Dahinter folgen dieselben Ergebnisse aus einem zweiten Durchgang."""
    grund, code, t0 = grundplan(a, ordner), code_stand(a.app), time.time()
    teile = [(a.von, a.bis)] if a.am_stueck or grund.etf else jahre(a.von, a.bis)
    werte = [a.startwert + i for i in range(getattr(a, "startwerte", 1))]
    laeufe = [(o, w) for o in ([ordner, ordner / "zweiter_durchgang"] if zweimal else [ordner]) for w in werte]
    plaene = [plan_kopie(grund, von=v, bis=b, startwert=w, name=v[:4], ordner=str(lauf_ordner(o, werte, w) / v[:4]))
              for o, w in laeufe for v, b in teile]

    def melden(i, e):
        if "fehler" not in e:
            print(f"  {e['von']} bis {e['bis']}: {bericht.kennzahl_zeile(e['kennzahlen'])} ({e['takte']} Durchläufe, "
                  f"{dauer_text(e['sekunden'])})", flush=True)
    alle = parallel(plaene, a.prozesse, melden)
    _pruefe_fehler(alle)
    ergebnisse = []
    for i, (_, w) in enumerate(laeufe):
        stuecke = alle[i * len(teile):(i + 1) * len(teile)]
        erg = bericht.verkette(stuecke)
        erg.update(startwert=w, sekunden=round(time.time() - t0, 1), abbrueche=[e["abbruch"] for e in stuecke if e["abbruch"]],
                   code=code, einstellungen=grund.einstellungen, annahmen=grund.annahmen(), rechner=rechner_stand())
        ergebnisse.append(erg)
    return ergebnisse


def lauf_ordner(ordner: Path, werte: list[int], wert: int) -> Path:
    return ordner / f"startwert_{wert}" if len(werte) > 1 else ordner


def befehl_lauf(a) -> int:
    ordner = neuer_ordner(a.name or "lauf")
    print(f"Der echte Bot-Code läuft von {a.von} bis {a.bis}. Ausgabe: {ordner}", flush=True)
    alle = rechne_lauf(a, ordner, a.zweimal)
    ergebnisse = alle[:a.startwerte]
    werte = [e["startwert"] for e in ergebnisse]
    for erg in ergebnisse:
        bericht.schreibe(lauf_ordner(ordner, werte, erg["startwert"]), erg, f"Replay {a.von} bis {a.bis}")
    if len(werte) > 1:
        (ordner / "bericht.md").write_text(bericht.streuung_text(ergebnisse, f"Replay {a.von} bis {a.bis}"), encoding="utf-8")
    print("\n" + (ordner / "bericht.md").read_text(encoding="utf-8"))
    if a.zweimal:
        zweit = alle[a.startwerte:]
        gleich = all(x["fingerabdruck"] == y["fingerabdruck"] and x["konto"] == y["konto"] for x, y in zip(ergebnisse, zweit))
        print(f"Zweimal gerechnet: {'GLEICH' if gleich else 'UNTERSCHIEDLICH'} "
              f"({ergebnisse[0]['fingerabdruck']} / {zweit[0]['fingerabdruck']})")
        return 0 if gleich else 1
    return 0


# ---------------------------------------------------------------------------
def befehl_stoerung(a) -> int:
    art_modul = stoerungen_etf if a.etf else stoerungen
    arten = a.art.split(",") if a.art else list(getattr(art_modul, "STANDARD", art_modul.ARTEN))      # siehe stoerungen_etf.STANDARD
    for x in arten:
        if x not in art_modul.ARTEN:
            raise SystemExit(f"Unbekannte Störung {x}. Möglich: {', '.join(art_modul.ARTEN)}")
    tage = art_modul.starttage(a.von, a.bis, a.db)
    ordner = neuer_ordner(a.name or "stoerung")
    print(f"{a.laeufe} Störungsläufe, Startwerte {a.startwert} bis {a.startwert + a.laeufe - 1}. Ausgabe: {ordner}", flush=True)
    grund, code, plaene = grundplan(a, ordner), code_stand(a.app), []
    for i in range(a.laeufe):
        nr = a.startwert + i
        art = arten[nr % len(arten)]
        daten = art_modul.lauf_daten(nr, art, tage)
        daten["einstellungen"].update(grund.einstellungen)
        plaene.append(plan_kopie(grund, name=f"{art}-{nr}", ordner=str(ordner / f"{art}-{nr}"), startwert=nr, **daten))
    kopf = dict(app=a.app or "", code=code, annahmen=grund.annahmen(), rechner=rechner_stand(), startwert=a.startwert, laeufe=a.laeufe, arten=arten,
                etf=a.etf)
    da: dict[int, dict] = {}

    def melden(i, e):
        for k in ("orders", "konto", "etf"):                   # braucht der Bericht nicht, bei tausenden Läufen viel Speicher
            e.pop(k, None)
        da[i] = e
        if len(da) % max(25, len(plaene) // 40) == 0:
            try:
                schreibe_stoerung(a, ordner, kopf, [da[k] for k in sorted(da)])
            except OSError as exc:                             # z. B. gerade in Excel geöffnet: weiterrechnen
                print(f"  Zwischenstand nicht gespeichert: {exc}", flush=True)
            print(f"  {len(da)} von {len(plaene)} fertig", flush=True)
    ergebnisse = parallel(plaene, a.prozesse, melden)
    text, alle = schreibe_stoerung(a, ordner, kopf, ergebnisse)
    print("\n" + text)
    if a.zeige:
        for v in alle:
            print(bericht.ablauf_text(v) + "\n")
        for e in ergebnisse:
            print(f"Vollständiger Ablauf: {ordner / e['name'] / 'ablauf.log'}")
    return 1 if any(e.get("fehler") for e in ergebnisse) else 0


def schreibe_stoerung(a, ordner: Path, kopf: dict, ergebnisse: list[dict]) -> tuple[str, list[dict]]:
    """Schreibt Tabellen und Bericht. Auch unterwegs, damit ein abgebrochener Nachtlauf nicht umsonst war.
    Stürzt der Replay selbst in einem Lauf ab, zählen die anderen trotzdem."""
    zeilen, alle, mehr = [], [], schalter(a)
    kaputt = [e for e in ergebnisse if e.get("fehler")]
    for e in ergebnisse:
        if e.get("fehler"):
            continue
        st = e["stoerungen"]
        for v in e["verstoesse"]:
            alle.append({**v, "lauf": e["name"], "art": st["art"],
                         "befehl": f"python -m sim.replay stoerung --art {st['art']} --startwert {e['name'].rsplit('-', 1)[1]} --laeufe 1 --zeige{mehr}"})
        zeilen.append(dict(lauf=e["name"], art=st["art"], von=e["von"], trades=len(e["trades"]), neustarts=e["neustarts"],
                           stoerungen=sum(st["ausgeloest"].values()), hoch=sum(v["schwere"] == "hoch" for v in e["verstoesse"]),
                           verstoesse=len(e["verstoesse"]), abbruch=e["abbruch"] or "", fingerabdruck=e["fingerabdruck"]))
    bericht.schreibe_csv(ordner / "laeufe.csv", zeilen)
    bericht.schreibe_csv(ordner / "verstoesse.csv", alle, ["lauf", "schwere", "regel", "zeit", "titel", "dauer_min", "gemeldet",
                                                          "text", "befehl"])
    (ordner / "verstoesse.json").write_text(json.dumps(alle, ensure_ascii=False, indent=1), encoding="utf-8")
    (ordner / "laeufe.json").write_text(json.dumps({**kopf, "zeilen": zeilen}, ensure_ascii=False, indent=1), encoding="utf-8")
    text = stoerungs_bericht(zeilen, alle, kopf)
    if len(ergebnisse) < kopf["laeufe"]:
        text = f"**Zwischenstand: {len(ergebnisse)} von {kopf['laeufe']} Läufen.**\n\n{text}"
    if a.gegen:
        text += "\n" + gegen_bericht(Path(a.gegen), alle, zeilen)
    if kaputt:
        (ordner / "abstuerze.txt").write_text("\n\n".join(f"{e['name']}: {e['fehler']}\n{e['spur']}" for e in kaputt), encoding="utf-8")
        text += (f"\n**Abgestürzt: {len(kaputt)} von {len(ergebnisse)} Läufen**, sie fehlen oben. Das ist ein Fehler im Replay, "
                 f"nicht im Bot: {', '.join(e['name'] for e in kaputt[:5])}. Einzelheiten: `abstuerze.txt`.\n")
    (ordner / "bericht.md").write_text(text, encoding="utf-8")
    return text, alle


def stoerungs_bericht(zeilen: list[dict], alle: list[dict], kopf: dict) -> str:
    """Tabelle: je Störungsart, wie viele Läufe einen Verstoß hatten und welchen."""
    alle_arten, regeln = (stoerungen_etf.ARTEN, REGELN_ETF) if kopf.get("etf") else (stoerungen.ARTEN, REGELN)
    z = [f"# Störungsläufe ({len(zeilen)})", "", f"Bot-Code: {kopf['code']}. Annahmen: {kopf['annahmen']}. "
         f"Gerechnet mit {kopf.get('rechner') or 'unbekannt'}.", "",
         "Gezählt werden Läufe mit mindestens einem Verstoß. „gemeldet“: Der Bot hat selbst "
         + ("etwas gemeldet, das zu diesem Verstoß passt." if kopf.get("etf") else "um Hilfe gerufen oder gesagt, dass er Trading 212 nicht erreicht."), "",
         "| Störungsart | Läufe | mit Käufen | ohne schweren Verstoß | schwere Verstöße (Läufe) |", "|---|---|---|---|---|"]
    je_lauf = defaultdict(set)
    for v in alle:
        je_lauf[v["lauf"]].add((v["schwere"], v["regel"]))
    for art in [x for x in alle_arten if any(r["art"] == x for r in zeilen)]:
        ls = [r for r in zeilen if r["art"] == art]
        schwer = Counter(regel for r in ls for s, regel in je_lauf[r["lauf"]] if s == "hoch")
        z.append(f"| {art} | {len(ls)} | {sum(r['trades'] > 0 for r in ls)} | "
                 f"{sum(not any(s == 'hoch' for s, _ in je_lauf[r['lauf']]) for r in ls)} | "
                 f"{', '.join(f'{k} {n}' for k, n in schwer.most_common()) or 'keine'} |")
    z += ["", "| Schwere | Regel | Läufe | Anzahl | gemeldet | Beispiel |", "|---|---|---|---|---|---|"]
    ordnung = {"hoch": 0, "mittel": 1, "niedrig": 2}
    for regel, (schwere, _) in sorted(regeln.items(), key=lambda x: ordnung[x[1][0]]):
        vs = [v for v in alle if v["regel"] == regel]
        if vs:
            z.append(f"| {schwere} | {regel} | {len({v['lauf'] for v in vs})} | {len(vs)} | {sum(v['gemeldet'] for v in vs)} | "
                     f"{vs[0]['lauf']} |")
    if kopf.get("etf"):
        ohne = [r["lauf"] for r in zeilen if not r["stoerungen"]]
        z += ["", f"Geprüft sind {len(regeln)} Regeln. In {len(zeilen) - len(ohne)} von {len(zeilen)} Läufen ist die Störung eingetreten"
              + (f", in diesen nicht: {', '.join(ohne)}." if ohne else ".")]
    return "\n".join(z) + "\n"


def gegen_bericht(ordner: Path, alle: list[dict], zeilen: list[dict]) -> str:
    """Vergleich mit einem früheren Störungslauf (z. B. main gegen Pull Request)."""
    kopf = json.loads((ordner / "laeufe.json").read_text(encoding="utf-8"))
    alt = json.loads((ordner / "verstoesse.json").read_text(encoding="utf-8"))
    gemeinsam = {r["lauf"] for r in kopf["zeilen"]} & {r["lauf"] for r in zeilen}
    z = [f"## Gegenüberstellung ({len(gemeinsam)} gleiche Läufe)", "",
         f"Vorher: {kopf.get('code') or ordner.name}. Annahmen dort: {kopf.get('annahmen', 'unbekannt')}. "
         "Gezählt sind Läufe mit dem Verstoß, in Klammern: davon vom Bot gemeldet.", "",
         "| Schwere | Regel | vorher | jetzt |", "|---|---|---|---|"]

    def zaehle(vs, regel):
        ls = {v["lauf"] for v in vs if v["regel"] == regel and v["lauf"] in gemeinsam}
        gem = {v["lauf"] for v in vs if v["regel"] == regel and v["lauf"] in gemeinsam and v["gemeldet"]}
        return ls, f"{len(ls)}" + (f" ({len(gem)})" if gem else "")
    for regel, (schwere, _) in sorted((REGELN_ETF if kopf.get("etf") else REGELN).items(), key=lambda x: {"hoch": 0, "mittel": 1, "niedrig": 2}[x[1][0]]):
        (a, ta), (b, tb) = zaehle(alt, regel), zaehle(alle, regel)
        if a or b:
            z.append(f"| {schwere} | {regel} | {ta} | {tb} |")
    sa = {v["lauf"] for v in alt if v["schwere"] == "hoch"} & gemeinsam
    sb = {v["lauf"] for v in alle if v["schwere"] == "hoch"} & gemeinsam
    z += ["", f"Läufe mit mindestens einem schweren Verstoß: vorher {len(sa)}, jetzt {len(sb)}. "
              f"Behoben {len(sa - sb)}, neu {len(sb - sa)}."]
    return "\n".join(z) + "\n"


# ---------------------------------------------------------------------------
def befehl_zukunft(a) -> int:
    """Darf der Bot etwas aus der Zukunft wissen? Zwei Proben, beide müssen bis zum Stichtag dieselben Orders geben:
    1. Kurse nach dem Stichtag fehlen. 2. Ab Stichtag mittags laufen alle Kurse völlig anders weiter."""
    from sim.replay.zukunft import pruefe
    ordner = neuer_ordner(a.name or "zukunft")
    tag = dt.date.fromisoformat(a.stichtag)
    a.von, a.bis = a.von or (tag - dt.timedelta(days=90)).isoformat(), (tag + dt.timedelta(days=30)).isoformat()
    ok, text = pruefe(grundplan(a, ordner), a.stichtag, a.prozesse)
    text += f"\nBot-Code: {code_stand(a.app)}. Gerechnet mit {rechner_stand()}.\n"
    (ordner / "bericht.md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


def befehl_eichung(a) -> int:
    from sim.replay.eichung import pruefe
    if a.etf:
        raise SystemExit("eichung prüft die US-Titel. Die Gegenprobe für den ETF steht im Bericht von: python -m sim.replay vergleich --etf")
    ordner = neuer_ordner(a.name or "eichung")
    text = pruefe(a.von, a.bis, a.db, a.app) + f"\nBot-Code: {code_stand(a.app)}. Gerechnet mit {rechner_stand()}.\n"
    (ordner / "bericht.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def befehl_vergleich(a) -> int:
    from sim.replay import vergleich, vergleich_etf
    ordner = neuer_ordner(a.name or "vergleich")
    if a.replay:
        erg = json.loads((Path(a.replay) / "ergebnis.json").read_text(encoding="utf-8"))
        a.von, a.bis = erg["von"], erg["bis"]
    else:
        print("Rechne zuerst den Replay (Kill-Switch aus, wie in der Rechnung) ...", flush=True)
        a.kill = "aus"
        erg = rechne_lauf(a, ordner / "replay")[0]
        bericht.schreibe(ordner / "replay", erg, f"Replay {a.von} bis {a.bis} ohne Kill-Switch")
    text = (vergleich_etf if erg.get("etf") else vergleich).vergleiche(erg, ordner, a.db, a.app)
    print("\n" + text)
    return 0


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(prog="python -m sim.replay", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="befehl", required=True)
    p = sub.add_parser("lauf", help="der echte Bot über einen Zeitraum")
    _gemeinsam(p), _zeitraum(p), _lauf_optionen(p)
    p.add_argument("--zweimal", action="store_true", help="zweimal rechnen und prüfen, ob beide Läufe gleich sind")
    p.add_argument("--startwerte", type=int, default=1, help="so viele Läufe mit verschiedenen erzeugten Tagesverläufen, dazu die Streuung")
    p.set_defaults(fn=befehl_lauf)
    p = sub.add_parser("stoerung", help="viele kurze Läufe mit Störungen")
    _gemeinsam(p), _zeitraum(p)
    p.set_defaults(bis=BIS_STOERUNG, startwert=1)
    p.add_argument("--laeufe", type=int, default=200)
    p.add_argument("--art", help="nur diese Störungen, mit Komma getrennt: " + ", ".join(stoerungen.ARTEN)
                                 + ". Im ETF-Modus: " + ", ".join(stoerungen_etf.ARTEN))
    p.add_argument("--zeige", action="store_true", help="zu jedem Verstoß den Ablauf ausgeben")
    p.add_argument("--gegen", help="Ausgabe-Ordner eines früheren Störungslaufs zum Vergleich")
    p.set_defaults(fn=befehl_stoerung)
    p = sub.add_parser("vergleich", help="Replay gegen den Tages-Backtest, Unterschiede je Trade. Im ETF-Modus gegen sim/zielgewichte.py, je Jahr")
    _gemeinsam(p), _zeitraum(p), _lauf_optionen(p)
    p.add_argument("--replay", help="fertigen Lauf benutzen (Ausgabe-Ordner von 'lauf --kill aus')")
    p.set_defaults(fn=befehl_vergleich)
    p = sub.add_parser("zukunft", help="Zukunftsblick-Test")
    _gemeinsam(p)
    p.add_argument("--stichtag", required=True)
    p.add_argument("--von", help="Beginn, Standard: 90 Tage vor dem Stichtag")
    p.set_defaults(fn=befehl_zukunft)
    p = sub.add_parser("eichung", help="Taugen die erzeugten Tagesverläufe? Vergleich mit echten 5m- und 1h-Kerzen")
    _gemeinsam(p), _zeitraum(p)
    p.set_defaults(fn=befehl_eichung, von="2024-12-02", bis="2026-12-23")
    a = ap.parse_args(argv)
    a.etf = ist_etf(a)
    a.spanne, a.rutscher = (standard if x is None else x for x, standard in zip((a.spanne, a.rutscher), KOSTEN[a.etf]))
    niedrige_prioritaet()
    for stelle in echte_uhr(Path(a.app or EIGENER_ORDNER)):
        print(f"ACHTUNG: Diese Stelle im Bot-Code liest die echte statt der künstlichen Uhr: {stelle}", flush=True)
    try:
        return a.fn(a)
    except FileNotFoundError as exc:                       # meist fehlt auf diesem Rechner das Kerzen-Archiv
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    raise SystemExit(main())
