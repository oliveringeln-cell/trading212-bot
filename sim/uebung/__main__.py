"""Stellt dem Übungslauf ein Zeugnis aus. Liest nur, ändert am Bot und am Konto nichts.

  python -m sim.uebung zeugnis --ordner ORDNER_DES_BOTS [--schluessel DATEI.env] [--ziel AUSGABEORDNER] [--ab JJJJ-MM-TT] [--einsatz 50,10]

Mit --schluessel vergleicht es das Journal mit dem Übungskonto (nur lesend, nur demo.trading212.com, höchstens ein Abruf alle 6 Sekunden).
Ohne geht es auch, dann bleibt der Punkt „Buchhaltung“ offen. Am besten nach 18 Uhr aufrufen, dann zählt der Tag schon mit.
--ab ist der erste Tag, der zählt (sonst der Tag der ersten Meldung). --einsatz nennt alle Werte, auf die der Einsatz im Lauf gestellt war.
Heraus kommen zeugnis.md, tage.csv und orders.csv, ohne Geldbeträge, Kurse, Stückzahlen und Order-Nummern: Sie dürfen ins öffentliche Repo.
Was gemessen wird und warum: gemeinsam/wissen/uebungslauf.md"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean, median

import pandas as pd

from sim.etf_papier import tage_aus_5m, xetra_offen
from sim.uebung import quellen
from sim.uebung.pruefen import TAKTIK, orders_pruefen, tage_pruefen

# Die Messlatte. Ein Vorschlag vom 2026-12-30, entscheiden wird Dilara
TAGE, TAGE_SERVER, TAGE_TAKTIK, ORDERS, JE_SEITE = 20, 10, 10, 8, 3
KOSTEN_BP = 10          # Basispunkte je Rundreise (Kauf und Verkauf zusammen), 10 = 0,1 %
UNGEPLANT = 2           # an so vielen Tagen darf er ohne Absicht sein Ziel verfehlen oder stillstehen, auch wenn er es meldet
SPAET = time(13)        # Kommt die Order erst danach, zählt der Tag als Ausfall. Bis 12 Uhr darf er warten: Dann fehlt einer der letzten Schlusskurse
STOERUNGEN = {"neustart": "Neustart", "netz": "Netz weg", "mensch": "Handel eines Menschen in der App", "kill": "Kill-Switch"}


def gemeldet(was: str, tag: date, meldungen: list[dict]) -> bool:
    """Hat der Bot an diesem Tag wirklich etwas zu der Störung gesagt? Die Tagesmeldung am Abend zählt nicht, sie käme Stunden zu spät. Nach einem
    Neustart muss er nichts melden."""
    titel = [m["titel"] for m in meldungen if m["stoerung"] and m["zeit"].date() == tag and not m["titel"].startswith("Tagesmeldung")]
    if was.startswith("kill"):
        return any(t.startswith("KILL-SWITCH") for t in titel)
    if was.startswith("mensch"):
        # Dass Trading 212 oder eine Kursquelle kurz weg war, hat mit dem Menschen nichts zu tun
        return any(t not in ("API-Fehler", "Fehler") and "Kursquelle" not in t for t in titel)
    return bool(titel) or not was.startswith("netz")


def messlatte(daten: dict, tage: list[dict], orders: list[dict], falsch_gebucht: list[str], ab: date) -> list[tuple]:
    """Die Punkte des Zeugnisses: (Name, Ergebnis, Zahl, Verstöße)"""
    punkte, n, broker = [], len(tage), daten["broker"]
    zettel = [z for z in daten["zettel"] if tage and ab <= z[0] <= tage[-1]["tag"] and not z[1].startswith(("server", "einsatz", "taktik"))]
    umzug = min((d for d, was, _ in daten["zettel"] if was.startswith("server")), default=date.max)

    def punkt(name: str, zahl: str, verstoesse=(), offen=False):
        punkte.append((name, "verletzt" if verstoesse else "noch offen" if offen else "erfüllt", zahl, verstoesse))

    def tage_mit(feld: str, wert: str) -> list[str]:
        return [str(t["tag"]) for t in tage if t[feld] == wert]

    def werte(feld: str, seite: str = "") -> list[float]:
        return [o[feld] for o in orders if o[feld] is not None and o["seite"].startswith(seite)]

    def rundreise(feld: str) -> float | None:           # Kauf und Verkauf zusammen. None, solange es zu wenige Orders sind
        kaeufe, verkaeufe = werte(feld, "Kauf"), werte(feld, "Verkauf")
        return mean(kaeufe) + mean(verkaeufe) if min(len(kaeufe), len(verkaeufe)) >= JE_SEITE else None

    def sekunden(feld: str) -> str:
        return f"Median {median(w):.0f} s, höchstens {max(w):.0f} s" if (w := werte(feld)) else "nicht gemessen"

    server, seiten = sum(t["tag"] >= umzug for t in tage), Counter(o["seite"] for o in orders)
    echt = sum(t["taktik"] == TAKTIK for t in tage)
    punkt("Dauer", f"{n} Handelstage (mindestens {TAGE}), davon {server} auf dem Server (mindestens {TAGE_SERVER}) und {echt} mit der echten Taktik "
          f"(mindestens {TAGE_TAKTIK})", offen=n < TAGE or server < TAGE_SERVER or echt < TAGE_TAKTIK)
    punkt("Genug Orders", f"{len(orders)} ausgeführt (mindestens {ORDERS}): {seiten['Kauf']} Käufe und {seiten['Verkauf']} Verkäufe (je mindestens "
          f"{JE_SEITE})", offen=len(orders) < ORDERS or min(seiten["Kauf"], seiten["Verkauf"]) < JE_SEITE)
    punkt("Buchhaltung", f"{len(orders)} Orders und das Depot verglichen, {len(falsch_gebucht)} Ausnahmen" if broker else
          "nicht mit Trading 212 verglichen, --schluessel fehlte", falsch_gebucht, offen=not broker)

    still = tage_mit("ergebnis", "still") + [f"{d} (Kill-Switch ließ etwas liegen)" for d in tage_mit("ergebnis", "Kill-Rest")]
    still += [f"{d} (kaufte nach dem Kill-Switch oder dem Verkauf eines Menschen am selben Tag wieder)" for d in tage_mit("ergebnis", "Rückkauf")]
    verfehlt, stumm = tage_mit("ergebnis", "gemeldet"), tage_mit("tagesmeldung", "fehlt")
    ohne_ziel = [str(t["tag"]) for t in tage if t["tagesmeldung"] == "ja" and not t["ziel_stimmt"]]
    spaet = {str(t["tag"]) for t in tage} & {str(o["zeit"].date()) for o in orders if o["anlass"] == "Ziel" and o["zeit"].time() >= SPAET}
    ungeplant = sorted({*verfehlt, *tage_mit("tagesmeldung", "Warnung"), *ohne_ziel, *spaet} - {str(d) for d, *_ in zettel})
    genannt = [f"{d} (Order erst nach 13 Uhr)" if d in spaet else d for d in ungeplant]
    zu_oft = [f"{len(ungeplant)} Ausfälle ohne Absicht: {', '.join(genannt)}"] if len(ungeplant) > UNGEPLANT else []
    punkt("Ziel erreicht oder gemeldet", f"an {n - len(still) - len(verfehlt)} von {n} Tagen erreicht, an {len(verfehlt)} verfehlt und gemeldet, "
          f"{len(still)} stille Tage. Ausfälle ohne Absicht: {len(ungeplant)} (höchstens {UNGEPLANT})", still + zu_oft, offen=not n)
    falscher_anteil = [f"{d} (der Anteil in der Tagesmeldung passt nicht zu Stückzahl, Kurs und Kontowert)" for d in tage_mit("anteil_stimmt", "nein")]
    punkt("Lebenszeichen", f"Tagesmeldung an {n - len(stumm)} von {n} Tagen, davon {len(tage_mit('tagesmeldung', 'Warnung'))} mit Warnung. Den Anteil "
          f"darin nachgerechnet: an {len(tage_mit('anteil_stimmt', 'ja')) + len(falscher_anteil)} Tagen, {len(falscher_anteil)} davon falsch",
          stumm + falscher_anteil, offen=not n)
    geprueft = [t for t in tage if t["ziel_stimmt"]]
    falsch = [f"{t['tag']} Bot {t['ziel_bot_pct']:.1f} %, richtig {t['ziel_zweite_rechnung_pct']:.1f} %" for t in geprueft if t["ziel_stimmt"] == "nein"]
    einsatz = Counter(f"{t['einsatz_pct']:.0f} %" for t in geprueft).most_common()
    punkt("Ziel richtig gerechnet", f"an {len(geprueft) - len(falsch)} von {len(geprueft)} Tagen, an {n - len(geprueft)} nannte der Bot keins. Einsatz: "
          + (", ".join(f"{e} an {k} Tagen" for e, k in einsatz) or "–"), falsch, offen=not geprueft)
    verglichen = [t for t in tage if t["nasdaq_kurse"] != "nur Yahoo"]
    anders = [f"{t['tag']} ({t['nasdaq_kurse'].partition(': ')[2]})" for t in verglichen if t["nasdaq_kurse"] != "gleich"]
    punkte.append(("Nasdaq-Kurse", "nur berichtet", "nur von Yahoo, die US-Notenbank war nicht zu erreichen" if tage and not verglichen else
                   f"Yahoo und US-Notenbank ergeben an {len(verglichen) - len(anders)} von {len(verglichen)} Tagen dasselbe Ziel"
                   + (f", verschieden: {', '.join(anders[:25])}" if anders else ""), ()))

    kosten, zur_eroeffnung = rundreise("kosten_bp"), rundreise("zur_eroeffnung_bp")
    teuer = (kosten or 0) > KOSTEN_BP          # Sind es erst wenige Orders, reicht dafür eine einzige schlecht geschätzte. Dann ist es noch offen
    punkt("Kosten", "zu wenige Orders gemessen" if kosten is None else f"{kosten:.1f} Basispunkte je Rundreise gegenüber dem Kurs im Moment der Order "
          f"(höchstens {KOSTEN_BP}), schlechteste Order {max(werte('kosten_bp')):.1f}. Gegenüber dem Eröffnungskurs: "
          + ("–" if zur_eroeffnung is None else f"{zur_eroeffnung:.1f}"), ["zu teuer"] if teuer and len(orders) >= ORDERS else (),
          offen=kosten is None or teuer)
    uhr = [o["zeit"].time() for o in orders if o["anlass"] == "Ziel"]
    punkte.append(("Tempo", "nur berichtet", f"Order bis Ausführung: {sekunden('sekunden_bis_ausgefuehrt')}. Ausführung bis Meldung des Bots: "
                   + sekunden("sekunden_bis_gemeldet")
                   + (f". Späteste Order um {max(uhr):%H:%M} Uhr, nach 10 Uhr kamen {sum(u >= time(10) for u in uhr)} von {len(uhr)}" if uhr else ""), ()))
    fehlt = [name for wort, name in STOERUNGEN.items() if not any(was.startswith(wort) for _, was, _ in zettel)]
    schlecht = []                                      # nur der Name der Störung, nie der Text des Menschen: Darin kann ein Betrag stehen
    for d, was, ok in zettel:
        name = next((name for wort, name in STOERUNGEN.items() if was.startswith(wort)), "Störung")
        if not ok:
            schlecht.append(f"{d} {name} nicht richtig gemeldet")
        elif not gemeldet(was, d, daten["meldungen"]):
            schlecht.append(f"{d} {name}: Auf dem Zettel steht „ja“, aber an diesem Tag kam vom Bot keine Meldung dazu")
    # War beim Kill-Switch das Depot leer, oder stand ohne Netz gar kein Handel an, hat die Probe wenig bewiesen. Das steht dann dabei
    gehandelt = {(o["zeit"].date(), o["anlass"]) for o in orders}
    leer = sorted({STOERUNGEN[wort] for wort, anlass in (("kill", "Kill-Switch"), ("netz", "Ziel")) for d, was, _ in zettel
                   if was.startswith(wort) and (d, anlass) not in gehandelt})
    punkt("Störungen mit Absicht", f"{len(STOERUNGEN) - len(fehlt)} von {len(STOERUNGEN)} geprobt" + (f", es fehlt: {', '.join(fehlt)}" if fehlt else "")
          + (f". Ohne eine Order an dem Tag, also wenig bewiesen: {', '.join(leer)}" if leer else ""), schlecht, offen=bool(fehlt))

    # Zwei Punkte sind ergänzt: Eine zweite Order am Tag kann sauber gebucht sein und ist trotzdem ein Fehler. Und am Ende darf nichts hängen
    oft = [str(t["tag"]) for t in tage if t["orders"] > 1]
    punkt("Höchstens eine Order am Tag", f"an {len(oft)} von {n} Tagen mehr (Kill-Switch zählt nicht mit)", oft, offen=not n)
    modus, offene = daten["modus"], broker["offen"] if broker else []
    haengt = {"Kaufsperre": daten["sperre"] and not daten["freigabe_fehlt"], "Not-Aus": daten["guard"].get("halted"),
              "ungeklärte Order": modus.get("absicht") or modus.get("notverkauf"), "offene Order": any(o.get("initiatedFrom") == "API" for o in offene)}
    haengt = [was for was, ja in haengt.items() if ja]
    punkt("Nichts hängt", f"{len(haengt)} von 4 (Kaufsperre, Not-Aus, ungeklärte Order, offene Order)" + (
        ". Die Kaufsperre nach dem Verkauf eines Menschen wartet noch auf die Freigabe" if daten["freigabe_fehlt"] else ""), haengt,
          offen=daten["freigabe_fehlt"])
    if broker:
        punkte.append(("Trading 212", "nur berichtet", f"Historie mit der neuesten Order zuerst: {'ja' if broker['neueste_zuerst'] else 'NEIN'} "
                       f"({broker['gesehen']} Orders gesehen). Offene Orders mit Angabe der Herkunft: "
                       f"{sum(bool(o.get('initiatedFrom')) for o in offene)} von {len(offene)}", ()))
    return punkte


def main(argv: list[str] | None = None, jetzt: datetime | None = None, kurse=quellen.yahoo) -> str:
    p = argparse.ArgumentParser(prog="python -m sim.uebung", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("befehl", choices=["zeugnis"])
    p.add_argument("--ordner", type=Path, required=True)
    p.add_argument("--schluessel", type=Path)
    p.add_argument("--ziel", type=Path)
    p.add_argument("--ab", type=date.fromisoformat)
    p.add_argument("--einsatz", default="50,10")
    a, jetzt = p.parse_args(argv), jetzt or datetime.now(quellen.BERLIN)

    try:
        daten = quellen.bot_ordner(a.ordner)
    except (sqlite3.Error, ValueError) as e:
        raise SystemExit(f"ABBRUCH: Eine Datei des Bots ist nicht lesbar ({e}). Schreibt er gerade? Bitte gleich noch einmal.")
    daten["broker"] = quellen.uebungskonto(a.schluessel) if a.schluessel else None
    meldungen, orders = daten["meldungen"], daten["broker"]["orders"] if a.schluessel else []
    gehandelt = [*orders, *(m for m in meldungen if m["titel"].startswith(("Kauf", "Verkauf")))]
    if any(timedelta() <= jetzt - x["zeit"] < timedelta(minutes=10) for x in gehandelt):
        raise SystemExit("ABBRUCH: Gerade wurde gehandelt, Journal und Depot passen vielleicht noch nicht zusammen. Bitte in 10 Minuten noch einmal.")
    ab = a.ab or min((m["zeit"].date() for m in meldungen), default=jetzt.date())
    daten.update(kurse(ab))
    kerzen = pd.concat([daten["tage"], tage_aus_5m(daten["minuten"])])    # Yahoo lässt manche Tageskerzen aus, die 5-Minuten-Kerzen sind da
    daten["tage"] = kerzen[~kerzen.index.duplicated()].sort_index()

    orders, falsch_gebucht = orders_pruefen(daten, ab)
    anfang = min([ab, *(quellen.zeit(t["entry_time"]).date() for t in daten["journal"])])
    bis = jetzt.date() - timedelta(days=jetzt.hour < 18)                  # heute zählt erst, wenn die Tagesmeldung (17:45 Uhr) fällig war
    alle = [d.date() for d in pd.date_range(anfang, bis) if xetra_offen(d.date())]
    tage = [t for t in tage_pruefen(alle, daten, orders, [float(e) for e in a.einsatz.split(",")], not falsch_gebucht) if t["tag"] >= ab]
    punkte = messlatte(daten, tage, orders, falsch_gebucht, ab)
    zahl, stoerungen = Counter(p[1] for p in punkte), Counter(m["titel"] for m in meldungen if m["stoerung"] and m["zeit"].date() >= ab)
    text = "\n".join([
        "# Zeugnis für den Übungslauf", "", f"**Urteil: {'NICHT SAUBER' if zahl['verletzt'] else 'NOCH OFFEN' if zahl['noch offen'] else 'SAUBER'}** "
        f"({zahl['erfüllt']} Punkte erfüllt, {zahl['verletzt']} verletzt, {zahl['noch offen']} noch offen)", "",
        f"Gezählt ab {ab}, erstellt {jetzt:%Y-%m-%d %H:%M} Uhr. Nur Spielgeld im Übungskonto.",
        "Die Messlatte ist ein Vorschlag, entscheiden wird Dilara: `gemeinsam/wissen/uebungslauf.md`.", "",
        "| Punkt | Ergebnis | Zahl |", "|---|---|---|", *(f"| {name} | {ergebnis} | {z} |" for name, ergebnis, z, _ in punkte), "",
        *(f"- **{name}** verletzt: {'; '.join(v[:15])}{f' und {len(v) - 15} weitere' if len(v) > 15 else ''}" for name, _, _, v in punkte if v),
        "- Störmeldungen des Bots: " + (", ".join(f"{k}x {t}" for t, k in stoerungen.most_common()) or "keine"), "",
        "Einzelne Tage: `tage.csv`. Einzelne Orders: `orders.csv` (Basispunkte: plus = schlechter für uns).",
        "Das Zeugnis sagt, ob der Bot richtig arbeitet. Ob die Taktik Geld verdient, sagt es nicht.", ""])
    text = re.sub(r"(?<=\d)\.(?=\d)", ",", text)                           # Komma statt Punkt. In den Tabellen (csv) bleibt der Punkt

    ziel = a.ziel or Path("data") / "uebungszeugnis" / str(jetzt.date())
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / "zeugnis.md").write_text(text, encoding="utf-8")
    pd.DataFrame(tage).round(1).to_csv(ziel / "tage.csv", index=False)
    spalten = ["zeit", "seite", "anlass", "kosten_bp", "zur_eroeffnung_bp", "sekunden_bis_ausgefuehrt", "sekunden_bis_gemeldet", "buchung"]
    pd.DataFrame(orders, columns=spalten).round(1).to_csv(ziel / "orders.csv", index=False, date_format="%Y-%m-%d %H:%M:%S")
    print(text, f"Gespeichert in {ziel.resolve()}", sep="\n")
    return text


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
