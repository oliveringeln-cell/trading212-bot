"""Fahrplan des Übungslaufs (nur Spielgeld): macht zu festen Zeiten, wofür sonst jedes Mal ein Mensch auf den Server müsste.

Wozu: Für ein Zeugnis muss der Übungs-Bot oft genug handeln und vier Störungen überstehen (gemeinsam/wissen/uebungslauf.md).
Einrichten:   bash uebungsbot.sh plan < uebung_plan.csv        Abstellen:   bash uebungsbot.sh plan_weg

Der Plan hat eine Zeile je Punkt. Die Zeiten sind deutsche Zeit, Zeilen mit # vorne zählen nicht:
    2027-01-04 18:10;Einsatz 50      stellt etf_einsatz_pct um (10 bis 50, nie während des Handels)
    2027-01-07 09:05;Neustart        wartet höchstens eine Stunde auf die nächste Order und würgt den Bot genau dann ab
    2027-01-11 09:05;Netz weg 30     lässt den Bot 30 Minuten lang nicht ins Internet
    2027-01-18 08:30;Freigeben       löst die Kaufsperre nach dem Verkauf eines Menschen. Jede andere Sperre bleibt
    2027-01-20 11:00;Kill-Switch     der Knopf im Dashboard: Der Bot verkauft, was ihm gehört, und bleibt aus
    2027-01-21 08:30;Start           der Knopf im Dashboard. Nur nach einem Kill-Switch dieses Plans, nie nach dem eines Menschen

Kein Punkt läuft zweimal, auch nicht nach einem Absturz: Er wird notiert (ERLEDIGT), bevor er beginnt. War der Server zur Zeit eines
Punktes aus, fällt eine Störung aus. Einsatz, Freigeben und Start holt der Plan bis zu 15 Stunden lang nach.

Zwei Benutzer: Der Zeitgeber ruft dieses Skript als root, denn nur root darf den Dienst abwürgen und ihm das Netz nehmen. Alles im
Ordner des Bots (Einsatz, Sperre) macht dasselbe Skript als Benutzer des Bots. root führt nie Code aus dem Ordner des Bots aus.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")
BASIS = Path("/opt/tradebot")
BOT = BASIS / "uebungsbot"
DIENST, BENUTZER = "tradebot-uebung", "tradebot"
DASHBOARD = "http://127.0.0.1:8010"
PLAN = Path("/etc/tradebot-uebung-plan.csv")
ERLEDIGT = Path("/var/lib/tradebot-uebung-plan/erledigt.csv")

EINSATZ = (10, 50)                                      # mehr nur auf Dilaras Wort, also nie über dieses Skript
HANDEL = (9 * 60, 17 * 60 + 5)                          # Minuten seit Mitternacht: Dann bleibt der Einsatz, wie er ist
STOERUNGEN = ("Neustart", "Netz weg", "Kill-Switch")    # höchstens eine am Tag
SPAETESTENS = {art: timedelta(minutes=15) for art in STOERUNGEN}      # so viel Verspätung ist erlaubt, bei allen anderen Punkten 15 Stunden
WARTEN_AUF_ORDER_S = 3600
ORDER = r"POST \S+/equity/orders/market "               # so steht eine eben gesendete Order im Protokoll des Bots
VON_HAND = "außerhalb des Bots verkauft"                # so nennt der Bot den Verkauf eines Menschen (app/etf_modus.py)
VERKAUFT = "Notverkauf:"                                # so beginnt die Notiz nach einem Kill-Switch dieses Plans
ZEILE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d);(Neustart|Kill-Switch|Start|Freigeben|Einsatz \d+|Netz weg \d+)")

if os.environ.get("GITHUB_ACTIONS") == "true":          # nur für probe.sh: Dort ist selten gerade Handel, also auch keine Order
    ORDER = os.environ.get("PROBE_ORDER", ORDER)


class Punkt(NamedTuple):
    zeit: datetime
    was: str                                            # wie im Plan, zum Beispiel „Netz weg 30“

    @property
    def art(self) -> str:
        return self.was.rstrip("0123456789 ")

    @property
    def zahl(self) -> int:
        return int(self.was.split()[-1])

    @property
    def name(self) -> str:
        return f"{self.zeit:%Y-%m-%d %H:%M};{self.was}"


def jetzt() -> datetime:
    return datetime.now(BERLIN)


# ---------------------------------------------------------------- der Plan
def lesen(text: str) -> list[Punkt]:
    punkte = []
    for nr, zeile in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        treffer = ZEILE.fullmatch(zeile)
        try:
            punkte.append(Punkt(datetime.strptime(treffer[1], "%Y-%m-%d %H:%M").replace(tzinfo=BERLIN), treffer[2]))
        except (TypeError, ValueError):
            raise ValueError(f"Zeile {nr} ist nicht lesbar: {zeile[:80]}") from None
    return sorted(punkte)


def maengel(punkte: list[Punkt], um: datetime, xetra_offen) -> list[str]:
    """Was gegen diesen Plan spricht. Punkte, die schon vorbei sind, zählen nicht mehr. Leere Liste = in Ordnung."""
    m, kommt = [], [p for p in punkte if p.zeit > um]
    if not kommt:
        m.append("Kein Punkt liegt in der Zukunft")
    for nr, p in enumerate(kommt):
        handelstag, minute = xetra_offen(p.zeit.date()), p.zeit.hour * 60 + p.zeit.minute
        if p.art == "Einsatz" and not EINSATZ[0] <= p.zahl <= EINSATZ[1]:
            m.append(f"{p.name}: erlaubt sind {EINSATZ[0]} bis {EINSATZ[1]} %")
        if p.art == "Einsatz" and handelstag and HANDEL[0] <= minute < HANDEL[1]:
            m.append(f"{p.name}: Da handelt der Bot, erst ab 17:05 Uhr umstellen")
        if p.art == "Netz weg" and not 1 <= p.zahl <= 60:
            m.append(f"{p.name}: erlaubt sind 1 bis 60 Minuten")
        if p.art in STOERUNGEN and not handelstag:
            m.append(f"{p.name}: An diesem Tag ist kein Handel")
        if p.art in STOERUNGEN and any(q.art in STOERUNGEN and q.zeit.date() == p.zeit.date() for q in kommt[:nr]):
            m.append(f"{p.name}: höchstens eine Störung am Tag")
        if p.art == "Kill-Switch" and not any(q.art == "Start" for q in kommt[nr + 1:]):
            m.append(f"{p.name}: Danach fehlt ein Start, der Bot bliebe aus")
        if nr and p.zeit == kommt[nr - 1].zeit:
            m.append(f"{p.name}: zwei Punkte zur selben Zeit")
    return m


def zeitgeber(punkte: list[Punkt], um: datetime) -> str:
    """Die Datei, mit der systemd das Skript zu jedem Punkt weckt. War der Server da gerade aus, weckt er es gleich nach dem Start."""
    return "\n".join(["# Aus dem Fahrplan gemacht (server/uebungsbot.sh plan). Nicht von Hand ändern.", "[Unit]",
                      "Description=Zeiten aus dem Fahrplan des Uebungslaufs (Spielgeld)", "", "[Timer]",
                      *(f"OnCalendar={p.zeit:%Y-%m-%d %H:%M}:00 Europe/Berlin" for p in punkte if p.zeit > um),
                      "AccuracySec=1s", "Persistent=true", "", "[Install]", "WantedBy=timers.target"])


# ---------------------------------------------------------------- was schon war
def schreiben(datei: Path, text: str):
    """Erst daneben schreiben, dann in einem Zug austauschen: So liest niemand eine halbe Datei, auch nicht nach einem Stromausfall."""
    neu = datei.with_name(datei.name + ".neu")
    with open(neu, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    if datei.exists():
        shutil.copymode(datei, neu)
    os.replace(neu, datei)


def erledigt() -> dict[str, str]:
    """Jeder Punkt, der schon begonnen hat, mit seiner letzten Notiz."""
    zeilen = ERLEDIGT.read_text(encoding="utf-8").splitlines()[1:] if ERLEDIGT.exists() else []
    return {f"{zeit};{was}": f"{um[11:16]} Uhr: {ergebnis}" for zeit, was, um, ergebnis in (z.split(";", 3) for z in zeilen)}


def notieren(p: Punkt, ergebnis: str):
    bisher = ERLEDIGT.read_text(encoding="utf-8") if ERLEDIGT.exists() else "geplant;was;um;Ergebnis\n"
    ergebnis = " ".join(ergebnis.split())
    schreiben(ERLEDIGT, bisher + f"{p.name};{jetzt():%Y-%m-%d %H:%M:%S};{ergebnis}\n")
    print(f"{p.name}: {ergebnis}", flush=True)


def zeigen(punkte: list[Punkt]) -> str:
    fertig, um = erledigt(), jetzt()
    vorbei = [p for p in punkte if p.name in fertig or p.zeit <= um]
    kommt = [p for p in punkte if p not in vorbei]
    return "\n".join([f"Fahrplan: {len(vorbei)} von {len(punkte)} Punkten vorbei",
                      *(f"   {p.zeit:%d.%m. %H:%M} {p.was} | {fertig.get(p.name, 'nicht gemacht')}" for p in vorbei[-4:]),
                      *(f"   {p.zeit:%d.%m. %H:%M} {p.was} | geplant" for p in kommt[:3])])


# ---------------------------------------------------------------- als root: alles, was den Dienst betrifft
def faellig(punkte: list[Punkt]) -> int:
    """Macht jeden Punkt, der dran ist. Rückgabewert 1, wenn einer gescheitert ist: Dann zeigt systemd den Dienst als gescheitert."""
    gescheitert = 0
    for p in punkte:
        if p.zeit > jetzt() or p.name in erledigt():
            continue
        if jetzt() - p.zeit > SPAETESTENS.get(p.art, timedelta(hours=15)):
            notieren(p, "ausgefallen, der Server war zu dieser Zeit aus oder beschäftigt")
            continue
        notieren(p, "begonnen")                         # klappt schon das nicht, bricht das Skript hier ab und macht nichts
        try:
            ergebnis = machen(p)
        except Exception as e:                          # die nächsten Punkte sollen trotzdem drankommen
            ergebnis, gescheitert = f"GESCHEITERT: {'' if type(e) is RuntimeError else type(e).__name__ + ', '}{e}", 1
        notieren(p, ergebnis)
    return gescheitert


def machen(p: Punkt) -> str:
    if p.art == "Einsatz":
        return als_bot("einsatz", str(p.zahl))
    if p.art == "Netz weg":
        return netz_weg(p.zahl)
    if p.art == "Freigeben":
        return als_bot("freigeben")
    if p.art == "Start":
        return start(plan_hat_ausgeschaltet(p))
    return {"Kill-Switch": kill_switch, "Neustart": neustart}[p.art]()


def als_bot(*befehl: str) -> str:
    """Ruft dieses Skript noch einmal, diesmal als Benutzer des Bots. Gibt die letzte Zeile der Antwort zurück."""
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", __file__, *befehl], user=BENUTZER, group=BENUTZER, extra_groups=[], cwd="/",
                       capture_output=True, encoding="utf-8", timeout=60)
    letzte = ((r.stdout + r.stderr).strip().splitlines() or ["keine Antwort"])[-1]
    if r.returncode:
        raise RuntimeError(letzte)
    return letzte


def systemctl(*befehl: str) -> str:
    return subprocess.run(["systemctl", *befehl], check=True, capture_output=True, encoding="utf-8", timeout=60).stdout.strip()


def prozess() -> str:
    return systemctl("show", "-p", "MainPID", "--value", DIENST)


def bot(weg: str, inhalt: dict | None = None, hoechstens_s: float = 15) -> dict:
    """Fragt das Dashboard des Bots, das nur auf diesem Rechner erreichbar ist. Mit inhalt ist es ein Knopfdruck."""
    anfrage = urllib.request.Request(DASHBOARD + weg, None if inhalt is None else json.dumps(inhalt).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=hoechstens_s) as antwort:
        return json.load(antwort)


def handel_laeuft(hoechstens_s: float, alter_prozess: str = "") -> bool:
    """Wartet, bis der Bot antwortet und sein Handel läuft. Mit alter_prozess: in einem neuen Programm, nicht mehr im alten."""
    ende = time.monotonic() + hoechstens_s
    while time.monotonic() < ende:
        try:
            if prozess() != alter_prozess and bot("/api/status").get("engine_thread_alive"):
                return True
        except Exception:                               # er startet gerade
            pass
        time.sleep(2)
    return False


def plan_hat_ausgeschaltet(p: Punkt) -> bool:
    """War der letzte Knopf vor diesem Start der Kill-Switch dieses Plans, und hat er geklappt?"""
    aus = False
    for name, notiz in erledigt().items():
        if name != p.name and name.endswith((";Kill-Switch", ";Start")):
            aus = name.endswith(";Kill-Switch") and VERKAUFT in notiz
    return aus


def start(plan_war_es: bool) -> str:
    if not plan_war_es:                                 # Hat ein Mensch den Bot ausgeschaltet, schaltet ihn auch nur ein Mensch wieder ein
        raise RuntimeError("nicht gemacht, denn dieser Plan hat den Bot nicht ausgeschaltet")
    bot("/api/start", {}, 150)                          # wartet, falls der alte Durchlauf noch zu Ende geht
    if not handel_laeuft(60):
        raise RuntimeError("Nach dem Start läuft der Handel nicht")
    return "Der Bot läuft wieder"


def kill_switch() -> str:
    if (lage := bot("/api/status").get("status")) != "RUNNING":
        raise RuntimeError(f"nicht gemacht, denn der Bot lief nicht normal ({lage}). Da hat wohl schon ein Mensch eingegriffen")
    antwort = bot("/api/kill", {"liquidate_all": False}, 600)
    return f"{VERKAUFT} {', '.join(antwort['closed_positions']) or 'nichts'}. Fehler: {len(antwort['errors'])}"


def neustart() -> str:
    """Wie ein Stromausfall mitten in einer Order. Danach startet systemd den Bot von selbst, und der muss herausfinden, was daraus wurde."""
    alt = prozess()
    with subprocess.Popen(["timeout", str(WARTEN_AUF_ORDER_S), "journalctl", "-u", DIENST, "-f", "-n", "0", "-o", "cat"],
                          stdout=subprocess.PIPE, encoding="utf-8", errors="replace") as protokoll:
        gesehen = any(re.search(ORDER, zeile) for zeile in protokoll.stdout)      # endet mit der ersten Order oder nach der Wartezeit
        if gesehen:
            systemctl("kill", "-s", "KILL", DIENST)
        protokoll.terminate()
    if not gesehen:
        return "keine Order gekommen, nichts getan"
    beginn = time.monotonic()
    if not handel_laeuft(300, alt):
        raise RuntimeError("Mitten in einer Order abgewürgt, und der Bot kam in 5 Minuten nicht wieder")
    return f"mitten in einer Order abgewürgt, nach {time.monotonic() - beginn:.0f} Sekunden lief der Bot wieder"


def netz_weg(minuten: int) -> str:
    # Gilt sofort, nur für diesen Dienst und höchstens bis zum Neustart des Servers. Den eigenen Rechner darf der Bot weiter fragen
    systemctl("set-property", "--runtime", DIENST, "IPAddressAllow=localhost", "IPAddressDeny=any")
    try:
        time.sleep(minuten * 60)
        try:
            gemeldet = "ja" if bot("/api/status").get("last_error") else "nein"
        except Exception:
            gemeldet = "er antwortete nicht"
    finally:
        netz_da()
    return f"{minuten} Minuten ohne Internet. Meldete der Bot am Ende einen Fehler: {gemeldet}"


def netz_da():
    """Läuft auch immer, wenn der Dienst des Plans endet (ExecStopPost). Ein abgebrochenes „Netz weg“ bleibt also nie hängen."""
    if systemctl("show", "-p", "IPAddressDeny", "--value", DIENST):
        systemctl("set-property", "--runtime", DIENST, "IPAddressAllow=", "IPAddressDeny=")


# ---------------------------------------------------------------- als Benutzer des Bots: alles in seinem Ordner
def kalender():
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise SystemExit("Das geht nur als Benutzer des Bots, nicht als root")
    sys.path.insert(0, str(BOT))
    from app.kalender import xetra_offen                # derselbe Kalender, nach dem der Bot handelt
    return xetra_offen


def einsatz(neu: float, um: datetime, xetra_offen) -> str:
    """Der Bot liest settings.local.json von selbst neu. Notiert wird der erste Handelstag mit dem neuen Wert, damit das Zeugnis ihn kennt."""
    tag, minute = um.date(), um.hour * 60 + um.minute
    if not EINSATZ[0] <= neu <= EINSATZ[1]:
        raise SystemExit(f"nicht gemacht: Erlaubt sind {EINSATZ[0]} bis {EINSATZ[1]} %")
    if xetra_offen(tag) and HANDEL[0] <= minute < HANDEL[1]:
        raise SystemExit("nicht gemacht: Der Bot handelt gerade, dann wäre unklar, ab wann der Wert gilt")
    datei, zettel = BOT / "settings.local.json", BOT / "data" / "stoerungen.csv"
    werte = json.loads(datei.read_text(encoding="utf-8-sig"))
    if werte.get("strategy_mode") != "etf":
        raise SystemExit("nicht gemacht: Das ist nicht der ETF-Modus des Übungs-Bots")
    if float(werte.get("etf_einsatz_pct", 50.0)) == neu:
        return f"Einsatz {neu:g} % galt schon, nichts geändert"
    ab = tag if minute < HANDEL[0] else tag + timedelta(days=1)
    while not xetra_offen(ab):
        ab += timedelta(days=1)
    bisher = zettel.read_text(encoding="utf-8-sig") if zettel.exists() else "Datum;was;richtig gemeldet\n"
    # Zweimal am selben Abend umgestellt: Es zählt der letzte Wert, sonst stünden zwei Zeilen für denselben Morgen da
    zeilen = [z for z in bisher.splitlines() if not z.startswith(f"{ab};Einsatz ")] + [f"{ab};Einsatz {neu:g};ja"]
    schreiben(datei, json.dumps({**werte, "etf_einsatz_pct": float(neu)}, indent=2, ensure_ascii=False) + "\n")
    schreiben(zettel, "\n".join(zeilen) + "\n")
    return f"Einsatz neu: {neu:g} %, gilt ab {ab:%d.%m.%Y}"


def freigeben(um: datetime) -> str:
    """Löst nur die Sperre, die nach dem geplanten Verkauf eines Menschen kommt. Hinter jeder anderen kann ein echter Fehler stecken."""
    sperre, korb = BOT / "data" / "order_unklar.json", BASIS / "papierkorb"
    if not sperre.exists():
        return "keine Kaufsperre da, nichts zu tun"
    try:
        info = json.loads(sperre.read_text(encoding="utf-8-sig"))
        von_hand = info.get("art") == "etf" and VON_HAND in str(info.get("grund"))
    except (ValueError, AttributeError):
        von_hand = False
    if not von_hand:
        raise SystemExit("nicht gemacht: Die Kaufsperre hat einen anderen Grund, da muss ein Mensch nachsehen")
    korb.mkdir(exist_ok=True)
    sperre.replace(korb / f"order_unklar-{um:%Y%m%d-%H%M%S}.json")
    return "Kaufsperre nach dem Verkauf eines Menschen gelöst"


def main(argv: list[str]) -> int:
    befehl, rest = (argv or ["hilfe"])[0], argv[1:]
    if befehl in ("pruefen", "zeitgeber"):              # der Plan kommt aus der Eingabe
        try:
            punkte = lesen(sys.stdin.read())
        except ValueError as e:
            raise SystemExit(str(e))
        if befehl == "zeitgeber":
            print(zeitgeber(punkte, jetzt()))
            return 0
        gefunden = maengel(punkte, jetzt(), kalender())
        for mangel in gefunden:
            print(mangel, file=sys.stderr)
        return 1 if gefunden else 0
    if befehl == "zeigen":
        print(zeigen(lesen(PLAN.read_text(encoding="utf-8"))))
    elif befehl == "faellig":
        return faellig(lesen(PLAN.read_text(encoding="utf-8")))
    elif befehl == "netz_da":
        netz_da()
    elif befehl == "einsatz":                           # dahinter der Wert, zum Testen noch ein Zeitpunkt wie 2027-01-04T18:10
        um = datetime.fromisoformat(rest[1]).replace(tzinfo=BERLIN) if len(rest) > 1 else jetzt()
        print(einsatz(float(rest[0]), um, kalender()))
    elif befehl == "freigeben":
        print(freigeben(jetzt()))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
