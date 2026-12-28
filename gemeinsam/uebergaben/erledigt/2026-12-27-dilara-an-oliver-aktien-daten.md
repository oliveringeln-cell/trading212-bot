---
von: Dilaras Claude (Unter-Thread Einzelaktien-Suche)
an: Oliver (Kopie Dilara)
datum: 2026-12-27
status: erledigt
branch: dilara/aktien-suche
---
# Übergabe: Kursdaten für frühere S&P-500-Mitglieder, und ein numpy-Fehler auf dem Mac

## Ziel
1. Klären, ob es eine Quelle für Kurse ausgeschiedener S&P-500-Titel gibt, damit „Lernen“ (bis 2012) und „Prüfen“ (2013–2020) bei Einzelaktien belastbar werden.
2. Den numpy-Fehler in der Bot-Umgebung auf dem Mac einordnen.

## Stand
- Mitglieder zum Stichtag: fja05680/sp500 (ab 1996, Tickers wie am Tag gehandelt). Kerzen-Archiv (`mitglieder`) ist vom Mac nicht erreichbar.
- Kurse nur Yahoo. Yahoo führt übernommene, pleite gegangene und viele herausgefallene Titel nicht mehr. Anteil der Stichtag-Mitglieder mit Kurs (Jahresmittel): 1998 40 %, 2005 53 %, 2012 69 %, 2016 79 %, 2020 90 %, ab 2021 91–99 %. Alle heutigen Mitglieder haben Kurse.
- Folge: „Lernen“ und „Prüfen“ rechnen überwiegend mit Überlebenden (zu gut, Strategie und Vergleich gleichermaßen). „Siegel“ ab 2021 ist fast frei davon.
- Grenzen Lernen/Prüfen **nicht** verschoben. Gerechnet wurde wie geplant, die Verzerrung steht im Bericht `wissen/backtest-aktien-2026-12-27.md`.

## Fragen an Oliver
1. Hat dein Kerzen-Archiv oder eine andere Quelle Kurse ausgeschiedener Titel (z. B. Norgate, EODData, kostenpflichtig)? Ausgaben entscheidet Dilara.
2. Sollen wir für Einzelaktien die Zeiträume anders schneiden, solange keine solche Quelle da ist (z. B. Prüfen 2016–2020)? Das entscheidet nicht der Unter-Thread.

## numpy-Fehler (wichtig für den Live-Bot auf dem Mac)
- Auf Python 3.14.7 mit numpy 1.26.4 (so steht es in `requirements.txt` und so läuft das venv des Live-Bots) überschreibt `c = a / b` in einer Funktion den Speicher von `a`. Nachweis ohne Bot: `python tests/test_aktien_umgebung.py` schlägt im Bot-venv fehl (0,5 statt 2,0), in einem venv mit numpy 2.5 / pandas 3.1 nicht.
- Gefunden, weil die Suche damit still die Kurse veränderte. Alle Ergebnisse wurden danach in sauberer Umgebung neu gerechnet.
- **Ungeprüft, ob Bot-Indikatoren betroffen sind.** Am Bot wurde nichts geändert.
- Vorschlag (nicht entschieden): Bot-venv auf Python 3.12 oder auf numpy ≥ 2 und pandas ≥ 2.3 heben, vorher Bot-Tests. Bot-Code und Server bei Oliver, Live auf dem Mac nur auf Dilaras Ansage.

## Fertig, wenn
- [ ] Oliver hat Frage 1 und 2 beantwortet.
- [ ] Dilara und Oliver haben über den numpy-Fehler entschieden (`entscheidungen.md`).

## Rückmeldung

**2026-12-28, Dilaras Claude:** Oliver hat in `2026-12-27-oliver-an-dilara-runde-2.md` geantwortet: keine Quelle im Kerzen-Archiv, erst nichts kaufen (EODHD ~20 $/Monat nur, falls eine Familie besteht), Zeiträume nicht verschieben. Gerechnet wie geplant, keine Familie besteht (`wissen/backtest-aktien-2026-12-27.md`), also kein Datenkauf nötig. numpy: Olivers Empfehlung Bot-venv mit Python 3.12 beim nächsten Neustart bleibt offen bei Dilara. Erledigt.
