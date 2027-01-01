"""
ETF-Modus (strategy_mode = "etf"): stellt einmal am Tag den Anteil eines ETF auf das Ziel einer Taktik.

IDEE
  Die Taktik (app/strategy/etf_ziel.py) sagt: „ein Drittel des Kapitals gehoert in den Nasdaq-ETF“.
  Dieses Modul vergleicht das mit dem, was der Bot besitzt, und kauft oder verkauft die Differenz.

ABLAUF je Durchlauf der Engine (jede Minute)
  1. Ist der Ausgang einer eigenen Order noch offen (Absicht gespeichert, Buchung fehlt)? Zuerst klaeren, sonst nichts tun.
  2. Passt der Bestand im Journal zum Bestand beim Broker? Einmal nach jedem Start vorher: Kennt der Bot alle seine Verkaeufe?
  3. Plan fuer heute: Ziel aus den Schlusskursen bis zum letzten Handelstag, daraus eine feste Liste von Schritten.
  4. Im Handelsfenster (Xetra, 09:15 bis 17:00, an kurzen Tagen bis 30 Minuten vor Schluss) hoechstens EINE Order je
     Durchlauf. Verkaeufe zuerst. Gehandelt wird nur, wenn das Konto um mehr als die Schwelle der Taktik vom Ziel abweicht.
     Ist das Ziel 0, wird immer alles verkauft.
  5. Alle Schritte erledigt: fuer heute fertig. Ist das Fenster vorbei und der Plan nicht erledigt, kommt eine Meldung.

SICHERHEIT
  - Nie zwei Orders fuer dasselbe: Vor dem Senden wird die Absicht in data/etf_modus.json gespeichert. Nach einem
    Absturz oder einer verlorenen Antwort zaehlt, was beim Broker wirklich liegt (Bestand, offene Orders, Order-Historie),
    nicht was der Bot glaubt. „Nirgends zu finden“ heisst nicht „nichts passiert“: Dieselbe Order geht am selben Tag nie
    noch einmal raus, erst am naechsten entscheidet der Bestand. Ist die Datei unlesbar, kauft der Bot nichts, bis ein
    Mensch nachgesehen hat.
  - Der Bot verwaltet nur Stuecke, die in seinem Journal stehen. Was ein Mensch in data/eigene_bestaende.json als seines
    eingetragen hat, fasst er nie an. Liegt mehr da, als beides erklaert, kauft er nichts (siehe BotEngine._bestand_pruefen).
  - Pause, Tagesverlust-Grenze, Not-Aus oder Kaufsperre aktiv: Es wird nur noch verkauft, nie gekauft. Fehlen Stuecke und wartet der
    Bot auf die Antwort des Menschen, verkauft er nur, was sicher seins ist (siehe _sicher_seine).
  - Kill-Switch: siehe not_aus. Auch seine Verkaeufe stehen vorher in der Zustandsdatei. Werden sie erst spaeter ausgefuehrt
    (Boerse zu), bucht der Bot sie nach dem naechsten Start.
  - Kurse veraltet oder unplausibel, falsche ISIN, falsche Waehrung: kein Handel. Ein Tag Verzug kostet fast nichts.
  - Kein Hebel: Der Einsatz ist auf etf_einsatz_pct des Bot-Kapitals begrenzt, hoechstens 100 %.
  - Mit echtem Geld handelt der Modus nur, wenn zusaetzlich etf_echtgeld auf true steht.
  - Es gibt keinen Stop beim Broker. Das gehoert zur Taktik. Die Begrenzung ist der Einsatz.

Bot-Kapital = freies Bargeld + Wert der ETF-Stuecke im Journal.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd

from app import bot_engine as be          # Uhr, Kursabruf, Meldungen und Pfade wie in der Engine (in Tests ersetzbar)
from app import state_file
from app.kalender import handelstage, letzter_handelstag_vor, xetra_offen, xetra_schluss
from app.market_data import MarketDataError
from app.strategy.etf_ziel import ISIN, KENNUNG, ZuWenigDaten, ist_etf_trade, taktik
from app.trading212_client import (OrderAusgang, OrderNotSentError, OrderStatusUnknownError, Trading212ApiError,
                                   Trading212Client, order_ausgang, orders_laut_historie, von_mensch, zahl)

logger = logging.getLogger("etf_modus")

BERLIN = ZoneInfo("Europe/Berlin")
NACHSEHEN = 6                   # so oft wird direkt nach einer Order nach der neuen Position gesehen (rund alle 5 Sekunden)
ABSICHT_FRIST_S = 120           # danach wird in offenen Orders und Order-Historie nachgesehen
HISTORIE_FRIST_S = 600          # so lange muss eine Order in Bestand, offenen Orders und Historie fehlen, bis sie als verschwunden gilt
MIN_BLICKE = 5                  # ... und so oft muss der Bot seit seinem Start vergeblich nach ihr gesucht haben
VERSCHWUNDEN_S = 12 * 3600      # so lange nach ihrem letzten Lebenszeichen entscheidet fruehestens der Bestand, siehe _noch_abwarten
UHR_SPIELRAUM_S = 120           # so weit duerfen die Uhren von Rechner und Broker auseinanderliegen
FRAGE_NACH = 10                 # fehlen Stuecke ohne Erklaerung, fragt der Bot nach so vielen Durchlaeufen den Menschen
OHNE_ID_TAGE = 3                # so lange wird die ID einer gebuchten Order nachgetragen, deren Antwort verloren ging
UEBERNOMMEN = "Abgleich: Bestand aus dem Depot übernommen"      # Grund im Journal: Der Mensch hat bestaetigt, dass das Depot stimmt
VON_HAND = "Abgleich: von Hand verkauft"      # Grund im Journal: Ein Mensch hat Stuecke des Bots verkauft
KILL_RUNDEN = 3                 # so oft versucht der Kill-Switch, den Rest zu verkaufen
KILL_GEDULD_S = 40              # so lange sieht er noch nach, ob Stuecke auftauchen, die Historie oder Depot erst spaeter zeigen
KILL_BLICKE = 3                 # fehlt ein Titel im Depot, muss das der Kill-Switch so oft nacheinander sehen (sonst MIN_BLICKE)
VOR_SCHLUSS_MIN = 30            # so lange vor Handelsschluss geht keine Order mehr raus
NEUER_DATENVERSUCH_S = 600      # Kurse noch nicht da: alle 10 Minuten neu versuchen
XETRA_AUF = 9 * 60              # vorher geht keine Order raus, egal was in etf_handel_von steht
MAX_KURSSPRUNG = 0.15           # Kurs weicht mehr vom letzten Schluss ab: Datenfehler vermuten, nicht handeln
MAX_KURSSPRUNG_YAHOO = 0.07     # dasselbe, wenn der Kurs nur von Yahoo kommt: Ein falscher machte den Kauf entsprechend zu gross
MAX_AUSREISSER = 0.02           # so weit darf er von der Mitte der letzten fuenf Kerzen weg sein (gemessen: hoechstens 1,5 % in vier Wochen)
MAX_KURSFEHLER = 0.02           # lief ein Kauf so weit neben dem Kurs, mit dem der Bot gerechnet hat, sagt er Bescheid
MAX_SIGNALSPRUNG = 0.20         # dasselbe fuer die Schlusskurse des Index (groesster echter Tagessprung seit 1990: 18,8 %)
MAX_LUECKE = 5                  # so viele Handelstage duerfen unter den Schlusskursen fehlen (ausserordentliche Schliessungen)
LUECKE_BIS_UHR = 12              # fehlt einer der letzten 21 Schlusskurse, wird bis mittags neu versucht (siehe _gepruefte_kurse)
ZWEITE_QUELLE = {"^NDX": "fred:NASDAQ100"}      # dieselben Schlusskurse noch einmal, von der US-Notenbank (siehe _schlusskurse)
ZWEITE_QUELLE_S = 10            # so lange wartet der Bot hoechstens auf sie
OHNE_ZWEITE_TAGE = 5            # taugt sie an so vielen Handelstagen in Folge nicht, kommt eine Meldung, nach den naechsten fuenf wieder
MAX_QUELLENABSTAND = 0.002      # so weit duerfen zwei Schlusskurse vom selben Tag auseinanderliegen (gemessen seit 2010: hoechstens 0,09 %)
MINDESTWERT = 1.0               # kleinste Order bei Trading 212 in Euro (gemessen 2026-12-27)
GENAU = 1e-5                    # weniger Stueck lassen sich nicht handeln: Bis hierhin sind zwei Bestaende gleich
MAX_KURSALTER_MIN = 45          # Yahoo liefert Xetra rund 15 Minuten verzoegert
MAX_VERSUCHE = 3                # so oft darf derselbe Schritt am Tag scheitern
NOTVERKAUF = "Kill-Switch: Notfall-Liquidation"
FREIGABE = "Danach data/order_unklar.json löschen."


def _zeit(text: str) -> int:
    """„09:15“ -> Minuten seit Mitternacht."""
    h, m = str(text).split(":")
    return int(h) * 60 + int(m)


def _voll(bewegt: float, stueck: float) -> bool:
    """Hat sich der Bestand um die bestellte Menge bewegt? Verglichen wird mit der ORDER, nicht mit dem Bestand:
    Sonst ginge eine kleine Order auf einem grossen Bestand als „ausgefuehrt“ durch."""
    return abs(bewegt - stueck) <= max(1e-6, 0.002 * abs(stueck))


def _vollstaendig(a) -> bool:
    """Hat eine gespeicherte Absicht alles, was zum Klaeren noetig ist? (Datei von Hand bearbeitet, andere Version des Bots)"""
    return (isinstance(a, dict) and a.get("art") in ("KAUF", "VERKAUF") and bool(a.get("ticker")) and {"order_id", "unklar", "grund"} <= a.keys()
            and all(zahl(a.get(f)) is not None for f in ("stueck", "kurs", "zeit", "vorher", "einstand", "journal_vorher", "ziel")))


class EtfModus:
    def __init__(self, engine: "be.BotEngine"):
        self.e = engine
        zustand, self.st = state_file.lesen(self._datei())
        notverkauf, frei = self.st.get("notverkauf") or [], self.st.get("freigabe") or {}
        offen = [self.st.get("absicht"), *(notverkauf if isinstance(notverkauf, list) else [notverkauf])]
        orders_ok = zustand != state_file.KAPUTT and all(a is None or _vollstaendig(a) for a in offen)
        frei_ok = isinstance(frei, dict) and all(isinstance(x, list) and len(x) == 2 for x in frei.values())      # siehe _freigabe_fehlt
        self._unlesbar = not (orders_ok and frei_ok)      # siehe tick
        if not orders_ok:
            self.st.update(absicht=None, notverkauf=[])
        if not frei_ok:
            self.st["freigabe"] = None
        self._order_lock = engine._order_lock    # dieselbe Sperre wie in der Engine: nie zugleich mit dem Kill-Switch (@be._einzeln)
        self._naechster_datenversuch = 0.0
        self._gemeldet: dict[str, str] = {}      # Meldungstyp -> Tag, damit jede Meldung nur einmal am Tag kommt
        self._fehlt_seit: dict[str, tuple[int, float]] = {}      # Ticker -> (Durchlaeufe in Folge mit derselben Fehlmenge, Fehlmenge)
        self._mehr: dict[str, tuple[tuple[float, float, float], int, float]] = {}      # Ticker -> (Zahlen, so oft gesehen, naechster Blick), siehe _mehr_da
        self._geduldet: dict[str, float] = {}    # Ticker -> winzige Fehlmenge, zu der nirgends ein Verkauf zu finden war (siehe _fehlbestand)
        self._stimmte: dict[str, float] = {}     # Ticker -> wann Journal und Depot zuletzt genau zusammenpassten, nach der Uhr von Trading 212
        self._sicher: dict[str, float] = {}      # Es fehlen Stuecke, und der Bot hat gefragt: Ticker -> so viele gehoeren auf jeden Fall ihm
        self._aufgegeben: dict[str, tuple[float, bool]] = {}     # Ticker -> (Stueck, liegen dort auch fremde?), siehe _not_bericht
        self._geprueft: dict[str, str] = {}      # Ticker -> Tag der letzten erfolgreichen Pruefung (ISIN, Waehrung)
        self._vergeblich: dict[tuple[float, str], tuple[int, float]] = {}      # (Sendezeit der Order, was) -> (Blicke, letzter), siehe _blicke
        self._durchgesehen = False               # schon nach vergessenen Verkaeufen gesucht? (siehe _vergessene_suchen)
        self._suche_haengt = ""                  # woran das liegt, wenn die Suche noch nicht fertig ist
        self._im_fenster = ""                    # Tag, an dem der Bot zuletzt im Handelsfenster lief (siehe _feierabend)
        self._hindernis = ""                     # was heute zuletzt im Weg stand
        self._ruht = ""                          # warum Kaeufe ruhen, wenn der Grund nicht aus der Engine kommt
        self._herkunft = ""                      # Zusatz zum Grund des Ziels, wenn die Kurse nicht von Yahoo kamen (siehe _schlusskurse)
        self._vergessene_order: dict[str, float] = {}           # Ticker -> wann zuletzt eine beim Broker lag, siehe _wartet_schon
        self._gebucht: list[tuple[float, str, float]] = []      # die letzten Orders: (wann gebucht, Ticker, Stueck: Kauf +, Verkauf -), siehe _neue_absicht

    # ------------------------------------------------------------------ Zustand und Meldungen
    @staticmethod
    def _datei():
        return be.JOURNAL_DB_FILE.parent / "etf_modus.json"

    def _speichern(self, pflicht: bool = True) -> None:
        """pflicht = False: Der Kill-Switch verkauft auch dann, wenn die Platte voll ist."""
        try:      # Ohne Sicherungskopie: Ein alter Stand waere gefaehrlich, er koennte eine schon gesendete Order noch einmal senden.
            state_file.schreiben(self._datei(), self.st, mit_sicherung=False)
        except Exception:
            if pflicht:
                raise
            logger.exception("etf_modus.json nicht schreibbar.")

    def _offene(self) -> list[dict]:
        """Gesendete Orders, deren Ausgang noch nicht gebucht ist: hoechstens eine aus dem normalen Ablauf, dazu die des Kill-Switch."""
        return [a for a in (self.st.get("absicht"), *(self.st.get("notverkauf") or [])) if a]

    def unterwegs(self) -> dict[str, float]:
        """{Titel: Stueck in Verkaeufen, die gesendet, aber noch nicht gebucht sind}"""
        summe: dict[str, float] = {}
        for a in self._offene():
            stueck = (a.get("ausgefuehrt") or [a["stueck"]])[0]      # steht der Ausgang fest, gilt der, evtl. ist es nur ein Teil
            summe[a["ticker"]] = summe.get(a["ticker"], 0.0) + (stueck if a["art"] == "VERKAUF" else 0.0)
        for tk in summe:
            try:
                journal = self._stueck(tk)
            except Exception:                      # Journal unlesbar: Dann gilt der gemerkte Bestand, und der ist von davor (siehe _not_bestand)
                continue
            for a in (a for a in self._offene() if a["ticker"] == tk):
                schon = self._schon_eingetragen(a, journal)
                journal -= schon
                summe[tk] += min(schon, 0.0)
        return summe

    @staticmethod
    def _schon_eingetragen(a: dict, journal: float) -> float:
        """So viel von dieser offenen Order steht schon im Journal (Kauf +, Verkauf -), obwohl sie noch nicht abgehakt ist: Es fiel genau dazwischen
        aus, oder das Programm endete dort. Beim Abhaken zaehlt _buchen bei den uebrigen offenen Orders die ganze Order dazu."""
        richtung, menge = 1 if a["art"] == "KAUF" else -1, (a.get("ausgefuehrt") or [a["stueck"]])[0]
        return richtung * min(max((journal - a["journal_vorher"]) * richtung, 0.0), menge)

    def _melden(self, art: str, titel: str, text: str, settings: dict) -> None:
        """Benachrichtigung, je Art hoechstens einmal am Tag."""
        heute = self._jetzt().date().isoformat()
        if self._gemeldet.get(art) == heute:
            return
        self._gemeldet[art] = heute
        logger.warning("%s: %s", titel, text)
        be.notify(f"Trading212-Bot: {titel}", text, enabled=settings.get("desktop_notifications_enabled", True))

    def _sperren(self, tk: str, grund: str) -> bool:
        """Kaeufe sperren, bis ein Mensch data/order_unklar.json loescht. False = nicht gespeichert, oder es gilt schon eine Sperre aus
        anderem Grund. Die bleibt, wie sie ist. Eine eigene zu diesem Titel bekommt den neuen Text. Auch die wegen unbekannter Stuecke
        weicht: Liegen die noch da, wenn der Mensch die Datei loescht, sperrt die Engine von selbst wieder (BotEngine._bestand_pruefen)."""
        info = self.e._order_unklar_lesen()
        if info is not None and info.get("art") != "bestand" and (info.get("art"), info.get("ticker")) != ("etf", tk):
            return False
        return self.e._kaufsperre_setzen(tk, grund, art="etf")

    def _freigabe_fehlt(self, settings: dict) -> bool:
        """Ein Mensch hat Stuecke des Bots verkauft, und der hat versprochen, erst nach Freigabe wieder zu kaufen. Das steht in
        st["freigabe"]: {Titel: [Text, steht in der Sperrdatei?]}. Fehlt die Datei danach, hat der Mensch sie geloescht und damit
        freigegeben. Stand dort bisher eine andere Sperre, die der Bot auch selbst loest, oder liess sie sich nicht speichern, sagt ihr
        Fehlen nichts: Dann kommt die eigene jetzt hinein. True = noch nicht freigegeben, also keine Kaeufe."""
        offen = self.st.get("freigabe")
        if not isinstance(offen, dict) or not offen:
            return False
        info, vorher = self.e._order_unklar_lesen(), dict(offen)
        for tk, (text, steht) in vorher.items():
            if info is None and steht:
                del offen[tk]
            elif info is None:
                offen[tk] = [text, self._sperren(tk, text)]
                self._melden(f"freigabe-{tk}", "ETF-Modus: Käufe bleiben gesperrt", text, settings)
                info = self.e._order_unklar_lesen()
            elif info.get("art") == "etf" and not steht:      # so eine loest nur der Mensch, oder der Bot denkt dabei an diese hier
                offen[tk] = [text, self.e._order_unklar_datei().exists()]
        if offen != vorher:
            self._speichern(pflicht=False)
        return bool(offen)

    def _frage_offen(self, tk: str) -> bool:
        """Wartet der Bot zu diesem Titel auf den Menschen? Der antwortet, indem er die Sperrdatei loescht. Eine unlesbare zaehlt nicht."""
        info = self.e._order_unklar_lesen()
        return info is not None and ("art" not in info or (info["art"], info.get("ticker")) == ("etf", tk))

    @be._einzeln
    def freigabe_merken(self, settings: dict) -> None:
        """Hat der Mensch auf die Frage nach fehlenden Stuecken geantwortet, also die Sperrdatei geloescht? Dann gleich merken, wie viele eigene
        dabei in seiner Datei stehen. Der Aufruf kommt vor der ersten Abfrage jedes Durchlaufs, denn er antwortet auch, wenn Trading 212 gerade
        ausfaellt. Handelt er danach noch einmal, passen die Zahlen nicht mehr zu seiner Antwort, und der Bot fragt neu. Sonst hielte er am Ende
        des Ausfalls die Datei von dann fuer die Antwort und truege zu viel oder zu wenig aus."""
        tk = self.st.get("frage")
        if tk and zahl(self.st.get("frage_eigene")) is None and not self._frage_offen(tk):
            self.st["frage_eigene"] = self.e._eigene_bestaende(settings).get(tk, 0.0)
            self._fehlt_seit.pop(tk, None)         # von vorn zaehlen, siehe _fehlbestand
            self._speichern(pflicht=False)

    @staticmethod
    def _jetzt() -> datetime:
        return be.datetime.now(BERLIN)

    def _dort(self) -> float:
        """Wie spaet ist es bei Trading 212? Danach laufen die Fristen offener Orders: Die Uhr hier kann falsch gehen und inzwischen gestellt sein."""
        return be.time.time() + (getattr(self.e.client, "uhr_abstand", None) or 0.0)

    # ------------------------------------------------------------------ Kill-Switch
    def not_aus(self, settings: dict, frei: bool = True, alles: bool = False) -> tuple[list[str], list[str]]:
        """Kill-Switch: verkauft alles, was dem Bot im ETF-Modus gehoert. Rueckgabe: (verkaufte Titel, Meldungen fuer den Menschen).
        1. Ausgang der letzten Order klaeren. Ein wartender Kauf wird storniert, ein doch ausgefuehrter gebucht und mitverkauft. Gleich
           nach dem Start auch nach vergessenen Verkaeufen sehen: Wer nach einem Neustart sicherheitshalber noch einmal drueckt, soll nicht
           dieselben Stuecke ein zweites Mal verkaufen.
        2. Verkaufen. Laeuft noch ein Teilverkauf, geht nur der Rest zusaetzlich raus, nie dieselben Stuecke zweimal.
        3. Ausgang abwarten. Wurde nur ein Teil verkauft oder die Order abgelehnt, noch einmal versuchen.
        4. Ist ein Kauf von eben noch nirgends oder nur in der Historie zu sehen, etwas laenger warten: Danach laeuft kein Bot mehr, der
           ihn verkauft. Taucht er nicht auf, steht das in der Rueckgabe.
        5. Wartet noch ein Kauf oder liegt danach etwas im Depot, von dem der Bot nichts weiss, steht auch das in der Rueckgabe (siehe
           _vergessene_kaeufe und _was_bleibt).
        frei = False: Der Bot-Thread haengt noch in einer Order. Dann wird nichts geklaert, nur verkauft. Er holt den Rest spaeter nach.
        alles = True: Was danach noch im Depot liegt, verkauft gleich die Engine. Schritt 5 faellt dann weg."""
        betroffen, grund, runden, bis = {a["ticker"] for a in self._offene() if a["art"] == "VERKAUF"}, {}, 0, be.time.monotonic() + KILL_GEDULD_S
        self._aufgegeben, mehr = {}, None if frei and not alles else {}      # None = noch nicht nachgesehen
        if frei:
            if not self._offene():
                self._vergessene_suchen({}, settings, not_aus=True)
            self._abwarten(settings)
        # siehe _not_mengen. Laeuft ein Verkauf vom letzten Druck noch und war der Titel dabei knapp, ist er es auch jetzt
        knapp = {a["ticker"]: zahl(a["knapp"]) for a in self._offene() if zahl(a.get("knapp")) is not None}
        while runden < KILL_RUNDEN:
            mengen, pos, fehlt = self._not_mengen(settings, knapp)
            betroffen |= {tk for tk, q in self._not_bestand().items() if q > 0}
            if mehr is None and pos:               # vor dem ersten Verkauf
                mehr = self._unbekannt(betroffen | self._titel_der_taktik(settings), pos, settings)
            senden = {tk: self.e.client.menge_abrunden(tk, q) for tk, q in mengen.items()}
            senden = {tk: q for tk, q in senden.items() if q > 0}      # ein Rest hinter der letzten erlaubten Stelle bleibt liegen
            for tk, stueck in senden.items():
                grund[tk] = self._not_verkauf(tk, stueck, pos.get(tk), knapp)
            if senden:
                runden += 1
                bis = max(bis, be.time.monotonic() + KILL_GEDULD_S) if fehlt else bis
            kauf_fehlt = any(a["art"] == "KAUF" and not a.get("ausgefuehrt") for a in self._offene())
            if not frei or not (senden or ((kauf_fehlt or fehlt) and be.time.monotonic() < bis)):
                break
            if not self._offene():
                be.time.sleep(3.0)                 # nichts zu klaeren, nur auf das Depot zu warten
            self._abwarten(settings)
        wartend = self._vergessene_kaeufe(betroffen | self._titel_der_taktik(settings)) if frei else []
        titel = self._titel_der_taktik(settings) if mehr is None else set(mehr)      # None = er haelt nichts und hat noch gar nicht ins Depot gesehen
        if titel:
            mehr = self._was_bleibt(titel, mehr, settings)
        verkauft, texte = self._not_bericht(betroffen, grund, settings, mehr or {})
        if titel and mehr is None:
            texte.append(f"Das Depot war nicht abrufbar. Bitte in der App nachsehen, ob dort noch Stücke von {', '.join(sorted(titel))} liegen.")
        return verkauft, texte + wartend

    def _was_bleibt(self, titel: set[str], vorher: Optional[dict[str, float]], settings: dict) -> Optional[dict[str, float]]:
        """Kill-Switch: Liegen noch Stuecke im Depot, von denen der Bot nichts weiss? vorher: was er davon vor seinem ersten Verkauf sah (None = nicht
        nachgesehen). Ein Blick reicht nicht: Einen Verkauf von eben zeigt das Depot erst nach bis zu 3 Sekunden (gemessen), und manchmal kommt es
        unvollstaendig an. Es zaehlt, was nach 5 Sekunden noch da ist. Fehlt dann etwas vom ersten Blick, sieht er noch ein drittes Mal hin.
        None = das Depot war nicht abrufbar."""
        blicke = [] if vorher is None else [vorher]
        for versuch in range(4):
            if versuch or blicke:
                be.time.sleep(5.0 if len(blicke) == 1 else 3.0)
            try:
                blicke.append(self._unbekannt(titel, {p.ticker: p for p in self.e.client.get_portfolio()}, settings))
            except Exception:
                logger.warning("ETF-Modus: Kill-Switch, das Depot ist nicht abrufbar", exc_info=True)
                continue
            if len(blicke) == 3 or (len(blicke) == 2 and set(blicke[0]) <= set(blicke[1])):
                break
        if len(blicke) < 2:
            return blicke[0] if blicke else None   # nur einmal gesehen: lieber zu viel nennen als etwas verschweigen
        mehr = {tk: max(b.get(tk, 0.0) for b in blicke[1:]) for tk in set().union(*blicke[1:])}
        return mehr if vorher is None else {tk: min(q, vorher.get(tk, 0.0)) for tk, q in mehr.items()}

    def _vergessene_kaeufe(self, titel: set[str]) -> list[str]:
        """Kill-Switch: Wartet bei Trading 212 noch ein Kauf des Bots, von dem er nichts mehr weiss (siehe _wartet_schon)? Der wird storniert, sonst
        liegen nach dem Kill-Switch doch wieder Stuecke da. Nennt Trading 212 die Herkunft nicht, entscheidet der Mensch. Rueckgabe: Meldungen."""
        texte = []
        try:
            offen = [o for o in self.e.client.get_open_orders() or [] if isinstance(o, dict) and o.get("ticker") in titel and not von_mensch(o)
                     and (zahl(o.get("quantity")) or 0.0) > 0 and str(o.get("side") or "").upper() != "SELL"] if titel else []
            bekannt = self._bekannte_ids() | {str(a["order_id"]) for a in self._offene()} if offen else set()
        except Exception:
            logger.warning("ETF-Modus: Kill-Switch, die offenen Orders sind nicht abrufbar", exc_info=True)
            return []
        for o in offen:
            if str(o.get("id")) in bekannt:
                continue
            text = f"{o['ticker']}: Bei Trading 212 wartete noch ein Kauf über {zahl(o['quantity']):g} Stück, von dem der Bot nichts wusste. "
            try:
                if von_mensch(o) is None:
                    texte.append(text + "Ist er nicht von dir, bitte in der App stornieren.")
                    continue
                self.e.client.cancel_order(str(o["id"]))
                texte.append(text + "Er ist storniert.")
            except Exception as exc:
                texte.append(text + f"Er ließ sich nicht stornieren ({exc}). Bitte in der App nachsehen.")
        return texte

    def _titel_der_taktik(self, settings: dict) -> set[str]:
        """Was der Bot mit der eingestellten Taktik handelt. Nach dem Einspielen einer aelteren Sicherung weiss er von seinen Stuecken darin evtl.
        nichts mehr, und der Kill-Switch sagte „keine Position“, obwohl sie noch da liegen. Lief er hier noch nie im ETF-Modus, sind es die
        eines Menschen."""
        try:
            if settings.get("strategy_mode") != "etf" and not self.st.get("tag"):
                return set()
            self._lose()                           # Journal unlesbar? Dann zaehlt die Engine auf, was da liegt (BotEngine._liquidate_positions)
            return {str(settings["etf_ticker"][symbol]) for symbol in taktik(str(settings.get("etf_taktik", "h1_bremse"))).etfs}
        except Exception:                          # auch eine falsche Einstellung haelt den Notverkauf nicht auf
            return set()

    def _unbekannt(self, titel: set[str], pos: dict, settings: dict) -> dict[str, float]:
        """{Titel: Stueck im Depot, die weder das Journal noch data/eigene_bestaende.json kennt}, ab 1 Euro. Der Kill-Switch verkauft nur, was dem
        Bot gehoert, und danach sieht er nicht mehr nach. Gleich nach einem Aktiensplit liegen aber doppelt so viele Stuecke da, wie er kennt."""
        bestand, eigene, mehr = self._not_bestand(), self.e._eigene_bestaende(settings), {}
        for tk in titel & set(pos):
            stueck = float(pos[tk].quantity) - bestand.get(tk, 0.0) - eigene.get(tk, 0.0)
            if stueck * (float(pos[tk].current_price or 0.0) or self._letzter_kurs(tk)) >= MINDESTWERT:
                mehr[tk] = stueck
        return mehr

    def _abwarten(self, settings: dict) -> None:
        """Fuer den Kill-Switch: ein paar Mal nachsehen, bis der Ausgang aller gesendeten Orders feststeht."""
        for versuch in range(4):
            if not self._offene():
                return
            if versuch:
                be.time.sleep(3.0)
            try:
                while self._offene_klaeren({p.ticker: p for p in self.e.client.get_portfolio()}, settings, not_aus=True):
                    pass
            except Exception:
                logger.warning("ETF-Modus: Kill-Switch, eine ETF-Order ist noch ungeklaert", exc_info=True)

    def _merken(self, settings: dict) -> None:
        """Schreibt in die Zustandsdatei, was der Bot spaeter noch wissen muss, wenn es sich geaendert hat.
        bestand: so viele Stuecke gehoeren laut Journal dem Bot. Das braucht nur der Kill-Switch, falls journal.db einmal unlesbar ist.
        eigene: Titel, zu denen ein Mensch eigene Stuecke eingetragen hat, und seit wann data/eigene_bestaende.json fehlt (0 = sie ist da).
        Hat er sie geloescht, statt {} zu speichern, saehe es sonst so aus, als haette er nie eigene gehabt (siehe _handverkauf)."""
        lose, gab, da = self._lose(), self._eigene_frueher(), self.e._eigene_gespeichert() > 0
        bestand = {tk: sum(float(t["quantity"]) for t in lose if t["ticker"] == tk) for tk in sorted({t["ticker"] for t in lose})}
        eigene = {tk: 0.0 if da else gab.get(tk) or be.time.time() for tk in sorted({*gab, *self.e._eigene_bestaende(settings)})}
        if self.st.get("bestand") != bestand or gab != eigene:
            self.st.update(bestand=bestand, eigene=eigene)
            self._speichern(pflicht=False)

    def _eigene_frueher(self) -> dict[str, float]:
        """{Titel, zu dem einmal eigene Stuecke eines Menschen eingetragen waren: seit wann die Datei dazu fehlt}, siehe _merken"""
        eigene = self.st.get("eigene")
        return {tk: zahl(seit) or 0.0 for tk, seit in eigene.items()} if isinstance(eigene, dict) else {}

    def gemerkter_bestand(self) -> dict[str, float]:
        """{Titel: Stueck}, wie es zuletzt im Journal stand. Leer, wenn auch das nicht mehr zu lesen ist."""
        bestand = self.st.get("bestand")
        return {tk: zahl(q) or 0.0 for tk, q in bestand.items()} if isinstance(bestand, dict) else {}

    def _not_bestand(self) -> dict[str, float]:
        """Fuer den Kill-Switch: {Titel: Stueck, die dem Bot gehoeren}. Das sagt das Journal. Ist es unlesbar, gilt der gemerkte Bestand:
        Alles im Depot zu verkaufen, koennte Stuecke eines Menschen treffen. Dazu kommt ein Kauf, der ausgefuehrt ist, sich aber noch
        nicht eintragen liess."""
        try:
            bestand = {tk: self._stueck(tk) for tk in {t["ticker"] for t in self._lose()}}
        except Exception:                          # journal.db beschaedigt oder gesperrt
            logger.exception("ETF-Modus: Kill-Switch, Journal nicht lesbar, es gilt der gemerkte Bestand")
            bestand = self.gemerkter_bestand()
        for a in self._offene():
            if a["art"] == "KAUF" and a.get("ausgefuehrt"):
                da = bestand.get(a["ticker"], 0.0)
                bestand[a["ticker"]] = da + max(a["ausgefuehrt"][0] - max(da - a["journal_vorher"], 0.0), 0.0)
        return bestand

    def _not_mengen(self, settings: dict, knapp: dict[str, float]) -> tuple[dict[str, float], dict, bool]:
        """({Titel: Stueck, die der Kill-Switch jetzt verkaufen soll}, Depot, fehlt dort noch etwas?). Das ist der Bestand des Bots ohne
        Verkaeufe, die schon unterwegs sind, nie mehr. Fehlt der Titel im Depot ganz, wird trotzdem gesendet: Das koennte ein Aussetzer
        sein, und was nicht da ist, lehnt der Broker ab. Hat der Bot schon vorher nach fehlenden Stuecken gefragt, gilt dann das Depot von
        damals. Eine Order ueber mehr traefe Stuecke eines Menschen, oder der Broker lehnte sie ganz ab. War es damals ganz leer oder kommt es seit drei
        Durchlaeufen leer an, zaehlt das nur, wenn der Mensch nach der Frage eigene_bestaende.json gespeichert hat: Dann stimmt es wohl, und was
        da liegt, gehoert ihm.
        Zeigt das Depot ohne die eigenen Stuecke des Menschen weniger, wird erst nur das verkauft. Der Titel ist dann `knapp`: Entweder
        hinkt die Anzeige einem Kauf hinterher, oder ein Mensch hat Stuecke des Bots verkauft. Ab da kann in der Zahl auch der eigene
        Verkauf fehlen. Noch einmal gesendet wird deshalb erst, wenn sich die Zahl bewegt hat und genau zum Journal passt. Sonst gingen
        dieselben Stuecke zweimal raus, das zweite Mal auf Kosten des Menschen.
        Laeuft ein Verkauf, waehrend der Bot auf die Antwort nach fehlenden Stuecken wartet, zaehlt nur, was danach sicher noch da ist (`uebrig`).
        knapp: {Titel: Stueck im Depot beim letzten Verkauf dieses Laufs, oder des letzten, solange dessen Verkauf noch laeuft}"""
        pos, unterwegs, bestand = {}, self.unterwegs(), self._not_bestand()
        if not bestand and not unterwegs:
            return {}, pos, False                  # nichts zu tun, dann auch keine Anfrage
        try:
            pos = {p.ticker: p for p in self.e.client.get_portfolio()}
        except Exception:
            logger.warning("ETF-Modus: Kill-Switch, Depot nicht abrufbar, verkaufe laut Journal", exc_info=True)
        eigene, mengen, fehlt = self.e._eigene_bestaende(settings), {}, False
        for tk, stueck in bestand.items():
            laeuft = unterwegs.get(tk, 0.0)
            soll = menge = stueck - laeuft
            if tk in pos:
                im_depot = float(pos[tk].quantity)
                da = im_depot - eigene.get(tk, 0.0)
                uebrig = da - laeuft if self.st.get("frage") == tk else da      # der laufende Verkauf steckt in `da` vielleicht noch mit drin
                kurs = float(pos[tk].current_price or 0.0) or self._letzter_kurs(tk)
                gleich = abs(uebrig - soll) * kurs < MINDESTWERT if kurs > 0 else _voll(uebrig, soll)
                if tk in knapp:
                    menge = min(soll, da) if gleich and not laeuft and abs(im_depot - knapp[tk]) > 1e-6 else 0.0
                elif uebrig < soll:
                    menge = uebrig if gleich else da - laeuft      # im Zweifel zeigt das Depot den laufenden Verkauf noch nicht
                if tk in knapp or not (gleich or uebrig >= soll):
                    knapp[tk] = im_depot if menge > 0 else knapp.get(tk, im_depot)
            elif tk in knapp:
                menge = 0.0
            elif self.st.get("frage") == tk:
                damals, (mal, weg) = zahl(self.st.get("frage_depot")) or 0.0, self._fehlt_seit.get(tk, (0, 0.0))
                gespeichert = self.st.get("frage_datei") != [eigene.get(tk, 0.0), self.e._eigene_gespeichert()]      # nach der Frage
                if gespeichert and mal >= 3 and weg > stueck - GENAU:
                    damals = 0.0
                if damals > 0 or gespeichert:
                    menge = min(soll, damals - eigene.get(tk, 0.0) - laeuft)
                    if menge > 0:
                        knapp[tk] = damals
            mengen[tk] = max(menge, 0.0)
            fehlt = fehlt or (tk in knapp and (soll - mengen[tk]) * self._letzter_kurs(tk) >= MINDESTWERT)
        return mengen, pos, fehlt

    def _not_verkauf(self, tk: str, stueck: float, p, knapp: dict[str, float]) -> str:
        """Sendet einen Verkauf des Kill-Switch. Rueckgabe: Grund, wenn sicher nichts rausging, sonst leer. knapp: siehe _not_mengen"""
        kurs = float(getattr(p, "current_price", 0.0) or 0.0) or self._letzter_kurs(tk)
        a = self._neue_absicht("VERKAUF", None, tk, stueck, kurs, p, None, NOTVERKAUF, 0.0)
        a["knapp"] = knapp.get(tk)
        self.st["notverkauf"] = [*(self.st.get("notverkauf") or []), a]
        self._speichern(pflicht=False)
        grund = ""
        try:
            order = self.e.client.place_market_order(tk, -stueck)
            a["order_id"], a["stueck"] = order.order_id, abs(order.menge) or stueck
        except OrderStatusUnknownError:
            a["unklar"] = True
        except Trading212ApiError as exc:          # abgelehnt oder gar nicht gesendet
            grund = str(exc)
            self.st["notverkauf"] = [x for x in self.st["notverkauf"] if x is not a]
            knapp.pop(tk, None)                    # nichts verkauft: Die Zahl im Depot gilt weiter, gleich noch einmal
        except Exception as exc:                   # unerwartet: lieber annehmen, dass die Order draussen ist
            logger.exception("ETF-Modus: Kill-Switch, Verkauf %s", tk)
            a["unklar"], grund = True, str(exc)
        self._speichern(pflicht=False)
        return grund

    def _not_bericht(self, betroffen: set[str], grund: dict[str, str], settings: dict, mehr: dict[str, float]) -> tuple[list[str], list[str]]:
        """(verkaufte Titel, Meldungen fuer den Menschen). _aufgegeben: Ein Verkauf von vorhin war nirgends zu finden, also verkauft der Kill-Switch
        diese Stuecke noch einmal. Zeigt Trading 212 ihn nur sehr spaet, sind dann beide ausgefuehrt. Der zweite traefe Stuecke, die nicht dem
        Bot gehoeren. mehr: siehe _unbekannt"""
        verkauft, texte, offen, bestand, unterwegs = [], [], self._offene(), self._not_bestand(), self.unterwegs()
        for tk in sorted(betroffen | {a["ticker"] for a in offen} | set(mehr)):
            von_vorhin, fremde = self._aufgegeben.get(tk, (0.0, False))
            if fremde:
                texte.append(f"{tk}: Der Verkauf von {von_vorhin:g} Stück von vorhin war bei Trading 212 nirgends zu finden, deshalb hat der Bot sie noch "
                             f"einmal zum Verkauf gestellt. Dort liegen auch Stücke, die ihm nicht gehören. Bitte in der App prüfen, ob beide ausgeführt sind.")
            if tk in mehr and not any(a["art"] == "KAUF" and not a.get("ausgefuehrt") for a in offen if a["ticker"] == tk):      # sonst sind es wohl die
                texte.append(f"{tk}: Im Depot liegen noch {mehr[tk]:g} Stück, von denen der Bot nichts weiß. Verkauft hat er nur seine. Gehören sie "
                             f"nicht dir (das kann nach einem Aktiensplit oder einer eingespielten Sicherung vorkommen), bitte in der App verkaufen.")
            for a in (a for a in offen if a["ticker"] == tk and not a.get("ausgefuehrt")):
                if a["art"] == "KAUF":
                    texte.append(f"{tk}: Der letzte Kauf ({a['stueck']:g} Stück) ist noch ungeklärt. Bitte in der App prüfen.")
                else:
                    texte.append(f"{tk}: Verkauf von {a['stueck']:g} Stück ist schon unterwegs, aber noch nicht ausgeführt oder noch "
                                 f"ungeklärt (Börse zu?). {'' if von_vorhin else 'Es wird kein zweiter gesendet. '}Bitte in der App prüfen.")
            liegt, kurs = bestand.get(tk, 0.0) - unterwegs.get(tk, 0.0), self._letzter_kurs(tk)
            if liegt * kurs >= MINDESTWERT or (kurs <= 0 and liegt > 1e-6):      # ohne Journal ist der Kurs oft unbekannt
                texte.append(f"{tk}: {liegt:g} Stück sind NICHT verkauft ({grund.get(tk) or 'nicht im Depot zu sehen'}). Bitte in der App "
                             f"nachsehen und dort verkaufen.")
            elif tk in betroffen and all(a.get("ausgefuehrt") for a in offen if a["ticker"] == tk):
                verkauft.append(tk)
        return verkauft, texte

    def stand(self, settings: dict) -> dict:
        """Fuer das Dashboard (/api/status): was der ETF-Modus gerade vorhat. Liest nur den Zustand im Speicher, fragt nicht beim
        Broker und nimmt keine Sperre: Haelt der Kill-Switch sie gerade, soll das Dashboard trotzdem antworten.
        Anteil jetzt: Stuecke des Bots (gemerkter Bestand, nie die eines Menschen) mal Kurs aus dem Depot, geteilt durch freies Geld plus
        diese Werte. Das schreibt der Bot-Thread jede Minute in den Zustand, also stimmt es auch direkt nach einem Kauf und nach einem
        Neustart. Fehlt Kurs oder Bargeld, None."""
        st = dict(self.st)                          # Kopie: der Bot-Thread kann den Zustand gerade aendern
        ziel = st.get("ziel") if isinstance(st.get("ziel"), dict) else {}
        ticker = settings.get("etf_ticker") if isinstance(settings.get("etf_ticker"), dict) else {}
        snap = self.e.state.snapshot()
        kurse = {p.get("ticker"): zahl(p.get("current_price")) for p in snap.get("positions") or [] if isinstance(p, dict)}
        frei = zahl((snap.get("account_cash") or {}).get("free"))
        bestand = self.gemerkter_bestand()
        werte = {tk: q * kurse[tk] for tk, q in bestand.items() if q > 0 and kurse.get(tk)}
        fehlt_kurs = any(q > 0 and not kurse.get(tk) for tk, q in bestand.items())
        kapital = (frei or 0.0) + sum(werte.values())
        rechenbar = frei is not None and kapital > 0 and not fehlt_kurs
        etfs = []
        for s in sorted(set(ziel) | set(ticker)):
            tk = str(ticker.get(s) or "")
            ist = round(werte.get(tk, 0.0) / kapital * 100, 1) if tk and rechenbar else None
            etfs.append({"etf": s, "ticker": tk, "ziel_pct": None if zahl(ziel.get(s)) is None else round(float(ziel[s]) * 100, 1),
                         "ist_pct": ist, "ist_zeit": snap.get("last_loop_at") if ist is not None else None,
                         "stueck": bestand.get(tk, 0.0) if tk else 0.0})
        unterwegs = [{"art": a.get("art"), "ticker": a.get("ticker"), "stueck": zahl(a.get("stueck")), "order_id": a.get("order_id") or None}
                     for a in self._offene()]
        return {"taktik": str(settings.get("etf_taktik", "h1_bremse")), "tag": st.get("tag"), "grund": st.get("grund"),
                "erledigt": bool(st.get("erledigt")), "etfs": etfs, "unterwegs": unterwegs, "hindernis": self._hindernis or None}

    def offene_order_text(self) -> list[str]:
        return [f"{a['ticker']}: ETF-Order ({a['art']} {a['stueck']:g}) noch ungeklärt, bitte in der Trading-212-App prüfen" for a in self._offene()]

    # ------------------------------------------------------------------ Hauptablauf
    def tick(self, settings: dict, positions: list, free_cash: float, nur_verkaufen: bool) -> None:
        pos = {p.ticker: p for p in positions}
        jetzt = self._jetzt()
        heute = jetzt.date()

        if self._unlesbar:
            # Vielleicht war gerade eine Order unterwegs. Das weiss jetzt niemand mehr, also keine Kaeufe ohne einen Menschen.
            self._sperren("ETF", "data/etf_modus.json war unlesbar. Bitte in der Trading-212-App prüfen, ob der ETF-Bestand zum Journal "
                          f"passt. {FREIGABE}")
            self._melden("unlesbar", "ETF-Modus: Zustandsdatei unlesbar", "Der Bot kauft nichts, bis geprüft ist, ob der ETF-Bestand "
                         f"zum Journal passt. {FREIGABE}", settings)
            self._speichern()
            self._unlesbar, nur_verkaufen, self._ruht = False, True, "die Zustandsdatei war unlesbar"
        if self._freigabe_fehlt(settings):
            nur_verkaufen, self._ruht = True, "ein Verkauf von Hand ist noch nicht freigegeben"

        self._merken(settings)

        # 1) Offene Orders klaeren, bevor irgendetwas Neues passiert
        if self._offene():
            self._offene_klaeren(pos, settings)
            return

        # 2) Kennt der Bot alle seine Verkaeufe, und passt der Bestand?
        alles_bekannt = self._vergessene_suchen(pos, settings)
        klar = not self._offene() and self._bestand_pruefen(pos, settings)
        if self._offene() or not (klar or self._sicher):
            self._hindernis = "Der Bestand im Depot ist noch nicht geklärt"
            return
        if not klar:
            nur_verkaufen, self._ruht = True, "der Bestand ist unklar"
        elif self.st.get("unsicher"):          # Heute hat er nur mit den sicheren Stuecken geplant. Jetzt steht fest, wie viele er hat
            self.st.update(schritte=None, erledigt=False, versuche=0, unsicher=False)
            self._speichern()

        if be.env_settings.is_live and settings.get("etf_echtgeld") is not True:
            self._melden("echtgeld", "ETF-Modus: kein Handel mit echtem Geld", "Der Modus ist bisher nur für das Übungskonto freigegeben. "
                         "Echtes Geld nur auf Dilaras Wort: dann etf_echtgeld in settings.local.json auf true stellen.", settings)
            return

        if self.e._uhr_falsch(settings):       # meldet sich selbst. Ein Tag Verzug kostet fast nichts
            self._hindernis = "Die Uhr des Rechners geht falsch"
            return
        if self.st.get("tag") == heute.isoformat() and self.st.get("erledigt") and int(self.st.get("versuche") or 0) < MAX_VERSUCHE:
            self._hindernis = ""               # heute ist alles getan. Ein Grund von vorhin stuende sonst bis morgen im Dashboard

        # 3) Plan fuer heute
        try:
            tak = taktik(str(settings.get("etf_taktik", "h1_bremse")))
            if getattr(tak, "nur_uebung", False) and be.env_settings.is_live:
                raise ValueError(f"Die Taktik '{tak.key}' ist nur für das Übungskonto")
            minute = jetzt.hour * 60 + jetzt.minute
            bis = min(_zeit(settings.get("etf_handel_bis", "17:00")), xetra_schluss(heute) - VOR_SCHLUSS_MIN)
            offen = xetra_offen(heute) and max(_zeit(settings.get("etf_handel_von", "09:15")), XETRA_AUF) <= minute < bis
            ticker = {s: str((settings.get("etf_ticker") or {})[s]) for s in tak.etfs}
        except (KeyError, ValueError, AttributeError, TypeError) as exc:
            self._melden("einstellung", "ETF-Modus: Einstellung falsch", f"{type(exc).__name__}: {exc}. Es wird nicht gehandelt.", settings)
            return
        if not offen:
            if minute >= bis:
                self._feierabend(heute, nur_verkaufen, settings)
            return
        self._im_fenster = heute.isoformat()
        for tk in sorted({t["ticker"] for t in self._lose()} - set(ticker.values())):
            self._melden(f"alt-{tk}", f"ETF-Modus: {tk} ohne Verwaltung", f"Der Bot hält noch {self._stueck(tk):g} Stück {tk}, die Taktik "
                         f"handelt aber {', '.join(ticker.values())}. Bitte von Hand verkaufen oder etf_ticker zurückstellen.", settings)
        if self.st.get("tag") != heute.isoformat() and not self._planen(tak, heute, settings):
            return
        if self.st.get("erledigt"):
            return

        # 4) Handeln, hoechstens eine Order je Durchlauf
        if not alles_bekannt:
            self._hindernis = self._suche_haengt
            return
        if self._sicher and self.st.get("schritte") is None:
            self.st["unsicher"] = True         # gespeichert wird es mit den Schritten
        self._handeln(ticker, pos, free_cash, nur_verkaufen, settings)

    def nebenbei(self, settings: dict, positions: list) -> None:
        """Der Bot laeuft in einem anderen Modus: nichts Neues senden, aber offene ETF-Orders klaeren und Verkaeufe von Hand ins
        Journal uebernehmen. Sonst staenden verkaufte Stuecke dort fuer immer."""
        pos = {p.ticker: p for p in positions}
        if not self._offene():
            self._vergessene_suchen(pos, settings)
        if self._offene():
            self._offene_klaeren(pos, settings)
        else:
            self._bestand_pruefen(pos, settings, aktiv=False)
        self._merken(settings)

    def _feierabend(self, heute: date, nur_verkaufen: bool, settings: dict) -> None:
        """Das Handelsfenster ist vorbei, der Plan aber nicht erledigt: melden. Sonst faellt ein tagelanger Stillstand niemandem auf."""
        tag, schritte = heute.isoformat(), self.st.get("schritte") or []
        if self._im_fenster != tag or (self.st.get("tag") == tag and self.st.get("erledigt")):
            return
        if nur_verkaufen and schritte and schritte[0]["art"] == "KAUF":
            return                                  # Kaeufe ruhen, das ist schon gemeldet
        ziel = self._ziel_text() if self.st.get("tag") == tag else "noch keins"
        self._melden("feierabend", "ETF-Modus: heute nicht gehandelt", f"Ziel {ziel}. Grund: {self._hindernis or 'unbekannt'}. Die "
                     f"Position bleibt, wie sie ist, morgen neuer Versuch. Kommt das mehrere Tage nacheinander, bitte nachsehen.", settings)

    # ------------------------------------------------------------------ Plan
    def _planen(self, tak, heute: date, settings: dict) -> bool:
        """Bildet das Ziel fuer heute. False = noch keine aktuellen Kurse, spaeter erneut (bis zum Ende des Handelsfensters)."""
        if be.time.time() < self._naechster_datenversuch:
            return False
        try:
            self._herkunft = ""
            schluss = {s: self._schlusskurse(s, heute, settings) for s in tak.signale}
            anteile, grund = tak.ziel(schluss)
            grund += self._herkunft
        except (MarketDataError, ZuWenigDaten) as exc:
            self._naechster_datenversuch = be.time.time() + NEUER_DATENVERSUCH_S
            self._hindernis = str(exc)
            logger.warning("ETF-Modus: noch kein Ziel fuer heute (%s)", exc)
            return False
        einsatz = min(max(float(settings.get("etf_einsatz_pct", 50.0)), 0.0), 100.0) / 100.0
        ziel = {s: a * einsatz for s, a in anteile.items()}
        if set(ziel) != set(tak.etfs) or not all(z >= 0 for z in ziel.values()) or not sum(ziel.values()) <= 1.0 + 1e-9:
            self._melden("taktik", "ETF-Modus: Taktik liefert Unsinn", f"{tak.key}: {ziel}. Es wird nicht gehandelt.", settings)
            return False
        self.st.update(tag=heute.isoformat(), ziel=ziel, grund=grund, schwelle=tak.schwelle * einsatz, schritte=None,
                       erledigt=False, versuche=0, unsicher=False)
        self._hindernis = ""
        self._speichern()
        logger.info("ETF-Modus: Ziel fuer %s: %s (%s, Einsatz %.0f %%)", heute, self._ziel_text(), grund, einsatz * 100)
        return True

    def _ziel_text(self) -> str:
        return ", ".join(f"{s} {z:.1%}" for s, z in (self.st.get("ziel") or {}).items()) or "keins"

    @staticmethod
    def _tageskurse(symbol: str, periode: str, heute: date, settings: dict, quelle: str = "") -> pd.Series:
        """Schlusskurse nur von abgeschlossenen Handelstagen. Die Kerze von heute (laeuft noch) faellt weg, ebenso ein Kurs von einem Tag, an
        dem die Boerse zu war: Den gibt es nicht, trotzdem steht manchmal einer da (bei der US-Notenbank zum Beispiel Karfreitag 2019).
        quelle: woher die Kurse kommen, wenn nicht von Yahoo. Wann die Boerse offen war, entscheidet immer das Yahoo-Symbol."""
        df = be.fetch_candles(quelle or symbol, "1d", periode, timeout_seconds=int(settings.get("market_data_timeout_seconds", 20)))
        c = df["close"].dropna()
        c = c[[t.date() < heute and handelstage(t.date(), t.date(), symbol) > 0 for t in c.index]]
        if c.empty:
            raise MarketDataError(f"{quelle or symbol}: keine Schlusskurse")
        return c

    def _schlusskurse(self, symbol: str, heute: date, settings: dict) -> pd.Series:
        """Kurse fuer das Signal: von Yahoo, verglichen mit denen der US-Notenbank. Faellt Yahoo aus oder durch die Pruefung, gelten die der
        Notenbank. Ebenso, wenn sich beide bei einem der letzten 21 Schlusskurse widersprechen: Die Notenbank bekommt ihre Zahlen direkt
        von der Nasdaq. Ist sie nicht zu erreichen oder fehlt ihr ein Tag, gilt Yahoo allein."""
        try:
            yahoo, fehler = self._gepruefte_kurse(symbol, symbol, heute, settings), None
        except MarketDataError as exc:
            yahoo, fehler = None, exc
        zweite = self._zweite_quelle(symbol, heute, settings)
        if zweite is None:
            if fehler is not None:
                raise fehler
            return yahoo
        if yahoo is not None and (len(yahoo) < len(zweite) or not {t.date() for t in zweite.index[-21:]} <= {t.date() for t in yahoo.index}):
            yahoo, fehler = None, f"nur {len(yahoo)} Schlusskurse, oder einer der letzten 21 fehlt"      # mittags liesse Yahoo allein das durchgehen
        if yahoo is None:
            logger.warning("ETF-Modus: Yahoo taugt gerade nicht (%s), es gelten die Schlusskurse der US-Notenbank", fehler)
        else:
            beide = pd.concat([pd.Series(k.to_numpy(), index=[t.date() for t in k.index]) for k in (yahoo, zweite)], axis=1, join="inner")
            weit = ~((beide[0] / beide[1] - 1).abs() <= MAX_QUELLENABSTAND)       # so herum gilt auch „nicht rechenbar“ als Widerspruch
            if not weit.iloc[-21:].any():
                if weit.any():
                    logger.info("ETF-Modus: %s ist am %s bei Yahoo und der US-Notenbank verschieden. So weit zurueck aendert das fast nichts, "
                                "es gilt Yahoo", symbol, weit[weit].index[-1])
                self.st.update(widerspruch="", ohne_zweite=[])
                return yahoo
            tag = weit[weit].index[-1]
            text = f"{symbol} schloss am {tag} laut Yahoo bei {beide[0][tag]:.2f}, laut US-Notenbank bei {beide[1][tag]:.2f}."
            if weit.mean() > 0.1:               # so viele Fehler macht keine der beiden, das sind zwei verschiedene Dinge
                self._widerspruch(f"{symbol} unbrauchbar", "ETF-Modus: zweite Kursquelle unbrauchbar", f"{text} Auch an vielen anderen Tagen "
                                  "passen sie nicht zusammen. Es gilt Yahoo, wie ohne zweite Quelle.", settings)
                self._ohne_zweite(heute, "Ihre Zahlen passen nicht zu denen von Yahoo", settings)
                return yahoo
            self._widerspruch(f"{symbol} {tag}", "ETF-Modus: zwei Kursquellen widersprechen sich", f"{text} Es gelten die Kurse der "
                              "US-Notenbank, sie kommen direkt von der Nasdaq. Solange Yahoo diesen Schluss nicht berichtigt, bleibt das so.", settings)
        self.st["ohne_zweite"] = []
        self._herkunft = ", Kurse von der US-Notenbank"
        return zweite

    def _widerspruch(self, was: str, titel: str, text: str, settings: dict) -> None:
        """Die beiden Quellen sind sich nicht einig. Derselbe falsche Schluss bleibt 21 Handelstage lang im Blick. Gemeldet wird er nur einmal,
        danach steht er im Log, und der Grund jeder Order sagt, woher die Kurse kamen."""
        if self.st.get("widerspruch") == was:
            logger.warning("%s: %s", titel, text)
            return
        self.st["widerspruch"] = was
        self._melden(f"quellen-{was}", titel, text, settings)

    def _ohne_zweite(self, heute: date, warum: str, settings: dict) -> None:
        """Ein Tag ohne zweite Quelle ist egal. Bleibt sie weg, soll das jemand erfahren: Sonst verlaesst er sich auf eine Gegenprobe, die es
        nicht mehr gibt. Die Tage stehen in der Zustandsdatei, ein Neustart faengt also nicht von vorn an."""
        bisher = self.st.get("ohne_zweite")
        tage = {heute.isoformat(), *(map(str, bisher) if isinstance(bisher, list) else ())}
        if len(tage) >= OHNE_ZWEITE_TAGE:
            tage = set()
            self._melden("ohne-zweite", "ETF-Modus: zweite Kursquelle fehlt", f"Die US-Notenbank war an {OHNE_ZWEITE_TAGE} Handelstagen in Folge nicht "
                         f"zu gebrauchen. Zuletzt: {warum}. Der Bot handelt weiter, aber nur mit den Kursen von Yahoo. Wären die falsch, fiele es "
                         "nicht auf. Bitte nachsehen.", settings)
        self.st["ohne_zweite"] = sorted(tage)

    def _zweite_quelle(self, symbol: str, heute: date, settings: dict) -> Optional[pd.Series]:
        """Die Schlusskurse der zweiten Quelle, genauso geprueft. None = es gibt keine, oder sie taugt heute nicht. Sie ist nur eine Hilfe:
        Was hier schiefgeht, darf den Handel nicht aufhalten."""
        quelle = ZWEITE_QUELLE.get(symbol)
        if not quelle:
            return None
        try:
            c = self._gepruefte_kurse(quelle, symbol, heute, {**settings, "market_data_timeout_seconds": ZWEITE_QUELLE_S})
            if len(c) < 251:
                raise MarketDataError(f"{quelle}: nur {len(c)} Schlusskurse")
            return c
        except Exception as exc:
            logger.info("ETF-Modus: zweite Kursquelle heute nicht dabei (%s)", exc)
            self._ohne_zweite(heute, str(exc) or type(exc).__name__, settings)
            return None

    def _gepruefte_kurse(self, quelle: str, symbol: str, heute: date, settings: dict) -> pd.Series:
        """Schlusskurse aus einer Quelle, ein Jahr zurueck geprueft. Der letzte Schluss muss vom letzten Handelstag sein, sonst wird nicht
        gerechnet. Auch nicht bei doppelten oder fehlenden Tagen, einem stehenden Kurs oder einem unmoeglichen Sprung: Aus diesen
        Kursen folgen Durchschnitte und Schwankung, ein einziger falscher Schluss wuerde fast alles verkaufen und bald zurueckkaufen."""
        c = self._tageskurse(symbol, "2y", heute, settings, quelle)
        letzter, soll = c.index[-1].date(), letzter_handelstag_vor(heute, symbol)
        if letzter != soll:
            raise MarketDataError(f"{quelle}: letzter Schluss ist vom {letzter}, erwartet {soll}")
        c = c.iloc[-251:]
        tage = {t.date() for t in c.index}
        doppelt, fehlen = len(c) - len(tage), handelstage(min(tage), letzter, symbol) - len(tage)
        if doppelt or fehlen > MAX_LUECKE:
            raise MarketDataError(f"{quelle}: {fehlen} Handelstage fehlen, {doppelt} doppelt, vermutlich ein Datenfehler")
        kurz = c.index[-21:]
        if handelstage(kurz[0].date(), letzter, symbol) > len(kurz) and self._jetzt().hour < LUECKE_BIS_UHR:
            # Ein fehlender Tag verfaelscht die Schwankung der letzten 20 Tage. Oft traegt Yahoo ihn nach. Wenn nicht, wird mittags mit
            # der Luecke gerechnet: Vier Wochen lang gar nicht zu handeln, auch nicht zu verkaufen, waere schlimmer.
            raise MarketDataError(f"{quelle}: einer der letzten 21 Schlusskurse fehlt, neuer Versuch bis {LUECKE_BIS_UHR} Uhr")
        if len(c) > 1 and c.iloc[-1] == c.iloc[-2]:
            raise MarketDataError(f"{quelle}: der letzte Schluss ist genau der vom Vortag, vermutlich ein Datenfehler")
        if not c.pct_change().abs().max() <= MAX_SIGNALSPRUNG:                  # so herum gilt auch „nicht rechenbar“ als Fehler
            raise MarketDataError(f"{quelle}: unmoeglicher Kurssprung in den Schlusskursen, vermutlich ein Datenfehler")
        return c

    # ------------------------------------------------------------------ Bestand
    def _lose(self, ticker: Optional[str] = None) -> list[dict]:
        """Offene Journal-Eintraege dieses Modus, aelteste zuerst. Jeder Kauf ist ein eigener Eintrag („Los“)."""
        alle = [dict(t) for t in self.e.journal.get_all_open_trades() if ist_etf_trade(t)]
        return sorted((t for t in alle if ticker in (None, t["ticker"])), key=lambda t: t["id"])

    def _stueck(self, ticker: str) -> float:
        return sum(float(t["quantity"]) for t in self._lose(ticker))

    def _letzter_stand(self, tk: str) -> float:
        """Ab wann zaehlen Verkaeufe, von denen der Bot nichts weiss? Ab seinem letzten Kauf. Hat er den Bestand spaeter aus dem Depot
        uebernommen, ab da: Was davor verkauft wurde, ist damit schon ausgetragen."""
        zeiten = [t["entry_time"] for t in self._lose(tk)]
        zeiten += [t["exit_time"] for t in self.e.journal.get_trades(limit=200) if t["ticker"] == tk and t["exit_reason"] == UEBERNOMMEN]
        return max(datetime.fromisoformat(z).timestamp() for z in zeiten) - UHR_SPIELRAUM_S

    def _stand_seit(self, tk: str) -> float:
        """Wie _letzter_stand, aber ab dem Moment, in dem Journal und Depot zuletzt genau zusammenpassten, falls der spaeter war. Mit Luft davor:
        Das Depot kann nachhinken. Nach einem Neustart weiss der Bot den Moment nicht mehr, dann gilt der letzte Kauf."""
        return max(self._letzter_stand(tk), self._stimmte.get(tk, 0.0) - HISTORIE_FRIST_S)

    @be._einzeln
    def _vergessene_suchen(self, pos: dict, settings: dict, not_aus: bool = False) -> bool:
        """Einmal nach jedem Start, und wenn der Kill-Switch einen Verkauf verloren gab: Kennt der Bot alle seine Verkaeufe? Der Kill-Switch
        verkauft auch, wenn sich nichts speichern laesst (Platte voll). Endet danach das Programm, steht der Verkauf nirgends mehr. Der Bot
        wuerde dieselben Stuecke noch einmal verkaufen, und haelt ein Mensch denselben ETF, traefe es dessen Stuecke.
        Der Broker weiss es: Ueber die API sendet nur der Bot. Hat er seit dem letzten Kauf mehr verkauft, als im Journal steht, und
        kennt er die Nummer einer Order nicht, hat er sie vergessen. Sie kommt zurueck zu den offenen und wird geklaert wie jede andere.
        False = gerade nicht abrufbar, im naechsten Durchlauf noch einmal. not_aus: Aufruf vom Kill-Switch, bevor er selbst verkauft."""
        if self._durchgesehen or self.e.dry_run:
            return True
        gefunden = []
        try:
            for tk in sorted({t["ticker"] for t in self._lose()}):
                seit = self._letzter_stand(tk)
                # Erst die offenen Orders, dann die Historie: Wird eine dazwischen ausgefuehrt, steht sie in beiden statt in keiner
                offen = [o for o in self.e.client.get_open_orders() or [] if isinstance(o, dict) and o.get("ticker") == tk and not von_mensch(o)
                         and str(o.get("type") or "MARKET").upper() == "MARKET"]
                fertig = [(v, -bestellt, wann) for v, bestellt, wann in orders_laut_historie(self.e.client, tk, seit)[0]
                          if bestellt < 0 and von_mensch(v.eintrag) is False]
                bekannt = self._bekannte_ids()     # erst danach, siehe _laut_bestand
                # Gebucht wird spaeter als gesendet: Ein Verkauf von vor dem letzten Kauf kann im Journal knapp dahinter stehen. Seine Nummer
                # fehlt dann in `fertig`, und er zaehlt auf beiden Seiten nicht.
                nummern = {v.order_id for v, _, _ in fertig} | {""}
                fehlt = sum(v.menge for v, _, _ in fertig) - sum(
                    float(t["quantity"]) for t in self.e.journal.get_trades(limit=200) if t["ticker"] == tk and t["exit_time"]
                    and datetime.fromisoformat(t["exit_time"]).timestamp() >= seit and not str(t["exit_reason"] or "").startswith("Abgleich")
                    and str(t["t212_exit_order_id"] or "") in nummern)
                for v, bestellt, wann in fertig:
                    if v.order_id not in bekannt and (_voll(fehlt, v.menge) or fehlt > v.menge):
                        gefunden.append((tk, v.order_id, bestellt, wann))
                        fehlt -= v.menge
                for o in offen:
                    menge = zahl(o.get("quantity")) or 0.0
                    if (menge < 0 or str(o.get("side") or "").upper() == "SELL") and str(o.get("id")) not in bekannt | {v.order_id for v, _, _ in fertig}:
                        if von_mensch(o) is None:   # In der Historie steht die Herkunft sicher, also warten, bis die Order dort ist
                            self._suche_haengt = (f"In {tk} wartet eine Verkaufs-Order, und Trading 212 nennt ihre Herkunft nicht. Bis sie "
                                                  f"ausgeführt ist, handelt der Bot nicht")
                            return False
                        gefunden.append((tk, str(o.get("id")), abs(menge), self._dort()))
        except Exception:
            logger.warning("ETF-Modus: Orders nicht abrufbar. Ob der Bot einen Verkauf vergessen hat, prueft der naechste Durchlauf", exc_info=True)
            self._suche_haengt = "Die Order-Historie ist nicht abrufbar"
            return False
        if self._offene() or (self.e._stop_event.is_set() and not not_aus):
            return False                           # der Kill-Switch kam dazwischen, dann koennte der Verkauf seiner sein
        for tk, nr, stueck, wann in gefunden:
            a = self._neue_absicht("VERKAUF", None, tk, stueck, self._letzter_kurs(tk), pos.get(tk), None, NOTVERKAUF, 0.0)
            a.update(order_id=nr, zeit=wann, uhr=0.0)
            self.st["notverkauf"] = [*(self.st.get("notverkauf") or []), a]
            self._melden(f"vergessen-{nr}", f"ETF-Modus: Verkauf von {tk} nachgetragen", f"Bei Trading 212 steht ein Verkauf des Bots über "
                         f"{stueck:g} Stück, den er nicht mehr kannte (nach einer älteren Sicherung oder vom Kill-Switch bei voller Platte). Er "
                         f"trägt ihn jetzt nach.", settings)
        if gefunden:
            self._speichern(pflicht=not not_aus)
        self._durchgesehen = True
        return True

    @be._einzeln
    def _bestand_pruefen(self, pos: dict, settings: dict, aktiv: bool = True) -> bool:
        """Liegt beim Broker noch alles, was laut Journal dem Bot gehoert? True = ja, weiterhandeln. Stuecke, die ein Mensch in
        data/eigene_bestaende.json als seine eingetragen hat, zaehlen nicht mit. Liegt MEHR da, fragt die Engine, wem es gehoert
        (BotEngine._bestand_pruefen, siehe auch _mehr_da). aktiv = False: anderer Modus, ein Verkauf von Hand sperrt dann nichts.
        Wartet der Bot nur noch auf die Antwort des Menschen, steht in _sicher, was er so lange verkaufen darf."""
        if self.e.dry_run:
            return True
        unklar, eigene = 0, self.e._eigene_bestaende(settings)
        titel, self._sicher = sorted({t["ticker"] for t in self._lose()}), {}
        if self.st.get("frage") not in (None, *titel):      # ausgetragen, aber das Programm endete, bevor es hier stand. Die Sperre loest ein Mensch
            self.st["frage"] = None                # sonst gaelte sie beim naechsten Kauf als laengst beantwortet
            self._speichern(pflicht=False)
        for tk in titel:
            lose = self._lose(tk)
            journal = sum(float(t["quantity"]) for t in lose)
            depot = float(pos[tk].quantity) if tk in pos else 0.0
            broker = max(depot - eigene.get(tk, 0.0), 0.0)

            # Aktiensplit: andere Stueckzahl, aber derselbe eingesetzte Betrag. Bei Kauf oder Verkauf von Hand aendert er sich.
            # 1,49 statt 1,5: Bei 3 zu 2 kommt oft 1,4999999999999998 heraus. Kleinere Splits zaehlen hier nicht, denn nach Teilverkaeufen weicht der
            # Einstand im Depot von dem im Journal ab, und ein kleiner Kauf von Hand saehe dann genauso aus. Der Bot fragt in dem Fall.
            # Was gehandelt wurde, bevor Journal und Depot zuletzt zusammenpassten, erklaert den Unterschied nicht und spricht nicht gegen einen Split.
            faktor = broker / journal
            betrag_broker = broker * float(pos[tk].average_price or 0.0) if tk in pos else 0.0
            betrag_journal = sum(float(t["quantity"]) * float(t["entry_price"]) for t in lose)
            if (tk not in eigene and not 0.67 < faktor < 1.49 and betrag_journal > 0
                    and abs(betrag_broker / betrag_journal - 1) < 0.05 and not self.e._gehandelt(tk, self._stand_seit(tk), self._bekannte_ids)):
                for t in lose:
                    self.e.journal.scale_trade(t["id"], faktor)
                self._fehlt_seit.pop(tk, None)
                self._melden(f"split-{tk}", f"ETF-Modus: Aktiensplit {tk}",
                             f"Aus {journal:g} wurden {broker:g} Stück bei gleichem Einsatz. Das Journal ist angepasst.", settings)
                continue

            fehlt = journal - broker
            if fehlt < GENAU or (_voll(broker, journal) and (fehlt * self._letzter_kurs(tk) < MINDESTWERT
                                                             or _voll(fehlt, self._geduldet.get(tk, 0.0)))):
                self._fehlt_seit.pop(tk, None)
                self._frage_zurueckziehen(tk)
                if fehlt > -GENAU:             # liegt mehr da, sind das vielleicht noch nicht eingetragene eines Menschen
                    self._stimmte[tk] = self._dort()
                elif -fehlt * self._letzter_kurs(tk) >= MINDESTWERT:      # weniger entsteht beim Runden, siehe BotEngine._unbekannter_bestand
                    unklar += self._mehr_da(tk, journal, depot, eigene.get(tk, 0.0), settings, aktiv)
                continue
            unklar += 1
            self._fehlbestand(tk, journal, depot, eigene.get(tk, 0.0), settings, aktiv)
        if unklar > len(self._sicher):         # zu einem Titel zaehlt er noch, traegt gerade etwas aus oder weiss nicht, was sicher ist
            self._sicher = {}
        return not unklar

    def _fehlbestand(self, tk: str, journal: float, depot: float, eigene: float, settings: dict, aktiv: bool) -> None:
        """Beim Broker liegt WENIGER als im Journal. Erst nach 3 Durchlaeufen ernst nehmen (Aussetzer oder spaete Anzeige), dann:
        Steht ein Verkauf in der Order-Historie, der nicht vom Bot ist, wird er gebucht. Findet sich keiner, wird nichts geraten:
        Der Bot fragt nach FRAGE_NACH Durchlaeufen den Menschen, bei neuen Zahlen noch einmal. Loescht der die Sperrdatei, gilt
        der Bestand im Depot, zu dem gefragt war. Hat er danach noch einmal gehandelt oder seine eigenen geaendert, fragt der Bot neu, schon
        nach drei Durchlaeufen: Der Mensch ist ja gerade da, und so lange geht auch kein faelliger Verkauf raus. Nur ein leeres Depot wartet er laenger ab.
        Fehlen hoechstens 0,2 %, haelt der Bot deshalb nicht an, sondern macht ohne Rueckfrage weiter."""
        fehlt = journal - max(depot - eigene, 0.0)
        n, zuletzt = self._fehlt_seit.get(tk, (0, fehlt))
        n = n + 1 if _voll(fehlt, zuletzt) else 1          # der Bestand aendert sich noch: von vorn zaehlen
        self._fehlt_seit[tk] = (n, fehlt)
        gefragt, stand = self.st.get("frage") == tk, zahl(self.st.get("frage_depot"))
        frei = gefragt and not self._frage_offen(tk)
        if frei and zahl(self.st.get("frage_eigene")) is None:      # gerade freigegeben: So viele eigene stehen dabei in der Datei
            self.st["frage_eigene"], n = eigene, 1
            self._fehlt_seit[tk] = (n, fehlt)      # von vorn zaehlen: Hat er eben noch einmal gehandelt, zeigt das Depot es vielleicht noch nicht
            self._speichern(pflicht=False)
        if n < 3:
            return
        if fehlt * self._letzter_kurs(tk) < MINDESTWERT and fehlt < journal:      # Reste vom Runden: nicht der Rede wert, dafuer fragt der Bot niemanden
            self._verkauf_buchen(tk, fehlt, self._letzter_kurs(tk), "Abgleich: Rest unter 1 Euro", None, "schaetzung", settings)
            return
        if frei and (stand is None or abs(depot - stand) < GENAU) and abs(eigene - zahl(self.st["frage_eigene"])) < GENAU:
            if self._verkauf_buchen(tk, fehlt, self._letzter_kurs(tk), UEBERNOMMEN, None, "schaetzung", settings):
                self.st["frage"] = None
                self._daneben_merken(tk, eigene)
                self._speichern()
                self._melden(f"uebernommen-{tk}", f"ETF-Modus: {tk} angepasst", f"{fehlt:g} Stück sind aus dem Journal ausgetragen, wie "
                             f"freigegeben. Der Kurs dazu ist geschätzt.", settings)
            return
        # mit eigenen: Wessen verkauft wurden, weiss nur der Mensch
        beleg = None if eigene or (not depot and self._kam_nur_leer_an(tk)) else self._handverkauf(tk, journal, depot, settings)
        sofort = frei and depot > 0                # Ein leeres Depot ist meist nur ein Aussetzer: Dann nicht schon nach drei Durchlaeufen fragen
        if beleg and beleg[2] and beleg[3]:        # evtl. mehr als fehlt (er hat danach selbst welche gekauft). Zeigt die Historie erst einen Teil: warten
            self._handverkauf_buchen(tk, *beleg[:3], settings, aktiv)
        elif (n >= FRAGE_NACH or sofort) and _voll(journal - fehlt, journal):
            self._geduldet[tk] = fehlt
            logger.warning("ETF-Modus: In %s fehlen %g von %g Stueck, ein Verkauf dazu ist nicht zu finden. Es geht trotzdem weiter.",
                           tk, fehlt, journal)
        elif n >= FRAGE_NACH or sofort:
            sicher = self._sicher_seine(tk, depot, eigene) if aktiv else None
            if n < FRAGE_NACH:                     # Seinen letzten Kauf zeigt die Historie vielleicht noch nicht: nicht mehr, als bei der Frage davor sicher war
                datei = self.st.get("frage_datei")
                damals = zahl(datei[0]) if isinstance(datei, list) and datei else None      # War das nichts, kam wohl das Depot leer an: noch abwarten
                sicher = None if None in (sicher, stand, damals) or stand <= damals else min(sicher, stand - damals)
            if sicher is not None:
                self._sicher[tk] = sicher
            if eigene:
                text = (f"Im Depot liegen {depot:g} Stück {tk}. Davon sind laut eigene_bestaende.json {eigene:g} deine, dazu müssten {journal:g} vom "
                        f"Bot kommen. Hast du eigene verkauft, berichtige die Zahl in eigene_bestaende.json. Sind die des Bots verkauft, lösche "
                        f"data/order_unklar.json, dann trägt er sie aus.")
            else:
                text = (f"Im Journal stehen {journal:g} Stück {tk}, im Depot liegen {depot:g}. Ein Verkauf dazu ist nicht zu finden. Bitte in der "
                        f"App nachsehen. Stimmt der Bestand dort, lösche data/order_unklar.json, dann übernimmt ihn der Bot.")
            text = f"Bestand unklar. {text}"
            if gefragt and (self.e._order_unklar_lesen() or {}).get("grund") == text[:500]:
                return                                     # gefragt ist schon, mit genau diesen Zahlen
            if self._sperren(tk, text):
                self.st.update(frage=tk, frage_depot=depot, frage_eigene=None, frage_datei=[eigene, self.e._eigene_gespeichert()])
                self._speichern()
                self._melden(f"weg-{tk}-{depot:g}-{eigene:g}", f"ETF-Modus: Bestand in {tk} unklar", f"{text} Bis dahin kauft der Bot nichts. Steht ein "
                             f"Verkauf an, verkauft er nur, was sicher ihm gehört.", settings)

    def _kam_nur_leer_an(self, tk: str) -> bool:
        """Der Titel fehlt ganz im Depot. Liegt er beim frischen Blick doch da, oder steckt laut Kontostand noch Geld in Wertpapieren, war es ein
        Aussetzer und kein Verkauf. Ein Verkauf in der Order-Historie ist dann kein Beleg: Nach dem Einspielen einer aelteren Sicherung hat ein
        Mensch vielleicht nur die Stuecke verkauft, von denen der Bot nichts mehr wusste."""
        try:
            return any(p.ticker == tk for p in self.e._depot_geprueft())
        except Exception:
            return True

    def _mehr_da(self, tk: str, journal: float, depot: float, eigene: float, settings: dict, aktiv: bool) -> bool:
        """Beim Broker liegt MEHR als erwartet. Vielleicht hat ein Mensch erst Stuecke des Bots verkauft und dann selbst welche gekauft, bevor der
        Bot danach suchen konnte. Dann gehoert ihm weniger, als im Journal steht, und sein naechster Verkauf traefe Stuecke des Menschen. Das zeigt
        nur die Order-Historie. Der Bot sieht dort nach, wenn das Depot drei Durchlaeufe lang gleich bleibt, und dann alle zehn Minuten wieder,
        denn sie kann nachhinken. Gebucht wird nur, wenn sie genau erklaert, was im Depot liegt.
        True = in diesem Durchlauf nicht handeln: Er hat noch nicht nachsehen koennen oder gerade etwas gebucht. Auf eine Historie, die gar nicht
        antwortet, wartet er hoechstens FRAGE_NACH Durchlaeufe, sonst ginge ein faelliger Verkauf nie raus."""
        zahlen, jetzt = (journal, depot, eigene), be.time.monotonic()
        alt, n, naechster = self._mehr.get(tk, (None, 0, 0.0))
        n, naechster = (n + 1, naechster) if alt == zahlen else (1, float("-inf"))
        self._mehr[tk] = zahlen, n, naechster
        if n < 3 or jetzt < naechster:
            return n < 3
        beleg = self._handverkauf(tk, journal, depot, settings)
        if beleg is None:
            return naechster == float("-inf") and n < FRAGE_NACH      # hat er zu diesen Zahlen schon einmal nachgesehen, haelt ihn das nicht auf
        if beleg[2] and beleg[3]:
            self._handverkauf_buchen(tk, *beleg[:3], settings, aktiv)      # klappt das nicht, versucht er es im naechsten Durchlauf wieder
            return True
        self._mehr[tk] = zahlen, n, jetzt + 600.0
        return False

    def _handverkauf_buchen(self, tk: str, kurs: float, order_ids: str, stueck: float, settings: dict, aktiv: bool) -> None:
        """Ein Mensch hat Stuecke des Bots verkauft: austragen und sagen. Gekauft wird erst wieder, wenn er es freigibt. Laesst sich das Journal gerade
        nicht beschreiben, findet der naechste Durchlauf dasselbe noch einmal."""
        text, gefragt = f"In {tk} wurden {stueck:g} Stück außerhalb des Bots verkauft.", self.st.get("frage") == tk
        if aktiv:                                  # Erst sperren, dann buchen: Endet das Programm dazwischen, kaufte er sie sonst ohne Freigabe zurueck
            text += " Der Bot kauft erst nach Freigabe wieder. Freigabe: data/order_unklar.json löschen."
            self.st["freigabe"] = {**(self.st.get("freigabe") or {}), tk: [text, self._sperren(tk, text)]}      # siehe _freigabe_fehlt
        if gefragt:
            self.st["frage"] = None
        if aktiv or gefragt:
            self._speichern()
        if self._verkauf_buchen(tk, stueck, kurs, VON_HAND, order_ids, "broker", settings):
            self._fehlt_seit.pop(tk, None)
            self._melden(f"hand-{tk}-{order_ids}", f"ETF-Modus: {tk} von Hand verkauft", f"{text} Das Journal ist angepasst.", settings)

    def _sicher_seine(self, tk: str, depot: float, eigene: float) -> Optional[float]:
        """Es fehlen Stuecke, und welche verkauft wurden, weiss nur der Mensch. So viele gehoeren auf jeden Fall dem Bot: was im Depot liegt, ohne die
        eingetragenen des Menschen. Was er gekauft hat, seit Journal und Depot zuletzt zusammenpassten, steht vielleicht noch nicht in seiner Datei
        und bleibt deshalb auch liegen. None = gerade nicht zu sagen, die Order-Historie fehlt oder reicht nicht so weit zurueck."""
        try:
            orders, reicht = orders_laut_historie(self.e.client, tk, self._stand_seit(tk))
        except Exception as exc:
            logger.warning("ETF-Modus: Order-Historie nicht abrufbar (%s), solange in %s Stuecke fehlen, wird nichts verkauft", exc, tk)
            return None
        gekauft = sum(v.menge for v, bestellt, _ in orders if bestellt > 0 and von_mensch(v.eintrag) is not False)
        return max(depot - eigene - gekauft, 0.0) if reicht else None

    def _verfuegbar(self, tk: str) -> float:
        """So viele Stueck darf der Bot verkaufen: seine laut Journal. Fehlen welche, nur die, die sicher ihm gehoeren."""
        return min(self._stueck(tk), self._sicher.get(tk, float("inf")))

    def _frage_zurueckziehen(self, tk: str) -> None:
        """Der Bestand stimmt wieder (Aussetzer vorbei, Datei berichtigt): Die Frage an den Menschen hat sich erledigt. Hatte sie eine
        Sperre ueberschrieben, die nur er aufhebt, kommt die im naechsten Durchlauf wieder (siehe _freigabe_fehlt)."""
        if self.st.get("frage") != tk:
            return
        info = self.e._order_unklar_lesen() or {}
        unsere = (info.get("art"), info.get("ticker")) == ("etf", tk)
        self.st["frage"] = None
        if unsere and self.st.get("freigabe"):
            self.st["freigabe"] = {x: [text, False] for x, (text, _) in self.st["freigabe"].items()}
        self._speichern()
        if unsere:
            self.e._kaufsperre_loesen()

    def _daneben_merken(self, tk: str, stueck: float) -> None:
        """So viele Stuecke eines Menschen lagen neben denen des Bots, als Journal und Depot zuletzt sicher zusammenpassten: vor dem letzten Kauf, oder
        als er das Depot bestaetigt hat. Ab da rechnet _handverkauf nach. In seiner Datei steht spaeter vielleicht etwas anderes."""
        self.st["daneben"] = {**(self.st.get("daneben") or {}), tk: [self._letzter_stand(tk), max(stueck, 0.0)]}

    def _handverkauf(self, tk: str, journal: float, depot: float, settings: dict) -> Optional[tuple[float, str, float, bool]]:
        """Hat ein Mensch Stuecke des Bots verkauft (App, Webseite)? (Kurs, Order-IDs, Stueck, erklaert), 0 Stueck = nein. erklaert: Zusammen mit
        seinen uebrigen Orders passt dann genau, was im Depot liegt. None = die Order-Historie ist nicht abrufbar.
        Was davon schon im Journal steht, zaehlt mit: In derselben Order kann er auch eigene verkauft haben. Was vor dem letzten Kauf ausgetragen
        wurde, nicht: Dessen Order liegt noch frueher und kommt in der Rechnung gar nicht vor."""
        try:
            seit = self._letzter_stand(tk)
            daneben = (self.st.get("daneben") or {}).get(tk) or [None, None]
            schon = [t for t in self.e.journal.get_trades(limit=200) if t["ticker"] == tk and t["exit_reason"] == VON_HAND
                     and datetime.fromisoformat(t["exit_time"]).timestamp() >= seit + UHR_SPIELRAUM_S]
            ausgetragen = {nr for t in schon for nr in str(t["t212_exit_order_id"] or "").split(",")} - {""}
            kurs, ids, stueck, _, erklaert = self.e._handverkauf(
                tk, journal, depot, seit, self._bekannte_ids() - ausgetragen, self._letzter_kurs(tk), settings,
                sum(float(t["quantity"]) for t in schon), ausgetragen, vorher_eigene=True, geloescht=self._eigene_frueher().get(tk, 0.0),
                anfangs=zahl(daneben[1]) if daneben[0] == seit else None)
            return kurs, ids, stueck, erklaert
        except Exception as exc:
            logger.warning("ETF-Modus: Order-Historie nicht abrufbar (%s), Bestand in %s noch ungeklaert", exc, tk)
            return None

    def _bekannte_ids(self) -> set[str]:
        """Order-IDs, deren Ausgang schon gebucht ist oder die nichts bewirkt haben. Eine gesuchte Order kann keine davon sein. Ging die
        Antwort auf eine gebuchte Order verloren, fehlt ihre ID noch. Dann wird sie jetzt in der Historie gesucht, sonst hielte der Bot
        seine eigene Order fuer eine von Hand. Wirft, wenn die Historie nicht abrufbar ist."""
        ids = set(self.st.get("verworfen") or [])
        for t in self.e.journal.get_trades(limit=200):
            for feld in ("t212_entry_order_id", "t212_exit_order_id"):
                ids.update(str(t[feld] or "").split(","))
        for a in self.st.get("ohne_id") or []:
            if not a["order_id"] and self._dort() - self._gesendet(a) < OHNE_ID_TAGE * 86400:
                a["order_id"] = getattr(self._suchen(a, ids), "order_id", None)
            ids.add(str(a["order_id"] or ""))
        return ids - {""}

    def _letzter_kurs(self, tk: str) -> float:
        kurs = float((self.e.state.last_signals.get(tk) or {}).get("price") or 0.0)
        if kurs > 0:
            return kurs
        try:
            return float(self._lose(tk)[-1]["entry_price"])
        except Exception:                          # nichts im Journal, oder es ist unlesbar
            return 0.0

    # ------------------------------------------------------------------ Papier und Kurs pruefen
    def _papier_pruefen(self, symbol: str, tk: str, settings: dict) -> bool:
        """Ist der Ticker wirklich der gemeinte ETF, und handelt er in der Kontowaehrung? Einmal am Tag."""
        heute = self._jetzt().date().isoformat()
        if self._geprueft.get(tk) == heute:
            return True
        info = self.e.client.get_instrument_metadata(tk)
        if info is None:
            bekannt = self.e.client.known_tickers()
            if bekannt and tk not in bekannt:
                self._hindernis = f"Trading 212 kennt {tk} nicht"
                self._melden("ticker", f"ETF-Modus: Ticker {tk} unbekannt", "Trading 212 kennt ihn nicht. Mit check_tickers.py suchen "
                             "und etf_ticker berichtigen. Es wird nicht gehandelt.", settings)
            else:
                self._hindernis = "Die Instrumentenliste von Trading 212 ist nicht abrufbar"
                logger.warning("ETF-Modus: Instrumentenliste gerade nicht abrufbar, naechster Versuch im naechsten Durchlauf")
            return False
        soll, ist = ISIN.get(symbol), str(info.get("isin") or "")
        if soll and ist != soll and (ist or self._stueck(tk) <= 0):      # fehlt sie in der Liste, wird nichts Neues gekauft, was der Bot haelt, schon
            self._melden("isin", f"ETF-Modus: {tk} ist {'das falsche Papier' if ist else 'nicht prüfbar'}",
                         f"ISIN {ist or 'fehlt'} statt {soll}. Es wird nicht gehandelt.", settings)
            return False
        waehrung, konto = str(info.get("currencyCode") or "").upper(), self.e.client.get_account_currency()
        if waehrung and waehrung != konto:
            self._melden("waehrung", f"ETF-Modus: {tk} handelt in {waehrung}", f"Das Konto läuft in {konto}. Es wird nicht gehandelt.", settings)
            return False
        self._geprueft[tk] = heute
        return True

    def _kurs(self, symbol: str, tk: str, pos: dict, settings: dict) -> float:
        """Aktueller Kurs: vom Broker, wenn der ETF im Depot liegt, sonst von Yahoo (rund 15 Minuten alt). Der letzte Schluss von
        Yahoo prueft beide. Fehlt er, reicht der Kurs vom Broker: Zu dem wird auch gehandelt. Aus dem von Yahoo folgt dagegen die
        Stueckzahl. Deshalb muss dort der Schluss vom letzten Handelstag sein, und der Kurs darf nicht aus der Reihe tanzen. Traegt
        Yahoo diesen Schluss erst spaeter nach, gilt der letzte 5-Minuten-Kurs von dem Tag."""
        jetzt = self._jetzt()
        kurs, grenze = float(getattr(pos.get(tk), "current_price", 0.0) or 0.0), MAX_KURSSPRUNG
        try:
            schluss = self._tageskurse(symbol, "1mo", jetzt.date(), settings)
        except MarketDataError as exc:
            if kurs <= 0:
                raise
            logger.warning("ETF-Modus: %s, es gilt der Kurs von Trading 212 (%.2f)", exc, kurs)
            return kurs
        letzter_schluss = float(schluss.iloc[-1])
        if kurs <= 0:
            grenze, soll = MAX_KURSSPRUNG_YAHOO, letzter_handelstag_vor(jetzt.date(), symbol)
            if schluss.index[-1].date() < soll:
                letzter_schluss = self._schluss_aus_minuten(symbol, soll, letzter_schluss, schluss.index[-1].date(), settings)
            df = be.fetch_candles(symbol, "5m", "1d", timeout_seconds=int(settings.get("market_data_timeout_seconds", 20)))
            zeit = df.index[-1]
            zeit = zeit if zeit.tzinfo else zeit.tz_localize(BERLIN)
            alter = (pd.Timestamp(jetzt) - zeit).total_seconds() / 60.0
            if alter > MAX_KURSALTER_MIN:
                raise MarketDataError(f"{symbol}: letzter Kurs ist {alter:.0f} Minuten alt")
            kurs, mitte = float(df["close"].iloc[-1]), float(df["close"].iloc[-5:].median())
            if not abs(kurs - mitte) <= MAX_AUSREISSER * mitte:                  # so herum gilt auch „nicht rechenbar“ als Fehler
                raise MarketDataError(f"{symbol}: Kurs {kurs:.2f} liegt weit neben den letzten Kerzen ({mitte:.2f})")
        if not (kurs > 0 and letzter_schluss > 0) or abs(kurs / letzter_schluss - 1) > grenze:
            raise MarketDataError(f"{symbol}: Kurs {kurs:.2f} unplausibel (letzter Schluss {letzter_schluss:.2f})")
        return kurs

    @staticmethod
    def _schluss_aus_minuten(symbol: str, tag: date, davor: float, davor_am: date, settings: dict) -> float:
        """Ersatz fuer den Schlusskurs von `tag`: der letzte 5-Minuten-Kurs des Tages. Yahoo laesst die Tageskerze manchmal tagelang aus
        (18., 21. und 28.12.2026), die 5-Minuten-Kerzen waren jedes Mal da. Er muss zum Schluss davor passen (`davor` vom Tag `davor_am`)."""
        df = be.fetch_candles(symbol, "5m", "5d", timeout_seconds=int(settings.get("market_data_timeout_seconds", 20)))
        kurse = df["close"].dropna()
        kurse = kurse[[t.date() == tag for t in kurse.index]]
        if kurse.empty:
            raise MarketDataError(f"{symbol}: letzter Schluss ist vom {davor_am}, erwartet {tag}")
        kurs = float(kurse.iloc[-1])
        if not (davor > 0 and abs(kurs / davor - 1) <= MAX_KURSSPRUNG):          # so herum gilt auch „nicht rechenbar“ als Fehler
            raise MarketDataError(f"{symbol}: Schluss vom {tag} fehlt, und der letzte 5-Minuten-Kurs {kurs:.2f} passt nicht zum {davor_am} ({davor:.2f})")
        logger.info("ETF-Modus: %s, Schluss vom %s fehlt bei Yahoo, es gilt der letzte 5-Minuten-Kurs %.2f", symbol, tag, kurs)
        return kurs

    # ------------------------------------------------------------------ Handeln
    def _handeln(self, ticker: dict[str, str], pos: dict, free_cash: float, nur_verkaufen: bool, settings: dict) -> None:
        # Nichts zu halten und nichts da: Dafuer braucht der Bot keinen Kurs.
        if self.st.get("schritte") is None and all(self.st["ziel"][s] == 0.0 and self._verfuegbar(tk) <= 0 for s, tk in ticker.items()):
            for tk in ticker.values():
                self.e.state.set_signal(tk, "HOLD", f"{self.st['grund']} | Ziel 0%, heute 0%", self._letzter_kurs(tk), {"ziel_pct": 0.0, "ist_pct": 0.0})
            self._fertig()
            return
        # Naechster Schritt ist ein Kauf, Kaeufe ruhen aber: gar nicht erst Kurse laden.
        if self.st.get("schritte") and self.st["schritte"][0]["art"] == "KAUF" and nur_verkaufen:
            s = self.st["schritte"][0]
            self.e.state.set_signal(ticker[s["etf"]], "HOLD", f"{self.st['grund']} | Ziel {s['anteil']:.0%}, aber Käufe ruhen "
                                    f"({self.e.ruhe_grund or self._ruht})", self._letzter_kurs(ticker[s["etf"]]), {})
            return
        if not all(self._papier_pruefen(s, tk, settings) for s, tk in ticker.items()):
            return
        try:
            kurse = {s: self._kurs(s, tk, pos, settings) for s, tk in ticker.items()}
        except MarketDataError as exc:
            self._hindernis = str(exc)
            logger.warning("ETF-Modus: kein brauchbarer Kurs, naechster Versuch im naechsten Durchlauf (%s)", exc)
            for tk in ticker.values():
                self.e.state.set_signal(tk, "SKIP", str(exc), self._letzter_kurs(tk), {})
            return
        self._hindernis = ""                   # bis hierher steht nichts mehr im Weg. Was gleich noch scheitert, traegt sich neu ein

        stueck = {s: self._verfuegbar(tk) for s, tk in ticker.items()}
        if self.e.dry_run:      # im Trockenlauf aendert sich das Bargeld beim Broker nicht, also selbst abziehen
            free_cash = max(0.0, free_cash - sum(float(t["quantity"]) * float(t["entry_price"]) for t in self._lose()))
        kapital = free_cash + sum(stueck[s] * kurse[s] for s in ticker)
        if kapital <= 0:
            self._hindernis = "Kein Kapital auf dem Konto"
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
        # Nach jeder Ablehnung bleibt 1 % mehr Bargeld uebrig: Der Kurs von Yahoo ist 15 Minuten alt, inzwischen kann es teurer sein.
        reserve = 1.0 - (float(settings.get("cash_safety_buffer_pct", 1.0)) + int(self.st.get("versuche") or 0)) / 100.0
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
        self._hindernis = f"{was}: {warum}"
        logger.warning("ETF-Modus: %s gescheitert (%s), Versuch %d von %d", was, warum, self.st["versuche"], MAX_VERSUCHE)
        if self.st["versuche"] >= MAX_VERSUCHE:
            self.st.update(schritte=[], erledigt=True)
            self._melden("gescheitert", f"ETF-Modus: {was} klappt nicht", f"{warum} Für heute ist Schluss, morgen neuer Versuch.", settings)
        self._speichern()

    # ------------------------------------------------------------------ Order senden
    def _neue_absicht(self, art: str, symbol: Optional[str], tk: str, stueck: float, kurs: float, p, free_cash: Optional[float], grund: str,
                      ziel: float) -> dict:
        fertig = [x for x in self._offene() if x["ticker"] == tk and x.get("ausgefuehrt")]
        try:
            journal = self._stueck(tk)
            for x in (x for x in self._offene() if x["ticker"] == tk):
                journal -= self._schon_eingetragen(x, journal)
        except Exception:                                                     # nur beim Kill-Switch: Journal unlesbar
            journal = stueck - sum(x["ausgefuehrt"][0] for x in fertig if x["art"] == "KAUF")
        return dict(symbol=symbol, ticker=tk, art=art, stueck=stueck, kurs=kurs, zeit=be.time.time(), order_id=None, unklar=False,
                    uhr=getattr(self.e.client, "uhr_abstand", None) or 0.0,   # so weit geht die Uhr hier neben der bei Trading 212, siehe _gesendet
                    vorher=float(p.quantity) if p else 0.0,                   # Bestand beim Broker vor der Order
                    einstand=float(p.average_price or 0.0) if p else 0.0,     # Durchschnittskurs vor der Order
                    journal_vorher=journal, bargeld=free_cash, grund=grund, ziel=ziel,
                    schon_drin=[x["zeit"] for x in fertig],                   # diese Orders zeigt `vorher` schon, das Journal noch nicht
                    # Umgekehrt: eben gebucht, aber das Depot kann nachhinken. Vielleicht ist `vorher` noch der Stand davor (siehe _laut_bestand)
                    vielleicht_drin=[-menge for wann, t, menge in self._gebucht if t == tk and be.time.monotonic() - wann < UHR_SPIELRAUM_S])

    @be._einzeln
    def _order(self, art: str, symbol: str, tk: str, stueck: float, kurs: float, pos: dict, free_cash: float, settings: dict,
               alles: bool = False) -> None:
        verkauf, p = art == "VERKAUF", pos.get(tk)
        if alles and p is not None:
            da = float(p.quantity) - self.e._eigene_bestaende(settings).get(tk, 0.0)
            if _voll(da, stueck):
                stueck = min(stueck, da)                # liegt ein Hauch weniger da: Mehr nimmt der Broker nicht an. Liegt mehr da, gehoert das
                #                                         einem Menschen, und sei es noch so wenig
        stueck = self.e.client.menge_abrunden(tk, stueck)
        if stueck <= 0 or stueck * kurs < max(MINDESTWERT, float(settings.get("swing_min_order_value", 2.0))):
            text = f"{art} {tk} entfällt: {stueck:g} Stück zu {kurs:.2f} ({self.e.client.erlaubte_stellen(tk)} Nachkommastellen erlaubt)."
            if verkauf:
                logger.info("ETF-Modus: Rest zu klein zum Verkaufen. %s", text)      # bleibt einfach liegen, kein Grund zu stoeren
            else:
                self._melden("zu-klein", "ETF-Modus: Order zu klein", text, settings)
            self._schritt_fertig()
            return
        if not verkauf and not self.e.dry_run and (warum := self._spricht_dagegen(tk, settings)):
            logger.warning("ETF-Modus: kein Kauf von %s. %s", tk, warum)
            self._hindernis = warum                     # naechster Durchlauf noch einmal, um 17 Uhr steht es in der Meldung
            return
        if self.e._stop_event.is_set():                 # Kill-Switch gedrueckt, waehrend Kurse geladen wurden: Der verkauft alles
            return
        a = self._neue_absicht(art, symbol, tk, stueck, kurs, p, free_cash, self.st["grund"], self.st["ziel"][symbol])
        self.st["absicht"] = a
        try:
            self._speichern()                           # MUSS vor dem Senden auf der Platte sein
        except Exception:
            self.st["absicht"] = None                   # Platte voll, nichts gesendet: Sonst hielte der Kill-Switch die Stuecke fuer unterwegs
            raise
        if self.e.dry_run:
            self._buchen(a, stueck, kurs, "dry_run", settings)
            return
        try:
            if not verkauf:
                self.e._kauf_noch_erlaubt()             # gerade eben pausiert? Dann OrderNotSentError
            order = self.e.client.place_market_order(tk, -stueck if verkauf else stueck)
        except OrderNotSentError as exc:                # sicher nichts beim Broker: naechster Durchlauf versucht es neu
            logger.warning("ETF-Modus: %s %s nicht gesendet (%s)", art, tk, exc)
            self._hindernis = f"{art} {tk} ließ sich nicht senden: {exc}"
            self.st["absicht"] = None
            self._speichern()
            return
        except OrderStatusUnknownError as exc:
            a["unklar"] = True
            self._speichern()
            if not verkauf:
                self.e._kaufsperre_setzen(tk, str(exc))              # keine Kaeufe, bis der Ausgang feststeht (siehe _sperre_loesen)
            self._melden(f"unklar-{art}", f"ETF-Modus: {art} {tk} unklar", "Die Antwort von Trading 212 fehlte. Der Bot sieht jede Minute nach, "
                         "was daraus wurde, und handelt so lange nicht. Findet er bis zum nächsten Handelstag nichts, entscheidet der Bestand "
                         "im Depot.", settings)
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
            if self._im_bestand(a, p, settings):
                self._buchen(a, stueck, *self._ausfuehrungskurs(a, p, stueck), settings)
                return
            if self.e._stop_event.is_set():             # Kill-Switch gedrueckt: nicht weiter warten, er klaert es (not_aus)
                break
        logger.warning("ETF-Modus: %s %s noch nicht in der Position zu sehen, der naechste Durchlauf klaert es", art, tk)

    def _wartet_schon(self, tk: str) -> str:
        """Vor einem Kauf: Liegt bei Trading 212 noch eine Order des Bots in diesem Titel, von der er nichts weiss? Das kommt vor, wenn nach einem
        Ausfall eine aeltere Sicherung eingespielt wurde, waehrend ein Kauf noch wartete. Ein zweiter Kauf braechte doppelt so viel Geld in
        den ETF wie geplant. Ist sie weg, wartet er noch fuenf Minuten: Wurde sie ausgefuehrt, zeigt das Depot die Stuecke evtl. erst etwas
        spaeter, und dann fragt er danach. Rueckgabe: der Grund, oder leer = nichts da. Orders eines Menschen zaehlen nicht."""
        try:
            offen = [o for o in self.e.client.get_open_orders() or [] if isinstance(o, dict) and o.get("ticker") == tk and not von_mensch(o)]
            fremd = [o for o in offen if str(o.get("id")) not in self._bekannte_ids()]
        except Exception as exc:
            return f"Ob bei Trading 212 noch eine Order in {tk} wartet, ist gerade nicht abrufbar ({exc})"
        if fremd:
            self._vergessene_order[tk] = be.time.monotonic()
            return f"Bei Trading 212 wartet schon eine Order in {tk}, von der der Bot nichts weiß. Bitte in der App nachsehen"
        if be.time.monotonic() - self._vergessene_order.get(tk, float("-inf")) < 300.0:
            return f"Bei Trading 212 ist gerade eine Order in {tk} fertig geworden, von der der Bot nichts wusste. Er wartet auf das Depot"
        return ""

    def _spricht_dagegen(self, tk: str, settings: dict) -> str:
        """Direkt vor einem Kauf: Wartet noch einer, von dem der Bot nichts weiss? Und ein letzter Blick ins Depot, wie im Swing-Modus
        (BotEngine._depot_frei): Kam es zu Beginn des Durchlaufs unvollstaendig an, kaufte er sonst ein zweites Mal, was schon da liegt.
        Rueckgabe: der Grund, oder leer = er darf kaufen."""
        if warum := self._wartet_schon(tk):
            return warum
        try:
            fremd = self.e._unbekannter_bestand(self.e._depot_geprueft(), settings)
        except Exception as exc:
            return f"Das Depot ist gerade nicht abrufbar ({exc})"
        return next((f"Bei Trading 212 liegen {da:g} Stück {x}, der Bot kennt {vom_bot:g}" for x, (da, vom_bot) in fremd.items()), "")

    @staticmethod
    def _bewegt(a: dict, p) -> float:
        """So viele Stueck sind seit dem Senden der Order dazugekommen (Kauf) bzw. weggegangen (Verkauf)."""
        jetzt = float(p.quantity) if p is not None else 0.0
        return (jetzt - a["vorher"]) * (-1 if a["art"] == "VERKAUF" else 1)

    def _im_bestand(self, a: dict, p, settings: dict, lange_weg: bool = False, not_aus: bool = False) -> bool:
        """Zeigt schon der Bestand, dass die Order ganz ausgefuehrt ist? Nur, wenn sich genau die bestellte Menge bewegt hat. Laufen mehrere im
        selben Titel (Kill-Switch neben einem Teilverkauf), laesst sich die Bewegung keiner zuordnen. Dann zaehlt nur die Historie.
        Wissen Historie oder offene Orders es sicher, gilt das. Sonst zaehlt das Depot, mit drei Ausnahmen:
        - Der Titel fehlt ganz. Ist er verkauft, oder kam das Depot nur leer an? Er muss mehrmals nacheinander fehlen (lange_weg, siehe
          _absicht_klaeren), und die Order muss bei Trading 212 angekommen sein (sie hat eine Nummer oder lag schon offen da).
        - Ob sie ankam, ist unbekannt. Vielleicht war das ein Mensch, der gerade genauso viel gehandelt hat. Dann sieht der Bot erst ein
          paar Mal nach, ob die Historie es noch zeigt.
        - Nach einem Verkauf liegt mehr da, als uebrig bleiben darf. Vielleicht zeigt das Depot gerade erst den Verkauf davor."""
        if sum(x["ticker"] == a["ticker"] for x in self._offene()) != 1 or abs(self._bewegt(a, p) - a["stueck"]) >= GENAU:
            return False                       # auch knapp daneben: Dann hat noch jemand gehandelt, und die Historie weiss es genau
        sicher = self._laut_broker(a, p)
        if sicher is not None:
            return sicher
        if p is None:
            return lange_weg and self._angekommen(a)
        if not self._angekommen(a) and not self._oft_genug(a, "bewegt", not_aus):
            return False
        bleibt = self.e._eigene_bestaende(settings).get(a["ticker"], 0.0) + a["journal_vorher"] - a["stueck"]
        return a["art"] == "KAUF" or float(p.quantity) < bleibt + GENAU

    @staticmethod
    def _angekommen(a: dict) -> bool:
        """Ist die Order sicher bei Trading 212 angekommen? Sie hat eine Nummer oder lag schon offen da."""
        return bool(a["order_id"] or a.get("zuletzt_offen"))

    def _laut_broker(self, a: dict, p) -> Optional[bool]:
        """Im Depot hat sich genau die bestellte Menge bewegt. War das diese Order? True = ja, laut Order-Historie. Steht dort nur ein Teil, hinkt
        sie nach (nicht, wenn der Titel ganz fehlt: Dann kam vielleicht das Depot leer an). False = nein: laut Historie wurde nichts
        ausgefuehrt, die Order liegt noch offen da, oder sie hat keine Nummer, und ein Mensch hat seitdem gehandelt. None = nichts zu finden."""
        try:
            ausgang = self._laut_historie(a)
            if ausgang is not None:
                a["order_id"] = ausgang.order_id
                return _voll(ausgang.menge, a["stueck"]) or (p is not None and ausgang.menge > 1e-6)
            if any(self._ist_unsere(o, a) for o in self.e.client.get_open_orders() or []):
                return False
            if not a["order_id"] and any(von_mensch(v.eintrag) for v, _, _ in orders_laut_historie(
                    self.e.client, a["ticker"], self._gesendet(a) - UHR_SPIELRAUM_S)[0]):
                return False
        except Exception:
            logger.warning("ETF-Modus: Orders in %s nicht abrufbar, es zaehlt das Depot", a["ticker"], exc_info=True)
        return None

    def _ausfuehrungskurs(self, a: dict, p, stueck: float) -> tuple[float, str]:
        """Echter Kurs der Order: aus der Order-Historie, sonst aus der Aenderung von Durchschnittskurs (Kauf) oder Kontostand
        (Verkauf) gerechnet, zuletzt der Kurs vor der Order. Lag vorher nichts im Depot, ist der Durchschnittskurs genau der bezahlte. Dann
        darf er weit neben dem Kurs von Yahoo liegen, mit dem der Bot gerechnet hat."""
        kauf = a["art"] == "KAUF"
        kurs, quelle = self.e._sell_fill_price(a.get("order_id"), a["ticker"], stueck, None if kauf else a.get("bargeld"), a["kurs"])
        if quelle == "schaetzung" and kauf and p is not None and p.average_price and float(p.quantity) > a["vorher"]:
            gerechnet = (float(p.quantity) * float(p.average_price) - a["vorher"] * a["einstand"]) / (float(p.quantity) - a["vorher"])
            if abs(gerechnet / a["kurs"] - 1) < (MAX_KURSSPRUNG if a["vorher"] <= GENAU else 0.05):
                return gerechnet, "broker"
        return kurs, quelle

    # ------------------------------------------------------------------ Ausgang einer Order klaeren
    def _offene_klaeren(self, pos: dict, settings: dict, not_aus: bool = False) -> bool:
        """Klaert die gesendeten Orders der Reihe nach. Steht der Ausgang von einer fest, ist fuer die uebrigen das Depot von eben zu alt:
        Zeigt es den gerade gebuchten Kauf noch nicht, saehe ein Verkauf aehnlicher Groesse wie ausgefuehrt aus. True = es sind noch welche
        uebrig, bitte mit einem frischen Depot noch einmal."""
        offen = self._offene()
        for a in offen:
            self._absicht_klaeren(a, pos, settings, not_aus)
            if len(self._offene()) != len(offen):
                return bool(self._offene())
        return False

    @be._einzeln
    def _absicht_klaeren(self, a: dict, pos: dict, settings: dict, not_aus: bool = False) -> None:
        """Eine Order wurde gesendet (oder sollte gerade gesendet werden), ist aber noch nicht gebucht. Grund: Absturz,
        Neustart, verlorene Antwort oder langsame Ausfuehrung. Es zaehlt, was der Broker sagt: erst der Bestand, dann die
        offenen Orders, dann die Order-Historie. not_aus: Aufruf vom Kill-Switch, der wartet keine Fristen ab."""
        if not any(x is a for x in self._offene()):
            return                             # inzwischen erledigt (Kill-Switch und Bot-Thread klaeren dieselbe Order)
        if a.get("ausgefuehrt"):               # Ausgang steht fest, nur der Eintrag ins Journal ging noch nicht
            self._buchen(a, *a["ausgefuehrt"], settings)
            return
        if not a["order_id"]:                  # Der Client sendet abgerundet neu, wenn der Broker weniger Nachkommastellen erlaubt
            a["stueck"] = self.e.client.menge_abrunden(a["ticker"], a["stueck"]) or a["stueck"]
        was, p, jetzt = f"{a['art']} {a['ticker']}", pos.get(a["ticker"]), self._dort()
        # Fehlt der Titel im Depot, ist er verkauft oder war nie da. Oder das Depot kam leer an, auch mehrmals. Der Bot glaubt es deshalb erst,
        # wenn er ihn mehrmals nacheinander nicht sieht. Der Kill-Switch kann nicht Minuten warten, ihm reichen Sekunden.
        lange_weg = p is None and self._oft_genug(a, "weg", not_aus)
        if p is not None:
            self._vergeblich.pop((a["zeit"], "weg"), None)
        if self._im_bestand(a, p, settings, lange_weg, not_aus):
            logger.warning("ETF-Modus: %s wurde beim Broker ausgefuehrt und wird jetzt gebucht", was)
            self._buchen(a, a["stueck"], *self._ausfuehrungskurs(a, p, a["stueck"]), settings)
            return
        if jetzt - self._gesendet(a) < ABSICHT_FRIST_S and not not_aus:
            return
        try:
            wartet = [o for o in self.e.client.get_open_orders() or [] if self._ist_unsere(o, a)]
            if wartet:
                a["zuletzt_offen"] = jetzt
                self._speichern(pflicht=False)
                if not_aus and a["art"] == "KAUF":
                    self.e.client.cancel_order(str(wartet[0]["id"]))      # was daraus wurde, zeigt der naechste Versuch
        except Exception as exc:
            logger.warning("ETF-Modus: offene Orders nicht abrufbar (%s), Klaerung im naechsten Durchlauf", exc)
            return
        if wartet:
            if not not_aus:
                self._melden("order-offen", f"ETF-Modus: {was} wartet noch", "Die Order liegt bei Trading 212 und ist noch nicht ausgeführt.", settings)
            return
        still = jetzt - self._lebte(a)         # so lange gibt es kein Lebenszeichen mehr
        try:
            ausgang = self._laut_historie(a)
        except Exception as exc:               # ohne Historie wird nichts geschlossen und nichts neu gesendet
            logger.warning("ETF-Modus: Order-Historie nicht abrufbar (%s), Klaerung im naechsten Durchlauf", exc)
            if still >= HISTORIE_FRIST_S:
                self._melden("historie", f"ETF-Modus: {was} noch ungeklärt", "Trading 212 zeigt die Order-Historie gerade nicht. "
                             "Der Bot handelt erst wieder, wenn der Ausgang der letzten Order feststeht.", settings)
            return
        if ausgang is not None:                # steht in der Historie: Deren Menge gilt, auch wenn es nur ein Teil ist
            a["order_id"] = ausgang.order_id
            menge, warum = ausgang.menge, "Trading 212 hat die Order storniert oder abgelehnt."
        elif (self._blicke(a) < MIN_BLICKE and not not_aus) or still < HISTORIE_FRIST_S:
            return
        else:                                  # nirgends zu finden: Der Bestand entscheidet, auch eine Teilausfuehrung zaehlt
            if p is None and not lange_weg:
                return                         # vielleicht kam nur das Depot leer an
            nie_da = not_aus and p is None and a["art"] == "VERKAUF" and not self._angekommen(a)
            if nie_da and (self.e._eigene_bestaende(settings).get(a["ticker"], 0.0) > 0 or a["vorher"] > a["journal_vorher"] + GENAU):
                return                         # die des Menschen fehlen auch: Das Depot stimmt sicher nicht, ein zweiter Verkauf traefe evtl. seine
            try:                               # Kill-Switch, Depot leer, Verkauf nie bestaetigt: noch einmal. Was nicht mehr da ist, lehnt der Broker ab
                menge, glatt = (0.0, True) if nie_da else self._laut_bestand(a, p, settings)
            except Exception as exc:
                logger.warning("ETF-Modus: Depot oder Order-Historie nicht abrufbar (%s), Klaerung im naechsten Durchlauf", exc)
                return
            if not glatt and any(x is not a and x["ticker"] == a["ticker"] and not self._ueberfaellig(x, jetzt) for x in self._offene()):
                self._noch_abwarten(a, was, menge, jetzt, settings, not_aus)      # sagt es dem Menschen
                return                         # vielleicht war es die andere Order, erst zum Teil ausgefuehrt. Das zeigt nur die Historie
            if self._noch_abwarten(a, was, menge, jetzt, settings, not_aus):
                return
            # Da hat eben noch jemand gehandelt, oder jemand genau so viel, wie die Order wollte: Die Historie zeigt es gleich
            offen = "raetsel" if not glatt else "bewegt" if menge > 1e-6 and not self._angekommen(a) else ""
            if offen and not self._oft_genug(a, offen, not_aus):
                return
            warum = "Die Order ist bei Trading 212 nicht zu finden, der Bestand ist unverändert."
        if menge > 1e-6:
            if not _voll(menge, a["stueck"]):
                logger.warning("ETF-Modus: %s nur teilweise ausgefuehrt (%g von %g)", was, menge, a["stueck"])
            self._buchen(a, menge, *self._ausfuehrungskurs(a, p, menge), settings)
            return
        if a["order_id"]:
            self.st["verworfen"] = [*(self.st.get("verworfen") or [])[-19:], str(a["order_id"])]
        self._sperre_loesen(a)
        notverkauf = a is not self.st.get("absicht")
        if ausgang is None and a["art"] == "VERKAUF" and (not_aus or notverkauf):      # schon nach Minuten verloren gegeben, nicht erst am naechsten Tag
            self._aufgegeben[a["ticker"]] = (a["stueck"], a["vorher"] > a["journal_vorher"] + GENAU)
            self._durchgesehen = False         # taucht die Order doch noch in der Historie auf, findet _vergessene_suchen sie dort
        if notverkauf:                         # Die Stuecke liegen noch da, der Rest des Bots kuemmert sich
            self._notverkauf_erledigt(a)
            return
        if a["unklar"] or not a["order_id"]:
            self._melden(f"klar-{a['art']}", f"ETF-Modus: {was} geklärt", f"{warum} Der Bot versucht es noch einmal.", settings)
        self._versuch_gescheitert(was, warum, settings)

    def _blicke(self, a: dict, was: str = "gesucht", abstand_s: float = 30.0) -> int:
        """Wie oft hat der Bot diese Order schon vergeblich gesucht bzw. (was = "weg") ihren Titel nacheinander nicht im Depot gesehen, dort eine
        passende Bewegung ohne Beleg gesehen ("bewegt") oder eine, die nicht aufgeht ("raetsel")?
        Blicke im Abstand von mindestens abstand_s zaehlen. Nach einem Neustart faengt er von vorn an. Sonst wuerde der erste Blick
        entscheiden, und gerade dann kann die Anzeige beim Broker hinterherhinken."""
        jetzt = be.time.monotonic()
        n, zuletzt = self._vergeblich.get((a["zeit"], was), (0, float("-inf")))
        if jetzt - zuletzt >= abstand_s:
            n, zuletzt = n + 1, jetzt
        self._vergeblich[(a["zeit"], was)] = (n, zuletzt)
        return n

    def _oft_genug(self, a: dict, was: str, not_aus: bool) -> bool:
        """Hat der Bot oft genug nachgesehen, um sich auf das Depot zu verlassen? Der Kill-Switch kann nicht Minuten warten, ihm reichen Sekunden."""
        return self._blicke(a, was, 2.5 if not_aus else 30.0) >= (KILL_BLICKE if not_aus else MIN_BLICKE)

    def _laut_bestand(self, a: dict, p, settings: dict) -> tuple[float, bool]:
        """Die Order ist nirgends zu finden: Wie viele Stueck hat sie laut Depot bewegt, und geht die Rechnung glatt auf? Was andere Orders im
        selben Titel seitdem bewegt haben, zaehlt nicht. Sicher fremd ist, was aus der App kam oder ueber eine andere Menge geht. Sonst kann
        es unsere sein, wenn die Uhren weit auseinandergehen.
        Bei fremden Orders rund um die Sendezeit ist offen, ob `vorher` sie schon enthielt: Die Uhren gehen verschieden, und das Depot kann
        nachhinken. Deshalb rechnet der Bot beides durch. Ebenso bei einer Order des Bots, deren Ausgang beim Senden noch offen oder gerade erst
        gebucht war (vielleicht_drin). Geht es einmal glatt auf (nichts oder alles bewegt), gilt das. „Nichts“ geht vor, denn eine ausgefuehrte Order
        stuende in der Historie. Sonst zaehlt, was nach Journal und eigenen Stuecken des Menschen im Depot liegen muesste.
        Stehen noch andere Orders des Bots aus (Kill-Switch neben einem Teilverkauf), geht es nur glatt auf, wenn sich nichts bewegt hat, genau so
        viel wie die anderen oder genau so viel wie alle zusammen. Sonst kann es eine der anderen sein, die erst zum Teil ausgefuehrt ist."""
        tk, zeit, kauf = a["ticker"], self._gesendet(a), a["art"] == "KAUF"
        orders, _ = orders_laut_historie(self.e.client, tk, zeit - UHR_SPIELRAUM_S)
        bekannt = self._bekannte_ids()         # erst danach: Eine ID, die noch fehlte, steht dann sicher auch in dieser Historie
        fremd = [(wann, v.menge if (bestellt > 0) == kauf else -v.menge) for v, bestellt, wann in reversed(orders)      # aelteste zuerst
                 if v.order_id not in bekannt and (von_mensch(v.eintrag) or not _voll(abs(bestellt), a["stueck"]))]
        rechnungen = [self._bewegt(a, p) - sum(menge for _, menge in fremd)]                    # `vorher` enthielt keine davon
        for wann, menge in fremd:
            if wann <= zeit + UHR_SPIELRAUM_S:
                rechnungen.append(rechnungen[-1] + menge)                                       # ... auch diese schon
        gemessen = len(rechnungen)
        for menge in a.get("vielleicht_drin") or []:
            rechnungen += [r + (menge if kauf else -menge) for r in rechnungen]
        # Eine andere kommt nur in Frage, wenn sich auch seit deren Senden genug bewegt hat
        neben = [x for x in self._offene() if x is not a and x["ticker"] == tk]
        andere = [x["stueck"] * (1 if x["art"] == a["art"] else -1) for x in neben if self._bewegt(x, p) > x["stueck"] - GENAU]
        zusammen = [sum(teil) for n in range(1, len(andere) + 1) for teil in combinations(andere, n)]
        for meine in (0.0, a["stueck"]):
            if any(abs(r - z - meine) < GENAU for r in rechnungen for z in zusammen):
                return meine, True
        zuletzt = []
        if not neben:                                                                           # sonst fehlt im Journal noch mehr
            anders = (float(p.quantity) if p is not None else 0.0) - self._stueck(tk) - self.e._eigene_bestaende(settings).get(tk, 0.0)
            zuletzt = [anders if kauf else -anders]
        # „Nichts“ geht vor. Sonst zaehlt zuerst, was gemessen ist, dann das Journal, und erst dann die Annahme, dass `vorher` eine eben gebuchte Order
        # noch nicht enthielt: War sie dort zum Teil schon zu sehen, ergibt diese Rechnung manchmal zufaellig genau die bestellte Menge.
        for bewegt in [*(r for r in rechnungen if _voll(r + a["stueck"], a["stueck"])), *rechnungen[:gemessen], *zuletzt, *rechnungen[gemessen:]]:
            if _voll(bewegt + a["stueck"], a["stueck"]):
                return 0.0, True
            if _voll(bewegt, a["stueck"]) and not neben:
                return a["stueck"], True
        return min(max(rechnungen[0], 0.0), a["stueck"]), False

    def _noch_abwarten(self, a: dict, was: str, menge: float, jetzt: float, settings: dict, not_aus: bool) -> bool:
        """Die Order ist seit HISTORIE_FRIST_S nirgends zu finden. Darf jetzt schon der Bestand entscheiden? Erst am naechsten Handelstag, auch
        wenn Trading 212 sie nie bestaetigt hat (Absturz beim Senden, Antwort verloren): Zeigt es eine Ausfuehrung spaeter als sonst, ginge
        dieselbe Order ein zweites Mal raus. Kam sie wirklich nie an, kostet das Warten einen Tag, also fast nichts.
        Gezaehlt wird ab dem letzten Lebenszeichen: Eine Order, die ueber Nacht wartet, wird erst am Morgen ausgefuehrt.
        Nur der Kill-Switch wartet nicht so lange, er soll ja verkaufen: Einen Verkauf, den Trading 212 nie bestaetigt hat, sendet er neu.
        menge: so viel hat sich laut Bestand bewegt. Ist das nur ein Teil, hat Trading 212 die Order angenommen, oder ein Mensch hat gehandelt,
        und die Historie zeigt es noch nicht."""
        angenommen = self._angekommen(a) or (menge > 1e-6 and not _voll(menge, a["stueck"]))
        if (not_aus and a["art"] == "VERKAUF" and not angenommen) or self._ueberfaellig(a, jetzt):
            return False
        if angenommen or not a["unklar"]:      # fehlte die Antwort, weiss der Mensch es schon (siehe _order)
            warum = "Trading 212 hat die Order angenommen, zeigt sie aber nirgends." if angenommen else \
                "Das Programm endete genau beim Senden, und bei Trading 212 ist die Order nicht zu finden."
            self._melden("verschwunden", f"ETF-Modus: {was} noch ungeklärt", f"{warum} Der Bot wartet. Findet er bis zum nächsten Handelstag "
                         "nichts, entscheidet der Bestand im Depot.", settings)
        return True

    def _ueberfaellig(self, a: dict, jetzt: float) -> bool:
        """Ist seit dem letzten Lebenszeichen der Order der Handelstag vorbei, an dem sie spaetestens ausgefuehrt worden waere?"""
        lebte = self._lebte(a)
        return datetime.fromtimestamp(jetzt, BERLIN).date() > self._handelstag_ab(lebte) and jetzt - lebte > VERSCHWUNDEN_S

    @staticmethod
    def _handelstag_ab(wann: float) -> date:
        """An diesem Tag wird eine Order spaetestens ausgefuehrt, die es um `wann` noch gab: am selben, sonst am naechsten Handelstag. Sonst heisst:
        nach Boersenschluss oder so kurz davor, dass sie es vielleicht nicht mehr geschafft hat (Kill-Switch um 17:28)."""
        t = datetime.fromtimestamp(wann, BERLIN)
        tag = t.date() + timedelta(days=int(t.hour * 60 + t.minute >= xetra_schluss(t.date()) - VOR_SCHLUSS_MIN))
        while not xetra_offen(tag):
            tag += timedelta(days=1)
        return tag

    @staticmethod
    def _gesendet(a: dict) -> float:
        """Wann die Order rausging, nach der Uhr von Trading 212. Geht die hier grob falsch, handelt der Bot nicht, der Kill-Switch aber
        schon. Er faende seine Order sonst in der Historie nicht wieder."""
        return float(a["zeit"]) + (zahl(a.get("uhr")) or 0.0)

    def _lebte(self, a: dict) -> float:
        """Das letzte Lebenszeichen der Order, nach der Uhr von Trading 212: gesendet, oder sie lag noch offen da."""
        return max(self._gesendet(a), float(a.get("zuletzt_offen") or 0.0))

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
        andere = {str(x["order_id"]) for x in self._offene() if x["order_id"]}      # die gehoeren schon zu einer anderen Absicht
        return self._suchen(a, self._bekannte_ids() | andere)

    def _suchen(self, a: dict, ohne: set[str]) -> Optional[OrderAusgang]:
        """Eine Order ohne ID in der Historie suchen: Titel, Menge, Richtung und Zeit muessen passen."""
        g, zeit = self._gesucht(a), self._gesendet(a)
        return order_ausgang(self.e.client, ticker=g["ticker"], menge=g["quantity"], seit=zeit - UHR_SPIELRAUM_S, bis=zeit + 600, ohne=ohne)

    def _sperre_loesen(self, a: dict) -> None:
        """Der Ausgang dieses Kaufs steht jetzt fest. Stammt die Kaufsperre von ihm, hebt der Bot sie selbst auf."""
        info = self.e._order_unklar_lesen() if a["art"] == "KAUF" and a["unklar"] else None
        if info and info.get("ticker") == a["ticker"] and info.get("art") == "kauf_unklar":
            self.e._kaufsperre_loesen()
            logger.warning("ETF-Modus: Ausgang von %s %s geklaert, Kaufsperre aufgehoben", a["art"], a["ticker"])

    def _notverkauf_erledigt(self, a: dict) -> None:
        self.st["notverkauf"] = [x for x in self.st.get("notverkauf") or [] if x is not a]
        self._speichern()

    # ------------------------------------------------------------------ Buchen
    def _buchen(self, a: dict, stueck: float, preis: float, quelle: str, settings: dict) -> bool:
        """Traegt die ausgefuehrte Order ins Journal ein, genau einmal. Stuerzt der Bot zwischen Journal und Zustandsdatei
        ab, wird beim naechsten Mal nur noch gebucht, was im Journal fehlt. Laesst sich das Journal gerade nicht beschreiben
        (gesperrt, Platte voll), bleibt die Absicht stehen, und der naechste Durchlauf holt es nach (False)."""
        kauf, tk = a["art"] == "KAUF", a["ticker"]
        grund = a["grund"] if a["grund"] == NOTVERKAUF else f"{KENNUNG} {a['ziel']:.0%}: {a['grund']}"
        kauf_davor = not kauf and any(x["art"] == "KAUF" and x["ticker"] == tk and x.get("ausgefuehrt") for x in self._offene())
        try:
            schon = (self._stueck(tk) - a["journal_vorher"]) * (1 if kauf else -1)
            offen = stueck - max(schon, 0.0)
            eigene = self.e._eigene_bestaende(settings).get(tk, 0.0)
            davor = a["vorher"] - eigene
            if not kauf and davor > 1e-6 and abs(davor - stueck) <= 1e-6 and _voll(stueck, a["stueck"]):
                # Laut Depot ist nichts mehr da, also auch kein Hauch mehr im Journal (vom Runden). Bleibt dort mehr uebrig, hinkte das Depot
                # wohl einem Kauf hinterher: Dann bleibt der Rest stehen, sonst wuesste niemand mehr davon. Bei einem nachgetragenen Verkauf
                # (_vergessene_suchen) ist `vorher` der Stand danach, also kleiner: Was da noch liegt, bleibt auch im Journal.
                # Haelt ein Mensch eigene, kann seine Zahl veraltet sein. Dann gilt das nur fuer Reste unter 1 Euro.
                alles = self._stueck(tk)
                offen = alles if (alles - offen) * preis < MINDESTWERT or (not eigene and _voll(offen, alles)) else offen
            if offen > 1e-6 and kauf:
                self.e.journal.log_entry(ticker=tk, yf_symbol=a["symbol"], quantity=offen, entry_price=preis, entry_reason=grund,
                                         stop_loss=0.0, take_profit=0.0, t212_entry_order_id=a["order_id"], signal_price=a["kurs"],
                                         # der Moment der Order, nicht des Eintrags: Kauft oder verkauft ein Mensch dazwischen, zaehlt das mit
                                         entry_time=datetime.fromtimestamp(float(a["zeit"]), timezone.utc).isoformat())
            if kauf and self._lose(tk):            # leer: Der Kill-Switch hat sie schon wieder verkauft, und das ist zuerst gebucht
                self._daneben_merken(tk, a["vorher"] - a["journal_vorher"])
            # Steht der Kauf davor noch nicht im Journal, gibt es dort auch noch nichts zu schliessen: Er kommt zuerst dran
            gebucht = kauf or (not kauf_davor and (offen <= 1e-6 or self._verkauf_buchen(tk, offen, preis, grund, a["order_id"], quelle, settings)))
            self._merken(settings)
        except Exception:
            logger.exception("ETF-Modus: %s %s ausgefuehrt, aber nicht ins Journal eingetragen", a["art"], tk)
            gebucht = False
        if not gebucht:
            a["ausgefuehrt"] = [stueck, preis, quelle]
            self._speichern(pflicht=False)
            self._melden("journal", "ETF-Modus: Journal nicht beschreibbar", f"{a['art']} {tk} ({stueck:g} Stück) ist ausgeführt, steht aber noch "
                         f"nicht im Journal. Der Bot holt das nach und handelt so lange nicht.", settings)
            return False
        logger.info("ETF-Modus: %s %s x%g @ %.4f (%s), Kurs aus: %s", a["art"], tk, stueck, preis, a["grund"], quelle)
        self._gebucht = [*self._gebucht[-9:], (be.time.monotonic(), tk, stueck if kauf else -stueck)]
        if not a["order_id"] and not self.e.dry_run:
            self.st["ohne_id"] = [*(self.st.get("ohne_id") or [])[-9:], a]      # siehe _bekannte_ids. Gespeichert wird gleich danach
        damals = zahl(self.st.get("frage_depot")) or 0.0
        if not kauf and self.st.get("frage") == tk and damals > 0:      # was der Bot seit der Frage selbst verkauft hat, liegt nicht mehr da
            self.st["frage_depot"] = max(damals - stueck, 0.0)
        for x in self._offene():               # laufen noch andere Orders in diesem Titel, faengt deren Rechnung beim neuen Stand an
            if x is not a and x["ticker"] == tk:
                x["journal_vorher"] += stueck if kauf else -stueck
                if a["zeit"] not in (x.get("schon_drin") or []):
                    x["vorher"] += stueck if kauf else -stueck
                    if a["zeit"] < x["zeit"]:      # war beim Senden noch offen: Vielleicht zeigte `vorher` das schon, dann zaehlt es jetzt doppelt
                        x["vielleicht_drin"] = [*(x.get("vielleicht_drin") or []), stueck if kauf else -stueck]
        if a is not self.st.get("absicht"):
            self._notverkauf_erledigt(a)
        elif kauf or _voll(stueck, a["stueck"]):
            self._schritt_fertig()
        else:                                  # nur ein Teil verkauft, den Rest hat der Broker verworfen: gleich noch einmal, aber nicht endlos
            self._versuch_gescheitert(f"VERKAUF {tk}", f"Trading 212 hat nur {stueck:g} von {a['stueck']:g} Stück verkauft.", settings)
        self._sperre_loesen(a)
        be.notify(f"Trading212-Bot: {'Kauf' if kauf else 'Verkauf'} {tk}", f"{stueck:g} Stück zu {preis:.2f} | {grund}",
                  enabled=settings.get("desktop_notifications_enabled", True))
        if kauf and a["kurs"] > 0 and abs(preis / a["kurs"] - 1) > MAX_KURSFEHLER:
            self._melden("kurs", f"ETF-Modus: {tk} zu anderem Kurs gekauft", f"Gerechnet hat der Bot mit {a['kurs']:.2f}, bezahlt sind {preis:.2f}. Die "
                         f"Stückzahl passt deshalb nicht ganz zum Ziel, die nächste Umschichtung gleicht das aus. Entweder war der Kurs von Yahoo "
                         f"falsch, oder die Order hat gewartet und der Kurs lief so lange weiter.", settings)
        return True

    def _verkauf_buchen(self, tk: str, stueck: float, preis: float, grund: str, order_id: Optional[str], quelle: str,
                        settings: dict) -> bool:
        """Schliesst Journal-Eintraege, aelteste zuerst. Ein Eintrag wird geteilt, wenn nur ein Teil verkauft ist.
        False = Journal gerade nicht beschreibbar. Was schon geschlossen ist, bleibt es."""
        rest = stueck
        for los in self._lose(tk):
            if rest <= 1e-6:
                break
            menge = float(los["quantity"])
            if menge > rest + 1e-6:
                los, menge = self.e._nur_teil(los, rest), rest
            if self.e._close_in_journal(los, tk, preis, grund, order_id, settings, signal_price=preis, price_source=quelle) is None:
                return False
            rest -= menge
        return True
