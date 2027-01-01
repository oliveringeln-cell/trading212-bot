"""Fragt Trading 212 mit dem Schlüssel des echten Kontos, ohne den laufenden Bot. Wird benutzt von server/echtbot.sh, nie von Hand.

Aufruf aus dem Ordner des Bots. Die Zugangsdaten kommen über die Eingabe, sonst stünden sie in der Prozessliste:

    python server/echt_konto.py schluessel               < schluessel.env    Gilt der Schlüssel, und darf er alles lesen, was der Bot braucht?
    python server/echt_konto.py stuecke                  < ...               Was liegt im Depot, und wem gehört es?
    python server/echt_konto.py stuecke eintragen        < ...               Alles, was nicht dem Bot gehört, als Eigentum eines Menschen eintragen
    python server/echt_konto.py bereit START BESTAETIGT  < ...               Spricht etwas dagegen, den Bot scharf zu schalten?
    python server/echt_konto.py notverkauf               < ...               Kill-Switch, wenn der Bot selbst nicht mehr antwortet
    python server/echt_konto.py andere START             < ...               Hat seit dem letzten „starten“ ein anderes Programm an diesem Konto gehandelt?
    python server/echt_konto.py rest                     < ...               Nach einem Notverkauf: Liegt vom ETF des Bots noch etwas da?

START: wann der Bot in Stufe 1 gestartet wurde. BESTAETIGT: wann ein Mensch zuletzt bestätigt hat, dass kein anderer Bot mehr an diesem Konto
hängt (0 = nie). Beides in Sekunden seit 1970.

Nur „notverkauf“ gibt Orders. Nur „stuecke eintragen“ schreibt etwas (data/eigene_bestaende.json). Stückzahlen und Beträge stehen nie in der
Ausgabe, sie landet in Chats. Rückgabewert: 0 = in Ordnung, 1 = nein (Grund in der Ausgabe). Dazu bei stuecke 3 = etwas ist ungeklärt, bei
bereit 3 = nur die Frage nach dem anderen Bot ist noch offen, bei notverkauf und rest 2 = nicht alles verkauft.
"""
import logging
import os
import sys
import threading
import time
from datetime import datetime

from echt_status import BERLIN, BOT, DATEN, bericht, journal, lies, ohne_zahlen, stuecke_des_bots, stuecke_des_menschen, ungeklaert, wem
from pruefe_echt import angaben

NEUSTART = "Dort ausschalten und seinen Schlüssel in der App löschen. Danach hier: stoppen, starten, und noch einmal scharf."


def schluessel(client) -> int:
    from app.trading212_client import Trading212ApiError
    fehlt = []
    for recht, abfrage in (("Kontodaten", client.get_account_info), ("Kontostand", client.get_account_cash), ("Depot", client.get_portfolio),
                           ("offene Orders", client.get_open_orders), ("Order-Historie", client.get_order_history), ("Titelverzeichnis", client.get_instruments)):
        try:
            abfrage()
        except Trading212ApiError as exc:
            if exc.status_code == 401:
                print("Trading 212 nimmt den Schlüssel nicht an. Mögliche Gründe: ein Tippfehler, er ist gelöscht, er gehört zum Übungskonto, "
                      "oder er gilt nicht für die Adresse dieses Servers. Hat der Server auch eine IPv6-Adresse, muss sie mit in die Liste")
                return 1
            if exc.status_code != 403:
                raise
            fehlt.append(recht)
    if fehlt:
        print("Dem Schlüssel fehlt ein Recht. In der App einen neuen anlegen, der auch das darf:", ", ".join(fehlt))
        return 1
    print("Der Schlüssel gilt für das echte Konto und darf alles lesen, was der Bot braucht. Ob er auch Orders geben darf, zeigt erst die erste Order")
    return 0


def lage(client) -> tuple[dict, dict, dict, dict]:
    """(Depot, Stücke des Bots, Stücke eines Menschen, Ungeklärtes)"""
    from app.config import load_settings
    depot = {p.ticker: (p.quantity, p.current_price) for p in client.get_portfolio()}
    bot, mensch, etf = stuecke_des_bots(), stuecke_des_menschen(), set(load_settings()["etf_ticker"].values())
    return depot, bot, mensch, ungeklaert(depot, bot, mensch, etf)


def unterwegs() -> list[dict]:
    """Orders des Bots, deren Ausgang noch nicht feststeht. Wirft, wenn seine Merk-Datei unlesbar ist."""
    stand = lies("etf_modus.json") or {}
    return [a for a in (stand.get("absicht"), *(stand.get("notverkauf") or [])) if a]


def stuecke(client, eintragen: bool) -> int:
    from app.config import load_settings
    from app.state_file import schreiben
    if eintragen:
        if unterwegs():
            print("Gerade ist noch eine Order des Bots unterwegs. Erst danach steht fest, was wem gehört. Bitte in ein paar Minuten noch einmal")
            return 1
        depot, bot, _, _ = lage(client)
        fremd = ungeklaert(depot, bot, {}, set(load_settings()["etf_ticker"].values()))
        zu_wenig = [tk for tk, rest in fremd.items() if rest < 0]
        if zu_wenig:
            print("Dem Bot fehlen Stücke im Depot, das muss zuerst geklärt sein (gemeinsam/wissen/notfall.md):", ", ".join(zu_wenig))
            return 1
        if fremd or lies("eigene_bestaende.json") is not None:
            schreiben(DATEN / "eigene_bestaende.json", {tk: round(rest, 6) for tk, rest in fremd.items()})
    depot, bot, mensch, offen = lage(client)
    print("Im Depot liegt nichts" if not depot else "Im Depot:")
    for tk in sorted({*depot, *offen}):
        print(f"   {tk}: {wem(tk, bot, mensch, offen)}")
    return 3 if offen else 0


def eigene_nummern() -> set[str]:
    """Nummern aller Orders, die dieser Bot gegeben hat"""
    stand, verkaeufe = lies("etf_modus.json") or {}, lies("verkauf_unklar.json") or {}
    nummern = {str(nr) for nr in stand.get("verworfen") or []}
    nummern |= {str(a.get("order_id")) for a in [*unterwegs(), *(stand.get("ohne_id") or []), *verkaeufe.values()]}
    for t in journal("select t212_entry_order_id, t212_exit_order_id from trades"):
        nummern.update(nr for feld in t.values() for nr in str(feld or "").split(","))
    return nummern - {"", "None"}


def beschreiben(orders: list[tuple[dict, float]]) -> str:
    return ", ".join(sorted({f"{o.get('ticker')} vom {datetime.fromtimestamp(wann, BERLIN):%d.%m.%Y}" if wann else f"{o.get('ticker')} (Zeit unbekannt)"
                             for o, wann in orders}))


def bereit(client, start: float, bestaetigt: float) -> int:
    """Vor „scharf“: Liegt nichts Ungeklärtes im Depot, und handelt kein anderes Programm an diesem Konto?"""
    from app.config import load_settings
    from app.trading212_client import _angelegt, _historie, von_mensch
    nein = []
    depot, bot, mensch, offen = lage(client)
    if offen:
        nein.append(f"Im Depot ist ungeklärt, wem die Stücke gehören: {', '.join(offen)}. Gehören sie einem Menschen, trägt meine_stuecke sie ein. "
                    "Sonst in der App verkaufen")
    if unterwegs():
        nein.append("Eine Order des Bots ist noch unterwegs. Bitte warten, bis sie erledigt ist")
    sperre, guard, knopf = lies("order_unklar.json"), lies("equity_guard.json") or {}, lies("schalter.json") or {}
    if sperre:
        nein.append("Es gilt noch eine Kaufsperre (Grund: siehe status). Wurden gerade Stücke eingetragen, löst sie der Bot in ein bis zwei Minuten selbst")
    if guard.get("halted"):
        nein.append("Der Not-Aus hat ausgelöst (gemeinsam/wissen/notfall.md)")
    if knopf.get("zuletzt") in ("kill", "pause"):
        nein.append("Im Dashboard wurde zuletzt Pause oder Kill-Switch gedrückt. Erst: stoppen, starten")

    eigene, etf = eigene_nummern(), set(load_settings()["etf_ticker"].values())
    # Offene Orders. Trading 212 schreibt dazu, wer sie gegeben hat. Fehlt das, zählt sie als Order eines Programms.
    wartet = [(o, _angelegt(o)) for o in client.get_open_orders() if str(o.get("id")) not in eigene]
    von_programm = [(o, wann) for o, wann in wartet if not von_mensch(o)]
    im_etf = [(o, wann) for o, wann in wartet if von_mensch(o) and o.get("ticker") in etf]
    if von_programm:
        nein.append(f"Es liegt eine offene Order da, die ein anderes Programm gegeben hat: {beschreiben(von_programm)}. {NEUSTART} "
                    "Die Order in der App löschen")
    if im_etf:
        nein.append(f"Ein Mensch hat eine offene Order in dem ETF, mit dem der Bot handelt: {beschreiben(im_etf)}. Bitte erst löschen oder abwarten")
    # Die letzten 50 Orders. Seit dem Start in Stufe 1 darf dort kein Programm etwas gegeben haben: Dieser Bot hat ja noch nicht gehandelt.
    fremd = [(o, _angelegt(o)) for _, o, _ in _historie(client)[0] if str(o.get("id")) not in eigene and not von_mensch(o)]
    seit_start = [(o, wann) for o, wann in fremd if wann and wann >= start]
    if seit_start:
        nein.append(f"Ein ANDERES Programm handelt an diesem Konto, zuletzt: {beschreiben(seit_start)}. Zwei Bots auf einem Konto kaufen doppelt. {NEUSTART}")
    if nein:
        print("\n".join(f"- {grund}" for grund in nein))
        return 1

    if wartet:
        print(f"Nur zur Info: Ein Mensch hat noch offene Orders in anderen Titeln, {beschreiben(wartet)}. Das stört den Bot nicht")
    if client.get_account_cash().free < 1.0:
        print("WARNUNG: Auf dem Konto ist kein freies Geld. Der Bot kann nichts kaufen")
    frueher = [(o, wann) for o, wann in fremd if (wann or start) >= bestaetigt]
    if bestaetigt and not frueher:
        return 0
    print("Im Depot ist alles geklärt, und seit dem Start hat kein anderes Programm gehandelt.",
          f"Davor schon: {beschreiben(frueher)}." if frueher else "Auch davor steht dort keine Order eines Programms.",
          "Ein Bot, der gerade nur wartet, ist so nicht zu sehen")
    return 3


def andere(client, start: float) -> int:
    """Hat seit dem letzten „starten“ ein anderes Programm an diesem Konto gehandelt? Vor „scharf“ fragt das bereit(), aber nur dieses eine Mal."""
    from app.trading212_client import _angelegt, _historie, von_mensch
    orders = [*client.get_open_orders(), *(o for _, o, _ in _historie(client)[0])]
    if unterwegs():                                     # sonst sähe die eigene Order, deren Nummer noch nicht feststeht, wie eine fremde aus
        print("Anderes Programm am Konto: gerade nicht zu sagen, eine Order des Bots ist noch unterwegs. Bitte in ein paar Minuten noch einmal")
        return 0
    eigene = eigene_nummern()
    fremd = [(o, _angelegt(o)) for o in orders if str(o.get("id")) not in eigene and not von_mensch(o)]
    fremd = [(o, wann) for o, wann in fremd if not wann or wann >= start]
    print("Anderes Programm am Konto: " + (f"JA! {beschreiben(fremd)}. Zwei Bots auf einem Konto kaufen doppelt. Sofort entschaerfen und den anderen suchen "
                                           "(in der App: jeden Schlüssel außer „Server“ löschen)" if fremd else "keins seit dem letzten starten"))
    return 0


def einstellungen() -> dict:
    """Für den Notverkauf. An einer kaputten Datei darf er nicht scheitern: Er braucht daraus nur den ETF, und der steht auch im Standard."""
    from app.config import DEFAULT_SETTINGS, load_settings
    try:
        return load_settings()
    except Exception as exc:
        logging.getLogger("echt_konto").warning("Einstellungen nicht lesbar (%s), der Notverkauf nimmt den Standard", type(exc).__name__)
        return dict(DEFAULT_SETTINGS)


def notverkauf(client) -> int:
    """Derselbe Kill-Switch wie im Dashboard, nur in einem eigenen Prozess. Der Dienst muss vorher aus sein, sonst verkaufen zwei."""
    logging.basicConfig(filename=DATEN / "bot.log", encoding="utf-8", level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    logging.raiseExceptions = False                     # Platte voll: Python zeigte sonst zu jeder Zeile fürs Log einen Fehlerbericht, mit Stückzahlen darin
    import app.notifications
    from app.bot_engine import BotEngine
    from app.config import load_watchlist
    from app.state import BotState
    from lauf_echt import mit_namen
    app.notifications._push = mit_namen
    bot = BotEngine(client=client, state=BotState(), settings_getter=einstellungen, watchlist_getter=load_watchlist)
    ergebnis = bericht(bot.kill(liquidate_all=False))
    for t in threading.enumerate():                     # die Meldung aufs Handy geht nebenher raus und braucht einen Moment
        if t is not threading.current_thread():
            t.join(timeout=12)
    return ergebnis


def nachsehen(client) -> int:
    """Der Notverkauf richtet sich nach dem Journal. Hier zählt nur das Depot: Liegt dort vom ETF des Bots noch etwas, das nicht als Eigentum eines
    Menschen eingetragen ist? Ein eben ausgeführter Verkauf ist dort erst nach ein paar Sekunden zu sehen, deshalb bis zu viermal."""
    etf, mensch, da = set(einstellungen()["etf_ticker"].values()), stuecke_des_menschen(), []
    for versuch in range(4):
        time.sleep(6 if versuch else 0)
        depot = {p.ticker: (p.quantity, p.current_price) for p in client.get_portfolio()}
        da = [tk for tk, menge in ungeklaert(depot, {}, mensch, etf).items() if tk in etf and menge > 0]
        if not da:
            return 0
    print(f"NOCH OFFEN: Im Depot liegen Stücke von {', '.join(da)}, die keinem Menschen zugeordnet sind. Hat der Bot sie gekauft, fehlen sie in seinem "
          "Journal. Dann bitte in der App verkaufen")
    return 2


def main() -> int:
    werte, m = angaben(sys.stdin.read())
    if m:
        print("Mit den Zugangsdaten stimmt etwas nicht:", "; ".join(m))
        return 1
    os.environ.update(werte)                            # bevor app.config geladen wird, denn dort wird die Umgebung gelesen
    sys.path.insert(0, str(BOT))
    from app.config import env_settings
    from app.trading212_client import Trading212ApiError, Trading212Client
    client = Trading212Client(env_settings.t212_api_key, env_settings.t212_api_secret, env_settings.t212_base_url)
    befehl, *rest = sys.argv[1:]
    try:
        if befehl == "schluessel":
            return schluessel(client)
        if befehl == "stuecke":
            return stuecke(client, rest == ["eintragen"])
        if befehl == "bereit":
            return bereit(client, float(rest[0]), float(rest[1]))
        if befehl == "andere":
            return andere(client, float(rest[0]))
        if befehl == "notverkauf":
            return notverkauf(client)
        if befehl == "rest":
            return nachsehen(client)
    except Trading212ApiError as exc:
        print("Trading 212 antwortet gerade nicht so, wie es soll:", ohne_zahlen(exc)[:300])
        return 1
    except Exception as exc:                            # der Text könnte Stückzahlen nennen, die Art des Fehlers reicht zum Suchen
        print(f"Das ließ sich nicht prüfen ({type(exc).__name__}). Im Zweifel in der App nachsehen")
        return 1
    print("Unbekannter Befehl", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
