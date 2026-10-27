"""
Prueft die Watchlist fuer den Swing-Modus: Gibt es den Ticker bei Trading212 (mit Waehrung), und liefert
Yahoo Tagesdaten fuer das Yahoo-Symbol? Fehlende Ticker bekommen Vorschlaege aus dem Trading212-Verzeichnis.
Aufruf im Terminal (Projektordner, venv aktiv):  python check_universe.py
Nur lesende Abfragen, es werden keine Orders gesendet.
"""
import warnings
warnings.filterwarnings("ignore")   # pandas/yfinance-Hinweise ausblenden

from app.config import env_settings, load_watchlist
from app.market_data import MarketDataError, fetch_candles
from app.trading212_client import Trading212Client


import builtins, pathlib as _pl
_OUT = []
_print = builtins.print
def print(*a, **k):
    _print(*a, **k)
    _OUT.append(" ".join(str(x) for x in a))


def main():
    client = Trading212Client(env_settings.t212_api_key, env_settings.t212_api_secret, env_settings.t212_base_url)
    known = client.known_tickers()
    if not known:
        print("Instrumentenverzeichnis von Trading212 nicht ladbar - spaeter erneut versuchen (Rate-Limit ca. 1x/50 s).")
        return
    instruments = client._instruments_cache or {}
    watchlist = load_watchlist()
    print(f"Account-Waehrung: {client.get_account_currency()} | {len(watchlist)} Watchlist-Eintraege\n")
    bad_t212, bad_yahoo = [], []
    for e in watchlist:
        t, y = e["t212_ticker"], e["yf_symbol"]
        info = instruments.get(t)
        t_ok = info is not None
        ccy = (info or {}).get("currencyCode", "?")
        try:
            df = fetch_candles(y, "1d", "3mo")
            y_ok, last = True, f"{df['close'].iloc[-1]:.2f}"
        except MarketDataError as exc:
            y_ok, last = False, str(exc)[:50]
        flag = "OK " if (t_ok and y_ok) else "FEHLT"
        print(f"{flag:5} {e.get('market', '?'):3} {y:10} {t:14} T212:{'ja' if t_ok else 'NEIN'} ({ccy})  Yahoo:{last if y_ok else 'NEIN - ' + last}")
        if not t_ok:
            bad_t212.append(e)
        if not y_ok:
            bad_yahoo.append(e)
    for e in bad_t212:
        word = (e.get("name") or e["yf_symbol"]).split()[0].lower()
        hits = [(k, v.get("name", "")) for k, v in instruments.items()
                if word in (v.get("name", "") + " " + v.get("shortName", "")).lower() and k.endswith("_EQ")][:6]
        print(f"\nVorschlaege fuer {e['t212_ticker']} ({e.get('name')}):")
        for k, n in hits or [("-", "keine Treffer")]:
            print(f"   {k:16} {n}")
    print(f"\nFertig: {len(bad_t212)} Ticker bei Trading212 nicht gefunden, {len(bad_yahoo)} ohne Yahoo-Daten.")
    print("Der Bot ueberspringt fehlende Ticker automatisch (Meldung beim Start). Korrigieren in watchlist.json.")


if __name__ == "__main__":
    try:
        main()
    finally:
        _pl.Path("universe_check.txt").write_text("\n".join(_OUT), encoding="utf-8")
