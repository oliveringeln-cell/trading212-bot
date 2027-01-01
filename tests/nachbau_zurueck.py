"""Zufallstest: Der Server faellt aus, und der Bot laeuft mit einer AELTEREN Sicherung von data/ weiter, oder ganz ohne (ETF-Modus).
Selbst kein Test: benutzt von test_zufall.py. Alles andere kommt aus nachbau_etf.py (Uhr, Kurse, Trading 212, Regeln R1 bis R12).

    python tests/nachbau_zurueck.py --profil orders,kill --laeufe 200 --prozesse 4
    python tests/nachbau_zurueck.py --profil kill --saat 34 --laut              einen Lauf genau ansehen
    python tests/nachbau_zurueck.py --profil kill --art leer                    nur ohne Sicherung

Ein Lauf: Jeden Abend stellt der Fahrplan den Einsatz um, der Bot handelt also fast jeden Tag. Jeden Abend und einmal am Tag an einer zufaelligen Stelle
wird data/ kopiert. Ein- oder zweimal stirbt der Server an einer zufaelligen Stelle. Zehn Minuten bis vier Handelstage spaeter startet der Bot wieder, und
zwar mit einer dieser Kopien. Was der Bot nach der Kopie getan hat, weiss er nicht mehr. Trading 212 weiss es.
Vor dem Start bringt der Mensch eigene_bestaende.json auf den Stand von heute. Danach tut er nur, was in den Meldungen steht: unbekannte Stuecke in der
App verkaufen, auf Fragen antworten, Sperren loesen.

Was anders zaehlt als in nachbau_etf.py:
  R1  ein Kauf vor dem Ausfall zaehlt nicht mit: Hat der Mensch die Stuecke in der App verkauft, darf der Bot am selben Tag noch einmal kaufen.
      Zu viel im ETF faellt trotzdem auf, das prueft R2 mit dem wahren Bestand
  R4  kennt der Bot nach dem Ausfall Stuecke nicht mehr, muss er sie melden (R9). Mehr kann er nicht, bis der Mensch antwortet
  R6  ganz ohne Sicherung und in einem anderen Modus weiss der Bot nicht einmal, dass er je ETFs gehandelt hat. Dann nennt der Kill-Switch auch keine
  R7  gilt erst wieder, wenn alles geklaert ist, und nicht an dem Tag, an dem der Mensch unbekannte Stuecke verkauft"""
from __future__ import annotations

import os
import subprocess
import sys

if __name__ == "__main__" and os.environ.get("PYTHONHASHSEED") != "0":      # sonst ist die Reihenfolge von Mengen nicht wiederholbar
    sys.exit(subprocess.run([sys.executable, "-W", "ignore", *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}).returncode)

import argparse
import multiprocessing
import pathlib
import random
import re
import shutil
import tempfile
import threading
import traceback
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import nachbau_etf as ne
from nachbau_etf import TK, Absturz, Lauf, Rechner, Uhr, state_file

# nacht = Sicherung vom letzten Abend, tag = die letzte ueberhaupt, oft mitten im Handel, alt = zwei bis fuenf Abende alt,
# zerrissen = jede Datei aus einer von zwei Sicherungen, wie wenn waehrend des Kopierens gehandelt wird, leer = gar keine
ARTEN = ("nacht", "nacht", "tag", "alt", "zerrissen", "leer")


class ServerWeg(Exception):
    """Der Server kommt heute nicht wieder: Der Rest des Tages faellt aus."""


class Zurueck(Lauf):
    def __init__(self, saat, profil, tage, arten=ARTEN):
        super().__init__(saat, profil, tage)
        self.zr = zr = random.Random(f"Ruecksicherung {profil}-{saat}")
        self.ablage = pathlib.Path(tempfile.mkdtemp(prefix="pruef_zurueck_"))
        self.kopien = []                                    # [(wann, abends?, Ordner)]
        self.weg_am = {zr.randrange(3, max(tage - 6, 4)): zr.choice(arten) for _ in range(zr.choice([1, 2]))}      # Tag -> womit es danach weitergeht
        self.kopie_in = self.weg_in = self.weg_art = None   # nach so vielen Anfragen, Datei- oder Journal-Schritten
        self.nr, self.tot_bis, self.spaeter = -1, -1, None
        self.zurueck_am = self.verkauft_am = None
        self.gleich = zr.random() < 0.5                     # der Mensch verkauft unbekannte Stuecke gleich, nicht erst am Abend
        self._neustart, self.w.neustart = self.w.neustart, self.neustart

    # ---- Sicherungen
    def kopiere(self, abends):
        ziel = self.ablage / f"{len(self.kopien):04d}"
        shutil.copytree(self.w.ordner, ziel)
        self.kopien.append((Rechner.wahr(), abends, ziel))

    def waehle(self, art):
        """Die Sicherung, die eingespielt wird: eine, bei „zerrissen“ zwei, bei „leer“ keine."""
        k, abends = self.kopien, [x for x in self.kopien if x[1]]
        if art == "nacht" and abends:
            return [abends[-1]]
        if art == "tag" and k:
            return [k[-1]]
        if art == "alt" and abends:
            return [abends[max(0, len(abends) - self.zr.randrange(2, 6))]]
        if art == "zerrissen" and len(k) > 1:
            i = self.zr.randrange(max(0, len(k) - 4), len(k) - 1)
            return [k[i], k[i + 1]]
        return []

    def einspielen(self, art):
        w, b, quellen = self.w, self.w.b, self.waehle(art)
        for datei in list(w.ordner.iterdir()):
            datei.unlink()
        for name in sorted({d.name for _, _, o in quellen for d in o.iterdir()}):
            da = self.zr.choice(quellen)[2] / name
            if da.exists():
                shutil.copy2(da, w.ordner / name)
        # Was der Mensch selbst besitzt, traegt er vor dem Start richtig ein. Steht dort noch eine alte, zu grosse Zahl, haelt der Bot seine eigenen
        # Stuecke fuer die des Menschen und kauft zu viel (Saat 505, Profil historie)
        eigene = {TK: round(b.mensch, 6)} if b.mensch > 1e-6 else {}
        if state_file.lesen(w.ordner / "eigene_bestaende.json")[1] != eigene:
            self.eigene_speichern(eigene)
        for o in b.orders:
            o["tag"] = None                                 # zaehlt fuer R1 nicht mehr mit
        b.genommen = b.aufgefuellt = 0.0
        self.zurueck_am = self.freigegeben = Rechner.wahr()      # was der Bot davor versprochen hat, weiss er evtl. nicht mehr (R12)
        self.schon_gewarnt.add("mehr")                      # R4 ruht, siehe oben
        self.unbekannt_seit = None
        alter = " und ".join(f"{(Rechner.wahr() - wann) / 3600:.1f} Stunden alt" for wann, _, _ in quellen) or "keine"
        b.notiz(f"SICHERUNG ({art}): {alter}. Bot besitzt {b.bot:g}, beim Broker warten {len(b.offen())} Orders")
        self.statistik[f"Sicherung: {art}"] += 1
        self.statistik["Sicherung: eine Order wartete noch"] += bool(b.offen())
        self._neustart()
        b.notiz(f"  Journal {w.journal:g}, Zustand {w.zustand}")
        anders = b.bot - w.journal
        self.statistik["Journal kennt danach zu wenig" if anders > 1e-5 else "Journal kennt danach zu viel" if anders < -1e-5 else "Journal stimmt danach"] += 1

    # ---- Ausfall
    def schritt(self, wo):
        if threading.current_thread() is threading.main_thread():
            if self.kopie_in is not None:
                self.kopie_in -= 1
                if self.kopie_in <= 0:
                    self.kopie_in = None
                    self.kopiere(abends=False)
            if self.weg_in is not None:
                self.weg_in -= 1
                if self.weg_in <= 0:
                    self.weg_in, self.weg_art = None, self.weg_am[self.nr]
                    self.w.b.notiz(f"SERVER WEG: {wo}")
                    raise Absturz(wo)
        super().schritt(wo)

    def neustart(self):
        """Wird nach jedem Absturz gerufen. War es nur das Programm, geht es gleich weiter, sonst mit einer Sicherung."""
        if self.weg_art is None:
            return self._neustart()
        art, self.weg_art = self.weg_art, None
        if self.zr.random() < 0.5:                          # noch am selben Tag wieder da. Unter zehn Minuten schafft das niemand
            Uhr.vor(self.zr.choice([600, 1800, 3600, 3 * 3600]))
            return self.einspielen(art)
        self.spaeter, self.tot_bis = art, self.nr + self.zr.choice([1, 1, 2, 4])
        raise ServerWeg

    def ein_tag(self, tag, nr):
        self.nr = nr
        if nr < self.tot_bis:
            self.w.b.notiz(f"{tag}: kein Bot")
            return
        if self.spaeter:
            self.w.uhr(tag, self.zr.choice([5, 300, 480, 530]))
            art, self.spaeter = self.spaeter, None
            self.einspielen(art)
        self.kopie_in = self.zr.randrange(1, 120)
        self.weg_in = self.zr.randrange(1, 150) if nr in self.weg_am else None
        try:
            super().ein_tag(tag, nr)
            self.kopiere(abends=True)
        except ServerWeg:
            self.absturz_in = self.kill_in = None
            self.platte_voll = self.journal_zu = False
            self.w.b.get_antwort = lambda pfad: None
        finally:
            self.weg_in = self.kopie_in = None

    # ---- Der Mensch liest die Meldung und tut, was darin steht
    def verkauft_unbekannte(self):
        """„Gehören sie dir? … Sonst in der App verkaufen.“ Er rechnet mit den Zahlen aus der Meldung."""
        w, b = self.w, self.w.b
        info = state_file.lesen(w.sperre)[1] if w.sperre.exists() else {}
        zahlen = re.search(r"liegen (\S+) Stück \S+ der Bot kennt (\S+)\. Bis", info.get("grund", ""))
        if info.get("art") != "bestand" or self.zurueck_am is None or not zahlen or b.offen():
            return False
        menge = min(round(float(zahlen[1]) - float(zahlen[2]), 6), b.menge)
        if menge <= 0:
            return False
        b.mensch_handelt(-menge)
        b.orders[-1]["tag"], self.verkauft_am = None, self.nr
        self.statistik["Mensch verkauft unbekannte Stuecke"] += 1
        return True

    def mensch(self):
        """Mit eigenen Stuecken handelt er erst wieder, wenn nach dem Ausfall alles geklaert ist. Sonst muesste er bei jedem Handel sofort seine Zahl
        berichtigen, sonst haelt der Bot den Rest fuer die des Menschen (bekannt, siehe gemeinsam/wissen/fallen.md)."""
        if "mehr" not in self.schon_gewarnt:
            super().mensch()

    def mensch_gibt_frei(self, sofort=False):
        if (sofort or self.zr.random() < 0.5) and self.verkauft_unbekannte():
            return
        super().mensch_gibt_frei(sofort)

    def tick(self, n=1):
        for _ in range(n):
            super().tick(1)
            if self.gleich and self.zurueck_am and self.zr.random() < 0.1:
                self.verkauft_unbekannte()

    # ---- Regeln
    def kill_darf_schweigen(self):
        return self.w.s["strategy_mode"] != "etf" and not state_file.lesen(self.w.ordner / "etf_modus.json")[1].get("tag")

    def pruefe_regeltext(self, tag, vorher):
        if self.verkauft_am == self.nr:
            return
        if not self.zurueck_am or "mehr" not in self.schon_gewarnt and not self.w.sperre.exists() and Rechner.wahr() - self.zurueck_am > 24 * 3600:
            super().pruefe_regeltext(tag, vorher)

    def pruefe_bestand(self):
        seit = self.unbekannt_seit or Rechner.wahr() - 17 * 3600
        if any(s >= seit and "gesperrt" in titel and "der Bot kennt" in text for s, titel, text in self.w.meldungen):
            self.w.meldungen.append((Rechner.wahr(), "unbekannte Stücke", "(die taegliche Erinnerung zaehlt auch als Meldung)"))
        super().pruefe_bestand()
        if not self.unterwegs() and not self.abweichung():
            self.schon_gewarnt.discard("mehr")              # alles wieder im Lot: Ab jetzt gilt R4 wie immer

    def laufe(self):
        try:
            return super().laufe()
        finally:
            shutil.rmtree(self.ablage, ignore_errors=True)


def ein_lauf(auftrag):
    """(Saat, Verstoesse, Statistik, Fehler im Durchlauf, Ablauf)"""
    saat, profil, tage, arten = auftrag
    ne.nb.logging.disable(ne.nb.logging.CRITICAL)
    l = None
    try:
        l = Zurueck(saat, profil, tage, arten)
        v = l.laufe()
        return saat, v, dict(l.statistik), dict(l.w.fehler), l.w.b.protokoll
    except BaseException as exc:
        if l:
            l.aushaken()
        return saat, [f"PRUEFSTAND: {''.join(traceback.format_exception(exc)[-4:])}"], {}, {}, l.w.b.protokoll if l else []


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profil", default="", help="wie bei nachbau_etf.py, mehrere mit Komma. Leer = alle")
    ap.add_argument("--laeufe", type=int, default=100)
    ap.add_argument("--ab", type=int, default=0)
    ap.add_argument("--tage", type=int, default=30)
    ap.add_argument("--prozesse", type=int, default=4)
    ap.add_argument("--saat", type=int)
    ap.add_argument("--laut", action="store_true")
    ap.add_argument("--art", default="", help="nur diese Sicherungen: " + ", ".join(sorted(set(ARTEN))))
    ap.add_argument("--zeigen", type=int, default=5, help="so viele Verstoesse je Profil ausgeben")
    a = ap.parse_args()
    ne.leise()
    arten = tuple(a.art.split(",")) if a.art else ARTEN
    profile = [p + "+fahrplan" for p in (a.profil.split(",") if a.profil else ne.PROFILE)]
    if a.saat is not None:
        _, v, statistik, fehler, ablauf = ein_lauf((a.saat, profile[0], a.tage, arten))
        if a.laut:
            print("\n".join(ablauf))
        print("\n".join(v) or "keine Verstoesse", statistik, fehler, sep="\n")
        sys.exit(bool(v))
    schlecht = 0
    with multiprocessing.Pool(a.prozesse, initializer=ne.leise) as pool:
        for profil in profile:
            gesamt, fehlerarten, bruch = Counter(), Counter(), []
            for saat, v, statistik, fehler, _ in pool.imap_unordered(ein_lauf, [(s, profil, a.tage, arten) for s in range(a.ab, a.ab + a.laeufe)]):
                gesamt.update(statistik); fehlerarten.update(fehler)
                if v:
                    bruch.append((saat, v))
            schlecht += len(bruch)
            print(f"== {profil}: {a.laeufe} Laeufe zu {a.tage} Tagen, {len(bruch)} mit Verstoss | {dict(gesamt)} | Fehler im Durchlauf {dict(fehlerarten)}", flush=True)
            for saat, v in sorted(bruch)[:a.zeigen]:
                print(f"   Saat {saat}: {v[0][:600]}", flush=True)
    sys.exit(bool(schlecht))
