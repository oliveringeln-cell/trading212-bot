"""
Einmal-Diagnose-Skript: prüft, welche Ticker aus watchlist.json bei Trading212
wirklich als Instrument existieren (Ursache für den 404-Fehler beim Order-Platzieren).
Aufruf im Terminal (im Projektordner, venv aktiv): python check_tickers.py
"""
import json
import sys

from app.config import env_settings, load_watchlist
from app.trading212_client import Trading212Client, Trading212ApiError

print(f"Live-Modus aktiv: {env_settings.is_live} | Base-URL: {env_settings.t212_base_url}")

client = Trading212Client(env_settings.t212_api_key, env_settings.t212_api_secret, env_settings.t212_base_url)
try:
    instruments = client.get_instruments()
except Trading212ApiError as e:
    print("FEHLER beim Abrufen der Instrumentenliste:", e.status_code, e.payload)
    sys.exit(1)

print(f"Instrumente insgesamt bei Trading212 verfuegbar: {len(instruments)}\n")
by_ticker = {i.get("ticker"): i for i in instruments}

watchlist = load_watchlist()
any_broken = False
for entry in watchlist:
    yf_sym = entry["yf_symbol"]
    ticker = entry["t212_ticker"]
    if ticker in by_ticker:
        info = by_ticker[ticker]
        print(f"OK    {yf_sym:6s} -> {ticker:14s} | name={info.get('name')}")
    else:
        any_broken = True
        matches = sorted(t for t in by_ticker if t and t.startswith(yf_sym.upper()))
        print(f"FEHLT {yf_sym:6s} -> {ticker:14s} NICHT gefunden! Aehnliche Ticker bei Trading212: {matches[:8]}")

if not any_broken:
    print("\nAlle Watchlist-Ticker sind bei Trading212 gueltig.")
else:
    print("\n-> Bei 'FEHLT'-Zeilen: den passenden Ticker aus der Liste 'Aehnliche Ticker' in watchlist.json eintragen.")
