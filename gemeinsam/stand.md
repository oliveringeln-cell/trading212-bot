# Stand

Stand: 2026-12-14 · Offene Aufgaben: `aufgaben.md` · Details zum Betrieb: `wissen/betrieb.md`

| Was | Gilt gerade |
|---|---|
| **Live-Instanz** | Dilaras Mac, Ordner `~/Desktop/trading212-bot`, live seit 2026-11-24. **Nur dort.** |
| Server `tradebot-1` (Hetzner) | Bot installiert, Code auf `main` (`29a39c0`, 2026-12-14), `settings.local.json` mit `auto_start=false`. Dienst läuft seit 2026-12-14 dauerhaft (startet auch nach Neustarts), **ohne Handel**: Engine gestoppt (`auto_start=false`), keine API-Schlüssel, `practice`, Live-Handel aus. Dashboard nur per SSH-Tunnel. Daneben seit 2026-12-14: `tradebot-sim` (Papier-Simulation aus Branch `sim/paper`, Stand `faa3fa1`, erster Handelstag 2026-12-15 ohne Trade, Bericht `wissen/papier-simulation-2026-12-15.md`, holt sich den Code alle 10 Minuten selbst, kein Zugriff auf `.env`). Dienst `tradebot-datahub` angelegt, aber aus (Yahoo blockt ihn, siehe `wissen/fallen.md`) |
| Olivers Windows-PC | Entwicklung. Keine `.env`, keine Handelsdaten. Seit 2026-12-15 läuft dort der Papier-Dauerlauf des Tagesziel-Bots (`python -m sim.tagesziel loop`, nur virtuelles Geld, kein Broker, Worktree `oliver-sim-tagesziel`, Daten in `data/tagesziel/`). Stoppen: `python -m sim.tagesziel stop`. Startet nach PC-Neustart nicht von selbst. Seit 2026-12-19 zusätzlich das Kerzen-Archiv (Windows-Aufgabe `trading212-kerzen-archiv`, täglich 23:30, nur Kursdaten, `wissen/betrieb.md`) |
| Strategie | Swing, nur US-Aktien, höchstens 1 Position |
| Risiko | 0,75 % pro Trade, Kill-Switch 10 % vom Hoch |
| Code | `main` = Mac-Stand `48938cb` + gemeinsames Gedächtnis (PR #1) + getrennte Einstellungen (PR #2), gemergt 2026-12-14. Der Live-Ordner steht seit 2026-12-14 auf `main` (`2d139ff`), Bot dort neu gestartet |
| Beleg für die Strategie | **Gates nicht bestanden**, siehe `wissen/backtests.md` |

`settings.json` im Repo passt zu diesen Werten (geprüft 2026-12-12 und 2026-12-14). Mac umgestellt auf `settings.local.json` (2026-12-14, leer: keine Abweichungen vom Repo). `settings_trennen.py` meldet „OK“, `ENABLE_LIVE_TRADING` ist dort an, Bot läuft live (`dry_run=False`), gestartet über `Bot-starten.command`. Journal: kein Trade seit 2026-10-16, keine offene Position (geprüft 2026-12-14).

Weiterarbeit ab 2026-12-12 in T3.
