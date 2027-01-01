# Notfall: den Bot sofort anhalten

Stand: 2026-12-30 · Für Dilara und Oliver, ohne Claude und ohne Computer · Gilt für das Übungskonto und für das echte Konto

**Kurz: In der Trading-212-App den API-Schlüssel löschen.** Danach kann kein Programm mehr handeln, egal auf welchem Rechner es läuft. Das geht vom Handy und dauert eine Minute.

## 1. Anhalten
1. App öffnen und oben prüfen, dass das richtige Konto gewählt ist (Übung oder echt).
2. ☰ → Einstellungen → API (Beta).
3. Den Schlüssel des Bots antippen, nach unten wischen, **Löschen**, bestätigen.

Der Schlüssel ist dann sofort und endgültig weg. Trading 212 lehnt jede weitere Anfrage des Bots ab. Zum Weitermachen braucht es einen neuen Schlüssel.

## 2. Danach nachsehen
- **Positionen bleiben liegen.** Wer raus will, verkauft in der App. Immer erst den Schlüssel löschen, dann verkaufen.
- **Offene Orders ansehen.** Ob Trading 212 sie mit dem Schlüssel löscht, steht nirgends. Ein Stop des Bots darf bleiben, er schützt die Position. Alles andere löschen.
- Am Rechner nichts löschen, vor allem nicht den Ordner `data/`. Claude braucht ihn, um den Fehler zu finden.
- Uhrzeit und was zu sehen war aufschreiben (`uebergaben/offen/` oder einfach in den Chat). Neu gestartet wird erst, wenn die Ursache klar ist.

## 3. Ist es überhaupt ein Notfall?
| Was zu sehen ist | Notfall? | Was tun |
|---|---|---|
| Mehrere Käufe oder Verkäufe am selben Tag (Taktik mit dem Nasdaq-ETF) | **ja** | Schlüssel löschen. Geplant ist höchstens eine Order am Tag. Ausnahme: der Tag, an dem jemand den Einsatz geändert hat |
| Der Bot kauft etwas anderes als vereinbart | **ja** | Schlüssel löschen |
| Orders, obwohl der Bot aus sein sollte | **ja** | Schlüssel löschen. Vielleicht läuft irgendwo ein zweiter |
| Der Schlüssel ist irgendwo sichtbar geworden (Chat, Bildschirmfoto, Repo) | **ja** | Schlüssel löschen, neuen anlegen |
| Meldung „NOT-AUS“ | nein | Der Bot kauft von selbst nichts mehr. In Ruhe entscheiden |
| Meldung „Kauf … gesperrt“ | nein | Der Bot wartet auf einen Menschen, siehe `betrieb.md` |
| Meldung „Kein Lebenszeichen vom … Bot“ | nein | Der Bot steht und gibt keine Order auf. Was zu tun ist: `betrieb.md`, „Alarm vom Wächter“ |
| Der Nasdaq fällt stark, der Bot tut nichts | nein | So ist die Taktik gebaut: Sie entscheidet einmal am Tag nach dem Schlusskurs und hat keinen Stop. Verkaufen dürft ihr trotzdem jederzeit |
| Server oder Mac nicht erreichbar | nein | Ohne Programm keine Orders. Die Position bleibt, wie sie ist |

## 4. Weniger hart, wenn Zeit ist
- **Echter Bot auf dem Server:** Oliver, `ssh SERVER sudo echtbot alles_verkaufen`. Verkauft alles, was dem Bot gehört, lässt ihn aus und sagt, ob etwas offen blieb. Das geht nur, solange der Schlüssel noch gilt.
- **Kill-Switch** im Dashboard: verkauft alles, was dem Bot gehört, und hält ihn an. Das Häkchen „auch fremde/manuelle Positionen“ nie setzen, es verkauft auch eigene Stücke. **Pause:** keine neuen Käufe. Auf dem Mac unter http://127.0.0.1:8000, auf dem Server nur mit Olivers Freigabe.
- **Mac, zweimal drücken:** im Terminal-Fenster von `Bot-starten.command` Strg+C drücken (Taste „ctrl“, nicht „cmd“) und warten, bis dort „Bot beendet … Neustart in 15 Sekunden“ steht. Das kann 50 Sekunden dauern. Dann gleich noch einmal Strg+C, sonst startet der Bot neu (gemessen am 2027-01-01, bis dahin stand hier „einmal reicht“).
- **Server ganz aus:** Oliver, in der Hetzner-Konsole „Power off“. Nach dem Einschalten laufen die Bots weiter wie vorher, auch der echte.

## 5. Vorbeugen: gilt für jeden neuen Schlüssel
- **An die Adresse des Rechners binden.** Beim Anlegen fragt die App nach dem Zugriff. „Nur vertrauenswürdige IP-Adressen“ wählen und die Adresse des Servers eintragen, Oliver hat sie. Dann nützt ein gestohlener Schlüssel nichts, und ein zweiter Bot auf einem anderen Rechner kann mit ihm nicht handeln.
- **Je Rechner ein eigener Schlüssel,** mit dem Rechner im Namen („Server“, „Mac“). Hört ein Rechner auf zu handeln, wird sein Schlüssel gelöscht. So sind zwei Live-Bots auf einem Konto auch technisch ausgeschlossen.
- Ob man die Adresse später noch ändern kann, steht nirgends. Notfalls einen neuen Schlüssel anlegen.

Quelle: [Hilfe von Trading 212](https://helpcentre.trading212.com/hc/en-us/articles/14584770928157-Trading-212-API-key), gelesen am 2026-12-30. In der App noch nicht ausprobiert. Vorschlag: einmal am Ende des Übungslaufs mit dem Schlüssel des Übungskontos üben.
