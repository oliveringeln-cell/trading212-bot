# Regeln für das gemeinsame Gedächtnis

Stand: 2026-12-12 · Gilt für Dilara, Oliver und beide Claudes.

## Zurückschreiben (am Ende jeder Aufgabe, ohne Nachfrage)
| Was hat sich geändert? | Wohin |
|---|---|
| Version, Laufort, Modus | `stand.md` |
| Etwas ist zu tun oder erledigt | `aufgaben.md` |
| Dilara oder Oliver hat etwas entschieden | Zeile in `entscheidungen.md`, überholte Zeile dort markieren |
| Vorschlag ohne Bestätigung | `vorschlaege.md` |
| Schneller Gedanke, noch nicht sortiert | `ideen-inbox.md` |
| Verhalten, Technik, Betrieb | passende Datei in `wissen/` |
| Backtest gelaufen | Zeile in `wissen/backtests.md`, auch wenn verworfen. Langer Bericht: eigene Datei `wissen/backtest-<thema>-JJJJ-MM-TT.md` |
| Der andere soll etwas tun oder wissen | neue Datei in `uebergaben/offen/` nach `uebergaben/_vorlage.md` |

## Grundsätze
- **Jeder Fakt steht genau einmal.** Andere Dateien verweisen darauf. Bestehende Dateien ergänzen statt neue anlegen.
- **Entscheidungen und Vorschläge bleiben getrennt.** Als Entscheidung gilt nur, was Dilara oder Oliver selbst bestätigt hat, mit Name und Datum.
- Den Stand beschreiben, nicht das Gespräch. Kurz, Datum als JJJJ-MM-TT. Ungeprüftes so kennzeichnen.
- Dateinamen klein, ohne Leerzeichen und Umlaute.
- Keine Schlüssel, Passwörter, `.env`-Inhalte, Server-Adressen oder aktuellen Kontostände.
- Persönliches (eigener Stil, eigene Pfade) in `CLAUDE.local.md` im Repo-Ordner. Die Datei bleibt auf dem eigenen Rechner.

## Wer entscheidet was
Vorgeschlagen von Oliver am 2026-12-12, **von Dilara bestätigt am 2026-12-14** (siehe `entscheidungen.md`):
- **Dilara:** Risiko, Live an/aus, Märkte, Einzahlungen, Ausgaben (Risiko und Live standen so schon in ihrer Fassung der `CLAUDE.md`).
- **Oliver:** Server (Zugang und jede Änderung dort). Den Betrieb leitet seit 2026-12-18 Dilara (`organisation.md`).
- **Claude:** Technik und Strategie-Varianten im Backtest, im Rahmen der Gates aus `wissen/strategie.md`.

## Git
- Vor der Arbeit `git pull`, danach committen und pushen. Kleine Commits mit klarer Beschreibung.
- Reine Textänderungen in `gemeinsam/` direkt auf `main`.
- Code, `settings.json`, `watchlist.json`, `datahub.json` und `CLAUDE.md` über einen eigenen Branch und Pull Request. Der andere schaut kurz drüber.
- Bei einem Konflikt beide Stände lesen und zusammenführen, nie blind überschreiben. Nie `push --force` auf `main`.
- Ein Merge nach `main` ändert den laufenden Bot nicht. Auf Mac und Server wird bewusst von Hand aktualisiert.

## Widersprüche
- Die jüngere bestätigte Entscheidung gilt. Die ältere Stelle in derselben Aufgabe korrigieren.
- Widerspricht eine Notiz dem echten Stand (Code, Einstellungen, Server), gilt der echte Stand. Notiz korrigieren.
- Weicht der echte Stand von einer **Entscheidung** ab (z. B. höheres Risiko als beschlossen): nicht anpassen, sondern sofort melden.

## Übergaben
Dateiname `JJJJ-MM-TT-<von>-an-<an>-<thema>.md`. Nach Erledigung die Rückmeldung ausfüllen, `status: erledigt` setzen und die Datei nach `uebergaben/erledigt/` verschieben. Dauerhaftes Wissen daraus gehört nach `wissen/`.
