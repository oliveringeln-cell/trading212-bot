"""Prüft die Orders und die Tage des Übungslaufs. Kein Netz und kein Bot-Code: Die Daten kommen aus quellen.py, die zweite Rechnung des
Ziels aus sim/gegen/kandidat_a.py (nur nach dem Regeltext geschrieben)."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, time, timedelta

import pandas as pd

from sim.etf_papier import BERLIN
from sim.gegen.kandidat_a import signal, soll_fuer_handelstage
from sim.uebung.quellen import zeit
from sim.zielgewichte import NASDAQ_ETF

TICKER = "SXRVd_EQ"     # so heißt der ETF bei Trading 212
TAKTIK, HALTEN = "h1_bremse", "halten_nasdaq"       # die echte, und die nur für den Übungslauf: für Wochen, in denen die echte 0 % will
NACH_ORDER = 1.0        # Prozentpunkte. So nah muss er nach einer eigenen Order am Ziel sein. Ein Zehntel des Einsatzes gilt nur für Tage ohne Order
GENAU = 2e-5            # Stück. Kleinere Unterschiede kommen vom Runden
SPIEL = 0.3             # Prozentpunkte. Die Anteile in der Tagesmeldung sind gerundet, und Yahoo trifft den Kurs nicht ganz genau
NACHGERECHNET = 1.0     # Prozentpunkte. So weit darf der Anteil in der Tagesmeldung höchstens neben dem nachgerechneten liegen
VON_HAND = "Abgleich: von Hand verkauft"        # dieser Grund steht im Journal, wenn ein Mensch Stücke des Bots verkauft hat
IM_BERICHT = re.compile(re.escape(NASDAQ_ETF) + r": Ziel (?:([\d.]+) %|\?), jetzt (?:([\d.]+) %|\?)")


# ---------------------------------------------------------------- Orders
def gleich(a: float, b: float) -> bool:
    return abs(a / b - 1) <= 1e-4       # Kurse: höchstens 1 Basispunkt auseinander


def orders_pruefen(daten: dict, ab: date) -> tuple[list[dict], list[str]]:
    """Alle ausgeführten Orders des Bots seit ab, gemessen, und alles, was in der Buchhaltung nicht stimmt."""
    # Jede Zeile im Journal ist ein Kauf und, sobald sie geschlossen ist, auch ein Verkauf. Eine Order kann auf mehrere Zeilen verteilt
    # sein. Grund „Abgleich“ heißt: Nicht der Bot hat verkauft, sondern ein Mensch. Das zählt hier nicht.
    buch = [dict(seite=seite, nr=str(t[f"t212_{e}_order_id"] or ""), zeit=zeit(t[f"{e}_time"]), kurs=t[f"{e}_price"], menge=t["quantity"],
                 grund=str(t[f"{e}_reason"])) for t in daten["journal"] for seite, e in (("Kauf", "entry"), ("Verkauf", "exit"))
            if t[f"{e}_time"] and not str(t[f"{e}_reason"]).startswith("Abgleich")]
    broker, fehler = daten["broker"], []
    if not broker:                      # ohne Schlüssel gilt, was im Journal steht
        for b in buch:
            b["nr"] = b["nr"] or f"{b['zeit']:%Y-%m-%d %H:%M}"
        orders = [*{(b["seite"], b["nr"]): {**b, "fertig": None, "buchung": "nicht verglichen"} for b in buch}.values()]
    else:
        orders, bekannt = [o for o in broker["orders"] if o["bot"]], {b["nr"] for b in buch}
        for b in (b for b in buch if not b["nr"]):       # Die Antwort ging verloren, also fehlt die Nummer. Dann müssen Kurs und Zeit passen
            frist = timedelta(minutes=10) if b["seite"] == "Kauf" else timedelta(days=5)          # ein Verkauf wird evtl. erst Tage später gebucht
            b["nr"] = next((o["nr"] for o in orders if o["nr"] not in bekannt and o["seite"] == b["seite"] and gleich(o["kurs"], b["kurs"])
                            and timedelta(minutes=-10) < b["zeit"] - o["zeit"] < frist), "")
        for o in orders:
            meine = [b for b in buch if b["nr"] == o["nr"]]
            zu_viel = sum(b["menge"] for b in meine) - o["menge"]
            o["buchung"] = ("fehlt im Journal" if not meine else "zu viel gebucht (doppelt?)" if zu_viel > GENAU else "zu wenig gebucht" if zu_viel < -GENAU
                            else "stimmt" if all(gleich(b["kurs"], o["kurs"]) for b in meine) else "falscher Kurs im Journal")
            if o["buchung"] != "stimmt" and o["zeit"].date() >= ab:
                fehler.append(f"{o['zeit']:%Y-%m-%d} {o['seite']} {o['buchung']}")
        fehler += [f"{b['zeit']:%Y-%m-%d} {b['seite']} steht im Journal, aber nicht bei Trading 212" for b in buch
                   if b["nr"] not in {o["nr"] for o in orders} and b["zeit"].date() >= ab]
        soll = Counter(daten["eigene"])
        for t in daten["journal"]:
            soll[t["ticker"]] += 0 if t["exit_time"] else t["quantity"]
        fehler += [f"Depot bei {tk} ist nicht Journal + eigene" for tk in sorted({*soll, *broker["depot"]})
                   if abs(soll[tk] - broker["depot"].get(tk, 0.0)) > GENAU]
    orders = sorted((o for o in orders if o["zeit"].date() >= ab), key=lambda o: o["zeit"])
    for o in orders:
        messen(o, next((b["grund"] for b in buch if b["nr"] == o["nr"]), ""), daten)
        if o.get("ticker", TICKER) != TICKER or abs(o["kosten_bp"] or 0.0) > 100:
            fehler.append(f"{o['zeit']:%Y-%m-%d} {o['seite']} in einem fremden Titel oder mehr als 1 % neben dem Kurs des ETF")
    return orders, fehler


def kurs_um(minuten: pd.DataFrame, wann: datetime) -> float | None:
    """Kurs in diesem Moment: in der 5-Minuten-Kerze gerade von der Eröffnung zum Schluss gezogen. None, wenn 20 Minuten lang keine kam."""
    davor = minuten.loc[wann - timedelta(minutes=20):wann]
    if davor.empty:
        return None
    k, vergangen = davor.iloc[-1], (wann - davor.index[-1]).total_seconds() / 300
    return float(k["open"] + (k["close"] - k["open"]) * min(vergangen, 1.0))


def messen(o: dict, grund: str, daten: dict) -> None:
    """Kosten in Basispunkten (plus = schlechter für uns) gegenüber dem Kurs im Moment der Order und dem Eröffnungskurs, dazu die Sekunden."""
    ziel, richtung = re.match(r"ETF-Ziel (\d+)%", grund), 1 if o["seite"] == "Kauf" else -1
    o.update(anlass="Kill-Switch" if grund.startswith("Kill") else "Ziel", ziel=float(ziel[1]) if ziel else None)
    eroeffnung = daten["tage"]["open"].get(pd.Timestamp(o["zeit"].date())) if o["anlass"] == "Ziel" else None
    for name, kurs in (("kosten_bp", kurs_um(daten["minuten"], o["zeit"])), ("zur_eroeffnung_bp", eroeffnung)):
        o[name] = richtung * (o["kurs"] / kurs - 1) * 1e4 if kurs else None
    danach = [(m["zeit"] - o["fertig"]).total_seconds() for m in daten["meldungen"] if o["fertig"] and re.fullmatch(rf"{o['seite']} \S+", m["titel"])]
    o["sekunden_bis_ausgefuehrt"] = max(0.0, (o["fertig"] - o["zeit"]).total_seconds()) if o["fertig"] else None
    o["sekunden_bis_gemeldet"] = min((s for s in danach if -2 <= s < 3600), default=None)


# ---------------------------------------------------------------- Tage. Alle Anteile in Prozent des Kapitals
def nach_kurs(anteil: float, faktor: float) -> float:
    """So groß ist der Anteil, nachdem sich der Kurs um diesen Faktor geändert hat, ohne dass gehandelt wurde."""
    return 100 * anteil * faktor / (100 - anteil + anteil * faktor)


def erklaert(m: dict) -> bool:
    """Kann diese Störmeldung erklären, warum er heute nicht gehandelt hat? Nicht, wenn sie nachts kam oder Trading 212 nur kurz weg war. Auch
    nicht, wenn sie nur sagt, dass eine der beiden Kursquellen ausfällt oder sich irrt: Dann handelt er mit der anderen."""
    ende = time(13) if (m["zeit"].month, m["zeit"].day) == (12, 30) else time(16)
    return m["stoerung"] and "Kursquelle" not in m["titel"] and m["zeit"].time() >= (ende if m["titel"] in ("API-Fehler", "Fehler") else time(9, 15))


def laut_notenbank(alle: list[date], daten: dict) -> dict[date, float]:
    """Dieselbe zweite Rechnung (Ziel bei vollem Einsatz, in Prozent) mit den Schlusskursen der US-Notenbank. Es fehlen Tage, für die sie den
    letzten Schluss nicht hat."""
    if daten.get("ndx_notenbank") is None or daten["ndx_notenbank"].empty:
        return {}
    a, b = (soll_fuer_handelstage(signal(k), pd.DatetimeIndex(alle)) for k in (daten["ndx"], daten["ndx_notenbank"]))
    return {d: soll * 100 for d, soll, tag, soll_tag in zip(alle, b["soll"], b["us_tag"], a["us_tag"]) if tag >= soll_tag}      # NaT (gar keiner): auch nicht


def konto_am_abend(lose: list[tuple], schluss: dict[date, float], daten: dict):
    """Eine Funktion: Wie viel war das Konto am Abend dieses Tages wert? Der letzte bekannte Wert, ohne den Gewinn seitdem. Den letzten Wert nennt
    Trading 212, der Bot schreibt ihn in equity_guard.json. Er selbst rechnet sein Kapital anders: freies Geld plus seine Stücke. None = nicht zu
    sagen, zum Beispiel weil ein Mensch dort noch andere Titel hat: Deren Kurse kennt das Zeugnis nicht."""
    zuletzt, konto = schluss[max(schluss)], daten["guard"].get("last_equity")
    if not konto or any(stueck for titel, stueck in daten["eigene"].items() if titel != TICKER):
        return lambda d: None
    konto -= daten["eigene"].get(TICKER, 0.0) * zuletzt              # Stücke eines Menschen gehören nicht zum Kapital des Bots
    return lambda d: konto - sum(q * ((raus or zuletzt) - (rein if von > d else schluss[d])) for von, bis, q, rein, raus in lose if bis > d)


def tage_pruefen(alle: list[date], daten: dict, orders: list[dict], einsaetze: list[float], buch_stimmt=True) -> list[dict]:
    """Je Handelstag: Welches Ziel nannte der Bot, stimmt es, war er danach nah genug dran, und wenn nicht, hat er es gesagt?"""
    modus, minuten, aus, notenbank = daten["modus"], daten["minuten"], [], laut_notenbank(alle, daten)
    zweite_rechnung = soll_fuer_handelstage(signal(daten["ndx"]), pd.DatetimeIndex(alle))["soll"] * 100       # bei vollem Einsatz
    schluss = {**daten["tage"]["close"].groupby(daten["tage"].index.date).last(), **minuten["close"].groupby(minuten.index.date).last()}
    lose = [(zeit(t["entry_time"]).date(), zeit(t["exit_time"]).date() if t["exit_time"] else date.max, t["quantity"], t["entry_price"], t["exit_price"])
            for t in daten["journal"] if t["yf_symbol"] == NASDAQ_ETF]
    konto_am = konto_am_abend(lose, schluss, daten)
    notiert = sorted((ab, float(e[1])) for ab, was, _ in daten["zettel"] if (e := re.match(r"einsatz (\d+)", was)))      # ab diesem Morgen gilt er
    taktiken = sorted((ab, e[1]) for ab, was, _ in daten["zettel"] if (e := re.match(r"taktik (\w+)", was)))             # ebenso
    kurs, einsatz, gestern = 1.0, einsaetze[0], None
    for d, voll in zip(alle, zweite_rechnung):
        taktik = next((t for ab, t in reversed(taktiken) if ab <= d), TAKTIK)
        voll = 100.0 if taktik == HALTEN else voll                   # „Halten“ will immer den vollen Einsatz
        heute, handel = [m for m in daten["meldungen"] if m["zeit"].date() == d], [o for o in orders if o["zeit"].date() == d]
        bericht = next((m for m in heute if m["titel"].startswith("Tagesmeldung")), None)
        zahlen = IM_BERICHT.search(bericht["text"]) if bericht else None
        laut_bericht, jetzt = (float(x) if x else None for x in (zahlen.groups() if zahlen else (None, None)))

        # 1) Ziel des Bots, die genaueste Angabe zuerst. Im Journal steht es nur auf ganze Prozent
        geplant = modus["ziel"][NASDAQ_ETF] * 100 if modus.get("tag") == str(d) else None
        laut_order = next((o["ziel"] for o in reversed(handel) if o["ziel"] is not None), None)
        ziel, genau = next(((z, g) for z, g in ((geplant, 0.15), (laut_bericht, 0.15), (laut_order, 0.6)) if z is not None), (None, 0))
        if any("Ziel noch keins" in m["text"] for m in heute):
            ziel = None                 # Er konnte heute nicht rechnen. Die Tagesmeldung zeigt dann noch das Ziel von gestern
        if geplant is not None:
            einsatz = modus["schwelle"] * 1000                       # die Schwelle ist ein Zehntel des Einsatzes
        elif laut_zettel := [e for ab, e in notiert if ab <= d]:
            einsatz = laut_zettel[-1]
        elif ziel and voll > 0:                                      # geraten: Ist der Bot nach einer Umstellung stehen geblieben, fällt es so nicht auf
            einsatz = min(einsaetze, key=lambda e: abs(ziel - e * voll / 100))
        richtig, gruende = einsatz * voll / 100, [m for m in heute if erklaert(m)]
        anders = einsatz * (voll if taktik == HALTEN else notenbank.get(d, voll)) / 100              # „Halten“ braucht keine Kurse
        nasdaq = "gleich" if d in notenbank else "nur Yahoo"
        if d in notenbank and abs(anders - richtig) > 0.15:           # Die beiden Quellen widersprechen sich. Richtig ist, was zum Bot passt
            wie_notenbank = ziel is not None and abs(ziel - anders) < abs(ziel - richtig)
            nasdaq, richtig = ("verschieden: Bot wie US-Notenbank", anders) if wie_notenbank else ("verschieden: Bot wie Yahoo", richtig)
        nach_plan = [o for o in handel if o["anlass"] == "Ziel"]      # ohne den Notverkauf des Kill-Switch
        if gruende and geplant is None and not nach_plan and ziel is not None and ziel == gestern and abs(ziel - richtig) > genau:
            ziel = None                 # Bot aus oder Trading 212 weg, und er hat es gemeldet: In der Tagesmeldung steht noch das Ziel von gestern
        gestern = laut_bericht if laut_bericht is not None else gestern

        # 2) Anteil am Abend: aus der Tagesmeldung. Geglaubt wird er nur, wenn auch Stückzahl (Journal), Kurs und Kontowert ihn ergeben. Sonst zählt
        #    diese Rechnung, auch wenn die Tagesmeldung fehlt. Ist im Journal etwas falsch gebucht, taugt es dafür nicht
        kurs, konto = schluss.get(d, kurs), konto_am(d) if buch_stimmt and d in schluss else None
        gerechnet = 100 * sum(q for von, bis, q, *_ in lose if von <= d < bis) * kurs / konto if konto and konto > 0 else None
        anteil_stimmt = "" if None in (jetzt, gerechnet) else "ja" if abs(jetzt - gerechnet) <= NACHGERECHNET else "nein"
        if anteil_stimmt != "ja":
            jetzt = next((x for x in (gerechnet, jetzt, laut_order) if x is not None), 0.0)

        # 3) Entschieden hat der Bot am Morgen oder bei seiner letzten Order. Es zählt der Anteil, zurückgerechnet auf den Kurs von da
        damals = kurs_um(minuten, handel[-1]["zeit"] if handel else datetime.combine(d, time(9, 15), BERLIN))
        dabei, verlangt = nach_kurs(jetzt, (damals or kurs) / kurs), richtig if ziel is None else ziel
        daneben, schwelle = abs(verlangt - dabei), einsatz / 10 if verlangt > 0 else 0.0
        if verlangt > 0 and nach_plan:
            schwelle = min(schwelle, NACH_ORDER)
        kill = next((m["zeit"] for m in heute if m["titel"].startswith("KILL-SWITCH") and time(9) <= m["zeit"].time() < time(17)), None)
        rest = kill and any(t["yf_symbol"] == NASDAQ_ETF and zeit(t["entry_time"]) < kill and (not t["exit_time"] or zeit(t["exit_time"]).date() > d)
                            for t in daten["journal"])
        # Nach dem Kill-Switch und nach dem Verkauf eines Menschen darf er an diesem Tag nichts mehr kaufen. Am Anteil am Abend sieht man das nicht
        von_hand = [zeit(t["exit_time"]) for t in daten["journal"] if t["yf_symbol"] == NASDAQ_ETF and str(t["exit_reason"]).startswith(VON_HAND)]
        schluss_ab = min([z for z in (kill, *von_hand) if z and z.date() == d], default=None)
        rueckkauf = schluss_ab and any(o["seite"] == "Kauf" and o["zeit"] > schluss_ab for o in handel)
        stoerungen = sorted({m["titel"] for m in heute if m["stoerung"]})
        aus.append(dict(tag=d, tagesmeldung="fehlt" if not bericht else "Warnung" if "WARNUNG" in bericht["titel"] else "ja", taktik=taktik,
                        einsatz_pct=einsatz, ziel_bot_pct=ziel, ziel_zweite_rechnung_pct=richtig,
                        ziel_stimmt="" if ziel is None else "ja" if abs(ziel - richtig) <= genau else "nein",
                        anteil_stimmt=anteil_stimmt, anteil_pct=dabei, daneben_punkte=daneben, schwelle_punkte=schwelle,
                        orders=sum(not (o["seite"] == "Verkauf" and o["menge"] < o.get("bestellt", 0.0) - GENAU) for o in nach_plan),
                        ergebnis="Kill-Rest" if rest else "Rückkauf" if rueckkauf else "erreicht" if daneben <= schwelle + SPIEL
                        else "gemeldet" if gruende else "still",
                        stoerungen=" / ".join(stoerungen)))
        aus[-1]["nasdaq_kurse"] = nasdaq
    return aus
