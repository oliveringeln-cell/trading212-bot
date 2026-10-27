"""Sucht Trading212-Instrumente nach Name oder Ticker.
Aufruf (Projektordner, venv aktiv):  python find_ticker.py Mercedes Meta
"""
import sys

from app.config import env_settings
from app.trading212_client import Trading212Client

if len(sys.argv) < 2:
    print("Aufruf: python find_ticker.py <Suchbegriff> [weiterer Begriff ...]")
    sys.exit(1)

client = Trading212Client(env_settings.t212_api_key, env_settings.t212_api_secret, env_settings.t212_base_url)
instruments = client.get_instruments()
for term in sys.argv[1:]:
    t = term.lower()
    hits = [i for i in instruments
            if any(t in str(i.get(k, "")).lower() for k in ("ticker", "name", "shortName", "isin"))]
    print(f"\n=== '{term}': {len(hits)} Treffer ===")
    for i in hits[:25]:
        print(f"{i.get('ticker'):18s} | {i.get('name')} | {i.get('currencyCode')} | {i.get('type')} | {i.get('isin')}")
