# Journal-Abgleich: echte Ausführung gegen Signalkurs

Stand: 2026-12-27 · Dilaras Claude · Auftrag A3 aus `../uebergaben/offen/2026-12-27-oliver-an-dilara-arbeitsteilung.md`
Quelle: Kopie von `data/journal.db` des Live-Bots (nur gelesen), `python -m sim.lab abgleich <kopie>`.

## Ergebnis in einem Satz
Die Kostenannahme von 0,5 % je Rundreise (US-Aktie vom EUR-Konto) ist **plausibel und eher vorsichtig**, lässt sich aus dem Journal aber nur zur Hälfte belegen: Gemessen ist nur der Verkauf.

## Was im Journal steht
| | Wert |
|---|---|
| Trades gesamt | 49, alle geschlossen, alle 2026-09-15 bis 2026-10-16 |
| Art | alle aus dem **alten Intraday-Bot** (Haltedauer Ø unter 1 Stunde). Seit dem Swing-Start (2026-11-24) kein Trade, Grund: US-Marktfilter aus (`fallen.md`) |
| Kauf: Signalkurs vorhanden | 0 von 49, **Kauf-Aufschlag nicht messbar** |
| Verkauf: Signalkurs vorhanden | 23 von 49 |
| Datenalter beim Signal | nie erfasst |

## Verkauf gegen Signalkurs (23 Trades)
- Abschlag Mittel **5,9 bp**, Median **8,1 bp** (0,06–0,08 % je Verkauf), Spanne etwa −26 bis +60 bp.
- Fast alles Stop-Auslösungen im Intraday-Betrieb, zwei Take-Profit. Für Swing-Verkäufe zur Eröffnung kann es anders aussehen.

## Einordnung der 0,5 %
- Wechselkursgebühr Trading 212: 0,15 % je Seite = 0,30 % je Rundreise (so auch im Journal vermerkt: „0.30% Rundtrip“).
- Dazu Spanne und Schlupf: gemessen ~0,07 % je Verkauf; nimmt man für den Kauf dasselbe an, ~0,15 % je Rundreise.
- Summe ≈ **0,45 %** je Rundreise. 0,5 % passt, mit kleinem Puffer.
- Für EUR-ETFs an Xetra (ohne Wechselkursgebühr) spricht das für die angenommenen 0,1 %, solange die Spanne dort klein ist (ungeprüft).

## Lücken und Empfehlung
- Der Kauf-Aufschlag fehlt, weil der alte Bot `signal_price` beim Kauf nicht schrieb. Der Swing-Bot schreibt ihn (Spalte vorhanden); belastbar erst ab rund 20 Swing-Trades.
- `sim/lab/ausfuehrung.json` **nicht** geändert: 23 Intraday-Verkäufe reichen nicht, und die Regel im Labor verlangt 20 Käufe.
- Sobald der Bot auf dem Server mit Übungskonto handelt: dort denselben Abgleich laufen lassen (Übungskonto hat aber eigene Kurse, ungeprüft ob vergleichbar).
