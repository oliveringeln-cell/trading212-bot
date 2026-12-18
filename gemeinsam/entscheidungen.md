# Entscheidungen

Nur von Dilara oder Oliver bestätigt. Neueste oben. Überholtes nicht löschen, sondern im Status markieren. Einträge vor dem 2026-12-12 stammen aus Dilaras Übergabe und dem Archiv `claude/`.

| Datum | Wer | Entscheidung | Grund | Status |
|---|---|---|---|---|
| 2026-12-18 | Oliver | PRs, die nur Simulation oder Doku ändern (`sim/`, Tests dafür, `gemeinsam/`, `.gitignore`, `.env.example`), darf Oliver nach Prüf-Agent und grünen Tests selbst mergen. Bot-Code, `settings.json`, Risiko, Server und harte Regeln brauchen weiter Dilaras Review. Der Update-Thread prüft täglich um 22:30 alle Worktrees (ungesicherte Änderungen, nicht gepushte Commits, offene PRs) und meldet. Committen bleibt Sache des jeweiligen Threads | Vier PRs warteten auf Review, nichts kam nach `main`. Simulation berührt kein echtes Geld | gilt, Dilara zur Info |
| 2026-12-15 | Claude im Auftrag von Oliver | Alle Papier-Läufe (5 Server-Taktiken, 2 Tagesziel-Taktiken) laufen unverändert weiter bis rund 20 Handelstage, IBS-Reversal gilt als verworfen. Keine weiteren Parameter-Suchen. Nächster Simulations-Schwerpunkt: Kosten (EUR-Titel ohne FX, weniger und größere Trades) | Keine Taktik hat vor Kosten einen klaren Vorteil, die Kosten von rund 0,5 % je Rundreise sind der größte Hebel. Ein Handelstag beweist nichts (`wissen/papier-simulation-2026-12-15.md`) | gilt bis Olivers Rückmeldung |
| 2026-12-14 | Oliver | Server-Dienst läuft dauerhaft, aber ohne Handel (keine Schlüssel, `practice`, `auto_start=false`) | Server ist bereit, der Umzug vom Mac bleibt Dilaras Entscheidung | gilt |
| 2026-12-14 | Oliver | Organisation wie ein Unternehmen: Leitung (Dilara, Oliver), Abteilungen Strategie, Simulation, Entwicklung (Oliver) sowie Review, Nachrichten, Betrieb (Dilara). Ziel 3 % pro Monat nach Gebühren innerhalb der Risiko-Grenzen (`organisation.md`) | Alle arbeiten an einem Ziel, Ergebnisse gehen nach oben, die Leitung plant den nächsten Schritt | Struktur gilt. Ziel und Zuordnung: Dilaras Ja steht aus |
| 2026-12-14 | Dilara (Vorschlag Oliver) | Wer entscheidet was: Dilara entscheidet Risiko, Live an/aus, Märkte, Einzahlungen und Ausgaben. Oliver entscheidet Server und Betrieb. Claude entscheidet Technik und Strategie-Varianten im Backtest, im Rahmen der Gates (`wissen/strategie.md`) | Klare Zuständigkeit, damit keiner auf den anderen wartet | gilt |
| 2026-12-12 | Oliver | Arbeit in T3 über einen Head-Thread je Person, der für jede Aufgabe einen Unter-Thread mit eigenem Branch startet und ihn nach Erledigung settlet (Ablauf in `CLAUDE.md`) | Parallel mit Dilara über GitHub arbeiten, ohne sich gegenseitig zu überschreiben | gilt, PR #1 auf Dilaras Ansage gemergt 2026-12-14 |
| 2026-12-12 | Oliver | Gemeinsames Gedächtnis im Repo mit dieser Struktur, dazu ein Ideen-Eingang | Beide sollen mit eigenen Claude-Konten dasselbe Wissen nutzen | gilt, PR #1 auf Dilaras Ansage gemergt 2026-12-14 |
| 2026-12-12 | Oliver | Eigener Server (Hetzner), dort vorerst kein Live-Handel | Dauerbetrieb ohne offenen Laptop | gilt, Umschaltung entscheidet Dilara |
| 2026-12-07 | Dilara | Risiko pro Trade 0,75 %, Kill-Switch 10 % vom Hoch, danach Pause bis zu ihrer Freigabe | 15 % Rücksetzer sind ihr zu viel | gilt |
| 2026-12-07 | Dilara | Risiko pro Trade 1,5 %, Kill-Switch 15 % | – | überholt am selben Tag |
| 2026-11-24 | Dilara | Live mit Swing, nur US-Aktien, höchstens 1 Position | Möchte live handeln, obwohl der Backtest keinen belastbaren Vorteil zeigt | gilt |
| 2026-11-24 | Dilara | EU-Aktien erst später, wenn echte Trades das rechtfertigen | – | gilt |

## Grundsätze aus der bisherigen Arbeit
In Dilaras Übergabe als „Entscheidungen und Gründe“ geführt, ohne Datum:
- Kein Framework-Wechsel (Freqtrade, NautilusTrader und LEAN haben keinen Trading-212-Adapter).
- Tageskerzen statt Intraday (Daten verzögert, kurze Historie).
- Kein Shorting, keine Inverse-ETFs, kein ML- oder News-Signal im Handelsentscheid.
- Einstellungen nicht nach Gefühl ändern, nur mit Backtest und Protokoll.
