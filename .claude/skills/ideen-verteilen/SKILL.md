---
name: ideen-verteilen
description: Sortiert die Einträge unter „Neu“ in gemeinsam/ideen-inbox.md in die Abteilungen aus gemeinsam/organisation.md (plus Wissen und Leitung), archiviert sie und meldet, was wohin ging. Verwenden bei „Ideen verteilen“, „Inbox sortieren“, „Inbox aufräumen“, „Ideen einsortieren“, „was liegt in der Inbox, verteil das“ oder wenn beim Chat-Start jemand ja sagt, dass die Inbox jetzt dran ist.
---

# Ideen verteilen

Sortiert die Einträge unter „Neu“ in `gemeinsam/ideen-inbox.md`, einen nach dem anderen.

## Vorher
1. `git pull`.
2. `gemeinsam/organisation.md` lesen. Dort stehen die Abteilungen, ihre Aufgaben und ihr Lead. **Nicht hier nachpflegen**, jeder Fakt steht genau einmal. Hat sich die Liste geändert, gilt `organisation.md`.
3. `gemeinsam/ideen-archiv.md` lesen. Steht ein Inbox-Eintrag dort schon (kann nach einem Git-Merge passieren): nur aus der Inbox entfernen.

## Wohin
| Art der Idee | Ziel |
|---|---|
| Passt zu einer Abteilung aus `organisation.md`, **klarer Auftrag** (man weiß, was zu tun ist und wann es fertig ist) | `gemeinsam/aufgaben.md`, Abschnitt der Abteilung, als `- [ ]` |
| Passt zu einer Abteilung, **ohne klaren Auftrag** | `gemeinsam/vorschlaege.md`, Abschnitt der Abteilung |
| **Wissen**: Fakt, Link, Beobachtung, keine Arbeit | passende Datei in `gemeinsam/wissen/`. Ungeprüftes als „ungeprüft“ markieren |
| **Leitung**: Ziel, OKRs, Organisation, Geld (Einzahlungen, Ausgaben), Risiko, Live an/aus | `gemeinsam/vorschlaege.md`, Abschnitt Leitung |

Die Abteilung ergibt sich aus der Spalte „Aufgabe“ in `organisation.md`. Wissen und Leitung sind keine Abteilungen dort, sie haben keinen eigenen Lead: Bei Leitung als Lead „Dilara + Oliver“ nennen (bei Geld und Risiko entscheidet nur Dilara, siehe `gemeinsam/README.md`), bei Wissen „–“.

## Regeln
- **Originaltext und Name der Person mitnehmen**, nichts schönen oder weglassen. Format im Ziel: `- JJJJ-MM-TT Name: Originaltext` (Datum aus der Inbox, sonst heute). Eine knappe Einordnung darf dahinter, abgesetzt mit „·“.
- **Erst nach Doppeltem suchen** (in `aufgaben.md`, `vorschlaege.md`, `wissen/`, `entscheidungen.md`). Gibt es die Idee schon: dort ergänzen statt doppelt anlegen.
- **Passt eine Idee in zwei Abteilungen: aufteilen.** Jeder Teil kommt mit Originaltext und Verweis auf den anderen Teil an.
- **Ist sie unklar:** in der Inbox lassen und **genau eine** Rückfrage dahinter schreiben: `→ Rückfrage (JJJJ-MM-TT, Claude): …`.
- **Verteilen heißt nicht entscheiden und nicht umsetzen.** Nichts bauen, nichts als beschlossen eintragen.
- **Alles zu Risiko oder Live-Handel bleibt Vorschlag**, bis ein Mensch zustimmt, auch wenn es wie ein klarer Auftrag klingt. Also nie nach `aufgaben.md`.
- **Bei jeder Zuordnung Abteilung und Lead nennen**, kurz im Chat beim Sichten.
- Verteilte Einträge aus „Neu“ entfernen und als Zeile in `gemeinsam/ideen-archiv.md` eintragen: Datum, Person, Originaltext, Abteilung (Lead), Ziel-Datei mit Abschnitt.
- Fehlt in `aufgaben.md` oder `vorschlaege.md` der Abschnitt einer Abteilung aus `organisation.md`: anlegen, in der Reihenfolge von `organisation.md`.

## Am Ende
1. Abschlussmeldung als kurze Tabelle:

   | Idee | Abteilung | Lead | Ziel-Datei |
   |---|---|---|---|

   Darunter in einer Zeile, was mit Rückfrage in der Inbox bleibt.
2. Committen und pushen. Reine Textänderungen in `gemeinsam/` gehen direkt auf `main` (siehe `gemeinsam/README.md`). Commit-Text z. B. `Ideen verteilt: 3 Einträge`.
