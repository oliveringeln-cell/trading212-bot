"""Tests für das Zeugnis des Übungslaufs (sim/uebung/). Kein Netz, kein Konto, alle Daten sind erfunden. Nur 127.0.0.1.
Start:  python tests/test_uebung.py   (aus dem Projektordner, rund 10 Sekunden)

lauf() spielt einen Bot nach, der 22 Handelstage lang alles richtig macht, samt den vier absichtlichen Störungen. Er bekommt „SAUBER“.
Danach wird je Punkt der Messlatte eine Sache kaputt gemacht, und genau dieser Punkt muss anschlagen."""
import contextlib
import copy
import hashlib
import io
import json
import pathlib
import re
import sqlite3
import sys
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from unittest import mock

import httpx
import numpy as np
import pandas as pd

WURZEL = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))
sys.stdout.reconfigure(encoding="utf-8")
from sim.etf_papier import BERLIN, xetra_offen
from sim.generalprobe import broker
from sim.uebung import __main__ as uebung
from sim.uebung import quellen
from sim.uebung.pruefen import konto_am_abend
from sim.zielgewichte import NASDAQ, NASDAQ_ETF, H1Bremse, Halten

assert quellen.PAUSE >= 6, "Der Bot benutzt denselben Schlüssel, das Werkzeug muss sich zurückhalten"
quellen.PAUSE = 0.0
T = "SXRVd_EQ"
TAGE = [d.date() for d in pd.date_range("2027-01-04", "2027-03-01") if xetra_offen(d.date())][:22]
KILL, MENSCH, NETZ = 10, 13, 4                  # an diesen Tagen (gezählt ab 0) passieren die Störungen
EIGENE = 0.51234                                # so viele Stücke gehören dem Menschen
SCHLUESSEL = "T212_ENVIRONMENT=practice\nT212_API_KEY=mein-schluessel\nT212_API_SECRET=mein-geheimnis\n"
SPALTEN = ("id INTEGER PRIMARY KEY, ticker TEXT, yf_symbol TEXT, quantity REAL, entry_time TEXT, entry_price REAL, entry_reason TEXT, exit_time TEXT, "
           "exit_price REAL, exit_reason TEXT, t212_entry_order_id TEXT, t212_exit_order_id TEXT")

# ---------------------------------------------------------------- Kurse: Zwischen zwei Punkten im Abstand von 5 Minuten läuft der ETF gerade
zufall = np.random.default_rng(7)
US = pd.bdate_range(end=str(TAGE[-1]), periods=330)
NDX = pd.Series(15000 * np.exp(np.cumsum(zufall.normal(0.002, 0.016, len(US)))), index=US)          # steigt und schwankt: Die Bremse greift
PUNKTE, p = {}, 1507.35
for tag in TAGE:
    p *= np.exp(zufall.normal(0, 0.006))
    PUNKTE[tag] = p * np.exp(np.concatenate([[0], np.cumsum(zufall.normal(0, 0.0004, 102))]))
    p = PUNKTE[tag][-1]
MINUTEN = pd.concat([pd.DataFrame({"open": k[:-1], "high": np.maximum(k[:-1], k[1:]), "low": np.minimum(k[:-1], k[1:]), "close": k[1:], "volume": 5.0},
                                  index=pd.date_range(datetime.combine(tag, time(9), BERLIN), periods=102, freq="5min")) for tag, k in PUNKTE.items()])
KERZEN = pd.DataFrame({"open": [k[0] for k in PUNKTE.values()], "close": [k[-1] for k in PUNKTE.values()], "high": 9e3, "low": 1.0, "volume": 9.0},
                      index=pd.DatetimeIndex([str(tag) for tag in PUNKTE]))
KERZEN = KERZEN.drop(KERZEN.index[6])           # eine Tageskerze fehlt, wie so oft bei Yahoo


def kurse(ab):
    return dict(ndx=NDX, tage=KERZEN, minuten=MINUTEN)


def kurs(wann: datetime) -> float:
    minute = (wann - datetime.combine(wann.date(), time(9), BERLIN)).total_seconds() / 300
    return float(np.interp(minute, range(103), PUNKTE[wann.date()]))


# ---------------------------------------------------------------- Ein Bot, der alles richtig macht
def lauf(spread=2.0, wechsel=range(1, 9, 2), mensch=MENSCH, still=(), falsch=(), doppelt=(), menge=1.0, kill=1.0, halten=(), zurueck=(), uhr={}) -> dict:
    """wechsel: Tage mit 40 statt 50 % Einsatz. still: Der Bot handelt nicht und sagt nichts. falsch: Er rechnet das Ziel falsch.
    doppelt: Er handelt später am Tag noch einmal hin und her. spread: Basispunkte je Order gegenüber dem Kurs im Moment der Order.
    menge: So viel von der nötigen Stückzahl handelt er. kill: So viel vom Bestand verkauft der Kill-Switch. halten: Tage mit der
    Übungstaktik „Halten“, sie will immer den vollen Einsatz. zurueck: Tage, an denen er nach dem Kill-Switch oder dem Verkauf eines
    Menschen alles gleich wieder kauft. uhr: {Tag: Uhrzeit}, an diesen Tagen handelt er nicht am Morgen, sondern dann."""
    bar, journal, historie, meldungen = 5000.0, [], [], []

    def melde(wann, titel, text=""):
        meldungen.append({"ts": int(wann.timestamp()), "title": f"Trading212-Bot: {titel}", "message": text})

    def besitz():
        return sum(t["quantity"] for t in journal if not t["exit_time"])

    def order(wann, menge, grund, ziel=0.0, api=True):
        """Eine Order, wie Trading 212 sie zeigt und wie der Bot sie bucht: Verkauft werden die ältesten Lose zuerst, zur Not nur ein Teil davon."""
        nonlocal bar
        nr, preis = str(52_000_000_001 + len(historie)), round(kurs(wann) * (1 + np.sign(menge) * spread / 1e4), 2)
        zeiten = [(wann + timedelta(seconds=s)).astimezone(timezone.utc) for s in (0, 2.4, 9)]
        historie.insert(0, {"order": {"id": int(nr), "ticker": T, "status": "FILLED", "quantity": menge, "initiatedFrom": "API" if api else "IOS",
                                      "createdAt": f"{zeiten[0]:%Y-%m-%dT%H:%M:%S}.000Z"},
                            "fill": {"id": int(nr) * 10, "type": "TRADE", "price": preis, "quantity": menge, "filledAt": zeiten[1].isoformat()}})
        bar -= menge * preis
        if menge > 0:
            journal.append(dict(ticker=T, yf_symbol=NASDAQ_ETF, quantity=menge, entry_time=zeiten[0].isoformat(), entry_price=preis, entry_reason=grund,
                                exit_time=None, exit_price=None, exit_reason=None, t212_entry_order_id=nr, t212_exit_order_id=None))
        rest = -menge
        for t in [t for t in journal if not t["exit_time"]]:
            if rest > 1e-9:
                if t["quantity"] > rest + 1e-9:
                    journal.append({**t, "quantity": round(t["quantity"] - rest, 5)})
                    t["quantity"] = rest
                t.update(exit_time=zeiten[2].isoformat(), exit_price=preis, exit_reason=grund, t212_exit_order_id=nr)
                rest = round(rest - t["quantity"], 5)
        if api:
            melde(zeiten[2], f"{'Kauf' if menge > 0 else 'Verkauf'} {T}", f"{abs(menge):g} Stück zu {preis:.2f} | {grund}")

    for i, tag in enumerate(TAGE):
        morgens, abends = (datetime.combine(tag, t, BERLIN) for t in (uhr.get(i, time(9, 15, 20)), time(17, 45)))
        einsatz = 0.4 if i in wechsel else 0.5
        taktik = Halten() if i in halten else H1Bremse()
        ziel = einsatz * taktik.ziel({NASDAQ: NDX[NDX.index < str(tag)]})[0][NASDAQ_ETF] * (0.9 if i in falsch else 1)
        kapital = bar + besitz() * kurs(morgens)
        if abs(ziel - besitz() * kurs(morgens) / kapital) > einsatz / 10 and i not in still:
            order(morgens, round(menge * (ziel * kapital / kurs(morgens) - besitz()), 5), f"ETF-Ziel {ziel:.0%}: Nasdaq 21000: SMA50 drueber")
        if i in doppelt:
            order(morgens + timedelta(hours=1), 0.02345, f"ETF-Ziel {ziel:.0%}: noch einmal")
        warnung = ""
        if i == NETZ:                           # Die Antwort ging verloren: Die Order steht ohne Nummer im Journal
            next(t for t in journal if t["entry_time"][:10] == str(tag))["t212_entry_order_id"] = None
            melde(morgens, f"ETF-Modus: KAUF {T} unklar")
            melde(morgens + timedelta(minutes=2), f"ETF-Modus: KAUF {T} geklärt")
        if i == KILL:
            order(datetime.combine(tag, time(14), BERLIN), -round(kill * besitz(), 5), "Kill-Switch: Notfall-Liquidation")
            melde(datetime.combine(tag, time(14, 1), BERLIN), "KILL-SWITCH ausgelöst")
            warnung = "Der Handels-Thread läuft nicht (Status STOPPED)"
        if i == mensch:                         # Ein Mensch verkauft in der App die Hälfte der Stücke des Bots
            order(datetime.combine(tag, time(11), BERLIN), -round(besitz() / 2, 5), "Abgleich: von Hand verkauft", api=False)
            melde(datetime.combine(tag, time(11, 2), BERLIN), f"ETF-Modus: {T} von Hand verkauft")
        if i in zurueck:
            wann = datetime.combine(tag, time(14, 10), BERLIN)
            order(wann, round(ziel * (bar + besitz() * kurs(wann)) / kurs(wann) - besitz(), 5), f"ETF-Ziel {ziel:.0%}: Nasdaq 21000: SMA50 drueber")
        wert = besitz() * PUNKTE[tag][-1]
        melde(abends, f"Tagesmeldung: WARNUNG, {warnung}" if warnung else "Tagesmeldung, alles normal", "Status RUNNING, letzter Durchlauf vor 0 Min.\n"
              f"ETF ({taktik.key}): {NASDAQ_ETF}: Ziel {round(ziel * 100, 1):g} %, jetzt {round(wert / (bar + wert) * 100, 1):g} %\nErgebnis: noch kein Trade")
    zettel = {0: "server", 1: "Neustart", NETZ: "Netz weg", KILL: "Kill-Switch", MENSCH: "Mensch handelt in der App"}
    return dict(journal=journal, historie=historie, meldungen=meldungen, depot=round(besitz() + EIGENE, 5), offen=[],
                stoerungen=["Datum;was;richtig gemeldet"] + [f"{TAGE[12 if was == 'server' else i]};{was};ja" for i, was in zettel.items()],
                modus={"tag": str(TAGE[-1]), "ziel": {NASDAQ_ETF: ziel}, "schwelle": einsatz / 10, "erledigt": True, "absicht": None, "notverkauf": []},
                guard={"peak": 5123.45, "halted": False, "last_equity": round(bar + (besitz() + EIGENE) * PUNKTE[TAGE[-1]][-1], 2), "ts": 1.0}, sperre=None)


# ---------------------------------------------------------------- Zeugnis ausstellen lassen
def zeugnis(l: dict, schluessel=True, bis=TAGE[-1], *mehr) -> tuple[str, dict, str]:
    """(Urteil, {Punkt: Ergebnis}, alle Ausgaben zusammen). Prüft nebenbei, dass am Ordner des Bots nichts geändert wurde und kein Betrag herauskommt."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
        ordner = pathlib.Path(ordner)
        data, aus = ordner / "bot mit Leerzeichen" / "data", ordner / "aus"
        data.mkdir(parents=True)
        db = sqlite3.connect(data / "journal.db")
        db.execute(f"CREATE TABLE trades ({SPALTEN})")
        for t in l["journal"]:
            db.execute(f"INSERT INTO trades ({','.join(t)}) VALUES ({','.join('?' * len(t))})", list(t.values()))
        db.commit()
        db.close()
        for name, inhalt in (("etf_modus.json", l["modus"]), ("equity_guard.json", l["guard"]), ("eigene_bestaende.json", {T: EIGENE}),
                             ("order_unklar.json", l["sperre"])):
            if inhalt is not None:
                (data / name).write_text(json.dumps(inhalt), encoding="utf-8")
        (data / "notifications.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in l["meldungen"]) + '{"ts": 17', encoding="utf-8")
        (data / "stoerungen.csv").write_text("\n".join(l["stoerungen"]), encoding="utf-8")
        env = ordner / "konto.env"
        env.write_text(SCHLUESSEL, encoding="utf-8")
        antworten = {"/equity/history/orders": {"items": l["historie"], "nextPagePath": None}, "/equity/orders": l["offen"],
                     "/equity/positions": [{"instrument": {"ticker": T}, "quantity": l["depot"]}]}
        echt, quellen.hole = quellen.hole, lambda adresse, auth: antworten[adresse.removeprefix(quellen.UEBUNG).partition("?")[0]]
        vorher = {d.name: hashlib.md5(d.read_bytes()).hexdigest() for d in data.iterdir()}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                text = uebung.main(["zeugnis", "--ordner", str(data.parent), "--ziel", str(aus), "--ab", str(TAGE[0]), "--einsatz", "50,40", *mehr,
                                    *(["--schluessel", str(env)] if schluessel else [])], jetzt=datetime.combine(bis, time(18, 5), BERLIN), kurse=kurse)
        finally:
            quellen.hole = echt
        assert vorher == {d.name: hashlib.md5(d.read_bytes()).hexdigest() for d in data.iterdir()}, "Das Werkzeug darf im Ordner des Bots nichts ändern"
        alles = "\n".join((aus / name).read_text(encoding="utf-8") for name in ("zeugnis.md", "tage.csv", "orders.csv"))
    keine_betraege(alles, l)
    return re.search(r"Urteil: ([A-Z ]+)", text)[1], dict(re.findall(r"^\| (.+?) \| (erfüllt|verletzt|noch offen) \|", text, re.M)), alles


def keine_betraege(text: str, l: dict) -> None:
    geheim = [EIGENE, l["depot"], *l["guard"].values()] + [t[f] for t in l["journal"] for f in ("quantity", "entry_price", "exit_price") if t[f]]
    geheim += [z["order"]["id"] for z in l["historie"]] + [abs(z["fill"]["quantity"] * z["fill"]["price"]) for z in l["historie"]]
    geheim = {form for g in geheim for form in (f"{g:g}", f"{g:.1f}", f"{g:.2f}", str(g)) if len(form) > 4}
    zahlen = {z for t in (text.replace(",", " "), re.sub(r"(?<=\d),(?=\d)", ".", text)) for z in re.findall(r"\d+(?:\.\d+)?", t)}      # Punkt oder Komma
    gefunden = geheim & zahlen
    assert not gefunden and not re.search(r"€|EUR|Stück\b", text), f"Beträge, Kurse, Stückzahlen oder Order-Nummern in der Ausgabe: {gefunden}"


def nur(l: dict, punkt: str, ergebnis: str, was: str, **mehr) -> str:
    """Genau dieser Punkt schlägt an, alle anderen bleiben erfüllt."""
    urteil, punkte, alles = zeugnis(l, **mehr)
    auffaellig = {name: e for name, e in punkte.items() if e != "erfüllt"}
    assert auffaellig == {punkt: ergebnis}, (was, auffaellig, alles)
    assert urteil == {"verletzt": "NICHT SAUBER", "noch offen": "NOCH OFFEN"}[ergebnis], (was, urteil)
    print(f"  {was} -> {punkt}: {ergebnis}")
    return alles


GUT = lauf()


def kaputt(aendern) -> dict:
    l = copy.deepcopy(GUT)
    aendern(l)
    return l


def mit_meldung(l: dict, tag: int, uhr: time, titel: str) -> dict:
    """Der Bot sagt an diesem Tag noch etwas."""
    l["meldungen"].append({"ts": int(datetime.combine(TAGE[tag], uhr, BERLIN).timestamp()), "title": f"Trading212-Bot: {titel}", "message": "x"})
    return l


# ---------------------------------------------------------------- Tests
def test_sauber():
    assert len([z for z in GUT["historie"] if z["order"]["initiatedFrom"] == "API"]) == 12, "Der Beispiel-Lauf soll 12 Orders des Bots haben"
    urteil, punkte, alles = zeugnis(GUT)
    assert urteil == "SAUBER" and len(punkte) == 10 and set(punkte.values()) == {"erfüllt"}, alles
    assert "| Kosten | erfüllt | 4,0 Basispunkte" in alles, alles                     # 2 beim Kauf, 2 beim Verkauf
    assert "Order bis Ausführung: Median 2 s, höchstens 2 s. Ausführung bis Meldung des Bots: Median 7 s" in alles, alles
    assert "Einsatz: 50 % an 18 Tagen, 40 % an 4 Tagen" in alles and "Historie mit der neuesten Order zuerst: ja (13 Orders gesehen)" in alles, alles
    print("OK 1: ein sauberer Lauf mit allen vier Störungen bekommt SAUBER, die Zahlen stimmen")


def test_buchhaltung():
    b, geschlossen = "Buchhaltung", next(i for i, t in enumerate(GUT["journal"]) if t["exit_time"])
    alles = nur(kaputt(lambda l: l["journal"].pop(geschlossen)), b, "verletzt", "Order fehlt im Journal")
    assert "Kauf fehlt im Journal" in alles or "Kauf zu wenig gebucht" in alles, alles
    assert "doppelt?" in nur(kaputt(lambda l: l["journal"].append(dict(l["journal"][geschlossen]))), b, "verletzt", "doppelt gebucht")
    assert "falscher Kurs" in nur(kaputt(lambda l: l["journal"][geschlossen].update(entry_price=1490.01)), b, "verletzt", "falscher Kurs beim Kauf")
    assert "falscher Kurs" in nur(kaputt(lambda l: l["journal"][geschlossen].update(exit_price=1490.01)), b, "verletzt", "falscher Kurs beim Verkauf")
    assert "Depot bei SXRVd_EQ" in nur(kaputt(lambda l: l.update(depot=l["depot"] + 0.01)), b, "verletzt", "Depot weicht ab")
    alles = nur(kaputt(lambda l: l["historie"].pop(next(i for i, z in enumerate(l["historie"]) if z["order"]["initiatedFrom"] == "API"))), b, "verletzt",
                "Buchung ohne Order")
    assert "aber nicht bei Trading 212" in alles, alles

    def anderer_tag(l):                         # Die Buchung ohne Order-Nummer passt nur, wenn auch die Zeit stimmt
        ohne_nummer = next(t for t in l["journal"] if not t["t212_entry_order_id"])
        ohne_nummer["entry_time"] = (datetime.fromisoformat(ohne_nummer["entry_time"]) + timedelta(days=1)).isoformat()
    nur(kaputt(anderer_tag), b, "verletzt", "Buchung zur falschen Zeit")
    nur(GUT, b, "noch offen", "ohne Schlüssel aufgerufen", schluessel=False)

    def zwei_teile(l):                          # Trading 212 zeigt eine Order in zwei Teilen, je Teil eine Zeile: Das ist kein Fehler
        z = l["historie"][3]
        teile = [{"order": z["order"], "fill": {**z["fill"], "id": k, "quantity": z["fill"]["quantity"] / 2}} for k in (1, 2)]
        l["historie"][3:4] = teile
    assert zeugnis(kaputt(zwei_teile))[0] == "SAUBER"
    print("OK 2: fehlende, doppelte, falsche und überzählige Buchungen und ein falsches Depot fallen auf")


def test_tage():
    alles = nur(lauf(still=[2]), "Ziel erreicht oder gemeldet", "verletzt", "stiller Tag")
    assert f"- **Ziel erreicht oder gemeldet** verletzt: {TAGE[2]}\n" in alles, alles
    tagesmeldung = [i for i, m in enumerate(GUT["meldungen"]) if "Tagesmeldung" in m["title"]]
    alles = nur(kaputt(lambda l: l["meldungen"].pop(tagesmeldung[16])), "Lebenszeichen", "verletzt", "eine Tagesmeldung fehlt")
    assert f"- **Lebenszeichen** verletzt: {TAGE[16]}\n" in alles, alles
    nur(kaputt(lambda l: l.update(meldungen=[m for m in l["meldungen"] if "Tagesmeldung" not in m["title"]])), "Lebenszeichen", "verletzt", "alle fehlen")
    alles = nur(lauf(falsch=[2]), "Ziel richtig gerechnet", "verletzt", "falsches Ziel")
    assert re.search(rf"\*\*Ziel richtig gerechnet\*\* verletzt: {TAGE[2]} Bot \d+,\d %, richtig \d+,\d %\n", alles), alles

    def keine_kurse(l):                         # Der Bot konnte nicht rechnen und sagt es. Die Tagesmeldung zeigt noch das Ziel von gestern
        l["meldungen"].append({"ts": int(datetime.combine(TAGE[17], time(17, 1), BERLIN).timestamp()),
                               "title": "Trading212-Bot: ETF-Modus: heute nicht gehandelt", "message": "Ziel noch keins. Grund: ^NDX: letzter Schluss fehlt."})
        m = l["meldungen"][tagesmeldung[17]]
        m["message"] = re.sub(r"Ziel [\d.]+ %", "Ziel 12.3 %", m["message"])
    assert zeugnis(kaputt(keine_kurse))[0] == "SAUBER", "Ein altes Ziel an einem gemeldeten Tag ist kein Rechenfehler"
    nur(lauf(doppelt=[8]), "Höchstens eine Order am Tag", "verletzt", "zweite Order am selben Tag")
    print("OK 3: stille Tage, fehlende Tagesmeldungen und falsche Ziele fallen auf")


def test_zweite_quelle():
    """Die Schlusskurse der US-Notenbank neben denen von Yahoo. Sie entscheiden nichts, zeigen aber, ob Yahoo falsch lag."""
    richtig, zeile = "Ziel richtig gerechnet", r"\| Nasdaq-Kurse \| nur berichtet \| (.*) \|"
    tag = TAGE[12]
    letzter = NDX.index[NDX.index < str(tag)][-1]                       # der Schluss, mit dem der Bot am Tag 13 rechnet
    falsch = NDX.copy()
    falsch[letzter] *= 1.03

    def mit(l, yahoo, notenbank):
        with mock.patch.dict(globals(), kurse=lambda ab: dict(ndx=yahoo, ndx_notenbank=notenbank, tage=KERZEN, minuten=MINUTEN)):
            urteil, punkte, alles = zeugnis(l)
        return urteil, punkte, re.search(zeile, alles)[1], [z.rsplit(",", 1)[1] for z in alles.splitlines() if re.match(r"2027-\d\d-\d\d,", z)]

    urteil, _, text, je_tag = mit(GUT, NDX, NDX)
    assert urteil == "SAUBER" and text == "Yahoo und US-Notenbank ergeben an 22 von 22 Tagen dasselbe Ziel" and je_tag == ["gleich"] * 22, (urteil, text, je_tag)
    for ohne in (None, NDX[:0], NDX[:0].astype(float)):
        urteil, _, text, je_tag = mit(GUT, NDX, ohne)
        assert urteil == "SAUBER" and "nur von Yahoo" in text and je_tag == ["nur Yahoo"] * 22, (urteil, text, je_tag)
    # Yahoo irrte sich an einem Tag, der Bot rechnete mit den richtigen Kursen: sauber, und die betroffenen Tage stehen da
    urteil, _, text, je_tag = mit(GUT, falsch, NDX)
    assert urteil == "SAUBER" and f"{tag} (Bot wie US-Notenbank)" in text and str(TAGE[11]) not in text, (urteil, text)
    assert je_tag[:12] == ["gleich"] * 12 and je_tag[12] == "verschieden: Bot wie US-Notenbank" and "verschieden: Bot wie Yahoo" not in je_tag, je_tag
    urteil, punkte, _, _ = mit(GUT, falsch, None)
    assert punkte[richtig] == "verletzt", "ohne die zweite Quelle sieht es aus wie ein Rechenfehler des Bots"
    # Umgekehrt: Der Bot nahm den falschen Kurs von Yahoo. Er hat richtig gerechnet, aber das Zeugnis nennt den Tag
    with mock.patch.dict(globals(), NDX=falsch):
        l = lauf()
    urteil, punkte, text, je_tag = mit(l, falsch, NDX)
    assert punkte[richtig] == "erfüllt" and f"{tag} (Bot wie Yahoo)" in text and "Bot wie US-Notenbank" not in text and je_tag[12] == "verschieden: Bot wie Yahoo", (punkte, text)
    assert mit(l, NDX, NDX)[1][richtig] == "verletzt", "passt das Ziel zu keiner Quelle, ist es falsch"
    # Hat die Notenbank den letzten Schluss noch nicht, wird dieser Tag nicht verglichen
    urteil, _, text, je_tag = mit(GUT, NDX, NDX[NDX.index < NDX.index[NDX.index < str(TAGE[-1])][-1]])
    assert urteil == "SAUBER" and "an 21 von 21 Tagen" in text and je_tag[-1] == "nur Yahoo" and set(je_tag[:-1]) == {"gleich"}, (text, je_tag)

    # Meldet der Bot nur, dass eine der beiden Quellen fehlt oder sich irrt, erklärt das keinen stillen Tag: Dann handelt er mit der anderen
    for titel, erwartet in ((None, "verletzt"), ("ETF-Modus: zwei Kursquellen widersprechen sich", "verletzt"), ("ETF-Modus: zweite Kursquelle fehlt", "verletzt"),
                            ("ETF-Modus: heute nicht gehandelt", "erfüllt")):
        l = lauf(still=[2])
        if titel:
            l["meldungen"].append({"ts": int(datetime.combine(TAGE[2], time(9, 16), BERLIN).timestamp()), "title": f"Trading212-Bot: {titel}", "message": "x"})
        assert mit(l, NDX, NDX)[1]["Ziel erreicht oder gemeldet"] == erwartet, titel

    # Der Abruf (Kurse erfunden): Feiertage stehen dort als Punkt oder leer. Steht am Feiertag doch ein Kurs, zählt er nicht. Die Reihenfolge ist
    # egal, eine Zeile ohne Datum auch. Ist die Notenbank nicht zu erreichen, geht es ohne sie weiter
    def antwort(inhalt, status=200):
        return mock.patch.object(httpx, "get", side_effect=lambda adresse, **k: gefragt.append((adresse, k)) or httpx.Response(status, text=inhalt, request=httpx.Request("GET", adresse)))
    gefragt = []
    with antwort("observation_date,NASDAQ100\n2026-12-28,20200.750\n2026-12-24,20300.500\n2026-12-25,20300.500\n2026-12-26,\n2026-11-26,.\n,20400.000\n"):
        k = quellen.notenbank(TAGE[0])
    assert list(k.items()) == [(pd.Timestamp("2026-12-24"), 20300.5), (pd.Timestamp("2026-12-28"), 20200.75)], k
    assert gefragt[0][0].startswith("https://fred.stlouisfed.org/") and gefragt[0][1]["params"] == {"id": "NASDAQ100", "cosd": str(TAGE[0] - timedelta(days=400))}, gefragt
    with contextlib.redirect_stdout(io.StringIO()) as aus:
        for inhalt, status in (("<html>Wartung</html>", 200), ("", 200), ("observation_date,NASDAQ100\nheute,1.0\n", 200), ("Fehler", 503)):
            with antwort(inhalt, status):
                assert quellen.notenbank(TAGE[0]) is None, inhalt
        with mock.patch.object(httpx, "get", side_effect=httpx.ConnectTimeout("zu langsam")):
            assert quellen.notenbank(TAGE[0]) is None
    assert aus.getvalue().count("nur mit Yahoo") == 5, aus.getvalue()
    print("OK 3b: Schlusskurse der US-Notenbank daneben: falsche Kurse bei Yahoo fallen auf und zählen nicht als Rechenfehler des Bots")


def test_pruefung_pr42():
    """Diese Bots kamen in der ersten Fassung durch, oder ein richtiger Bot fiel durch"""
    ziel, tagesmeldung = "Ziel erreicht oder gemeldet", [i for i, m in enumerate(GUT["meldungen"]) if "Tagesmeldung" in m["title"]]

    def mit(l, *meldungen):
        l["meldungen"] += [{"ts": int(datetime.combine(TAGE[i], uhr, BERLIN).timestamp()), "title": f"Trading212-Bot: {titel}", "message": ""}
                           for i, uhr, titel in meldungen]
        return l
    nur(lauf(menge=1.1), ziel, "verletzt", "handelt 10 % zu viel")
    assert "Kill-Switch ließ etwas liegen" in nur(lauf(kill=0.66), ziel, "verletzt", "Kill-Switch lässt ein Drittel liegen")
    nur(mit(lauf(still=[2]), (2, time(3), "API-Fehler")), ziel, "verletzt", "stiller Tag, nachts um 3 war Trading 212 kurz weg")
    nur(mit(lauf(still=range(14, 22)), *((i, time(9, 20), "Einstiege gesperrt") for i in range(14, 22))), ziel, "verletzt", "steht 8 Tage still und meldet es")
    nur(kaputt(lambda l: l["historie"][0]["order"].update(ticker="AAPL_US_EQ")), "Buchhaltung", "verletzt", "Order in einem fremden Titel")
    nur(kaputt(lambda l: l["stoerungen"].append(f" {TAGE[15]};Mensch verkauft 2 Stück für 3012.55 €;nein")), "Störungen mit Absicht", "verletzt",
        "Text des Menschen bleibt draußen")
    assert zeugnis(kaputt(lambda l: l["stoerungen"].append(f"{TAGE[MENSCH]};Mensch, 2 Teile;ja (nach 2 Minuten)")))[0] == "SAUBER"

    def bot_aus(l):                             # Den ganzen Tag aus, und er sagt es. In der Tagesmeldung steht noch das Ziel von gestern
        gestern, m = l["meldungen"][tagesmeldung[17]]["message"], l["meldungen"][tagesmeldung[18]]
        m.update(title="Trading212-Bot: Tagesmeldung: WARNUNG, Der Handels-Thread läuft nicht (Status STOPPED)",
                 message=re.sub(r"Ziel [\d.]+ %", re.search(r"Ziel [\d.]+ %", gestern)[0], m["message"]))
    assert zeugnis(kaputt(bot_aus))[0] == "SAUBER", "Ein Ziel von gestern ist kein Rechenfehler, wenn der Bot sagt, dass er aus war"
    print("OK 4: falsche Ordergröße, liegen gebliebene Stücke, fremde Titel und langer Stillstand fallen auf")


def test_funde_zeitraffer():
    """Was der Zeitraffer (sim/zeitraffer) am Zeugnis fand: Mal war es zu streng, mal zu gutgläubig"""
    ziel, stoerung = "Ziel erreicht oder gemeldet", "Störungen mit Absicht"
    berichte = [i for i, m in enumerate(GUT["meldungen"]) if "Tagesmeldung" in m["title"]]

    # Er kauft am selben Tag wieder. Am Abend stimmt der Anteil, und es war seine einzige Order an dem Tag
    for tag in (KILL, MENSCH):
        alles = nur(lauf(zurueck=[tag]), ziel, "verletzt", "kauft nach dem Kill-Switch gleich wieder" if tag == KILL else "kauft nach dem Verkauf des Menschen gleich wieder")
        assert f"{TAGE[tag]} (kaufte nach dem Kill-Switch oder dem Verkauf eines Menschen am selben Tag wieder)" in alles, alles
    nur(lauf(zurueck=[KILL + 1]), "Höchstens eine Order am Tag", "verletzt", "zweite Order einen Tag nach dem Kill-Switch")

    # Auf dem Zettel steht „ja“, aber der Bot hat nichts gemeldet
    def ohne(titel, tag, neu=None):
        def aendern(l):
            vorher = len(l["meldungen"])
            l["meldungen"][berichte[tag]]["title"] = "Trading212-Bot: Tagesmeldung: WARNUNG, Käufe gesperrt, ein Mensch muss nachsehen"
            l["meldungen"] = [m for m in l["meldungen"] if titel not in m["title"]]
            assert len(l["meldungen"]) == vorher - 1, titel
            if neu:
                mit_meldung(l, tag, time(11, 5), neu)
        return kaputt(aendern)
    for titel, tag, name in (("unklar", NETZ, "Netz weg"), ("von Hand verkauft", MENSCH, "Handel eines Menschen in der App"), ("KILL-SWITCH", KILL, "Kill-Switch")):
        alles = nur(ohne(titel, tag), stoerung, "verletzt", f"{name}: „ja“ auf dem Zettel, aber keine Meldung")
        assert f"{TAGE[tag]} {name}: Auf dem Zettel steht „ja“" in alles, alles
    for anderes in ("API-Fehler", "ETF-Modus: zweite Kursquelle fehlt"):
        nur(ohne("von Hand verkauft", MENSCH, anderes), stoerung, "verletzt", f"Verkauf des Menschen nicht gemeldet, nur „{anderes}“")
    assert zeugnis(ohne("von Hand verkauft", MENSCH, f"ETF-Modus: Bestand in {T} unklar"))[0] == "SAUBER", "Fragt er nach, hat er es auch gemeldet"
    assert zeugnis(ohne("unklar", NETZ, "API-Fehler"))[0] == "SAUBER"

    # Kill-Switch, bevor er an dem Tag gerechnet hatte: In der Tagesmeldung steht noch das Ziel von gestern. Das ist kein Rechenfehler. An einem Tag, an dem
    # er morgens gehandelt hat, wäre es einer. Dafür ist der Kill-Switch hier an einem Tag, an dem sich das Ziel ändert
    with mock.patch.dict(globals(), KILL=15):
        def ziel_von_gestern(l):
            gestern, heute = (re.search(r"Ziel [\d.]+ %", l["meldungen"][i]["message"])[0] for i in [i for i, m in enumerate(l["meldungen"]) if "Tagesmeldung" in m["title"]][14:16])
            assert gestern != heute, "So prüft der Test nichts"
            bericht = next(m for m in l["meldungen"] if "Status STOPPED" in m["title"])
            bericht["message"] = bericht["message"].replace(heute, gestern)
            return l
        assert zeugnis(ziel_von_gestern(lauf()))[0] == "SAUBER"
        assert zeugnis(lauf(wechsel=(1, 3, 5, 7, KILL)))[0] == "SAUBER"
        nur(ziel_von_gestern(lauf(wechsel=(1, 3, 5, 7, KILL))), "Ziel richtig gerechnet", "verletzt", "am Tag des Kill-Switch noch mit dem Ziel von gestern gehandelt")

    # In der Tagesmeldung steht ein geschönter Anteil. Das Zeugnis rechnet ihn nach und nimmt dann seinen eigenen
    def behauptet(l, tag):
        m = l["meldungen"][[i for i, m in enumerate(l["meldungen"]) if "Tagesmeldung" in m["title"]][tag]]
        m["message"] = re.sub(r"jetzt [\d.]+ %", "jetzt " + re.search(r"Ziel ([\d.]+ %)", m["message"])[1], m["message"])
        return l
    for tag in (KILL, MENSCH):
        alles = nur(behauptet(copy.deepcopy(GUT), tag), "Lebenszeichen", "verletzt", "meldet den vollen Anteil, obwohl die Stücke weg sind")
        assert f"{TAGE[tag]} (der Anteil in der Tagesmeldung passt nicht" in alles, alles
    _, punkte, alles = zeugnis(behauptet(lauf(still=[2]), 2))
    assert {p for p, e in punkte.items() if e == "verletzt"} == {ziel, "Lebenszeichen"} and f"{ziel}** verletzt: {TAGE[2]}\n" in alles, alles

    def halb_so_viel(l):                        # Er hält sein Kapital für doppelt so groß, wie es ist. In der Tagesmeldung passt trotzdem alles zusammen
        eigene = EIGENE * PUNKTE[TAGE[-1]][-1]
        l["guard"]["last_equity"] = (l["guard"]["last_equity"] - eigene) / 2 + eigene
    _, punkte, alles = zeugnis(kaputt(halb_so_viel))          # nur am Tag des Kill-Switch stimmt es: Da hat er 0 %
    assert {p for p, e in punkte.items() if e == "verletzt"} == {ziel, "Lebenszeichen"} and "an 22 Tagen, 21 davon falsch" in alles, alles

    # Am Abend nach dem Verkauf eines Menschen ist die Kaufsperre genau richtig. Sie muss nur noch gelöst werden
    sperre = {"gesperrt": True, "art": "etf", "ticker": T, "grund": f"In {T} wurden 1.23456 Stück außerhalb des Bots verkauft. Der Bot kauft erst nach Freigabe wieder."}
    alles = nur(kaputt(lambda l: l.update(sperre=sperre)), "Nichts hängt", "noch offen", "Kaufsperre nach dem Verkauf eines Menschen")
    assert "wartet noch auf die Freigabe" in alles, alles
    nur(kaputt(lambda l: l.update(sperre={**sperre, "art": "kauf"})), "Nichts hängt", "verletzt", "Kaufsperre anderer Art")
    assert zeugnis(kaputt(lambda l: l.update(sperre={**sperre, "gesperrt": False})))[0] == "SAUBER"

    alles = zeugnis(GUT)[2]
    assert "Späteste Order um 09:15 Uhr, nach 10 Uhr kamen 0 von 11" in alles and "wenig bewiesen" not in alles, alles
    assert "Späteste Order um 14:10 Uhr, nach 10 Uhr kamen 1 von " in zeugnis(lauf(zurueck=[2]))[2]

    # Zwei Tage mit einer Order am Nachmittag gehen durch, beim dritten ist Schluss. Mittags ist noch nicht zu spät: Fehlt ein Schlusskurs, wartet er bis 12
    assert zeugnis(lauf(uhr={2: time(16, 5), 3: time(16, 5)}))[0] == "SAUBER"
    assert zeugnis(lauf(uhr=dict.fromkeys((2, 3, 5), time(12, 59))))[0] == "SAUBER"
    alles = nur(lauf(uhr=dict.fromkeys((2, 3, 5), time(13))), ziel, "verletzt", "handelt an drei Tagen erst am Nachmittag")
    assert "3 Ausfälle ohne Absicht: " + ", ".join(f"{TAGE[i]} (Order erst nach 13 Uhr)" for i in (2, 3, 5)) in alles, alles

    def ohne_order(l):                          # Netz weg an einem Tag, an dem ohnehin nichts zu tun war. Es zählt, das Zeugnis sagt es aber dazu
        l["stoerungen"] = [z.replace(str(TAGE[NETZ]), str(TAGE[16])) if "Netz" in z else z for z in l["stoerungen"]]
        mit_meldung(l, 16, time(9, 20), "API-Fehler")
    urteil, _, alles = zeugnis(kaputt(ohne_order))
    assert urteil == "SAUBER" and "4 von 4 geprobt. Ohne eine Order an dem Tag, also wenig bewiesen: Netz weg" in alles, alles
    print("OK 5: Rückkauf am selben Tag, verschwiegene Störungen, geschönter Anteil, Handel erst am Nachmittag, und zwei Fälle, in denen das "
          "Zeugnis zu streng war")


def test_kontowert():
    """Von Hand nachgerechnet: 2 Stück am ersten Tag zu 100 gekauft und am dritten zu 130 verkauft, 1 Stück am zweiten Tag zu 110 gekauft und
    behalten. Am dritten Abend ist das Konto 1000 wert."""
    a, b, c = TAGE[:3]
    lose, schluss = [(a, c, 2.0, 100.0, 130.0), (b, date.max, 1.0, 110.0, None)], {a: 105.0, b: 120.0, c: 140.0}

    def werte(eigene, guard):
        am = konto_am_abend(lose, schluss, dict(guard=guard, eigene=eigene))
        return [am(d) for d in (a, b, c)]
    assert werte({}, {"last_equity": 1000.0}) == [920.0, 960.0, 1000.0]              # am dritten Tag 2 x 10 und 20 gewonnen, am zweiten 2 x 15 und 10
    assert werte({T: 1.0}, {"last_equity": 1000.0}) == [780.0, 820.0, 860.0]         # ein weiteres Stück gehört einem Menschen, heute ist es 140 wert
    assert werte({T: 1.0, "ANDERER_EQ": 3.0}, {"last_equity": 1000.0}) == werte({}, {}) == [None] * 3, "Dann ist der Wert nicht zu sagen"
    print("OK 5b: Wert des Kontos an früheren Abenden, auch wenn dort Stücke eines Menschen liegen")


def test_rest():
    nur(lauf(spread=6.0), "Kosten", "verletzt", "zu teuer")
    assert "| Genug Orders | erfüllt | 8 ausgeführt" in nur(lauf(spread=6.0, wechsel=[1, 3]), "Kosten", "verletzt", "zu teuer nach acht Orders")
    wenig = zeugnis(mit_meldung(lauf(spread=6.0, wechsel=[1, 3], mensch=None), MENSCH, time(11, 2), f"unbekannte Stücke {T}"))[1]
    assert {p: e for p, e in wenig.items() if e != "erfüllt"} == {"Genug Orders": "noch offen", "Kosten": "noch offen"}, "Nach sieben Orders ist es zu früh"
    # Hier kauft der Mensch eigene Stücke, statt die des Bots zu verkaufen. Der meldet es, handelt danach aber nicht noch einmal
    nur(mit_meldung(lauf(wechsel=[1, 3], mensch=None), MENSCH, time(11, 2), f"unbekannte Stücke {T}"), "Genug Orders", "noch offen", "nur 7 Orders")
    nur(kaputt(lambda l: l["stoerungen"].insert(1, f"{TAGE[2]};server;ja")), "Dauer", "noch offen", "erst 18 Tage, 16 davon auf dem Server", bis=TAGE[17])
    nur(kaputt(lambda l: l["stoerungen"].pop(1)), "Dauer", "noch offen", "22 Tage, aber nie auf dem Server")
    nur(kaputt(lambda l: l["stoerungen"].pop()), "Störungen mit Absicht", "noch offen", "eine Störung nicht geprobt")
    nur(kaputt(lambda l: l["stoerungen"].append(f"{TAGE[15]:%d.%m.%Y},Netz weg,nein")), "Störungen mit Absicht", "verletzt", "Störung nicht richtig gemeldet")
    nur(kaputt(lambda l: l.update(sperre={})), "Nichts hängt", "verletzt", "Kaufsperre aktiv (Datei ohne Inhalt)")
    assert zeugnis(kaputt(lambda l: l.update(sperre={"gesperrt": False})))[0] == "SAUBER", "So gibt ein Mensch die Käufe frei"
    nur(kaputt(lambda l: l["guard"].update(halted=True)), "Nichts hängt", "verletzt", "Not-Aus aktiv")
    nur(kaputt(lambda l: l.update(sperre={"gesperrt": True, "grund": "Kauf unklar"})), "Nichts hängt", "verletzt", "Kaufsperre aktiv")
    nur(kaputt(lambda l: l["modus"].update(absicht={"art": "KAUF"})), "Nichts hängt", "verletzt", "ungeklärte Order")
    nur(kaputt(lambda l: l["offen"].append({"ticker": T, "initiatedFrom": "API"})), "Nichts hängt", "verletzt", "offene Order des Bots")
    print("OK 6: Kosten, Anzahl, Dauer, Störungen und hängende Sperren")


def test_uebungstaktik():
    """Tag 3 bis 9 mit der Übungstaktik „Halten“, davor und danach die echte. Der Zettel nennt beide Wechsel."""
    halten, zettel = range(2, 9), [f"{TAGE[2]};Taktik halten_nasdaq;ja", f"{TAGE[9]};Taktik h1_bremse;ja"]

    def mit(l, *zeilen):
        l["stoerungen"] += zeilen
        return l
    urteil, punkte, alles = zeugnis(mit(lauf(halten=halten), *zettel))
    assert urteil == "SAUBER" and "und 15 mit der echten Taktik" in alles, alles
    tage = [z.split(",") for z in alles.splitlines() if z.startswith("2027-")]
    assert [z[2] for z in tage if len(z) > 9] == ["h1_bremse"] * 2 + ["halten_nasdaq"] * 7 + ["h1_bremse"] * 13, tage
    richtig = "Ziel richtig gerechnet"
    alles = nur(lauf(halten=halten), richtig, "verletzt", "„Halten“ ohne Zeile auf dem Zettel")
    assert str(TAGE[2]) in alles and "richtig 50,0 %" not in alles, alles
    _, punkte, alles = zeugnis(mit(lauf(halten=halten), zettel[0]))      # zurück zur echten Taktik, aber der Zettel sagt es nicht
    assert punkte[richtig] == "verletzt" and "richtig 50,0 %" in alles and "und 2 mit der echten Taktik" in alles, alles
    nur(mit(copy.deepcopy(GUT), *zettel), richtig, "verletzt", "laut Zettel „Halten“, aber der Bot rechnet nach der echten Taktik")
    # Dasselbe in einem unruhigen Nasdaq, in dem die echte Taktik an allen sieben Tagen bremst. Der Einsatz steht auf dem Zettel, das Zeugnis muss ihn also
    # nicht raten. Mit den Kursen der US-Notenbank kommt dasselbe Urteil heraus: „Halten“ braucht keine
    wild = pd.Series(15000 * np.exp(np.cumsum(np.random.default_rng(2).normal(0.003, 0.019, len(NDX)))), index=NDX.index)
    zettel += [f"{TAGE[0]};Einsatz 50;ja", f"{TAGE[2]};Einsatz 40;ja", f"{TAGE[4]};Einsatz 50;ja"]
    for notenbank in (None, wild):
        with mock.patch.dict(globals(), NDX=wild, kurse=lambda ab: dict(ndx=wild, ndx_notenbank=notenbank, tage=KERZEN, minuten=MINUTEN)):
            assert zeugnis(mit(lauf(wechsel=(2, 3), halten=halten), *zettel))[1][richtig] == "erfüllt"
            assert zeugnis(mit(lauf(wechsel=(2, 3)), *zettel))[1][richtig] == "verletzt", "laut Zettel „Halten“, aber der Bot bremst"
    nur(mit(lauf(halten=range(2, 15)), zettel[0], f"{TAGE[15]};Taktik h1_bremse;ja"), "Dauer", "noch offen", "nur 9 Tage mit der echten Taktik")
    print("OK 7: Tage mit der Übungstaktik rechnet das Zeugnis nach deren Regel, und mindestens 10 Tage gehören der echten")


# ---------------------------------------------------------------- Abrufe: nur lesen, nur das Übungskonto, selten genug
def bricht_ab(was: str, aufruf) -> str:
    try:
        aufruf()
    except SystemExit as e:
        assert "ABBRUCH" in str(e) and "mein-" not in str(e), (was, str(e))        # verständlich, und kein Schlüssel im Text
        return str(e)
    raise AssertionError(f"{was}: hätte abbrechen müssen")


def test_abbruch():
    def konto(inhalt: str) -> str:
        env.write_text(inhalt, encoding="utf-8")
        return bricht_ab(inhalt, lambda: quellen.uebungskonto(env))

    with tempfile.TemporaryDirectory() as ordner, mock.patch.object(httpx, "get", side_effect=AssertionError("Hier darf nichts abgefragt werden")):
        env = pathlib.Path(ordner) / "konto.env"
        for inhalt in (SCHLUESSEL.replace("practice", "live"), SCHLUESSEL.partition("\n")[2], "#" + SCHLUESSEL, SCHLUESSEL + "T212_ENVIRONMENT=live\n",
                       SCHLUESSEL + "T212_BASE_URL=https://live.trading212.com/api/v0\n", "T212_ENVIRONMENT=practice\n"):
            assert "nichts abgefragt" in konto(inhalt)
        for adresse in ("https://live.trading212.com/api/v0/equity/orders", "http://demo.trading212.com/api/v0/equity/orders",
                        "https://demo.trading212.com.example.org/api/v0/equity/orders"):
            assert "nur das Übungskonto" in bricht_ab(adresse, lambda: quellen.hole(adresse, ("mein-schluessel", "mein-geheimnis")))
        assert "journal.db" in bricht_ab("falscher Ordner", lambda: uebung.main(["zeugnis", "--ordner", ordner]))
    bricht_ab("unlesbare Datei", lambda: zeugnis(kaputt(lambda l: l["stoerungen"].append("31.13.2027;Netz weg;ja"))))
    gerade = {"ts": int(datetime.combine(TAGE[-1], time(18), BERLIN).timestamp()), "title": f"Trading212-Bot: Kauf {T}", "message": ""}
    assert "in 10 Minuten" in bricht_ab("gerade gehandelt", lambda: zeugnis(kaputt(lambda l: l["meldungen"].append(gerade))))
    print("OK 8: echtes Konto, fehlendes practice und fremde Adressen werden abgelehnt, bevor etwas abgefragt wird")


class Konto(broker.Konto):
    """Das nachgebaute Trading 212, dazu der Abruf /equity/positions und eine Historie in Seiten zu je 2 Orders."""
    def get(self, pfad, frage):
        if pfad == "/equity/positions":
            return [{"instrument": {"ticker": p["ticker"]}, "quantity": p["quantity"]} for p in super().get("/equity/portfolio", frage)]
        antwort = super().get(pfad, frage)
        if pfad == "/equity/history/orders":
            ab, alle = int(frage.get("cursor", ["0"])[0]), antwort["items"]
            weiter = ("" if ab else "/api/v0/equity/history/orders?") + f"limit=50&cursor={ab + 2}"            # mal ein ganzer Pfad, mal nur das Ende
            antwort = {"items": alle[ab:ab + 2], "nextPagePath": weiter if ab + 2 < len(alle) else None}
        return antwort


def test_abrufe():
    k = Konto(1e6, lambda titel: 1500.0, verzug_depot=0.0, verzug_historie=0.0)
    soll = [("Kauf", 2.0, True), ("Kauf", 1.5, False), ("Verkauf", 0.5, True), ("Kauf", 0.25, True), ("Verkauf", 0.25, False)]
    for i, (seite, menge, bot) in enumerate(soll):
        o = k._neue_order(T, menge if seite == "Kauf" else -menge, "MARKET", "API" if bot else "IOS")
        o["erstellt"] += 60 * i - 600
        k._ausfuehren(o)
    k._neue_order(T, 1.0, "LIMIT", "IOS", 1000.0)                                  # bleibt offen
    server, adresse = broker.starte(k)
    with tempfile.TemporaryDirectory() as ordner, mock.patch.object(quellen, "UEBUNG", adresse):
        env = pathlib.Path(ordner) / "konto.env"
        env.write_text((WURZEL / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")      # In der Vorlage steht die Live-Adresse, als Kommentar
        with mock.patch.dict(broker.GRENZEN, {"GET /equity/history/orders": (2, 4)}):
            b = quellen.uebungskonto(env)
        assert k.zu_oft == {"GET /equity/history/orders": 1}, k.zu_oft             # einmal „zu viele Abrufe“ bekommen und gewartet
        assert [(o["seite"], o["menge"], o["bot"]) for o in b["orders"]] == soll and b["depot"] == {T: 3.0}, b
        assert b["neueste_zuerst"] and [o["initiatedFrom"] for o in b["offen"]] == ["IOS"], b
        with (mock.patch.dict(broker.GRENZEN, {name: (99, 1) for name in broker.GRENZEN}), mock.patch.object(quellen, "PAUSE", 6.0),
              mock.patch.object(quellen.time, "sleep") as pause):
            quellen.uebungskonto(env)
        gewartet = [aufruf.args[0] for aufruf in pause.call_args_list]
        assert len(gewartet) == 5 and all(5 < s <= 6 for s in gewartet), gewartet  # 3 Seiten Historie, Depot, offene Orders
        k.stoere("502", 60)
        bricht_ab("Trading 212 antwortet nicht", lambda: quellen.uebungskonto(env))
    assert all(name.startswith("GET ") for name in k.aufrufe), k.aufrufe
    server.shutdown()
    k.schliessen()
    print("OK 9: Historie in mehreren Seiten, „zu viele Abrufe“, 6 Sekunden Pause, nur GET")


if __name__ == "__main__":
    test_sauber()
    test_buchhaltung()
    test_tage()
    test_zweite_quelle()
    test_pruefung_pr42()
    test_funde_zeitraffer()
    test_kontowert()
    test_rest()
    test_uebungstaktik()
    test_abbruch()
    test_abrufe()
    print("ALLE TESTS OK")
