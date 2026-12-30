# Steuern und Zinsen bei Trading 212 (Deutschland)

Stand: 2026-12-30 · Olivers Claude · Quelle: Hilfeseiten von Trading 212 (Links unten), nur gelesen, nicht am Konto ausprobiert. Keine Steuerberatung.

## Das Wichtigste
1. **Trading 212 zieht die Steuer seit dem 2026-01-05 selbst ab**, für alle mit Steuersitz in Deutschland, deren Konto bei Trading 212 EU liegt (früher FXFlat). Vorher musste man alles selbst erklären.
2. **Vor dem ersten Gewinn den Freistellungsauftrag einrichten.** Ohne ihn geht die Steuer vom ersten Euro an ab. In der App: ☰ → Tax overview (Steuerübersicht) → Exemption → „Set up now“. Er deckt 1.000 € Ertrag im Jahr ab, bei Ehepaaren 2.000 €, und spart so bis zu 264 € im Jahr (Ehepaare 527 €). Liegt schon einer bei einer anderen Bank, zählen beide zusammen.
3. **Für unsere Beträge heißt das: fast keine Steuer.** Bei Aktien-ETFs sind 30 % des Gewinns immer frei. 1.000 € reichen damit für 1.428 € ETF-Gewinn im Jahr.

## Was abgezogen wird
| Ertrag | Steuer (25 % und Soli, ohne Kirchensteuer) |
|---|---|
| Gewinn aus Aktien-ETFs (SXRV, SXR8, EQQQ, XNAS) | 18,5 % (30 % sind frei, das rechnet Trading 212 selbst) |
| Gewinn aus Einzelaktien (Swing-Taktik) | 26,4 % |
| Gewinn aus Anleihen- und Geldmarkt-ETFs (IUSM, XEON, nur Kandidat D) | 26,4 % |
| Zinsen auf freies Geld, Dividenden von Einzelaktien | 26,4 % |
| Gold-Papiere (4GLD, nur Kandidat D) | eigene Regeln, nicht nachgesehen |

Reihenfolge: erst die 30 % bei Aktien-ETFs, dann Verluste, dann der Freistellungsauftrag.

**Verluste:** Es gibt zwei Töpfe. Verluste aus Einzelaktien zählen nur gegen Gewinne aus Einzelaktien. Verluste aus ETFs zählen gegen alles, auch gegen Zinsen. Was übrig bleibt, wandert ins nächste Jahr.

**Vorabpauschale:** Eine kleine jährliche Steuer auf ETFs, die ihre Erträge behalten. Für 2025 rechnet Trading 212 sie nicht ab, ab dem Steuerjahr 2026 automatisch. Sie trifft nur, was über den Jahreswechsel im Depot liegt.

## Zinsen auf freies Geld
Muss in der App eingeschaltet werden, gilt auch für Invest-Konten. Fremde Seiten nennen für Dezember 2026 zwischen 2,3 und 2,8 % im Jahr auf Euro, seit dem 2026-12-03 nur auf die ersten 100.000 €. Der gültige Satz steht in der App. Der Vorschlag dazu liegt bei Dilara (`../vorschlaege.md`).

## Was das für den Bot heißt
- **Backtests und Replay rechnen ohne Steuer**, das Journal des Bots auch. Auf dem echten Konto kommt weniger an, sobald der Freistellungsauftrag verbraucht ist.
- **Der Abzug sieht für den Bot wie ein kleiner Verlust aus**, so wie eine Auszahlung (`betrieb.md`). Für den Not-Aus bei 10 % ist er zu klein: Selbst 20 % Gewinn auf das halbe Konto kosten rund 1,8 % des Kontos.
- **Offen, zeigt erst das echte Konto:** ob die Steuer gleich beim Verkauf vom Guthaben abgeht, und was passiert, wenn das Guthaben dafür nicht reicht. Mit halbem Einsatz bleibt immer genug Geld liegen.
- **Das Übungskonto** rechnet vermutlich keine Steuer. Vor echtem Geld nicht wundern, wenn beide dort verschieden aussehen.

## Quellen
- [How am I taxed? (Trading 212 FXFlat)](https://helpcentre.trading212.com/hc/en-us/articles/24308101760029-How-am-I-taxed-Trading-212-FXFlat): Abzug seit 2026-01-05, Verlusttöpfe, 30 % bei Aktien-ETFs, Vorabpauschale
- [What is an exemption order](https://helpcentre.trading212.com/hc/en-us/articles/24308608879517-What-is-an-exemption-order): Freistellungsauftrag, Weg in der App
- [How do I get a Capital Income Statement](https://helpcentre.trading212.com/hc/en-us/articles/25976246710813-How-do-I-get-a-Capital-Income-Statement): Steuerbescheinigung ab dem Steuerjahr 2026
- Sparer-Pauschbetrag 2027 unverändert: [ETL](https://www.etl.de/aktuelles/sparer-pauschbetrag-richtig-nutzen-2027/), [DKB](https://www.dkb.de/finanzwissen/sparerpauschbetrag)
- Zinsen: [Interest on Cash](https://helpcentre.trading212.com/hc/en-us/articles/15475153380637-Interest-on-cash), [Investing in the Web](https://investingintheweb.com/brokers/trading-212-interest-on-cash/) (fremde Seite)
