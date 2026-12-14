# Stand

Stand: 2026-12-14 · Offene Aufgaben: `aufgaben.md` · Details zum Betrieb: `wissen/betrieb.md`

| Was | Gilt gerade |
|---|---|
| **Live-Instanz** | Dilaras Mac, Ordner `~/Desktop/trading212-bot`, live seit 2026-11-24. **Nur dort.** |
| Server `tradebot-1` (Hetzner) | Bot installiert, Dienst ausgeschaltet und noch nie gestartet. Keine API-Schlüssel, `practice`, Live-Handel aus |
| Olivers Windows-PC | Nur Entwicklung. Keine `.env`, keine Handelsdaten |
| Strategie | Swing, nur US-Aktien, höchstens 1 Position |
| Risiko | 0,75 % pro Trade, Kill-Switch 10 % vom Hoch |
| Code | `main` = Mac-Stand `48938cb` + gemeinsames Gedächtnis (PR #1) + getrennte Einstellungen (PR #2), gemergt 2026-12-14. Der Live-Ordner steht noch auf `48938cb` (Branch `dilara-mac-stand`) |
| Beleg für die Strategie | **Gates nicht bestanden**, siehe `wissen/backtests.md` |

`settings.json` im Repo passt zu diesen Werten (geprüft 2026-12-12 und 2026-12-14). Im Live-Ordner auf dem Mac gibt es keine lokale Änderung an `settings.json`, die Datei entspricht also dem Repo (geprüft 2026-12-14 per `git status`). `.env` und der laufende Prozess wurden nicht geprüft.

Weiterarbeit ab 2026-12-12 in T3.
