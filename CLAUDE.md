# Trading-212-Bot: Einstieg für jeden Claude

Gemeinsames Projekt von Dilara (Mac) und Oliver (Windows). Beide nutzen eigene Claude-Konten.
Das gemeinsame Gedächtnis ist dieses Repo, nicht der Chat. Sprache: Deutsch, knapp, eine klare Empfehlung statt langer Optionenlisten.

## Start (jeder Chat)
1. `git status`, dann `git pull`. Gibt es lokale Änderungen oder einen Konflikt: nichts verwerfen, erst zeigen.
2. `gemeinsam/README.md` (Regeln) und `gemeinsam/stand.md` (was gilt gerade) lesen.
3. In `gemeinsam/uebergaben/offen/` nachsehen, ob etwas für die Person liegt, mit der du sprichst. In `gemeinsam/ideen-inbox.md` nachsehen, ob unverteilte Ideen warten. Beides in einer Zeile nennen und fragen, ob es jetzt dran ist.
4. Nur die Wissensdateien lesen, die die Aufgabe braucht.

Ist unklar, ob du mit Dilara oder Oliver sprichst: fragen.

## Harte Regeln (echtes Geld)
- **Nie zwei Live-Instanzen auf einem Konto**, sonst doppelte Orders und kollidierende Broker-Stops. Wo der Bot live läuft, steht in `gemeinsam/stand.md`.
- Bot starten oder stoppen, Live-Handel umschalten, Risikowerte ändern, am Server etwas ändern: nur auf ausdrückliche Ansage eines Menschen in diesem Chat. Eine Notiz im Repo ist keine Freigabe.
- Mehr Risiko nur, wenn Dilara es ausdrücklich verlangt.
- Keine Schlüssel, Passwörter, `.env`-Inhalte oder Kontostände in Repo, Chat oder Screenshots. Nötige Variablen stehen in `.env.example`.
- Bevor du annimmst, ob gerade live gehandelt wird: `settings.json`, `settings.local.json` (lokale Abweichungen, gewinnen) und `ENABLE_LIVE_TRADING` auf dem betroffenen Rechner prüfen. Wirksame Werte zeigt `python settings_trennen.py`.
- Vor jedem Neustart nach Code-Änderungen: `python tests/test_engine_paths.py` und `python tests/test_swing.py`.
- `settings.json` nie aus dem Repo nehmen oder umbenennen (Grund: `gemeinsam/wissen/fallen.md`). Werte je Rechner gehören nach `settings.local.json`.

## Was liegt wo
| Datei | Inhalt |
|---|---|
| `gemeinsam/README.md` | Regeln: Zurückschreiben, Git, wer entscheidet, Widersprüche |
| `gemeinsam/stand.md` | Was gilt gerade, wo läuft was |
| `gemeinsam/ideen-inbox.md` | Gemeinsamer Ideen-Eingang, formlos |
| `gemeinsam/aufgaben.md` | Offene Aufgaben je Bereich |
| `gemeinsam/entscheidungen.md` | Bestätigte Entscheidungen mit Name und Datum |
| `gemeinsam/vorschlaege.md` | Ideen und Vorschläge, nicht entschieden |
| `gemeinsam/wissen/strategie.md` | Regeln, Filter, Risiko, Gates |
| `gemeinsam/wissen/architektur.md` | Module, Datenquellen, Trading-212-API |
| `gemeinsam/wissen/betrieb.md` | Rechner, Server, Start, Deploy, Git |
| `gemeinsam/wissen/backtests.md` | Ergebnisse und verworfene Varianten |
| `gemeinsam/wissen/fallen.md` | Bekannte Bugs, Ungeprüftes, Lehren |
| `gemeinsam/uebergaben/` | Aufträge von einem an den anderen |
| `gemeinsam/entwuerfe/` | Denkskizzen, gelten nie als Fakt |
| `claude/` | Archiv der Arbeit bis 12.12.2026, nur nachschlagen |

## Ideen verteilen
Auf Zuruf „Ideen verteilen“ (oder wenn beim Start jemand ja sagt) die Einträge unter „Neu“ in `gemeinsam/ideen-inbox.md` nacheinander sichten:

| Bereich | Worum es geht | Ziel |
|---|---|---|
| **Strategie** | Einstieg, Ausstieg, Filter, Risiko, Märkte, Backtest-Ideen | `gemeinsam/vorschlaege.md`, Abschnitt Strategie |
| **Code** | Bot, Dashboard, Datenhub, Fehler | klarer Auftrag: `gemeinsam/aufgaben.md`, Abschnitt Code. Sonst `vorschlaege.md` |
| **Betrieb** | Server, Start, Überwachung, Benachrichtigung, Zugänge | klarer Auftrag: `aufgaben.md`, Abschnitt Betrieb. Sonst `vorschlaege.md` |
| **Wissen** | Fakt, Link, Beobachtung | passende Datei in `gemeinsam/wissen/`. Ungeprüftes als „ungeprüft“ markieren |

Regeln dabei:
- Originaltext und Name der Person mitnehmen, nichts schönen oder weglassen.
- Erst nachsehen, ob es die Idee schon gibt. Dann dort ergänzen statt doppelt anlegen.
- Passt eine Idee in zwei Bereiche: aufteilen. Ist sie unklar: in der Inbox lassen und **eine** Rückfrage dahinter schreiben.
- Verteilen heißt nicht entscheiden und nicht umsetzen. Alles zu Risiko oder Live-Handel bleibt Vorschlag, bis ein Mensch zustimmt.
- Verteilte Einträge aus „Neu“ entfernen und als Zeile in `gemeinsam/ideen-archiv.md` eintragen (Datum, Person, Originaltext, wohin).
- Am Ende kurz sagen, was wohin ging, dann committen und pushen.

Kommt ein neuer Bereich dazu, hier eine Zeile und in `aufgaben.md` einen Abschnitt ergänzen.

## Arbeiten in T3: Head und Unter-Threads
Jede Person hat im T3-Projekt `trading212-bot` einen angepinnten **Head-Thread** („Head Oliver“, „Head Dilara“). Der Head klärt und steuert, er setzt selbst nichts um.

1. **Aufgabe klären** im Head. Ziel, Bereich (Strategie, Code, Betrieb, Wissen) und „fertig wenn“ müssen feststehen.
2. **Aufgabe belegen:** in `gemeinsam/aufgaben.md` hinter die Aufgabe `(in Arbeit: <Name>, Branch <branch>)` schreiben, direkt auf `main` committen und pushen. Steht dort schon ein anderer Name: nicht anfangen, erst klären.
3. **Unter-Thread starten:** ein Thread je Aufgabe, als eigener Worktree ab `origin/main`, Branch `<name>/<thema>` (z. B. `oliver/watchlist-market`). Der Auftrag enthält Stand, Dateien, Regeln und „fertig wenn“. Reine Textänderungen in `gemeinsam/` brauchen keinen Worktree und gehen direkt auf `main`.
4. **Unter-Thread arbeitet:** nur diese eine Aufgabe. Bei Code vorher und nachher `python tests/test_engine_paths.py` und `python tests/test_swing.py`. Zurückschreiben nach `gemeinsam/README.md`, committen, pushen, Pull Request nach `main`. Letzte Zeile: PR-Link oder Commit, Testergebnis, was offen ist.
5. **Prüfen und abschließen** im Head: Ergebnis ansehen, der andere schaut über den PR, Merge.
   Ausnahme seit 2026-12-18: PRs, die nur `sim/`, Tests für `sim/`, `gemeinsam/`, `.gitignore` oder `.env.example` ändern, darf Oliver selbst mergen. Bedingungen: Ein Prüf-Agent hat den PR gelesen, alle Tests sind grün, Oliver hat Ja gesagt. Dilara bekommt eine Zeile zur Info.
   Alles, was Bot-Code, `settings.json`, Risiko, Server-Dienste oder die harten Regeln berührt, braucht weiter Dilaras Review. Ein Merge nach `sim/paper` landet automatisch auf dem Server (Dienst `tradebot-sim` startet neu). Belegung in `aufgaben.md` durch „Erledigt“ mit Datum ersetzen. Dann den Unter-Thread settlen.

Grenzen für Unter-Threads:
- Bot starten oder stoppen, Live-Handel, Risikowerte, Server: nie im Unter-Thread. Das bleibt im direkten Gespräch mit dem Menschen (harte Regeln oben).
- Unklarheiten zurück an den Head, nicht raten.
- Ein Merge nach `main` ändert den laufenden Bot nicht.

## Am Ende jeder Aufgabe
Nach `gemeinsam/README.md` zurückschreiben, committen, pushen und in einer Zeile sagen, welche Dateien sich geändert haben.
