# Entwurf: echtes Geld auf dem Server

Stand: 2026-12-30 · Vorschlag von Olivers COS, **nicht entschieden** · Entscheiden wird Dilara, und zwar erst nach einem sauberen Übungslauf und auf eigene Ansage im Chat (`../entscheidungen.md`, 2026-12-27)

**Kurz:** Was bis dahin noch fehlt und wie der Umschalttag abläuft. Frühester Termin ist Anfang Februar, denn der Übungslauf braucht 20 Handelstage ab dem 4. Januar. Nichts hier passiert von selbst.

## Was noch fehlt
| Was | Wer | Stand |
|---|---|---|
| Übungslauf mit dem Urteil SAUBER (`../wissen/uebungslauf.md`), frühestens am 29. Januar | der Bot, ausgewertet von Olivers Claude | läuft ab 4. Januar |
| Messlatte bestätigen oder ändern (drei Fragen in `uebungslauf.md`) | Dilara | offen |
| PR #43, #49 und #52 auf `main` | Dilaras Claude liest, Dilara sagt Ja | #43 liegt fertig da |
| Skript für den echten Bot auf dem Server. Das heutige (`server/uebungsbot.sh`) nimmt mit Absicht nur das Übungskonto an | Olivers Claude baut, Dilaras Claude prüft | offen, nach den drei PRs |
| Einmal messen, ob Trading 212 bei offenen Orders sagt, wer sie aufgegeben hat. Fehlt das, könnte der Bot eine Order von Dilara für seine halten | im Übungskonto, eine Minute in der App | offen |
| Meldungen aufs Handy (steckt in #43, aus). Bei echtem Geld sollte niemand erst auf dem Server nachsehen müssen | Dilara und Oliver, je eine App | offen |
| Freistellungsauftrag und Zinsen auf freies Geld einschalten (`../vorschlaege.md`, Leitung) | Dilara, zwei Klicks | offen |
| Notfall einmal geübt: Schlüssel des Übungskontos in der App löschen (`../wissen/notfall.md`) | Dilara oder Oliver, am letzten Übungstag | offen |

## Der Umschalttag
Am besten an einem Abend nach 17:30 Uhr oder am Wochenende, dann handelt niemand.
1. **Mac aus.** Dilara beendet den Bot dort. Hält er noch eine Position, erst verkaufen oder warten.
2. **Schlüssel des Macs löschen**, in der App. Danach kann der Mac nicht mehr handeln, auch wenn ihn jemand aus Versehen startet. Das ist sicherer als jede Einstellung im Programm.
3. **Neuen Schlüssel anlegen**, Name „Server“, nur für die Adresse des Servers („Restrict access to trusted IPs“). Dilara gibt ihn direkt an Oliver, wie beim Übungskonto.
4. **Einrichten.** Oliver gibt den Server frei. Der echte Bot bekommt einen eigenen Ordner, einen eigenen Dienst und ein eigenes, leeres Journal. Der Übungs-Bot läuft daneben weiter, mit seinem eigenen Konto.
5. **Kontrolle vor dem Start** (macht das Skript, sonst startet nichts): echtes Konto, ETF-Modus, Einsatz nicht höher als vereinbart, Not-Aus bei 10 % an, der Schlüssel des Übungskontos ist es nicht.
6. **Start**, nur auf Dilaras Ansage. Die erste Order kommt am nächsten Handelstag gegen 9:20 Uhr, und nur wenn die Taktik dann investiert sein will.

## Danach
- **Erste Woche mit 10 % Einsatz,** erst dann 50 %. Kosten und Tempo im echten Konto kennt noch niemand.
- Jeden Abend dieselbe Kontrolle wie im Übungslauf. Dafür braucht das Zeugnis einen zweiten Schlüssel, der nur lesen darf. Beim Anlegen lässt sich das auswählen.
- Der Übungs-Bot bleibt an. Neue Fassungen laufen zuerst bei ihm, frühestens eine Woche später im echten Konto.

## Was man wissen muss
- Mit halbem Einsatz brachte die Taktik seit 2013 rund 0,6 % im Monat, der größte Rücksetzer war 8 %. Im Nachbau bis 1972 zurück gab es auch 15 %. Dann hätte der Not-Aus bei 10 % alle neuen Käufe gesperrt (verkaufen darf der Bot weiter), und jemand hätte entscheiden müssen, wie es weitergeht.
- Von 2000 bis 2012 brachte sie fast nichts. Ein paar schlechte Jahre am Stück sind möglich.
- Der Bot hat in dieser Taktik keinen Stop im Markt. Fällt der Nasdaq über Nacht um 10 %, verliert ein Konto mit 50 % Einsatz 5 %.

## Was ist normal?
Damit niemand die Taktik nach ein paar schlechten Wochen für kaputt hält, und nach ein paar guten nicht für sicher. Gerechnet mit 50 % Einsatz von jedem Handelstag aus: Nasdaq in Euro, 1972 bis 2020 nachgebaut, ohne Zinsen auf freies Geld und ohne Not-Aus (`python -m sim.suche.normal`, 2027-01-01).

| Nach | im Minus | in der Mitte | jedes 20. Mal schlechter als | schlimmster Fall |
|---|---|---|---|---|
| 1 Woche | 38 % | 0,0 % | −1,6 % | −5,6 % |
| 1 Monat | 41 % | 0,0 % | −2,8 % | −9,0 % |
| 3 Monate | 41 % | +0,6 % | −4,8 % | −11,1 % |
| 6 Monate | 37 % | +1,6 % | −5,2 % | −11,4 % |
| 1 Jahr | 29 % | +4,0 % | −4,4 % | −12,9 % |
| 3 Jahre | 13 % | +17,3 % | −4,1 % | −13,8 % |

- **Ein Minus nach drei Monaten sagt fast nichts.** Auch in den guten Jahren 2013 bis 2020 (echter ETF) kam das in 29 % der Fälle vor.
- **Unter dem Höchststand ist das Konto fast immer:** an 62 % der Tage um mehr als 3 %. Einmal dauerte es zehn Jahre bis zum nächsten Hoch (März 2000 bis März 2010).
- **Gar nichts zu halten ist auch normal:** an 20 % der Tage will die Taktik 0 %. Meist nur für ein paar Tage, aber fast einmal im Jahr für mindestens vier Wochen am Stück, am längsten ein halbes Jahr.
- **Nicht normal ist etwas anderes:** dass der Bot etwas anderes hält, als die Taktik will, oder dass die Tagesmeldung fehlt. Das zeigt jeden Abend das Zeugnis, nicht der Kontostand.

## Fragen an Dilara (erst, wenn der Übungslauf fertig ist)
1. Echtes Geld für diese Taktik, ja oder nein? Den Betrag bitte nicht ins Repo schreiben, es ist öffentlich.
2. Einsatz: erste Woche 10 %, danach 50 %?
3. Der Swing-Bot auf dem Mac bleibt danach aus? Empfehlung: ja. Zwei Bots auf einem Konto gehen nicht, und die Swing-Taktik verdient nichts (`../wissen/replay.md`).
