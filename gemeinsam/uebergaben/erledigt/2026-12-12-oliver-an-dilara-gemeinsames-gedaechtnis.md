---
von: Oliver
an: Dilara
datum: 2026-12-12
status: erledigt
branch: gemeinsame-memory
---
# Übergabe: Gemeinsames Gedächtnis im Repo

## Ziel
Dilara und Oliver arbeiten mit getrennten Claude-Konten am selben Wissensstand.

## Stand
- Deine `CLAUDE.md` ist auf `gemeinsam/` aufgeteilt. Das Original liegt unverändert in `claude/uebergabe-claude-md-2026-12-12.md`.
- Dein Archiv `claude/` ist unverändert. Am Code und an den Einstellungen des Bots wurde nichts geändert.
- Neu ist `gemeinsam/ideen-inbox.md` als gemeinsamer Eingang für Ideen.

## Entscheidungen (bestätigt, mit Name)
- Struktur: Oliver, 2026-12-12

## Vorschläge (nicht entschieden)
- Wer entscheidet was, siehe `gemeinsam/README.md`.
- „Änderungen nur am Mac“ entfällt. Code-Änderungen laufen von beiden Rechnern über Branches.

## Auftrag
1. `gemeinsam/stand.md`, `gemeinsam/entscheidungen.md` und `gemeinsam/wissen/strategie.md` lesen: Stimmt das so?
2. Den Vorschlag „Wer entscheidet was“ bestätigen oder ändern.
3. Auf dem Mac auf `main` wechseln und `git pull`, am besten ohne offene Position. Der laufende Bot wird dadurch nicht neu gestartet.
4. Danach Claude fragen: „Was ist der Stand?“ Die Antwort sollte aus `gemeinsam/stand.md` kommen.

## Fertig, wenn
- [ ] Inhalte von Dilara geprüft
- [ ] Rollen bestätigt und in `gemeinsam/entscheidungen.md` eingetragen

## Rückmeldung
2026-12-14, Dilaras Claude: Punkt 1 geprüft, Inhalt stimmt mit Dilaras Original überein, PR #1 gemergt. Offen: Punkt 2 (Rollen, Dilara) und Punkt 3 (Live-Ordner auf `main`, nur ohne offene Position).
2026-12-14: Punkt 3 erledigt, Live-Ordner auf `main`. Offen bleibt nur Punkt 2 (Rollen bestätigen, Dilara).
2026-12-14: Punkt 2 erledigt, Dilara bestätigt die Rollen unverändert. Übergabe abgeschlossen.
