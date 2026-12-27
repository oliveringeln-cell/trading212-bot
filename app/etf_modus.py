"""
ETF-Modus (strategy_mode = "etf"): stellt einmal am Tag den Anteil eines ETF auf das Ziel einer Taktik.

IDEE
  Die Taktik (app/strategy/etf_ziel.py) sagt: „ein Drittel des Kapitals gehoert in den Nasdaq-ETF“.
  Dieses Modul vergleicht das mit dem, was der Bot besitzt, und kauft oder verkauft die Differenz.

ABLAUF je Durchlauf der Engine (jede Minute)
  1. Haengt noch eine eigene Order in der Luft (Absicht gespeichert, Buchung fehlt)? Zuerst klaeren.
  2. Passt der Bestand im Journal zum Bestand beim Broker?
  3. Plan fuer heute: Ziel aus den Schlusskursen bis zum letzten Handelstag, daraus eine feste Liste von Schritten.
  4. Im Handelsfenster (Xetra, 09:15 bis 17:00, an kurzen Tagen bis 30 Minuten vor Schluss) hoechstens EINE Order je
     Durchlauf. Verkaeufe zuerst. Gehandelt wird nur, wenn das Konto um mehr als die Schwelle der Taktik vom Ziel abweicht.
     Ist das Ziel 0, wird immer alles verkauft.
  5. Alle Schritte erledigt: fuer heute fertig.

SICHERHEIT
  - Nie zwei Orders fuer dasselbe: Vor dem Senden wird die Absicht in data/etf_modus.json gespeichert. Nach einem
    Absturz oder einer verlorenen Antwort zaehlt, was beim Broker wirklich liegt (Bestand, offene Orders, Order-Historie),
    nicht was der Bot glaubt. Ist diese Datei unlesbar, kauft der Bot nichts, bis ein Mensch nachgesehen hat.
  - Der Bot verwaltet nur Stuecke, die in seinem Journal stehen. Von Hand gekaufte Anteile fasst er nicht an.
  - Pause, Tagesverlust-Grenze, Not-Aus oder Kaufsperre aktiv: Es wird nur noch verkauft, nie gekauft.
  - Kill-Switch: Er wartet eine laufende Order ab, klaert ihren Ausgang (siehe not_aus) und verkauft dann alles.
  - Kurse veraltet oder unplausibel, falsche ISIN, falsche Waehrung: kein Handel. Ein Tag Verzug kostet fast nichts.
  - Kein Hebel: Der Einsatz ist auf etf_einsatz_pct des Bot-Kapitals begrenzt, hoechstens 100 %.
  - Es gibt keinen Stop beim Broker. Das gehoert zur Taktik. Die Begrenzung ist der Einsatz.

Bot-Kapital = freies Bargeld + Wert der ETF-Stuecke im Journal.
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd

from app import bot_engine as be          # Uhr, Kursabruf, Meldungen und Pfade wie in der Engine (in Tests ersetzbar)
from app import state_file
from app.kalender import letzter_handelstag_vor, xetra_offen, xetra_schluss
from app.market_data import MarketDataError
from app.strategy.etf_ziel import ISIN, KENNUNG, ZuWenigDaten, ist_etf_trade, taktik
from app.trading212_client import (OrderAusgang, OrderNotSentError, OrderStatusUnknownError, Trading212ApiError,
                                   Trading212Client, order_ausgang)

logger = logging.getLogger("etf_modus")

BERLIN = ZoneInfo("Europe/Berlin")
NACHSEHEN = 6                   # so oft wird direkt nach einer Order nach der neuen Position gesehen (rund alle 5 Sekunden)
ABSICHT_FRIST_S = 120           # danach wird in offenen Orders und Order-Historie nachgesehen
HISTORIE_FRIST_S = 600          # so lange darf eine Order in Bestand, offenen Orders und Historie fehlen, bevor sie als „nicht da“ gilt
VOR_SCHLUSS_MIN = 30            # so lange vor Handelsschluss geht keine Order mehr raus
NEUER_DATENVERSUCH_S = 600      # Kurse noch nicht da: alle 10 Minuten neu versuchen
DATEN_BIS_UHR = 12 * 60         # ... aber nur bis 12 Uhr, dann heute kein Handel
MAX_KURSSPRUNG = 0.15           # Kurs weicht mehr vom letzten Schluss ab: Datenfehler vermuten, nicht handeln
MAX_SIGNALSPRUNG = 0.20         # dasselbe fuer die letzten Schlusskurse des Index (groesster echter Tagessprung seit 1990: 18,8 %)
MINDESTWERT = 1.0               # kleinste Order bei Trading 212 in Euro (gemessen 2026-12-27)
MAX_KURSALTER_MIN = 45          # Yahoo liefert Xetra rund 15 Minuten verzoegert
MAX_VERSUCHE = 3                # so oft darf derselbe Schritt am Tag scheitern


def _zeit(text: str) -> int:
    """„09:15“ -> Minuten seit Mitternacht."""
    h, m = str(text).split(":")
    return int(h) * 60 + int(m)


def _voll(bewegt: float, stueck: float) -> bool:
    """Hat sich der Bestand um die bestellte Menge bewegt? Verglichen wird mit der ORDER, nicht mit dem Bestand:
    Sonst ginge eine kleine Order auf einem grossen Bestand als „ausgefuehrt“ durch."""
    return abs(bewegt - stueck) <= max(1e-6, 0.002 * abs(stueck))


class EtfModus:
    def __init__(self, engine: "be.BotEngine"):
        self.e = engine
        zustand, self.st = state_file.lesen(self._datei())
        self._unlesbar = zustand == state_file.KAPUTT      # siehe tick
        self._order_lock = engine._order_lock    # dieselbe Sperre wie in der Engine: nie zugleich mit dem Kill-Switch (@be._einzeln)
        self._naechster_datenversuch = 0.0
        self._gemeldet: dict[str, str] = {}      # Meldungstyp -> Tag, damit jede Meldung nur einmal am Tag kommt
        self._fehlt_seit: dict[str, int] = {}    # Ticker -> Durchlaeufe in Folge mit zu wenig Bestand beim Broker
        self._geprueft: dict[str, str] = {}      # Ticker -> Tag der letzten erfolgreichen Pruefung (ISIN, Waehrung)
        self._bargeld_ok: Optional[float] = None # freies Bargeld, als der Bestand zuletzt gestimmt hat

    # ------------------------------------------------------------------ Zustand und Meldungen
    @staticmethod
    def _datei():
        return be.JOURNAL_DB_FILE.parent / "etf_modus.json"

    def _speichern(self) -> None:
        # Ohne Sicherungskopie: Ein alter Stand waere gefaehrlich, er koennte eine schon gesendete Order noch einmal senden.
        state_file.schreiben(self._datei(), self.st, mit_sicherung=False)

    def _melden(self, art: str, titel: str, text: str, settings: dict) -> None:
        """Benachrichtigung, je Art hoechstens einmal am Tag."""
        heute = self._jetzt().date().isoformat()
        if self._gemeldet.get(art) == heute:
            return
        self._gemeldet[art] = heute
        logger.warning("%s: %s", titel, text)
        be.notify(f"Trading212-Bot: {titel}", text, enabled=settings.get("desktop_notifications_enabled", True))

    @staticmethod
    def _jetzt() -> datetime:
        return be.datetime.now(BERLIN)

    # ------------------------------------------------------------------ Kill-Switch
    def not_aus(self, settings: dict) -> list[str]:
        """Kill-Switch gedrueckt, und der Ausgang der letzten ETF-Order steht noch nicht fest: jetzt klaeren. Ein wartender Kauf
        wird storniert. Wurde doch gekauft, steht es danach im Journal und wird mitverkauft. Rueckgabe: Text, falls es offen bleibt."""
        for versuch in range(3):
            if self.e.dry_run or not self.st.get("absicht"):
                return []
            if versuch:
                be.time.sleep(3.0)
            try:
                self._absicht_klaeren({p.ticker: p for p in self.e.client.get_portfolio()}, settings, not_aus=True)
            except Exception:
                logger.warning("ETF-Modus: Kill-Switch, die letzte ETF-Order ist noch ungeklaert", exc_info=True)
        return self.offene_order_text()

    def offene_order_text(self) -> list[str]:
        a = self.st.get("absicht")
        return [f"{a['ticker']}: ETF-Order ({a['art']} {a['stueck']:g}) noch ungeklärt, bitte in der Trading-212-App prüfen"] if a else []

    # ------------------------------------------------------------------ Hauptablauf
    def tick(self, settings: dict, positions: list, free_cash: float, nur_verkaufen: bool) -> None:
        pos = {p.ticker: p for p in positions}
        jetzt = self._jetzt()
        heute = jetzt.date()

        if self._unlesbar:
            # Vielleicht war gerade eine Order unterwegs. Das weiss jetzt niemand mehr, also keine Kaeufe ohne einen Menschen.
            self.e._kaufsperre_setzen("ETF", "data/etf_modus.json war unlesbar. Bitte in der Trading-212-App prüfen, ob der "
                                      "ETF-Bestand zum Journal passt, dann data/order_unklar.json löschen.", art="bestand")
            self._melden("unlesbar", "ETF-Modus: Zustandsdatei unlesbar", "Der Bot kauft nichts, bis geprüft ist, ob der ETF-Bestand "
                         "zum Journal passt. Freigabe: data/order_unklar.json löschen.", settings)
            self._speichern()
            self._unlesbar, nur_verkaufen = False, True

        # 1) Offene Absicht klaeren, bevor irgendetwas Neues passiert
        if self.st.get("absicht"):
            self._absicht_klaeren(pos, settings)
            return

        # 2) Bestand pruefen
        if not self._bestand_pruefen(pos, free_cash, settings):
            return
        self._bargeld_ok = free_cash

        # 3) Plan fuer heute
        try:
            tak = taktik(str(settings.get("etf_taktik", "h1_bremse")))
            minute = jetzt.hour * 60 + jetzt.minute
            bis = min(_zeit(settings.get("etf_handel_bis", "17:00")), xetra_schluss(heute) - VOR_SCHLUSS_MIN)
            offen = xetra_offen(heute) and _zeit(settings.get("etf_handel_von", "09:15")) <= minute < bis
            ticker = {s: str((settings.get("etf_ticker") or {})[s]) for s in tak.etfs}
        except (KeyError, ValueError, AttributeError, TypeError) as exc:
            self._melden("einstellung", "ETF-Modus: Einstellung falsch", f"{type(exc).__name__}: {exc}. Es wird nicht gehandelt.", settings)
            return
        if not offen:
            return
        if self.st.get("tag") != heute.isoformat() and not self._planen(tak, heute, minute, settings):
            return
        if self.st.get("erledigt"):
            return

        # 4) Handeln, hoechstens eine Order je Durchlauf
        self._handeln(ticker, pos, free_cash, nur_verkaufen, settings)

    # ------------------------------------------------------------------ Plan
    def _planen(self, tak, heute: date, minute: int, settings: dict) -> bool:
        """Bildet das Ziel fuer heute. False = noch keine aktuellen Kurse, spaeter erneut."""
        if be.time.time() < self._naechster_datenversuch:
            return False
        try:
            schluss = {s: self._schlusskurse(s, heute, settings) for s in tak.signale}
            anteile, grund = tak.ziel(schluss)
        except (MarketDataError, ZuWenigDaten) as exc:
            self._naechster_datenversuch = be.time.time() + NEUER_DATENVERSUCH_S
            logger.warning("ETF-Modus: noch kein Ziel fuer heute (%s)", exc)
            if minute >= DATEN_BIS_UHR:
                self._melden("daten", "ETF-Modus: heute kein Handel",
                             f"Keine aktuellen Kurse ({exc}). Die Position bleibt, wie sie ist.", settings)
                self.st.update(tag=heute.isoformat(), ziel=None, grund=str(exc), schritte=[], erledigt=True)
                self._speichern()
            return False
        einsatz = min(max(float(settings.get("etf_einsatz_pct", 50.0)), 0.0), 100.0) / 100.0
        ziel = {s: a * einsatz for s, a in anteile.items()}
        if set(ziel) != set(tak.etfs) or not all(z >= 0 for z in ziel.values()) or not sum(ziel.values()) <= 1.0 + 1e-9:
            self._melden("taktik", "ETF-Modus: Taktik liefert Unsinn", f"{tak.key}: {ziel}. Es wird nicht gehandelt.", settings)
            return False
        self.st.update(tag=heute.isoformat(), ziel=ziel, grund=grund, schwelle=tak.schwelle * einsatz, schritte=None,
                       erledigt=False, versuche=0)
        self._speichern()
        logger.info("ETF-Modus: Ziel fuer %s: %s (%s, Einsatz %.0f %%)", heute, self._ziel_text(), grund, einsatz * 100)
        return True

    def _ziel_text(self) -> str:
        return ", ".join(f"{s} {z:.1%}" for s, z in (self.st.get("ziel") or {}).items()) or "keins"

    @staticmethod
    def _tageskurse(symbol: str, periode: str, heute: date, settings: dict) -> pd.Series:
        """Schlusskurse nur von abgeschlossenen Tagen. Die Kerze von heute (laeuft noch) faellt weg."""
        df = be.fetch_candles(symbol, "1d", periode, timeout_seconds=int(settings.get("market_data_timeout_seconds", 20)))
        c = df["close"].dropna()
        c = c[[t.date() < heute for t in c.index]]
        if c.empty:
            raise MarketDataError(f"{symbol}: keine Schlusskurse")
        return c

    def _schlusskurse(self, symbol: str, heute: date, settings: dict) -> pd.Series:
        """Kurse fuer das Signal. Der letzte Schluss muss vom letzten Handelstag sein, sonst wird nicht gerechnet. Auch nicht
        bei einem unmoeglichen Kurs unter den letzten: Aus denen folgt die Schwankung, ein einziger falscher Schluss wuerde
        fast alles verkaufen und kurz darauf zurueckkaufen."""
        c = self._tageskurse(symbol, "2y", heute, settings)
        letzter, soll = c.index[-1].date(), letzter_handelstag_vor(heute, symbol)
        if letzter != soll:
            raise MarketDataError(f"{symbol}: letzter Schluss ist vom {letzter}, erwartet {soll}")
        if not c.iloc[-26:].pct_change().abs().max() <= MAX_SIGNALSPRUNG:       # so herum gilt auch „nicht rechenbar“ als Fehler
            raise MarketDataError(f"{symbol}: unmoeglicher Kurssprung in den letzten 25 Tagen, vermutlich ein Datenfehler")
        return c

    # ------------------------------------------------------------------ Bestand
    def _lose(self, ticker: Optional[str] = None) -> list[dict]:
        """Offene Journal-Eintraege dieses Modus, aelteste zuerst. Jeder Kauf ist ein eigener Eintrag („Los“)."""
        alle = [dict(t) for t in self.e.journal.get_all_open_trades() if ist_etf_trade(t)]
        return sorted((t for t in alle if ticker in (None, t["ticker"])), key=lambda t: t["id"])

    def _stueck(self, ticker: str) -> float:
        return sum(float(t["quantity"]) for t in self._lose(ticker))

    @be._einzeln
    def _bestand_pruefen(self, pos: dict, free_cash: float, settings: dict) -> bool:
        """Vergleicht Journal und Broker. True = alles klar, weiterhandeln."""
        if self.e.dry_run:
            return True
        alles_klar = True
        for tk in sorted({t["ticker"] for t in self._lose()}):
            lose = self._lose(tk)
            journal = sum(float(t["quantity"]) for t in lose)
            broker = float(pos[tk].quantity) if tk in pos else 0.0
            if _voll(broker, journal):
                self._fehlt_seit.pop(tk, None)
                continue

            # Aktiensplit: andere Stueckzahl, aber derselbe eingesetzte Betrag. Bei Kauf oder Verkauf von Hand aendert er sich.
            faktor = broker / journal
            betrag_broker = broker * float(pos[tk].average_price or 0.0) if tk in pos else 0.0
            betrag_journal = sum(float(t["quantity"]) * float(t["entry_price"]) for t in lose)
            if not 0.67 < faktor < 1.5 and betrag_journal > 0 and abs(betrag_broker / betrag_journal - 1) < 0.05:
                for t in lose:
                    self.e.journal.scale_trade(t["id"], faktor)
                self._fehlt_seit.pop(tk, None)
                self._melden(f"split-{tk}", f"ETF-Modus: Aktiensplit {tk}",
                             f"Aus {journal:g} wurden {broker:g} Stück bei gleichem Einsatz. Das Journal ist angepasst.", settings)
                continue

            if broker > journal:
                self._fehlt_seit.pop(tk, None)
                if broker - journal > self.e._eigene_bestaende(settings).get(tk, 0.0) + 1e-4:      # nicht als eigene bestaetigt
                    self._melden(f"mehr-{tk}", f"ETF-Modus: fremde Stücke in {tk}",
                                 f"Beim Broker liegen {broker:g} Stück, im Journal {journal:g}. Der Bot verwaltet nur seine eigenen.", settings)
                continue

            # Beim Broker liegt WENIGER als im Journal. Erst nach 3 Durchlaeufen ernst nehmen (Aussetzer der Schnittstelle).
            alles_klar = False
            self._fehlt_seit[tk] = self._fehlt_seit.get(tk, 0) + 1
            if self._fehlt_seit[tk] < 3:
                continue
            fehlt = journal - broker
            kurs = self._letzter_kurs(tk)
            vorher = self._bargeld_ok if self._bargeld_ok is not None else self.st.get("bargeld")
            zufluss = free_cash - float(vorher) if vorher is not None else 0.0
            if zufluss < 0.5 * fehlt * kurs:
                # Stuecke weg, aber kein Geld gekommen: eher eine Stoerung als ein Verkauf. Nichts umbuchen, nicht handeln.
                self._melden(f"weg-{tk}", f"ETF-Modus: Bestand in {tk} unklar",
                             f"Im Journal {journal:g} Stück, beim Broker {broker:g}, aber kein Geldeingang. "
                             f"Der Bot handelt nicht, bis es wieder passt. Bitte in der App nachsehen.", settings)
                continue
            # Von Hand verkauft: Journal nachziehen und Kaeufe sperren. Der Mensch wollte raus, der Bot kauft nicht dagegen an.
            preis, quelle = (zufluss / fehlt, "kontostand") if abs(zufluss / (fehlt * kurs) - 1) < 0.2 else (kurs, "schaetzung")
            grund = f"In {tk} wurden {fehlt:g} Stück außerhalb des Bots verkauft. Der Bot kauft erst nach Freigabe wieder."
            self._verkauf_buchen(tk, fehlt, preis, "Abgleich: von Hand verkauft", None, quelle, settings)
            self.e._kaufsperre_setzen(tk, grund, art="bestand")
            self._fehlt_seit.pop(tk, None)
            self._melden(f"hand-{tk}", f"ETF-Modus: {tk} von Hand verkauft", f"{grund} Freigabe: data/order_unklar.json löschen.", settings)
        return alles_klar

    def _letzter_kurs(self, tk: str) -> float:
        lose = self._lose(tk)
        return float((self.e.state.last_signals.get(tk) or {}).get("price") or (lose[-1]["entry_price"] if lose else 0.0))

    # ------------------------------------------------------------------ Papier und Kurs pruefen
    def _papier_pruefen(self, symbol: str, tk: str, settings: dict) -> bool:
        """Ist der Ticker wirklich der gemeinte ETF, und handelt er in der Kontowaehrung? Einmal am Tag."""
        heute = self._jetzt().date().isoformat()
        if self._geprueft.get(tk) == heute:
            return True
        info = self.e.client.get_instrument_metadata(tk)
        if info is None:
            if self.e.client.known_tickers():
                self._melden("ticker", f"ETF-Modus: Ticker {tk} unbekannt", "Trading 212 kennt ihn nicht. Mit check_tickers.py suchen "
                             "und etf_ticker berichtigen. Es wird nicht gehandelt.", settings)
            else:
                logger.warning("ETF-Modus: Instrumentenliste gerade nicht abrufbar, naechster Versuch im naechsten Durchlauf")
            return False
        soll, ist = ISIN.get(symbol), str(info.get("isin") or "")
        if soll and ist and ist != soll:
            self._melden("isin", f"ETF-Modus: {tk} ist das falsche Papier", f"ISIN {ist} statt {soll}. Es wird nicht gehandelt.", settings)
            return False
        waehrung, konto = str(info.get("currencyCode") or "").upper(), self.e.client.get_account_currency()
        if waehrung and waehrung != konto:
            self._melden("waehrung", f"ETF-Modus: {tk} handelt in {waehrung}", f"Das Konto läuft in {konto}. Es wird nicht gehandelt.", settings)
            return False
        self._geprueft[tk] = heute
        return True

    def _kurs(self, symbol: str, tk: str, pos: dict, settings: dict) -> float:
        """Aktueller Kurs: vom Broker, wenn der ETF im Depot liegt, sonst von Yahoo (rund 15 Minuten alt)."""
        jetzt = self._jetzt()
        letzter_schluss = float(self._tageskurse(symbol, "1mo", jetzt.date(), settings).iloc[-1])
        kurs = float(getattr(pos.get(tk), "current_price", 0.0) or 0.0)
        if kurs <= 0:
            df = be.fetch_candles(symbol, "5m", "1d", timeout_seconds=int(settings.get("market_data_timeout_seconds", 20)))
            zeit = df.index[-1]
            zeit = zeit if zeit.tzinfo else zeit.tz_localize(BERLIN)
            alter = (pd.Timestamp(jetzt) - zeit).total_seconds() / 60.0
            if alter > MAX_KURSALTER_MIN:
                raise MarketDataError(f"{symbol}: letzter Kurs ist {alter:.0f} Minuten alt")
            kurs = float(df["close"].iloc[-1])
        if not kurs > 0 or abs(kurs / letzter_schluss - 1) > MAX_KURSSPRUNG:
            raise MarketDataError(f"{symbol}: Kurs {kurs:.2f} unplausibel (letzter Schluss {letzter_schluss:.2f})")
        return kurs

    # ------------------------------------------------------------------ Handeln
    def _handeln(self, ticker: dict[str, str], pos: dict, free_cash: float, nur_verkaufen: bool, settings: dict) -> None:
        # Naechster Schritt ist ein Kauf, Kaeufe ruhen aber: gar nicht erst Kurse laden.
        if self.st.get("schritte") and self.st["schritte"][0]["art"] == "KAUF" and nur_verkaufen:
            s = self.st["schritte"][0]
            self.e.state.set_signal(ticker[s["etf"]], "HOLD", f"{self.st['grund']} | Ziel {s['anteil']:.0%}, aber Käufe ruhen "
                                    f"(Pause, Tageslimit, Not-Aus oder Kaufsperre)", self._letzter_kurs(ticker[s["etf"]]), {})
            return
        if not all(self._papier_pruefen(s, tk, settings) for s, tk in ticker.items()):
            return
        try:
            kurse = {s: self._kurs(s, tk, pos, settings) for s, tk in ticker.items()}
        except MarketDataError as exc:
            logger.warning("ETF-Modus: kein brauchbarer Kurs, naechster Versuch im naechsten Durchlauf (%s)", exc)
            for tk in ticker.values():
                self.e.state.set_signal(tk, "SKIP", str(exc), self._letzter_kurs(tk), {})
            return

        stueck = {s: self._stueck(tk) for s, tk in ticker.items()}
        if self.e.dry_run:      # im Trockenlauf aendert sich das Bargeld beim Broker nicht, also selbst abziehen
            free_cash = max(0.0, free_cash - sum(float(t["quantity"]) * float(t["entry_price"]) for t in self._lose()))
        kapital = free_cash + sum(stueck[s] * kurse[s] for s in ticker)
        if kapital <= 0:
            return
        ist = {s: stueck[s] * kurse[s] / kapital for s in ticker}
        ziel = self.st["ziel"]
        for s, tk in ticker.items():
            self.e.state.set_signal(tk, "HOLD", f"{self.st['grund']} | Ziel {ziel[s]:.0%}, heute {ist[s]:.0%}", kurse[s],
                                    {"ziel_pct": round(ziel[s] * 100, 1), "ist_pct": round(ist[s] * 100, 1)})

        # Schritte einmal am Tag festlegen. Danach wird jeder Schritt hoechstens einmal ausgefuehrt.
        if self.st.get("schritte") is None:
            schwelle = float(self.st.get("schwelle", 0.05))
            schritte = []
            if any(abs(ziel[s] - ist[s]) > schwelle or (ziel[s] == 0.0 and stueck[s] > 0) for s in ticker):
                for s in sorted(ticker, key=lambda x: ziel[x] - ist[x]):          # groesster Verkauf zuerst
                    if ziel[s] != ist[s]:
                        schritte.append(dict(etf=s, art="KAUF" if ziel[s] > ist[s] else "VERKAUF", anteil=ziel[s]))
            self.st["schritte"] = schritte
            self._speichern()
            logger.info("ETF-Modus: %s | Ziel %s, heute %s, Schwelle %.0f Punkte -> %s", self.st["grund"], self._ziel_text(),
                        ", ".join(f"{s} {x:.1%}" for s, x in ist.items()), schwelle * 100,
                        ", ".join(f"{x['art']} {x['etf']}" for x in schritte) or "kein Handel")

        if not self.st["schritte"]:
            self._fertig()
            return
        # Die Menge entsteht erst jetzt, aus dem Bestand und dem Bargeld von diesem Moment.
        schritt = self.st["schritte"][0]
        s, tk = schritt["etf"], ticker[schritt["etf"]]
        fehlt = schritt["anteil"] * kapital - stueck[s] * kurse[s]                # in Euro, negativ = zu viel
        if schritt["art"] == "VERKAUF":
            alles = schritt["anteil"] == 0.0
            self._order("VERKAUF", s, tk, stueck[s] if alles else -fehlt / kurse[s], kurse[s], pos, free_cash, settings, alles)
            return
        if nur_verkaufen:
            return              # Anzeige kommt im naechsten Durchlauf (oben)
        reserve = 1.0 - float(settings.get("cash_safety_buffer_pct", 1.0)) / 100.0
        self._order("KAUF", s, tk, min(fehlt, free_cash * reserve) / kurse[s], kurse[s], pos, free_cash, settings)

    def _schritt_fertig(self) -> None:
        self.st.update(schritte=(self.st.get("schritte") or [])[1:], versuche=0, absicht=None)
        if not self.st["schritte"]:
            self._fertig()
        else:
            self._speichern()

    def _fertig(self) -> None:
        self.st.update(schritte=[], erledigt=True, absicht=None)
        self._speichern()
        logger.info("ETF-Modus: fuer heute fertig, Ziel %s", self._ziel_text())

    def _versuch_gescheitert(self, was: str, warum: str, settings: dict) -> None:
        """Zaehlt Fehlversuche. Nach MAX_VERSUCHE ist fuer heute Schluss, morgen wird neu geplant."""
        self.st["absicht"] = None
        self.st["versuche"] = int(self.st.get("versuche") or 0) + 1
        logger.warning("ETF-Modus: %s gescheitert (%s), Versuch %d von %d", was, warum, self.st["versuche"], MAX_VERSUCHE)
        if self.st["versuche"] >= MAX_VERSUCHE:
            self.st.update(schritte=[], erledigt=True)
            self._melden("gescheitert", f"ETF-Modus: {was} klappt nicht", f"{warum} Für heute ist Schluss, morgen neuer Versuch.", settings)
        self._speichern()

    # ------------------------------------------------------------------ Order senden
    @be._einzeln
    def _order(self, art: str, symbol: str, tk: str, stueck: float, kurs: float, pos: dict, free_cash: float, settings: dict,
               alles: bool = False) -> None:
        verkauf, p = art == "VERKAUF", pos.get(tk)
        if alles and p is not None and _voll(float(p.quantity), stueck):
            stueck = float(p.quantity)                  # alles verkaufen: genau so viel, wie der Broker als Bestand nennt
        stueck = self.e.client.menge_abrunden(tk, stueck)
        if stueck <= 0 or stueck * kurs < max(MINDESTWERT, float(settings.get("swing_min_order_value", 2.0))):
            text = f"{art} {tk} entfällt: {stueck:g} Stück zu {kurs:.2f} ({self.e.client.erlaubte_stellen(tk)} Nachkommastellen erlaubt)."
            if verkauf:
                logger.info("ETF-Modus: Rest zu klein zum Verkaufen. %s", text)      # bleibt einfach liegen, kein Grund zu stoeren
            else:
                self._melden("zu-klein", "ETF-Modus: Order zu klein", text, settings)
            self._schritt_fertig()
            return
        if self.e._stop_event.is_set():                 # Kill-Switch gedrueckt, waehrend Kurse geladen wurden: Der verkauft alles
            return
        a = dict(symbol=symbol, ticker=tk, art=art, stueck=stueck, kurs=kurs, zeit=be.time.time(), order_id=None, unklar=False,
                 vorher=float(p.quantity) if p else 0.0,                      # Bestand beim Broker vor der Order
                 einstand=float(p.average_price or 0.0) if p else 0.0,        # Durchschnittskurs vor der Order
                 journal_vorher=self._stueck(tk), bargeld=free_cash,
                 grund=self.st["grund"], ziel=self.st["ziel"][symbol])
        self.st["absicht"] = a
        self._speichern()                               # MUSS vor dem Senden auf der Platte sein
        if self.e.dry_run:
            self._buchen(stueck, kurs, "dry_run", settings)
            return
        try:
            if not verkauf:
                self.e._kauf_noch_erlaubt()             # gerade eben pausiert? Dann OrderNotSentError
            order = self.e.client.place_market_order(tk, -stueck if verkauf else stueck)
        except OrderNotSentError as exc:                # sicher nichts beim Broker: naechster Durchlauf versucht es neu
            logger.warning("ETF-Modus: %s %s nicht gesendet (%s)", art, tk, exc)
            self.st["absicht"] = None
            self._speichern()
            return
        except OrderStatusUnknownError as exc:
            a["unklar"] = True
            self._speichern()
            text = "Die Antwort von Trading 212 fehlte. Der Bot sieht jede Minute nach, was daraus wurde, und handelt so lange nicht."
            if not verkauf:
                self.e._kaufsperre_setzen(tk, str(exc))              # keine Kaeufe, bis der Ausgang feststeht (siehe _sperre_loesen)
                text += " Bleibt es länger als 6 Stunden offen, kommt eine Erinnerung."
            self._melden(f"unklar-{art}", f"ETF-Modus: {art} {tk} unklar", text, settings)
            return
        except Trading212ApiError as exc:                             # eindeutig abgelehnt: nichts passiert
            self._versuch_gescheitert(f"{art} {tk}", f"Trading 212 lehnt ab: {exc}.", settings)
            return
        a["order_id"] = order.order_id
        a["stueck"] = stueck = abs(order.menge) or stueck             # evtl. auf die erlaubten Nachkommastellen gekuerzt
        self._speichern()

        # Auf die neue Position warten. Kommt sie nicht, klaert das der naechste Durchlauf (_absicht_klaeren).
        for _ in range(NACHSEHEN):
            be.time.sleep(3.0)
            try:
                p = self.e.client.get_position(tk)
            except Exception as exc:
                logger.warning("ETF-Modus: Position %s gerade nicht abrufbar: %s", tk, exc)
                continue
            if _voll(self._bewegt(a, p), stueck):
                self._buchen(stueck, *self._ausfuehrungskurs(a, p, stueck), settings)
                return
            if self.e._stop_event.is_set():             # Kill-Switch gedrueckt: nicht weiter warten, er klaert es (not_aus)
                break
        logger.warning("ETF-Modus: %s %s noch nicht in der Position zu sehen, der naechste Durchlauf klaert es", art, tk)

    @staticmethod
    def _bewegt(a: dict, p) -> float:
        """So viele Stueck sind seit dem Senden der Order dazugekommen (Kauf) bzw. weggegangen (Verkauf)."""
        jetzt = float(p.quantity) if p is not None else 0.0
        return (jetzt - a["vorher"]) * (-1 if a["art"] == "VERKAUF" else 1)

    def _ausfuehrungskurs(self, a: dict, p, stueck: float) -> tuple[float, str]:
        """Echter Kurs der Order: aus der Order-Historie, sonst aus der Aenderung von Durchschnittskurs (Kauf) oder Kontostand
        (Verkauf) gerechnet, zuletzt der Kurs vor der Order."""
        kauf = a["art"] == "KAUF"
        kurs, quelle = self.e._sell_fill_price(a.get("order_id"), a["ticker"], stueck, None if kauf else a["bargeld"], a["kurs"])
        if quelle == "schaetzung" and kauf and p is not None and p.average_price and float(p.quantity) > a["vorher"]:
            gerechnet = (float(p.quantity) * float(p.average_price) - a["vorher"] * a["einstand"]) / (float(p.quantity) - a["vorher"])
            if abs(gerechnet / a["kurs"] - 1) < 0.05:
                return gerechnet, "broker"
        return kurs, quelle

    # ------------------------------------------------------------------ Offene Absicht klaeren
    @be._einzeln
    def _absicht_klaeren(self, pos: dict, settings: dict, not_aus: bool = False) -> None:
        """Eine Order wurde gesendet (oder sollte gerade gesendet werden), ist aber noch nicht gebucht. Grund: Absturz,
        Neustart, verlorene Antwort oder langsame Ausfuehrung. Es zaehlt, was der Broker sagt: erst der Bestand, dann die
        offenen Orders, dann die Order-Historie."""
        a = self.st["absicht"]
        tk, was, p = a["ticker"], f"{a['art']} {a['ticker']}", pos.get(a["ticker"])
        bewegt, alter = self._bewegt(a, p), be.time.time() - float(a["zeit"])
        if _voll(bewegt, a["stueck"]):
            logger.warning("ETF-Modus: %s wurde beim Broker ausgefuehrt und wird jetzt gebucht", was)
            self._buchen(a["stueck"], *self._ausfuehrungskurs(a, p, a["stueck"]), settings)
            return
        if alter < ABSICHT_FRIST_S and not not_aus:
            return
        try:
            wartet = [o for o in self.e.client.get_open_orders() or [] if self._ist_unsere(o, a)]
            if wartet and not_aus and a["art"] == "KAUF":
                self.e.client.cancel_order(str(wartet[0]["id"]))      # was daraus wurde, zeigt der naechste Versuch
        except Exception as exc:
            logger.warning("ETF-Modus: offene Orders nicht abrufbar (%s), Klaerung im naechsten Durchlauf", exc)
            return
        if wartet:
            if not not_aus:
                self._melden("order-offen", f"ETF-Modus: {was} wartet noch", "Die Order liegt bei Trading 212 und ist noch nicht ausgeführt.", settings)
            return
        try:
            ausgang = self._laut_historie(a)
        except Exception as exc:               # ohne Historie wird nichts geschlossen und nichts neu gesendet
            logger.warning("ETF-Modus: Order-Historie nicht abrufbar (%s), Klaerung im naechsten Durchlauf", exc)
            if alter >= HISTORIE_FRIST_S:
                self._melden("historie", f"ETF-Modus: {was} noch ungeklärt", "Trading 212 zeigt die Order-Historie gerade nicht. "
                             "Der Bot handelt erst wieder, wenn der Ausgang der letzten Order feststeht.", settings)
            return
        if ausgang is None and alter < HISTORIE_FRIST_S:
            return                             # noch nirgends zu sehen: weiter warten

        # Steht die Order in der Historie, gilt deren Menge (auch ein Teil).
        if ausgang is not None and ausgang.menge > 1e-6:
            a["order_id"] = ausgang.order_id
            if not _voll(ausgang.menge, a["stueck"]):
                logger.warning("ETF-Modus: %s nur teilweise ausgefuehrt (%g von %g)", was, ausgang.menge, a["stueck"])
            self._buchen(ausgang.menge, *self._ausfuehrungskurs(a, p, ausgang.menge), settings)
            return
        if a["art"] == "KAUF" and a["unklar"] and ausgang is None and self.e._order_unklar_lesen() is not None:
            return                             # gesperrt, bis ein Mensch nachgesehen hat
        warum = ("Trading 212 hat die Order storniert oder abgelehnt." if ausgang is not None else
                 "Die Order ist bei Trading 212 nicht zu finden, der Bestand ist unverändert.")
        self._sperre_loesen(a)
        if a["unklar"]:
            self._melden(f"klar-{a['art']}", f"ETF-Modus: {was} geklärt", f"{warum} Der Bot versucht es noch einmal.", settings)
        self._versuch_gescheitert(was, warum, settings)

    @staticmethod
    def _gesucht(a: dict) -> dict:
        """Titel und Menge, wie der Broker sie fuehrt (Verkaeufe mit Minuszeichen)."""
        return {"ticker": a["ticker"], "quantity": a["stueck"] * (-1 if a["art"] == "VERKAUF" else 1)}

    def _ist_unsere(self, o, a: dict) -> bool:
        """Ist diese offene Order beim Broker unsere? Ohne Order-ID (Antwort verloren) zaehlen Titel, Menge und Richtung. Die Zeit
        nicht, die Uhren koennen verschieden gehen. Im Zweifel gilt sie als unsere: Dann wird gewartet statt neu gesendet."""
        if not isinstance(o, dict):
            return False
        if a["order_id"]:
            return str(o.get("id")) == str(a["order_id"])
        return Trading212Client._order_matches(o, str(o.get("type") or "").upper(), self._gesucht(a), 0.0) != "no"

    def _laut_historie(self, a: dict) -> Optional[OrderAusgang]:
        """Was laut Order-Historie aus der Order wurde. None = steht dort (noch) nicht. Wirft, wenn sie nicht abrufbar ist."""
        if a["order_id"]:
            return order_ausgang(self.e.client, order_id=a["order_id"])
        g = self._gesucht(a)
        return order_ausgang(self.e.client, ticker=g["ticker"], menge=g["quantity"], seit=float(a["zeit"]) - 5, bis=float(a["zeit"]) + 600)

    def _sperre_loesen(self, a: dict) -> None:
        """Der Ausgang dieses Kaufs steht jetzt fest. Stammt die Kaufsperre von ihm, hebt der Bot sie selbst auf."""
        info = self.e._order_unklar_lesen() if a["art"] == "KAUF" and a["unklar"] else None
        if info and info.get("ticker") == a["ticker"] and info.get("art") == "kauf_unklar":
            self.e._kaufsperre_loesen()
            logger.warning("ETF-Modus: Ausgang von %s %s geklaert, Kaufsperre aufgehoben", a["art"], a["ticker"])

    # ------------------------------------------------------------------ Buchen
    def _buchen(self, stueck: float, preis: float, quelle: str, settings: dict) -> None:
        """Traegt die ausgefuehrte Order ins Journal ein, genau einmal. Stuerzt der Bot zwischen Journal und Zustandsdatei
        ab, wird beim naechsten Mal nur noch gebucht, was im Journal fehlt."""
        a = self.st["absicht"]
        kauf = a["art"] == "KAUF"
        grund = f"{KENNUNG} {a['ziel']:.0%}: {a['grund']}"
        schon = (self._stueck(a["ticker"]) - a["journal_vorher"]) * (1 if kauf else -1)
        offen = stueck - max(schon, 0.0)
        if not kauf and a["vorher"] - stueck <= 1e-6:
            offen = self._stueck(a["ticker"])  # beim Broker ist nichts mehr da, also auch kein Rest hinter dem Komma im Journal
        if offen > 1e-6:
            if kauf:
                self.e.journal.log_entry(ticker=a["ticker"], yf_symbol=a["symbol"], quantity=offen, entry_price=preis, entry_reason=grund,
                                         stop_loss=0.0, take_profit=0.0, t212_entry_order_id=a["order_id"], signal_price=a["kurs"])
            else:
                self._verkauf_buchen(a["ticker"], offen, preis, grund, a["order_id"], quelle, settings)
        logger.info("ETF-Modus: %s %s x%g @ %.4f (%s), Kurs aus: %s", a["art"], a["ticker"], stueck, preis, a["grund"], quelle)
        self.st["bargeld"] = a["bargeld"] + (-1 if kauf else 1) * stueck * preis
        self._bargeld_ok = None                # erst der naechste Durchlauf kennt das neue Bargeld
        self._schritt_fertig()
        self._sperre_loesen(a)
        be.notify(f"Trading212-Bot: {'Kauf' if kauf else 'Verkauf'} {a['ticker']}", f"{stueck:g} Stück zu {preis:.2f} | {grund}",
                  enabled=settings.get("desktop_notifications_enabled", True))

    def _verkauf_buchen(self, tk: str, stueck: float, preis: float, grund: str, order_id: Optional[str], quelle: str,
                        settings: dict) -> None:
        """Schliesst Journal-Eintraege, aelteste zuerst. Ein Eintrag wird geteilt, wenn nur ein Teil verkauft ist."""
        rest = stueck
        for los in self._lose(tk):
            if rest <= 1e-6:
                break
            menge = float(los["quantity"])
            if menge > rest + 1e-6:
                los = {**los, "id": self.e.journal.split_trade(los["id"], rest), "quantity": rest}
                menge = rest
            self.e._close_in_journal(los, tk, preis, grund, order_id, settings, signal_price=preis, price_source=quelle)
            rest -= menge
