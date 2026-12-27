# Stand

Stand: 2026-12-27 · Offene Aufgaben: `aufgaben.md` · Details zum Betrieb: `wissen/betrieb.md`

| Was | Gilt gerade |
|---|---|
| **Live-Instanz** | Dilaras Mac, Ordner `~/Desktop/trading212-bot`, live seit 2026-11-24. **Nur dort.** |
| Server `tradebot-1` (Hetzner) | Bot installiert, Code auf `main` (`29a39c0`, 2026-12-14), `settings.local.json` mit `auto_start=false`. Dienst läuft seit 2026-12-14 dauerhaft (startet auch nach Neustarts), **ohne Handel**: Engine gestoppt (`auto_start=false`), keine API-Schlüssel, `practice`, Live-Handel aus. Dashboard nur per SSH-Tunnel. Daneben seit 2026-12-14: `tradebot-sim` (Papier-Simulation aus Branch `sim/paper`, Stand `faa3fa1`, erster Handelstag 2026-12-15 ohne Trade, Bericht `wissen/papier-simulation-2026-12-15.md`, holt sich den Code alle 10 Minuten selbst, kein Zugriff auf `.env`). Dienst `tradebot-datahub` angelegt, aber aus (Yahoo blockt ihn, siehe `wissen/fallen.md`). Zuletzt direkt angesehen am 2026-12-15, seitdem ungeprüft (SSH-Schlüssel gesperrt) |
| Olivers Windows-PC | Entwicklung. Keine `.env` im Projekt, keine Handelsdaten. Seit 2026-12-27 liegt dort der Schlüssel für das **Übungskonto** (nur Spielgeld, außerhalb des Repos, geprüft). Noch läuft damit kein Bot. Der Papier-Dauerlauf des Tagesziel-Bots ist seit dem PC-Neustart am 2026-12-19 aus und bleibt aus (Backtest und Papier negativ). Seit 2026-12-19 läuft das Kerzen-Archiv (Windows-Aufgabe `trading212-kerzen-archiv`, täglich 23:30, nur Kursdaten, `wissen/betrieb.md`). Seit 2026-12-27 arbeitet dort der COS-Thread von Oliver, alle 3 Stunden ein Lauf, solange der PC an ist |
| Strategie | Swing, nur US-Aktien, höchstens 1 Position |
| Risiko | 0,75 % pro Trade, Kill-Switch 10 % vom Hoch |
| Code | `main` = Mac-Stand `48938cb` + gemeinsames Gedächtnis (PR #1) + getrennte Einstellungen (PR #2), gemergt 2026-12-14. Der Live-Ordner steht seit 2026-12-14 auf `main` (`2d139ff`), Bot dort neu gestartet |
| Beleg für die Strategie | **Gates nicht bestanden**, siehe `wissen/backtests.md`. Seit mindestens 2026-12-04 kauft sie nichts, weil der US-Marktfilter aus ist |
| Bester Kandidat | **„H1 mit Schwankungs-Bremse“** (Kandidat A der Suche vom 2026-12-27): wie H1 „Nasdaq-100 in Dritteln“, aber mit weniger Geld im Markt, wenn der Nasdaq stark schwankt. Mit halbem Einsatz rund 0,6 % pro Monat, größter Rücksetzer seit 2013 −8 %, passt also unter den Kill-Switch von 10 %. Mit vollem Einsatz 1,08 % und −15,6 % (2013–2020), 1,18 % und −12,4 % (ab 2021). **Grenzen:** 2000 bis 2012 brachte die Regel fast nichts, und im Nachbau ab 1972 fiel sie auch mit halbem Einsatz um 15 %. Der Vorsprung vor H1 ist nicht bewiesen. Den strengeren Zufallsvergleich besteht sie nicht, und das Gate 2013–2020 hängt am Startjahr (`wissen/taktik-suche-1.md`). 1 % pro Monat gibt es ohne Hebel nur mit vollem Einsatz. Gut genug für das Übungskonto, kein Beleg für echtes Geld. H1 allein verfehlt das Calmar-Gate 2013–2020 (`wissen/gegenrechnung-h1.md`) und verlor 2000 bis 2003 56 % (`wissen/h1-nachrechnung-2026-12-27.md`). Papier-Code für beide auf `main`, noch nicht auf dem Server. Echtes Geld: nein (Dilara, 2026-12-27) |
| Ziel | Bis 2027-01-03 ein sauberer Bot auf dem Server mit der bis dahin besten Taktik, zuerst mit Übungskonto (Oliver, 2026-12-27) |

`settings.json` im Repo passt zu diesen Werten (geprüft 2026-12-12 und 2026-12-14). Mac umgestellt auf `settings.local.json` (2026-12-14, leer: keine Abweichungen vom Repo). `settings_trennen.py` meldet „OK“, `ENABLE_LIVE_TRADING` ist dort an, Bot läuft live (`dry_run=False`), gestartet über `Bot-starten.command`. Journal: kein Trade seit 2026-10-16, keine offene Position (geprüft 2026-12-14).

Weiterarbeit ab 2026-12-12 in T3.
