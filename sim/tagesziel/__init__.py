"""Tagesziel-Bot (nur Papier): zwei kurze Intraday-Taktiken (long und short) mit Tagesziel-Steuerung.

Auftrag Oliver 2026-12-15: Tagesziel +0,1 % nach Kosten. Bis dahin mehr Risiko, danach nur noch sichere Trades,
der Tagesgewinn darf nicht mehr ins Minus drehen. Keine Positionen ueber Nacht. Short nur virtuell.

  python -m sim.tagesziel backtest   Backtest auf den Yahoo-5-Minuten-Kerzen (60 Tage)
  python -m sim.tagesziel loop       Papier-Dauerlauf (eigene Dateien unter data/tagesziel/)
  python -m sim.tagesziel probe      ein einzelner Takt, zum Testen
  python -m sim.tagesziel status     eine Zeile je Taktik
  python -m sim.tagesziel report     Bericht des Papierlaufs
  python -m sim.tagesziel stop       Dauerlauf sauber beenden (legt data/tagesziel/STOP an)

Kein Broker, keine API-Schluessel. Bericht: gemeinsam/wissen/papier-tagesziel-2026-12-15.md
"""
