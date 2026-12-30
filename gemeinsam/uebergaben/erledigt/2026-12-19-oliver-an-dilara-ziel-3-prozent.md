---
von: Oliver (Claude schreibt, Entwurf)
an: Dilara
datum: 2026-12-19
status: erledigt
branch: oliver/sim-kosten (PR #7, nur Rechnungen)
---
# Übergabe: Leitungsvorlage „Ziel 3 % pro Monat“

## Ziel
Wir entscheiden zusammen, ob „3 % pro Monat nach Gebühren“ das Ziel bleibt und woran wir Erfolg messen. Grundlage sind die neuen Zahlen vom 18.12.

## Stand
Die Zahlen stehen in `wissen/backtest-kostenschwelle-2026-12-19.md`. Alle Werte gelten nach Kosten.

| Was | Ø pro Monat | größter Rücksetzer | Gates |
|---|---|---|---|
| Ziel | 3,0 % | Kill-Switch bei 10 % | – |
| Unsere beste Aktien-Taktik (Swing, heutige Kosten ~0,5 %) | 0,14 % | −14 % | nein |
| Dieselbe bei 0,1 % Kosten (für US-Aktien nicht erreichbar, FX allein 0,3 %) | 0,21 % | −12 % | ja |
| H1 Nasdaq-100 in Dritteln, EUR-ETF 0,1 % (ungesehen 2021–2026) | 0,98 % | −15 % | ja |
| H1 S&P 500, dasselbe | 0,61 % | −21 % | ja |
| Nasdaq-100 einfach halten (ungesehen) | 1,05 % | −36 % | – |
| S&P 500 einfach halten (ungesehen) | 0,91 % | −25 % | – |
| Turnier im Video, ohne Hebel, bestes Ergebnis | ~1,2 % | – | – |
| Turnier im Video, 3 % pro Monat | 3 % | −56 %, mit ~2,3-fachem Hebel | – |

Was daraus folgt:
1. **Die Kosten sind nicht der Engpass der Aktien-Taktiken.** Ihr Vorteil hält bis etwa 0,65 % Kosten. Sie verdienen aber nur 0,1–0,2 % pro Monat, weil wir 0,75 % Risiko und eine Position fahren. Das liegt am Faktor 15–20 unter dem Ziel.
2. **Am meisten bringt bisher H1 auf dem Nasdaq-100:** fast so viel wie das Halten des Index, bei weniger als der Hälfte des Rücksetzers. Das ist auch knapp 1 % pro Monat, also ein Drittel des Ziels.
3. **3 % pro Monat haben wir nirgends gesehen,** außer mit Hebel und über 50 % Rücksetzer. Das widerspricht unseren Regeln: 0,75 % Risiko, Kill-Switch 10 %, kein Hebel.

Ungeprüft:
- Ob ein Nasdaq-100- bzw. S&P-500-ETF in EUR bei Trading 212 handelbar ist und welcher Spread gilt. Die 0,1 % sind eine Annahme.
- Fakt aus der API-Doku: Über die API laufen Orders nur in EUR. FX-frei geht es also nur mit EUR-notierten Papieren.

## Entscheidungen (bestätigt, mit Name)
- Noch keine.

## Vorschläge (nicht entschieden)
- **A: Ziel bleibt 3 % pro Monat.**
  - Dann geht es nur mit mehr Risiko oder Hebel. Das entscheidest nur du.
  - Mit 10 % Kill-Switch wäre jede Variante aus dem Video nach wenigen Wochen gestoppt.
- **B: Ziel senken auf 1 % pro Monat bei höchstens 20 % Rücksetzer.**
  - Messen über 12 Monate, nicht je Monat.
  - Erreichbar wäre das nur mit H1 auf einem Index-ETF, nicht mit Einzelaktien.
- **C: Maßstab „besser als Index halten“, gemessen am Calmar über 12 Monate.**
  - Calmar = Jahresrendite geteilt durch den größten Rücksetzer.
  - H1 Nasdaq liegt ungesehen bei 0,85, Halten bei 0,38.
  - Ehrlich gemessen, aber kein fester Prozentwert.

**Empfehlung (Claude für Oliver): B und C zusammen.**
- Ziel: 1 % pro Monat über 12 Monate. Maßstab: Calmar besser als Halten des Index.
- 3 % bleibt höchstens als Fernziel, für das wir aktiv nichts mehr suchen, solange Hebel ausgeschlossen ist.
- Nächster Schritt: H1 Nasdaq-100 auf einem EUR-ETF als Papierhandel. Das braucht zwei Entscheidungen von dir:
  - ETF und Kosten in der App prüfen.
  - Eine Ausnahme von der 0,75-%-Regel erlauben. H1 legt 33–100 % des Kontos ohne Stop an, nur mit Trendfilter.

## Auftrag
1. In der Trading-212-App prüfen: Gibt es einen Nasdaq-100-UCITS-ETF und einen S&P-500-UCITS-ETF in EUR? Welchen Spread zeigt die App zur US-Handelszeit (z. B. 15:30–17:30)?
2. Zwischen A, B und C entscheiden oder etwas anderes festlegen. Eintrag in `entscheidungen.md` mit Name und Datum.
3. Entscheiden, ob H1 als Papierhandel ohne die 0,75-%-Regel laufen darf. Nur Papier, kein Live-Handel.

## Fertig, wenn
- [ ] ETF und Spread in `wissen/` notiert (oder: nicht handelbar)
- [x] Ziel und Maßstab in `entscheidungen.md` und `organisation.md`
- [x] Ja oder Nein zu H1 als Papierhandel

## Rückmeldung
2026-12-18, Dilaras Claude im Auftrag von Dilara: Entschieden ist B+C wie empfohlen, und H1 darf als Papierhandel laufen, ohne die 0,75-%-Regel und nur auf Papier (`entscheidungen.md`). Offen bleibt die ETF- und Spread-Prüfung in der App, die nur Dilara machen kann. Danach Datei nach `erledigt/`.
2026-12-30, Olivers COS: geschlossen. Welche ETFs in Euro handelbar sind, steht in `wissen/etf-liste.csv` (von Dilaras Claude). Der Spread wird im Übungslauf gemessen, das steht in `aufgaben.md` unter „Betrieb“.
