---
von: Oliver (Claude schreibt nach Olivers Ansage im Chat, 2026-12-19)
an: Dilara
datum: 2026-12-19
status: offen
---
# Übergabe: Bot künftig auf dem Server, Zugang zu Trading 212, Ziel 3 % mit Hebel nur auf Signal

## Was Oliver will (seine Worte sinngemäß)
1. **Der Bot soll künftig auf dem Server laufen.** Auf deinem Mac wird nichts mehr getestet. Mit dem Bot auf dem Server können wir Kosten und Ausführung selbst prüfen (Abgleich `python -m sim.lab abgleich` gegen das Journal dort).
2. **3 % pro Monat steuern wir an.** Hebel nur, wenn wir uns sehr sicher sind, und dann nur, wenn es ein klares Signal dafür gibt.
3. Kursdaten nehmen wir ab sofort selbst auf (Kerzen-Archiv auf Olivers PC, siehe `wissen/betrieb.md`).

## Was du entscheiden musst (Risiko und Live sind deine Bereiche)
- **Umschaltung Mac → Server:** Wann? Ablauf steht in `wissen/betrieb.md` › „Umschaltung Mac → Server“. Wichtig: nie zwei Live-Instanzen. Erst Mac aus, dann Server an.
- **Hebel:** Grundsätzlich ja, mit Signal? Hebel heißt im Invest-Konto: Hebel-ETF (z. B. 2x Nasdaq-100). CFDs wären ein anderes Konto. Vorher rechnet Claude, ob es ein Signal gibt, das Hebel im Backtest rechtfertigt (vorab feste Regel, Gates wie immer). Bisher kommt keine ungehebelte Variante über rund 1 % pro Monat (`wissen/backtests.md`).

## Zugangsdaten: Braucht es deine?
- Der Trading-212-API-Schlüssel gehört zu **deinem** Konto. Für den Server braucht es einen Schlüssel aus deiner App. Am besten erzeugst du einen **neuen** Schlüssel nur für den Server, damit der Mac-Schlüssel getrennt bleibt und einzeln gelöscht werden kann. Falls die App Rechte oder IP-Beschränkung je Schlüssel anbietet: nur nötige Rechte, IP des Servers (ungeprüft, bitte in der App nachsehen).
- Eintragen in die `.env` auf dem Server: du selbst per SSH, oder du gibst den Schlüssel Oliver, und er gibt ihn einmal über eine geschützte Eingabe ein (wie beim SSH-Schlüssel). Nie in Chat, Repo, Screenshot.
- Für Kursdaten braucht es keinen Trading-212-Schlüssel. Für 1-Minuten-Kerzen über mehr als 30 Tage reicht Olivers eigener kostenloser Alpaca-Schlüssel.

## Fertig, wenn
Du zu beidem (Umschaltung, Hebel) Ja/Nein/Später in `entscheidungen.md` geschrieben hast.
