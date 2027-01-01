# Wenn der Server ganz weg ist

Stand: 2027-01-01 · Für Oliver und Dilara · Durchgespielt mit dem nachgebauten Trading 212, am echten Server noch nie geübt · Gilt für den ETF-Modus

**Kurz:** Das Geld liegt bei Trading 212, nicht auf dem Server. Weg ist nur das Gedächtnis des Bots. Er kann mit einer älteren Sicherung weiterlaufen, auch ganz ohne: Er kauft nichts doppelt und sagt, welche Stücke er nicht kennt.

## Was tun
1. **In der App nachsehen.** Was liegt im Depot? Wartet noch eine Order? Eine wartende löschen.
2. **Kommt der Server heute oder morgen wieder?** Dann reicht ein Blick auf das Ziel: Die Papierkonten auf Olivers PC rechnen es jeden Abend mit aus. Steht es auf 0 % und der Bot hält noch etwas, in der App verkaufen. Der Bot merkt das beim nächsten Start, trägt den Verkauf ein und wartet mit dem nächsten Kauf auf eure Freigabe (`etf-modus.md`, „von Hand verkauft“).
3. **Ist er wirklich weg,** passt niemand auf die Position auf. Wer das nicht will, löscht den API-Schlüssel und verkauft in der App (`notfall.md`).
4. **Neu aufsetzen** macht Oliver mit Claude, mit Sicherung oder ohne. Vor dem Start die Tabelle unten durchgehen.
5. **Danach die Meldungen lesen.** „Unbekannte Stücke“ sind fast immer die des Bots, gekauft nach der Sicherung. In der App verkaufen. Ein paar Minuten später kauft er von selbst wieder, wenn sein Ziel es will.

## Was in einer älteren Sicherung nicht mehr stimmt
| Datei | Was passieren kann | Was tun |
|---|---|---|
| `settings.local.json` | Einsatz und Taktik sind die von damals. War der Einsatz seitdem gesenkt, ist er wieder hoch | vor dem Start ansehen |
| `data/schalter.json` | Hat jemand den Bot seitdem gestoppt oder pausiert, läuft er jetzt wieder | vor dem Start ansehen. Startet der Server von selbst, erst den API-Schlüssel löschen |
| `data/eigene_bestaende.json` | Steht dort für einen Menschen zu viel, hält der Bot seine eigenen Stücke für dessen und kauft zu viel | auf den Stand von heute bringen |
| `data/equity_guard.json` | Der Not-Aus misst ab dem Hoch von damals. Fehlt die Datei, fängt er beim Stand von heute neu an: Bis er auslöst, sind dann noch einmal 10 % Minus möglich | wissen und, wenn nötig, den Einsatz senken |
| `data/journal.db` | Verkäufe nach der Sicherung trägt der Bot selbst nach. Käufe nicht, die meldet er als unbekannte Stücke | nichts |

## Gemessen
`tests/nachbau_zurueck.py` (Zweig `oliver/ruecksicherung`, noch nicht auf `main`) lässt den Server an einer zufälligen Stelle sterben und den Bot mit einer älteren Kopie von `data/` weiterlaufen: vom Abend davor, mitten aus dem Handel, mehrere Tage alt, aus zwei Zeiten gemischt oder leer. Gehandelt wird fast jeden Tag, dazu kommen die üblichen Störungen.

Mit der Fassung für das nächste Update (2027-01-03) kamen in 420 Abläufen zwei Lücken heraus:
- **Wartete beim Ausfall noch ein Kauf beim Broker** (2 Abläufe), kaufte der Bot danach ein zweites Mal. Am Ende lag mehr Geld im ETF als geplant, und er meldete unbekannte Stücke. Gemessen dauert eine Order eine Sekunde, der Server müsste also genau dann sterben. Deshalb Punkt 1 oben.
- **Der Kill-Switch sagte „Geschlossen: keine Position“** (8 Abläufe), obwohl noch Stücke da lagen, von denen der Bot nichts mehr wusste. Die Meldung „unbekannte Stücke“ kam mal vorher, mal erst Stunden danach. Nach dem Kill-Switch also immer in der App nachsehen.

Beides ist auf dem Zweig behoben. Das kommt nach dem Update auf Sonntag als eigener Pull Request, Dilaras Claude liest ihn vorher.

## Was noch fehlt
- **Eine Sicherung des Servers ist nirgends vermerkt** (Oliver sieht es in der Hetzner-Konsole: Server → Backups). Vorschlag: einschalten (`vorschlaege.md`, Dilara entscheidet, weil es Geld kostet). Dann kommt alles zurück, auch Schlüssel, Dienste und Einstellungen. Zwei Dinge dazu: Hetzner kopiert im laufenden Betrieb und zu einer Uhrzeit, die man nicht wählen kann. Und die Sicherungen verschwinden, wenn man den Server löscht, vorher also einen „Snapshot“ machen ([Hetzner](https://docs.hetzner.com/cloud/servers/backups-snapshots/faq/)).
- **Jede Nacht eine Kopie von `data/` auf Olivers PC,** sobald es den Schlüssel gibt, der nur lesen darf (PR #49). Das Zeugnis des Übungslaufs holt den Ordner ohnehin jeden Abend und hebt jede Kopie auf.
- **Offen:** Ob ein zurückgespielter Server seine Adresse behält, steht nicht in der Anleitung. Der API-Schlüssel kann an die Adresse gebunden sein, dann braucht es einen neuen.
- **Einmal üben,** nach dem Übungslauf, mit dem Übungsbot.
