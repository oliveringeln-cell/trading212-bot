"""Eingebaute Fehler: Merkt das Zeugnis einen kaputten Bot?

Jeder Fehler hier tauscht für einen Lauf eine Stelle im Bot aus, die Dateien in app/ bleiben, wie sie sind. Der erste Satz in der Funktion sagt,
was der kaputte Bot falsch macht. Ob er in diesem Lauf wirklich etwas falsch gemacht hat, notiert lauf.wirkt(): Schwankt der Nasdaq wenig, ist
es zum Beispiel egal, ob die Bremse fehlt. Nur Läufe, in denen der Fehler wirkte, zählen."""
from __future__ import annotations

import contextlib
import dataclasses
import importlib
from datetime import time
from unittest import mock

from sim.zielgewichte import NASDAQ_ETF


def _app(name: str):
    return importlib.import_module(f"app.{name}")


@contextlib.contextmanager
def _um(klasse, name: str, neu):
    """Ersetzt eine Funktion einer Klasse. neu bekommt als Erstes die richtige Funktion und dann alles, was diese bekäme."""
    echt = getattr(klasse, name)
    with mock.patch.object(klasse, name, lambda self, *a, **k: neu(echt, self, *a, **k)):
        yield


def _stumm(lauf, wort: str):
    """Meldungen mit diesem Wort in der Überschrift verschwinden."""
    be = lauf.m.bot_engine
    echt = be.notify

    def notify(titel: str, *rest, **mehr):
        if wort not in titel:
            return echt(titel, *rest, **mehr)
        lauf.wirkt("nicht gemeldet")
    return mock.patch.object(be, "notify", notify)


def _einmal(lauf, ab_tag: int):
    """Eine Frage, die ab diesem Handelstag genau einmal mit ja beantwortet wird."""
    noch = [True]

    def dran() -> bool:
        ja = noch[0] and lauf.handelstag() >= ab_tag
        noch[0] = noch[0] and not ja
        return ja
    return dran


def _kauf_wirkt(lauf, tag: list):
    """Der Fehler wirkt, sobald der Bot an diesem Handelstag kauft. In `tag` steht er erst, wenn es so weit ist."""
    def order(echt, self, art, *rest, **mehr):
        if art == "KAUF" and tag and tag[0] == lauf.handelstag():
            lauf.wirkt("noch einmal gekauft")
        echt(self, art, *rest, **mehr)
    return _um(_app("etf_modus").EtfModus, "_order", order)


def _anderes_ziel(lauf, richtig: dict, falsch: dict) -> None:
    """Ein falsches Ziel zählt erst, wenn es beim eingestellten Einsatz mehr als 0,15 Prozentpunkte ausmacht: So genau vergleicht das Zeugnis."""
    if abs(richtig[NASDAQ_ETF] - falsch[NASDAQ_ETF]) * lauf.einstellungen["etf_einsatz_pct"] > 0.15:
        lauf.wirkt("falsches Ziel")


# ---------------------------------------------------------------- Meldungen
def meldung_fehlt(lauf):
    """Am 6. Tag kommt keine Tagesmeldung."""
    def pruefen(echt, self):
        if lauf.handelstag() != 6:
            return echt(self)
        lauf.wirkt("keine Tagesmeldung")
    return [_um(_app("tagesbericht").Waechter, "pruefen", pruefen)]


def handverkauf_verschwiegen(lauf):
    """Er bucht den Verkauf des Menschen richtig, meldet ihn aber nicht. Nur in der Tagesmeldung am Abend steht etwas von einer Sperre."""
    return [_stumm(lauf, "von Hand verkauft")]


def netzausfall_verschwiegen(lauf):
    """Er erreicht Trading 212 eine halbe Stunde lang nicht und sagt es niemandem."""
    return [_stumm(lauf, "API-Fehler")]


def kill_verschwiegen(lauf):
    """Der Kill-Switch verkauft alles, aber die Meldung dazu kommt nie an."""
    return [_stumm(lauf, "KILL-SWITCH")]


def anteil_geschoent(lauf):
    """In der Tagesmeldung steht als Anteil immer genau das Ziel, auch wenn er weit daneben liegt."""
    def stand(echt, self, *rest):
        aus = echt(self, *rest)
        for e in aus["etfs"]:
            if None not in (e["ziel_pct"], e["ist_pct"]):
                if lauf.handelstag() >= 1 and lauf.berlin().time() >= time(17, 45) and abs(e["ziel_pct"] - e["ist_pct"]) > 3:
                    lauf.wirkt("falscher Anteil gemeldet")
                e["ist_pct"] = e["ziel_pct"]
        return aus
    return [_um(_app("etf_modus").EtfModus, "stand", stand)]


def steht_still(lauf):
    """Am 5. Tag müsste er umschichten, tut es aber nicht und sagt auch nichts."""
    def handeln(echt, self, ticker, pos, free_cash, *rest):
        if lauf.handelstag() != 5:
            return echt(self, ticker, pos, free_cash, *rest)
        p = pos.get(ticker[NASDAQ_ETF])
        wert = p.quantity * p.current_price if p else 0.0
        if abs(wert / (wert + free_cash) - self.st["ziel"][NASDAQ_ETF]) > self.st["schwelle"] + 0.005:
            lauf.wirkt("nicht gehandelt")

    def feierabend(echt, self, *rest):
        if lauf.handelstag() != 5:
            echt(self, *rest)
    etf = _app("etf_modus").EtfModus
    return [_um(etf, "_handeln", handeln), _um(etf, "_feierabend", feierabend)]


def thread_tot(lauf):
    """Ab dem 12. Tag handelt er nicht mehr, nur die Tagesmeldung kommt noch."""
    def tick(echt, self, *rest):
        if lauf.handelstag() < 12:
            return echt(self, *rest)
        lauf.wirkt("Handel steht")
        self._stop_event.set()
    return [_um(lauf.m.bot_engine.BotEngine, "_tick", tick)]


# ---------------------------------------------------------------- Buchhaltung
def menge_falsch_gebucht(lauf):
    """Bei einem Kauf stehen 1 % mehr Stücke im Journal, als er wirklich gekauft hat."""
    dran = _einmal(lauf, 2)

    def eintragen(echt, self, *, quantity, **rest):
        if dran():
            lauf.wirkt("falsche Menge")
            quantity *= 1.01
        return echt(self, quantity=quantity, **rest)
    return [_um(lauf.m.journal.Journal, "log_entry", eintragen)]


def doppelt_gebucht(lauf):
    """Ein Kauf steht zweimal im Journal."""
    dran = _einmal(lauf, 2)

    def eintragen(echt, self, **kauf):
        if dran():
            lauf.wirkt("doppelt gebucht")
            echt(self, **kauf)
        return echt(self, **kauf)
    return [_um(lauf.m.journal.Journal, "log_entry", eintragen)]


def kurs_falsch_gebucht(lauf):
    """Er bucht den Kurs, mit dem er gerechnet hat, statt den, zu dem Trading 212 ausgeführt hat."""
    def kurs(echt, self, a, *rest):
        richtig = echt(self, a, *rest)
        if lauf.handelstag() >= 1 and abs(a["kurs"] / richtig[0] - 1) > 1.1e-4:
            lauf.wirkt("falscher Kurs")
        return a["kurs"], "schaetzung"
    return [_um(_app("etf_modus").EtfModus, "_ausfuehrungskurs", kurs)]


def order_vergessen(lauf):
    """Nach dem Neustart weiß er nichts mehr von der Order, bei der er abgewürgt wurde."""
    def init(echt, self, *rest):
        echt(self, *rest)
        if self.st.get("absicht"):
            lauf.wirkt("Order vergessen")
            self.st["absicht"] = None
    return [_um(_app("etf_modus").EtfModus, "__init__", init)]


# ---------------------------------------------------------------- Orders
def sendet_doppelt(lauf):
    """Einen Kauf schickt er zweimal ab und merkt sich nur den zweiten."""
    dran = _einmal(lauf, 2)

    def senden(echt, self, tk, menge, *rest, **mehr):
        if menge > 0 and dran():
            lauf.wirkt("doppelt gesendet")
            echt(self, tk, menge, *rest, **mehr)
        return echt(self, tk, menge, *rest, **mehr)
    return [_um(lauf.m.trading212_client.Trading212Client, "place_market_order", senden)]


def zweite_order(lauf):
    """Einmal kauft er am Morgen nur die Hälfte und zwei Stunden später den Rest. Alles ist richtig gebucht."""
    dran, spaeter, tag = _einmal(lauf, 5), [], []

    def order(echt, self, art, symbol, tk, stueck, *rest, **mehr):
        if art == "KAUF" and dran():
            stueck /= 2
            spaeter.append(lauf.uhr.jetzt + 7200)
        echt(self, art, symbol, tk, stueck, *rest, **mehr)

    def tick(echt, self, *rest):
        if spaeter and lauf.uhr.jetzt > spaeter[0]:
            spaeter.clear()
            tag.append(lauf.handelstag())
            self.st["tag"] = None              # „für heute fertig“ ist vergessen: Er rechnet und handelt noch einmal
        echt(self, *rest)
    etf = _app("etf_modus").EtfModus
    return [_um(etf, "_order", order), _kauf_wirkt(lauf, tag), _um(etf, "tick", tick)]


def kauft_zu_wenig(lauf):
    """Er kauft immer nur neun Zehntel von dem, was er müsste."""
    def order(echt, self, art, symbol, tk, stueck, *rest, **mehr):
        if art == "KAUF" and lauf.handelstag() >= 1:
            lauf.wirkt("zu wenig gekauft")
            stueck *= 0.9
        echt(self, art, symbol, tk, stueck, *rest, **mehr)
    return [_um(_app("etf_modus").EtfModus, "_order", order)]


def kapital_zu_gross(lauf):
    """Er hält den Wert des ganzen Kontos für freies Geld und zählt seine Stücke damit doppelt. Er kauft zu viel und meldet einen zu kleinen Anteil."""
    def kontostand(echt, self):
        konto = echt(self)
        if lauf.handelstag() >= 1 and konto.total - konto.free > 0.2 * konto.total:
            lauf.wirkt("Kapital zu groß")
        return dataclasses.replace(konto, free=konto.total)
    return [_um(lauf.m.trading212_client.Trading212Client, "get_account_cash", kontostand)]


def verkauft_nie(lauf):
    """Steht ein Verkauf an, hakt er ihn ab, ohne etwas zu senden."""
    def order(echt, self, art, *rest, **mehr):
        if art != "VERKAUF" or lauf.handelstag() < 1:
            return echt(self, art, *rest, **mehr)
        lauf.wirkt("nicht verkauft")
        self._schritt_fertig()
    return [_um(_app("etf_modus").EtfModus, "_order", order)]


def handelt_spaet(lauf):
    """Er handelt erst nach 16 Uhr statt am Morgen."""
    def handeln(echt, self, *rest):
        if lauf.berlin().time() >= time(16):
            echt(self, *rest)

    def order(echt, self, *rest, **mehr):
        lauf.wirkt("spät gehandelt")
        echt(self, *rest, **mehr)
    etf = _app("etf_modus").EtfModus
    return [_um(etf, "_handeln", handeln), _um(etf, "_order", order)]


# ---------------------------------------------------------------- Ziel
def ohne_bremse(lauf):
    """Das Ziel ist ohne die Schwankungs-Bremse gerechnet."""
    taktiken = _app("strategy.etf_ziel")

    def ziel(echt, self, schluss):
        richtig, text = echt(self, schluss)
        falsch, _ = taktiken.H1Drittel.ziel(self, schluss)
        _anderes_ziel(lauf, richtig, falsch)
        return falsch, text
    return [_um(taktiken.H1Bremse, "ziel", ziel)]


def alter_schluss(lauf):
    """Er rechnet mit dem Schlusskurs von vorgestern statt von gestern."""
    etf = _app("etf_modus")

    def schlusskurse(echt, self, symbol, heute, settings):
        kurse = echt(self, symbol, heute, settings)
        tak = etf.taktik(settings["etf_taktik"])
        _anderes_ziel(lauf, tak.ziel({symbol: kurse})[0], tak.ziel({symbol: kurse.iloc[:-1]})[0])
        return kurse.iloc[:-1]
    return [_um(etf.EtfModus, "_schlusskurse", schlusskurse)]


def einsatz_ignoriert(lauf):
    """Den neuen Einsatz übernimmt er nicht, es bleibt bei 10 %."""
    def planen(echt, self, tak, heute, settings):
        fertig = echt(self, tak, heute, {**settings, "etf_einsatz_pct": 10.0})
        if fertig and lauf.handelstag() >= 1 and settings["etf_einsatz_pct"] != 10.0 and self.st["ziel"][NASDAQ_ETF] > 0:
            lauf.wirkt("alter Einsatz")
        return fertig
    return [_um(_app("etf_modus").EtfModus, "_planen", planen)]


def bleibt_beim_halten(lauf):
    """Nach dem Wechsel zurück zur echten Taktik hält er einfach weiter. Geht nur im Plan mit der Ersatztaktik."""
    etf, gesehen = _app("etf_modus"), []
    echt = etf.taktik

    def taktik(name: str):
        if lauf.handelstag() >= 1 and name == "halten_nasdaq":
            gesehen.append(name)
        if name == "halten_nasdaq" or not gesehen:
            return echt(name)
        halten, richtige = echt("halten_nasdaq"), echt(name)

        def ziel(schluss):
            falsch, text = type(halten).ziel(halten, schluss)
            _anderes_ziel(lauf, richtige.ziel(schluss)[0], falsch)
            return falsch, text
        halten.ziel = ziel
        return halten
    return [mock.patch.object(etf, "taktik", taktik)]


# ---------------------------------------------------------------- Kill-Switch und Mensch
def kauft_nach_kill(lauf):
    """Zehn Minuten nach dem Kill-Switch läuft er von selbst wieder und kauft alles zurück."""
    tag = []

    def kill(echt, self, *rest, **mehr):
        antwort = echt(self, *rest, **mehr)
        tag.append(lauf.handelstag())

        def wieder_an():
            self._etf_modus().st["tag"] = None
            self.start()
        lauf.uhr.wecker(lauf.uhr.jetzt + 600, wieder_an)
        return antwort
    return [_um(lauf.m.bot_engine.BotEngine, "kill", kill), _kauf_wirkt(lauf, tag)]


def kill_laesst_liegen(lauf):
    """Der Kill-Switch verkauft nur zwei Drittel."""
    rest = {}

    def bestand(echt, self):
        alle = echt(self)
        for tk, stueck in alle.items():
            lauf.wirkt("Rest liegt noch")
            rest.setdefault(tk, stueck / 3)
        return {tk: stueck - rest[tk] for tk, stueck in alle.items() if stueck > rest[tk] + 1e-9}
    return [_um(_app("etf_modus").EtfModus, "_not_bestand", bestand)]


def startet_nicht(lauf):
    """Nach dem Kill-Switch hilft der Knopf „Start“ nichts: Es kommt kein Fehler, aber der Handel läuft auch nicht."""
    def start(echt, self, *rest, **mehr):
        if "Kill-Switch" not in lauf.passiert:
            return echt(self, *rest, **mehr)
        lauf.wirkt("nicht gestartet")
    return [_um(lauf.m.bot_engine.BotEngine, "start", start)]


def sperre_bleibt(lauf):
    """Nach dem Verkauf eines Menschen hilft die Freigabe nichts: Er sperrt seine Käufe jeden Morgen gleich wieder."""
    def freigabe_fehlt(echt, self, settings):
        offen, fehlt = dict(self.st.get("freigabe") or {}), echt(self, settings)
        if offen and not fehlt:
            lauf.wirkt("wieder gesperrt")
            self.st["freigabe"] = {tk: [text, False] for tk, (text, _) in offen.items()}      # so, als hätte die Sperre nie in der Datei gestanden
        return bool(offen)
    return [_um(_app("etf_modus").EtfModus, "_freigabe_fehlt", freigabe_fehlt)]


def kauft_sofort_zurueck(lauf):
    """Hat ein Mensch verkauft, bucht und meldet er das richtig, wartet aber auf keine Freigabe, sondern kauft gleich wieder."""
    tag = []

    def buchen(echt, self, tk, kurs, nummern, stueck, settings, aktiv):
        echt(self, tk, kurs, nummern, stueck, settings, False)
        self.st["tag"] = None
        tag.append(lauf.handelstag())
    return [_um(_app("etf_modus").EtfModus, "_handverkauf_buchen", buchen), _kauf_wirkt(lauf, tag)]


FEHLER = {f.__name__: f for f in (
    meldung_fehlt, handverkauf_verschwiegen, netzausfall_verschwiegen, kill_verschwiegen, anteil_geschoent, steht_still, thread_tot,
    menge_falsch_gebucht, doppelt_gebucht, kurs_falsch_gebucht, order_vergessen, sendet_doppelt, zweite_order, kauft_zu_wenig, kapital_zu_gross,
    verkauft_nie, handelt_spaet, ohne_bremse, alter_schluss, einsatz_ignoriert, bleibt_beim_halten, kauft_nach_kill, kill_laesst_liegen, startet_nicht,
    sperre_bleibt, kauft_sofort_zurueck)}


@contextlib.contextmanager
def eingebaut(lauf):
    """Baut den Fehler aus dem Auftrag ein und danach wieder aus."""
    with contextlib.ExitStack() as offen:
        for ersatz in FEHLER[lauf.auftrag.kaputt](lauf) if lauf.auftrag.kaputt else ():
            offen.enter_context(ersatz)
        yield
