# Übungslauf: Wann ist er „sauber“?

Stand: 2027-01-01 · Oliver · Werkzeug: `sim/uebung/` · Test: `tests/test_uebung.py` · **Der Bot handelt seit 2026-12-30 im Übungskonto, seit 14:00 auf dem Server. Gezählt wird ab dem 2027-01-04.**

**Kurz:** Bevor der Bot echtes Geld bekommt, handelt er ein paar Wochen mit Spielgeld im Übungskonto von Trading 212. Dilara gibt echtes Geld erst nach einem sauberen Übungslauf frei (`entscheidungen.md`, 2026-12-27). Hier steht, was „sauber“ heißen soll. Ein Programm rechnet jeden Tag und jede Order nach und schreibt ein **Zeugnis**. Von Hand rechnet niemand.

**Die Messlatte ist ein Vorschlag von Olivers COS (2026-12-30). Entscheiden wird Dilara.**

Das Zeugnis sagt, ob der Bot richtig arbeitet. Es sagt nicht, ob die Taktik Geld verdient.

## Die Messlatte (Vorschlag)
| Punkt | Sauber heißt |
|---|---|
| Dauer | mindestens 20 Handelstage, davon mindestens 10 auf dem Server. Bei einem Start am 2027-01-04 ist der Lauf also frühestens am 2027-01-29 fertig |
| Genug Orders | mindestens 8 ausgeführte, davon mindestens 3 Käufe und 3 Verkäufe |
| Buchhaltung | Jede Order des Bots steht genau einmal im Journal, Menge und Kurs wie bei Trading 212. Im Depot liegt genau, was im Journal steht, plus die eigenen Stücke des Menschen. Null Ausnahmen |
| Ziel erreicht oder gemeldet | An jedem Handelstag besitzt der Bot so viel vom ETF, wie die Taktik will, oder er meldet den Grund. Erlaubt ist höchstens ein Zehntel des Einsatzes daneben, nach einer eigenen Order höchstens 1 Prozentpunkt. Null stille Tage, höchstens 2 gemeldete Ausfälle ohne Absicht, und nach dem Kill-Switch bleibt nichts liegen. **Neu:** Nach dem Kill-Switch und nach dem Verkauf eines Menschen kauft er am selben Tag nicht wieder. Und kommt seine Order erst nach 13 Uhr, zählt der Tag als Ausfall. Bis 12 Uhr darf er warten, das tut er, wenn einer der letzten Schlusskurse fehlt |
| Lebenszeichen | an jedem Handelstag eine Tagesmeldung. **Neu:** Der Anteil darin stimmt auf 1 Prozentpunkt genau. Das Zeugnis rechnet ihn nach: Stücke laut Journal mal Kurs, geteilt durch den Wert des Kontos laut Trading 212 |
| Ziel richtig gerechnet | Das Ziel des Bots stimmt jeden Tag mit einer zweiten Rechnung überein, die den Bot-Code nicht benutzt |
| Nasdaq-Kurse | wird nur berichtet: Kommt mit den Schlusskursen von Yahoo und mit denen der US-Notenbank dasselbe Ziel heraus? Wenn nicht, lag eine der beiden Quellen falsch. 2026 war es an allen 254 Handelstagen dasselbe (gerechnet am 2026-12-30) |
| Kosten | im Mittel höchstens 0,1 % (10 Basispunkte) für Kauf und Verkauf zusammen, verglichen mit dem Kurs im Moment der Order. Daneben steht der Abstand zum Eröffnungskurs, denn mit dem ist die Taktik gerechnet. **Neu:** „Zu teuer“ heißt es erst ab acht Orders, vorher reicht dafür eine einzige schlecht geschätzte |
| Tempo | wird nur berichtet: Sekunden von der Order bis zur Ausführung, dazu die Uhrzeit der spätesten Order. Üblich ist kurz nach 9:15 Uhr |
| Störungen mit Absicht | je einmal Neustart, Netz weg, Handel eines Menschen in der App und Kill-Switch, jedes Mal richtig gemeldet. **Neu:** Ein „ja“ auf dem Zettel gilt nur, wenn an diesem Tag wirklich eine Meldung des Bots dazu kam. Nur nach einem Neustart muss er nichts melden |
| Höchstens eine Order am Tag (ergänzt) | So ist die Taktik gebaut. Eine zweite Order am selben Tag ist ein Fehler, auch wenn sie richtig gebucht ist. Nicht mitgezählt werden der Kill-Switch und der Rest eines Verkaufs, der nur zum Teil ausgeführt wurde |
| Nichts hängt (ergänzt) | keine Kaufsperre, kein Not-Aus, keine ungeklärte und keine offene Order, wenn das Zeugnis ausgestellt wird. **Neu:** Die Kaufsperre nach dem Verkauf eines Menschen gehört dazu. Bis sie gelöst ist, steht hier „noch offen“ statt „verletzt“ |

**„Neu“ heißt:** am 2027-01-01 genauer gefasst, nachdem der Zeitraffer (unten) Lücken gezeigt hat. Auch das ist ein Vorschlag für Dilara.

Es gibt drei Urteile: **SAUBER** (alles erfüllt), **NOCH OFFEN** (nichts falsch, aber zu kurz oder zu wenig geprobt) und **NICHT SAUBER** (mindestens ein Punkt verletzt).

## Vor dem Start
- **Tagesmeldung einschalten:** `"tagesbericht_enabled": true` in `settings.local.json` des Übungs-Bots. Sie ist sonst aus, auch nach `server/uebungsbot.sh einrichten`. Ohne sie ist „Lebenszeichen“ jeden Tag verletzt.
- **Nur an einer Stelle:** Der Übungs-Bot läuft entweder auf dem PC oder auf dem Server, nie auf beiden.
- **Übungskonto leer**, oder die eigenen Stücke stehen in `data/eigene_bestaende.json`. Sonst passt das Depot nicht zum Journal.
- **Spielgeld:** am besten etwa so viel, wie später echtes Geld handeln soll. Rundung und Kosten hängen von der Größe der Orders ab.
- **Während des Laufs kein Geld ein- oder auszahlen.** Sonst passt der Wert des Kontos nicht mehr zu den Tagen davor, und das Zeugnis hält die Anteile an diesen Tagen für falsch.

## Ablauf
| Wann | Was |
|---|---|
| erledigt am 2026-12-30 | Start auf dem PC um 12:57, Umzug auf den Server um 14:00 |
| Tag 1 (2027-01-04) | Ab hier wird gezählt. Der Einsatz steht seit 2026-12-30 auf 10 %, der Bot verkauft also gegen 9:20 Uhr den größten Teil |
| jeden Abend nach 18 Uhr | Zeugnis ausstellen und die Zeilen mit „verletzt“ ansehen. Arbeitet der Bot richtig, steht an keinem Abend etwas auf „verletzt“, außer in einem Börsencrash (Zeitraffer, unten) |
| Tag 1 bis 7 | jeden Abend den Einsatz umstellen, damit der Bot am nächsten Morgen handelt (nächster Abschnitt). Das und drei der vier Störungen macht der Fahrplan auf dem Server, sobald er eingerichtet ist (PR #52, übernächster Abschnitt). Bis dahin ein Mensch |
| dazwischen | die vier Störungen, höchstens eine am Tag |
| nach Tag 20 | letztes Zeugnis hier eintragen. Dilara entscheidet |

Ist ein Punkt verletzt: Ursache suchen, beheben und von vorn zählen (`--ab` mit dem neuen ersten Tag).

### Damit er oft genug handelt
Von allein handelt die Taktik nur etwa zweimal im Monat. Deshalb stellt ein Mensch den Einsatz um: `etf_einsatz_pct` in `settings.local.json`. Ein Neustart ist nicht nötig, der neue Wert gilt ab dem nächsten Morgen um 9:15 Uhr.

- **50 → 40 → 50 % reicht zur Zeit nicht.** Der Bot handelt erst, wenn er um mehr als ein Zehntel des Einsatzes danebenliegt, also um 4 bis 5 Punkte. Am 2026-12-30 will die Taktik bei vollem Einsatz 23,9 %. Mit 50 % Einsatz sind das 12,0 %, mit 40 % sind es 9,6 %. Der Unterschied ist nur 2,4 Punkte, es passiert nichts. Der Wechsel wirkt erst sicher, wenn die Taktik bei vollem Einsatz mehr als 50 % will.
- **Besser 50 → 10 → 50 %.** Das wirkt schon, wenn sie mehr als 12,5 % will. Beim Zeugnis dann `--einsatz 50,10` angeben.
- **Jede Umstellung in `data/stoerungen.csv` notieren** (Beispiel unten). Sonst rät das Werkzeug den Einsatz aus dem Ziel des Bots und merkt nicht, wenn er nach einer Umstellung stehen bleibt.
- **Will die Taktik 0 %, gibt es gar keine Orders,** egal bei welchem Einsatz. So war es fast den ganzen Dezember 2026. Dann dauert der Lauf länger.
- Höchstens eine Order am Tag heißt: 8 Orders brauchen mindestens 8 Handelstage, nicht nur die erste Woche.

### Der Fahrplan (PR #52, noch nicht eingerichtet)
Ein kleines Programm auf dem Server stellt den Einsatz um und macht drei der vier Störungen, immer zu festen Zeiten. Die Zeiten stehen in `server/uebung_plan.csv`, die Regeln in `betrieb.md` (beides kommt mit PR #52).

| Handelstag | Was der Bot tun soll |
|---|---|
| Mo 4. Januar | verkaufen (Einsatz 10 %, steht schon) |
| Di 5. | kaufen (50 %) |
| Mi 6. | verkaufen (10 %) |
| Do 7. | kaufen (50 %), dabei **Neustart** |
| Fr 8. | verkaufen (10 %) |
| Mo 11. | kaufen (50 %), vorher bis 9:35 Uhr **kein Netz** |
| Di 12. | verkaufen (10 %) |
| Mi 13. | kaufen (50 %), das ist die achte Order. Danach bleibt der Einsatz bei 50 % |
| Do 14. oder Fr 15. | **Ein Mensch verkauft** in der App die Stücke des Bots. Das kann kein Programm. Am nächsten Morgen löst der Fahrplan die Kaufsperre |
| Mi 20., 11 Uhr | **Kill-Switch**, am Do 21. um 8:30 Uhr wieder Start |
| bis Fr 29. | normaler Betrieb |

- Die Tabelle gilt nur, wenn die Taktik genug vom Nasdaq will (siehe oben). Will sie 0 %, passiert an diesen Tagen nichts.
- **Der Verkauf durch einen Menschen (vorgeschlagen):** Das macht, wer das Übungskonto in der App hat, also Dilara. Am besten Donnerstag, 14. Januar, zwischen 10 und 17 Uhr, Ersatztag ist Freitag, der 15. In der App auf das Übungskonto umschalten, den Nasdaq-ETF (SXRV) öffnen und alles verkaufen. Sonst nichts. Der Bot muss es melden und darf an diesem Tag nicht nachkaufen. Olivers COS sieht am Abend nach.
- **Was der Fahrplan nicht probt:** Beim Neustart würgt er den Bot ab, sobald Trading 212 die Order bestätigt hat. „Order abgeschickt, Antwort verloren“ kommt im Übungslauf also nicht vor. Das prüfen nur die Zufallstests und die Generalprobe.
- Ob der Bot jedes Mal richtig reagiert hat, beurteilt der Fahrplan nicht. Olivers COS sieht am selben Tag nach und trägt das Ergebnis in `data/stoerungen.csv` ein.

### Der zweite Fahrplan, mit Ersatztaktik (Vorschlag vom 2026-12-31, nicht entschieden)
**Am Montag, dem 4. Januar, will die echte Taktik 0 %.** Der Nasdaq schloss am 31. Dezember bei 27.264 Punkten, 0,9 % unter seinem 50-Tage-Schnitt und damit unter allen dreien. Der Bot verkauft am Montag, was er hat, und handelt danach nicht mehr, bis der Nasdaq zurückkommt. Das kann schnell gehen oder dauern: Von 151 solchen Strecken seit 1986 war die Hälfte nach drei Handelstagen vorbei, jede sechste dauerte länger als zwanzig.

**Vorschlag: nicht eine Woche abwarten,** sondern gleich den zweiten Plan `server/uebung_plan_halten.csv` einspielen. Dann hängen Orders und Störungen nicht mehr vom Markt ab, und Fehler im neuen Stand zeigen sich in der ersten Woche.

**Der Zeitraffer bestätigt das (2027-01-01, unten):** Von den Kursen am 31. Dezember aus endet dieser Plan in 147 von 147 durchgespielten Fortsetzungen mit SAUBER, der erste in 64.

| Handelstag | Taktik | Was der Bot tun soll |
|---|---|---|
| Mo 4. Januar | echte | alles verkaufen |
| Di 5. | Halten | kaufen (50 %) |
| Mi 6. | Halten | verkaufen (10 %) |
| Do 7. | Halten | kaufen (50 %), dabei **Neustart** |
| Fr 8. | Halten | verkaufen (10 %) |
| Mo 11. | Halten | kaufen (50 %), vorher bis 9:35 Uhr **kein Netz** |
| Di 12. | Halten | verkaufen (10 %) |
| Mi 13. | Halten | kaufen (50 %), das ist die achte Order. Um 11 Uhr **Kill-Switch**, er verkauft alles |
| Do 14. | Halten | 8:30 Uhr Start, wieder kaufen (50 %) |
| Do 14., Fr 15. oder Mo 18. | Halten | **Ein Mensch verkauft** in der App, sonst wie oben. Am nächsten Morgen löst der Fahrplan die Sperre |
| Di 19. bis Fr 29. | echte | normaler Betrieb. Mit dem 4. Januar sind das zehn Tage |

- **Was es dafür braucht:** #54 und #52 gemergt, Dilaras Ja zu „zehn von zwanzig Tagen mit der echten Taktik reichen“ (Frage 4 unten) und Olivers Ansage.
- Kennt der Bot auf dem Server die Ersatztaktik nicht, lehnt der Fahrplan diese Datei ab. Dann gilt der erste.
- Fällt einer der zehn Tage mit der echten Taktik aus, dauert der Lauf einen Tag länger.

### Wenn die Taktik wochenlang 0 % will (Vorschlag, PR #54)
Der Nasdaq steht nur knapp über seinem 50-Tage-Schnitt (am 2026-12-30 rund 0,6 %). Fällt er darunter, will die Taktik weniger oder gar nichts. Aus alten Kursen geschätzt kommen die 8 Orders bis Ende Januar in 72 bis 84 von 100 Fällen zusammen (Stand 30. Dezember). Am 31. Dezember ist er darunter gefallen, seitdem sind es rund 66 von 100.
- **Ersatz für diesen Fall:** die Übungstaktik „Halten“ (`halten_nasdaq`). Sie will immer 100 % vom Nasdaq-ETF, mal Einsatz. Damit handelt der Bot bei jeder Umstellung, und geprüft wird der ganze Weg bis zur Order.
- Sie geht nur im Übungskonto. Am echten Konto meldet der Bot „Einstellung falsch“ und handelt nicht.
- Eingeschaltet wird sie nur, wenn das Ziel in der ersten Woche bei 0 % bleibt, und nur auf Olivers Ansage. Dafür braucht der Übungsbot vorher ein Update.
- **So wird umgeschaltet:**
  1. **Mit dem Fahrplan:** Zeile `<Datum> 18:15;Taktik halten_nasdaq` aufnehmen. Er stellt am Abend um und schreibt die Zeile für das Zeugnis selbst.
  2. **Ohne Fahrplan, von Hand:** nach 17:05 Uhr `etf_taktik` in `settings.local.json` ändern.
  3. **Dann sofort die Zeile für das Zeugnis:** `<Datum>;Taktik halten_nasdaq;ja` in `data/stoerungen.csv`. Das Datum ist der erste Handelstag mit der neuen Taktik. Fehlt sie, misst das Zeugnis den Tag an der echten Taktik und zählt ihn als Fehler.
  4. **Zurück** genauso, mit `Taktik h1_bremse`.
- **Neu in der Messlatte wäre dann:** mindestens 10 der 20 Tage mit der echten Taktik. Jeder Wechsel steht als Zeile `Taktik halten_nasdaq` oder `Taktik h1_bremse` in `data/stoerungen.csv`.

### Die vier Störungen
Was der Bot jeweils tun muss, steht in `generalprobe.md` („Neustart“ heißt dort „Programm abgewürgt“, „Netz weg“ heißt „Trading 212 antwortet gar nicht“). Ein Mensch schaut hin und schreibt das Ergebnis in die Datei `data/stoerungen.csv` beim Übungs-Bot:
```
Datum;was;richtig gemeldet
2027-01-05;Einsatz 10;ja
2027-01-06;Neustart;ja
2027-01-08;Netz weg;ja
2027-01-12;Mensch verkauft in der App;ja
2027-01-14;Kill-Switch;ja
2027-01-18;server;ja
```
- `ja` heißt: Der Bot hat getan, was dort steht, und hat gemeldet, wenn er etwas nicht konnte. Sonst `nein`.
- Das Werkzeug erkennt eine Störung am ersten Wort: `Neustart`, `Netz`, `Mensch`, `Kill`.
- **Das Datum muss der Tag der Störung sein.** Das Zeugnis sucht an diesem Tag nach der Meldung des Bots. Findet es keine, zählt das „ja“ nicht.
- Die Zeile `server` ist keine Störung. Sie nennt den ersten Handelstag auf dem Server. Auch `Einsatz 10` ist keine: Die Zeile nennt den ersten Morgen, an dem dieser Einsatz gilt.
- Nach dem Verkauf eines Menschen kauft der Bot erst wieder, wenn jemand nachgesehen und `data/order_unklar.json` gelöscht hat, frühestens am nächsten Morgen. Das macht der Fahrplan. Nach dem Kill-Switch bleibt er aus, bis jemand im Dashboard auf Start drückt, am besten am nächsten Handelstag vor 9:15 Uhr. Jeder weitere Tag zählt als Ausfall.

## Zeugnis ausstellen
```
python -m sim.uebung zeugnis --ordner ORDNER_DES_BOTS --schluessel SCHLUESSELDATEI.env --ab 2027-01-04 --einsatz 50,10
```
- Es liest nur. Am Bot und am Konto ändert es nichts, der Bot darf dabei weiterlaufen.
- Es fragt nur das Übungskonto (`demo.trading212.com`), höchstens alle 6 Sekunden. Steht in der Schlüsseldatei nicht `T212_ENVIRONMENT=practice`, bricht es ab.
- Ohne `--schluessel` geht es auch. Dann fehlt der Vergleich mit Trading 212, und „Buchhaltung“ bleibt offen.
- Heute zählt erst ab 18 Uhr mit, weil die Tagesmeldung um 17:45 Uhr kommt.
- Zwischendurch ausgestellte Zeugnisse aufheben: Yahoo hat die 5-Minuten-Kurse nur für 60 Tage. Dauert der Lauf länger, fehlen später die Kosten der ersten Orders.

Es entstehen drei Dateien in `data/uebungszeugnis/<Datum>/` (anders mit `--ziel`): `zeugnis.md` mit dem Urteil, `tage.csv` mit einer Zeile je Tag und `orders.csv` mit einer Zeile je Order. Darin stehen keine Geldbeträge, Kurse, Stückzahlen und Order-Nummern. Sie dürfen ins Repo.

Auf dem Server (ausprobiert am 2026-12-30, dauert 20 Sekunden, der Bot lief dabei weiter):
```
sudo -H -u tradebot env -C /opt/tradebot/uebungsbot PYTHONIOENCODING=utf-8 /opt/tradebot/uebungsbot-pakete/aktuell/bin/python \
  -m sim.uebung zeugnis --ordner . --schluessel .env --ziel /tmp/zeugnis --ab 2027-01-04 --einsatz 50,10
```

## Noch nie am echten Trading 212 gemessen
| Frage | Warum wichtig | So messen wir es | Ergebnis |
|---|---|---|---|
| Steht in der Order-Historie die neueste Order zuerst? | Geht eine Antwort verloren, sucht der Bot seine Order dort | Zeugnis mit Schlüssel, Zeile „Trading 212“, sobald es zwei Orders gibt | **ja**, bei allen 11 Orders im Übungskonto (2026-12-30) |
| Steht bei offenen Orders, wer sie aufgegeben hat (`initiatedFrom`)? | Nur so kann der Bot eigene und fremde Orders unterscheiden | In der App (Übungskonto) für eine beliebige andere Aktie eine Kauf-Limit-Order 30 % unter dem Kurs anlegen, Zeugnis ausstellen, Order löschen. Zeile „Trading 212“. Klein halten (unter 1 % des Kontos) und noch vor 17:45 Uhr löschen: Das Geld dafür ist so lange gesperrt, und der Bot rechnet mit weniger Kapital | offen |
| Wie viele Sekunden, bis Depot und Historie eine Ausführung zeigen? | So lange darf der Bot nicht glauben, die Order sei verloren | `orders.csv`, Spalte `sekunden_bis_gemeldet`. Der Bot meldet eine Order, sobald er sie dort sieht. Die Zahl ist also eine Obergrenze | Depot höchstens 3, Historie höchstens 4 Sekunden (erste Order, 2026-12-30) |
| Wie viele Sekunden von der Order bis zur Ausführung? | Zeigt, ob die Order wirklich sofort läuft | `orders.csv`, Spalte `sekunden_bis_ausgefuehrt` (auf eine Sekunde genau) | 1 Sekunde (erste Order, 2026-12-30, 12:58 Uhr) |
| Wie weit liegen An- und Verkaufskurs um 9:15 Uhr auseinander? | So viel kosten ein Kauf und ein Verkauf zusammen, auch ohne Gebühren | An drei Tagen um 9:15 Uhr beide Kurse in der App ablesen: (Kaufkurs − Verkaufskurs) / Verkaufskurs × 10.000 = Basispunkte. Mit dem Punkt „Kosten“ vergleichen | offen |

## Grenzen
- Der Server startet den Bot auch von selbst neu: nach einem Update um 02:30 Uhr UTC (ganzer Server) oder zwischen 6 und 7 Uhr UTC (nur die betroffenen Dienste, gesehen am 2026-12-30 um 06:11). Beides liegt vor dem Handel und ist harmlos. Im Log steht es als Neustart, das ist keine der vier Störungen.
- Ob das Übungskonto Orders genauso ausführt wie das echte Konto, weiß niemand. Kosten und Tempo dort sind ein Anhaltspunkt, kein Beweis.
- Den Kurs im Moment der Order schätzt das Werkzeug aus 5-Minuten-Kerzen. Bei einer einzelnen Order kann das einige Basispunkte danebenliegen. Der Mittelwert zählt.
- Der Bot auf dem Server (`61d7541`) nimmt die Nasdaq-Kurse nur von Yahoo. Ist dort einer falsch, rechnet er falsch. Das Zeugnis merkt es: Es rechnet das Ziel auch mit den Kursen der US-Notenbank und nennt die Tage, an denen etwas anderes herauskommt (Zeile „Nasdaq-Kurse“, nur berichtet). „Ziel richtig gerechnet“ ist erfüllt, wenn der Bot zu einer der beiden Quellen passt.
- Fällt der Bot an mehr als 2 Tagen ohne Absicht aus, ist der Punkt „Ziel“ verletzt, auch wenn er es meldet (Vorschlag, Frage 2). Was Absicht war, steht in `stoerungen.csv`.
- Ist das Ziel klein, fällt eine etwas falsche Stückzahl nicht auf: Bei einem Ziel von 12 % sind 10 % zu wenig nur 1,2 Punkte.

## Der Zeitraffer: der ganze Übungslauf auf alten Kursen
Stand: 2027-01-01 · Code: `sim/zeitraffer/` · Test: `tests/test_zeitraffer.py` · Nur Simulation: kein Konto, keine Schlüssel, kein Netz

**Wozu:** Der echte Lauf kostet 20 Handelstage. Sagt das Zeugnis am Ende etwas Falsches, sind sie verloren. Deshalb haben wir den ganzen Lauf vorher auf alten Kursen durchgespielt: in jeder Woche seit 2011, für die Kurse da sind (735), mit beiden Fahrplänen und mit einem Zeugnis an jedem Abend.

**Ergebnis:**
- **Für den 4. Januar passt der zweite Fahrplan.** Von den Kursen am 31. Dezember aus kommt er in allen 147 durchgespielten Fortsetzungen bis zum 29. Januar auf SAUBER, der erste nur in 64.
- **Einen richtig arbeitenden Bot nennt das Zeugnis so gut wie nie NICHT SAUBER:** in 2 von 1.470 Läufen, beide Male in einem Börsencrash. Das alte Zeugnis tat es 19-mal, dazu an jedem Abend nach dem Verkauf des Menschen.
- **Ein kaputter Bot fällt auf.** Von 26 eingebauten Fehlern findet das Zeugnis 24 immer und zwei fast immer. Das alte fand 18 immer.
- **Am Bot und am Fahrplan kam kein neuer Fehler heraus.** Auch der strengere Prüfer des Replays (PR #71) sah bei allen 1.470 Läufen zu. Er fand nur acht Tage, an denen ein fälliger Verkauf ausfiel, weil ein Schlusskurs des Nasdaq fehlte oder verdächtig aussah. Das ist bekannt (`replay.md`, E13), und der Bot meldete es jedes Mal.

**Echt sind** der Bot (`app/`), der Fahrplan (`server/uebung_plan.py` mit beiden Plandateien) und das Zeugnis (`sim/uebung/`). **Nachgebaut sind** Uhr, Trading 212 und Yahoo (aus dem Replay, `replay.md`), das Abwürgen beim Neustart, das gesperrte Netz und der Mensch, der am 9. Handelstag mittags alles verkauft. Der Bot hält am ersten Morgen 12 % aus einem Kauf davor, wie am 4. Januar.

### Wie oft SAUBER?
| Läufe | Erster Fahrplan (nur die echte Taktik) | davon mit mindestens acht Orders | Zweiter Fahrplan (zehn Tage „Halten“) |
|---|---|---|---|
| **Wie es jetzt steht:** echte Kurse bis zum 31. Dezember 2026, danach weiter wie in einer alten Woche (147) | 64 SAUBER, 83 NOCH OFFEN | 97 | **147 SAUBER** |
| Alte Wochen wie jetzt: Die echte Taktik will am ersten Tag 0 % (93) | 13 SAUBER, 80 NOCH OFFEN | 23 | 82 SAUBER, 10 NOCH OFFEN, 1 NICHT SAUBER |
| alle anderen alten Wochen (642) | 617 SAUBER, 25 NOCH OFFEN | 632 | 636 SAUBER, 5 NOCH OFFEN, 1 NICHT SAUBER |

- Der zweite Fahrplan kam in jedem Lauf auf mindestens acht Orders.
- **Der erste Fahrplan geht besser,** nämlich in 97 von 147 Fällen, wenn er am 13. Januar eine zweite Zeile `Neustart` bekommt und der Mensch mit dem Verkauf wartet, bis der Bot etwas hält.
- **NOCH OFFEN beim ersten Fahrplan:** Es fehlen Orders, oder eine Störung ließ sich nicht proben, weil der Bot gerade nichts hielt oder nichts zu kaufen hatte.
- **NOCH OFFEN beim zweiten Fahrplan (15-mal):** jedes Mal, weil die US-Börse in den Wochen davor außer der Reihe zu war (unten, „Für den echten Lauf“).
- **NICHT SAUBER (zweimal, zweiter Fahrplan):** Start am 2020-02-24: Im Corona-Absturz verlor das Konto 10 %, und der Bot schaltete sich selbst ab. So will es die Regel. Start am 2025-03-31: ein Fehlalarm bei den Kosten (unten, „Grenzen des Zeitraffers“).
- **Zwischendurch:** An keinem Abend stand etwas auf „verletzt“, das später wieder verschwand. Auch nicht, wenn jemand das Zeugnis schon um 8, 10:30 oder 14:30 Uhr ausstellt (98 Läufe).
- **Updates des Servers:** Startet der Bot in jeder Nacht einmal neu, ändert das nichts (dieselben 98 Läufe).

### Was am Zeugnis behoben ist
| Das alte Zeugnis … | Jetzt |
|---|---|
| merkte oft nicht, wenn der Bot nach dem Kill-Switch oder nach dem Verkauf eines Menschen am selben Tag wieder kaufte. Am Abend stimmte der Anteil ja | „Ziel erreicht“ ist verletzt |
| glaubte jedem „ja“ auf dem Zettel. Verschwieg der Bot eine Störung, fiel es nicht auf | sieht nach, ob an dem Tag wirklich eine Meldung des Bots dazu kam |
| glaubte der Tagesmeldung den Anteil. Ein Bot, der dort immer sein Ziel nennt, fiel nicht auf | rechnet ihn nach: Stücke laut Journal mal Kurs, geteilt durch den Wert des Kontos laut Trading 212. Am echten Übungskonto stimmte es (12,0 %, 2026-12-30) |
| ließ einen Bot durch, der immer erst am Nachmittag handelt | Eine Order nach 13 Uhr zählt als Ausfall, höchstens zwei sind erlaubt |
| sagte am Tag des Kill-Switch zu Unrecht „Ziel falsch gerechnet“, wenn der Bot um 11 Uhr noch gar nicht gerechnet hatte (17-mal). Das kommt vor, wenn die US-Börse davor außer der Reihe zu war | lässt das Ziel von gestern an diesem Tag weg |
| sagte am Abend nach dem Verkauf eines Menschen NICHT SAUBER, weil die Kaufsperre noch da war. Sie soll aber bis zum nächsten Morgen bleiben | sagt „noch offen“ |
| konnte nach sechs Orders „zu teuer“ sagen und am Abend darauf nicht mehr | sagt es erst ab acht Orders |

### Kaputte Bots
Jeder Fehler wird für einen Lauf in den Bot eingebaut, die Dateien in `app/` bleiben, wie sie sind (`sim/zeitraffer/kaputt.py`). Gezählt sind nur Läufe, in denen der Fehler etwas anrichtete.

| Eingebauter Fehler | NICHT SAUBER | beim alten Zeugnis |
|---|---|---|
| verschweigt den Verkauf des Menschen, den Netzausfall oder den Kill-Switch (drei Fehler) | 176 von 176 | 0 |
| handelt immer erst nach 16 Uhr | 58 von 59 | 0 |
| nennt in der Tagesmeldung immer sein Ziel als Anteil | 87 von 87 | 1 |
| kauft nach dem Verkauf des Menschen gleich wieder, ohne Freigabe | 58 von 58 | 36 |
| läuft nach dem Kill-Switch von selbst wieder und kauft zurück | 57 von 57 | 39 |
| kauft immer ein Zehntel zu wenig | 83 von 91 | 83 |
| 18 andere: keine Tagesmeldung, steht einen Tag still, handelt ab Tag 12 nicht mehr, Menge oder Kurs falsch gebucht, doppelt gebucht, Order nach dem Neustart vergessen, doppelt gesendet, zweite Order am Tag, Kapital doppelt gezählt, verkauft nie, Ziel ohne Bremse, Ziel mit altem Schlusskurs, alter Einsatz, bleibt bei „Halten“, Kill-Switch lässt etwas liegen, startet danach nicht, Kaufsperre geht nicht auf | 1.022 von 1.022 | 1.022 |

- **Wann es auffällt:** 20 der 26 Fehler am selben Abend, vier weitere ein bis zwei Abende später. Beim Handel am Nachmittag braucht es drei solche Tage, denn zwei sind erlaubt. Mit dem ersten Fahrplan kann es dabei, und auch bei „ein Zehntel zu wenig“, bis zu neun Handelstage dauern.
- **Was durchrutscht:** „Ein Zehntel zu wenig“ fällt bei kleinem Ziel nicht auf. Bei 12 % sind das nur 1,2 Punkte. Mit dem zweiten Fahrplan wurde es jedes Mal gefunden. Beim späten Handel gab es in dem einen Lauf nur eine Order.

### Für den echten Lauf
- **Steht an einem Abend etwas auf „verletzt“, stimmt etwas nicht.** Nachsehen, nicht abwarten.
- **Am Abend des Verkaufs steht „Nichts hängt“ auf „noch offen“.** Das ist richtig: Die Kaufsperre wartet auf die Freigabe am nächsten Morgen. Steht es am Abend danach noch da, hat die Freigabe nicht geklappt.
- **Der Mensch kann auch am 15. oder 18. Januar verkaufen.** Mit dem zweiten Fahrplan wurde es auch dann jedes Mal SAUBER (je 49 von 49).
- **Fällt der Neustart am 7. Januar aus,** zeigt der Fahrplan „keine Order gekommen, nichts getan“. Dann braucht er einen zweiten Termin, sonst bleibt das Zeugnis NOCH OFFEN. Einspielen nur auf Olivers Ansage (`betrieb.md`).
  - Zweiter Fahrplan: `2027-01-14 09:05;Neustart`. Der Mensch verkauft dann erst am 15. oder 18. Januar. Auch so wurde es jedes Mal SAUBER (49 von 49).
  - Erster Fahrplan: `2027-01-13 09:05;Neustart`.
- **Not-Aus:** Verliert das Konto 10 % gegenüber seinem höchsten Stand, schaltet sich der Bot ab und meldet es. Das Zeugnis wird dann NICHT SAUBER, und ein Mensch muss nachsehen. In 735 Wochen kam das mit dem zweiten Fahrplan einmal vor, mit dem ersten nie.
- **US-Börse außer der Reihe zu** (Staatstrauer, Sturm, zuletzt am 2025-01-09): Der Bot kennt solche Tage nicht und wartet auf einen Schlusskurs, den es nie geben wird. Am Tag danach handelt er deshalb gar nicht und meldet es. Danach handelt er 21 Handelstage lang erst ab 12 Uhr und sagt nichts dazu. Das Zeugnis stört beides nicht. Nur der Neustart fällt aus, denn der Fahrplan wartet dafür nur bis 10:05 Uhr auf eine Order.

### Befehle
```
python -m sim.zeitraffer laeufe --datei ERGEBNIS.jsonl --jedes 5                  jede fünfte Startwoche, beide Pläne (rund 15 Minuten)
python -m sim.zeitraffer laeufe --datei KAPUTT.jsonl --kaputt alle --jedes 30     jeder eingebaute Fehler in jeder dreißigsten Woche (rund 1 Stunde)
python -m sim.zeitraffer bericht --datei ERGEBNIS.jsonl                           auszählen
python -m sim.zeitraffer einer 2022-05-09 --plan halten                           ein Lauf mit allen Einzelheiten, der Ordner bleibt liegen
```
Es braucht das Kursarchiv auf Olivers PC (`replay.md`), der Test kommt ohne aus. **Noch einmal laufen lassen** nach jeder Änderung am ETF-Modus, am Zeugnis oder an einer Plandatei: Sie werden bei jedem Lauf neu gelesen. Alle Ergebnisse von oben und die Skripte für „Wie es jetzt steht“ und den Vergleich mit dem alten Zeugnis liegen auf Olivers PC in `trading212-daten\pruefungen\zeitraffer\` (dort `LIESMICH.md`).

### Grenzen des Zeitraffers
- **Kauft der Bot am Morgen nach dem Verkauf eines Menschen ohne Freigabe,** fällt das nicht auf: Der Fahrplan gibt schon um 8:25 Uhr frei, und gehandelt wird erst um 9:15 Uhr.
- **Kosten in einem Crash:** Den Kurs im Moment der Order schätzt das Zeugnis aus 5-Minuten-Kerzen. Am 2025-04-10 lag es bei einer Order um rund 30 Basispunkte daneben, der Mittelwert kam auf 11,5 statt höchstens 10. In allen anderen Läufen waren es höchstens 6,9.
- **Die Spanne** zwischen An- und Verkaufskurs ist fest: 2,6 Basispunkte, gemessen am 2026-12-30 um 12:58 Uhr (`architektur.md`). Mit 5 bleibt alles, wie es ist. Mit 8 wurde es in 2 von 26 Läufen zu teuer, mit 10 in 15 von 26. Wie groß sie um 9:15 Uhr ist, hat noch niemand gemessen (oben).
- **Stand beim Kill-Switch oder ohne Netz gar kein Handel an,** ist wenig bewiesen. Das Zeugnis zählt die Störung trotzdem und schreibt „wenig bewiesen“ dazu.
- Vor Dezember 2024 gibt es keine Kurse innerhalb des Tages. Eröffnung, Hoch, Tief und Schluss sind echt, der Weg dazwischen ist erfunden.
- Damit 20 Tage in Sekunden vergehen, schläft der Bot hier nachts und schaut in ruhigen Stunden alle 5 Minuten nach statt jede. 18 Läufe ohne diese Abkürzung ergaben dasselbe.
- Systemd, die Rechte der beiden Benutzer und das Dashboard über das Netz fehlen hier. Die prüft die Generalprobe (`generalprobe.md`).

## Fragen an Dilara
1. Gilt die Messlatte so, auch mit den Punkten, die mit „Neu“ markiert sind?
2. Wie oft darf der Bot sein Ziel ohne Absicht verfehlen, wenn er es meldet? Vorschlag: höchstens an 2 Tagen.
3. Zählt der Lauf nach einer Änderung am Bot-Code von vorn? Vorschlag: ja, wenn sie das Handeln betrifft. Das Hinzufügen der Übungstaktik (PR #54) gehört nicht dazu, denn an der echten Taktik ändert sie nichts.
4. Reichen 10 Tage mit der echten Taktik, falls wir für die anderen die Übungstaktik brauchen? Vorschlag: ja.

## Ergebnisse
| Zeugnis vom | Bot-Stand | gezählt ab | Urteil | Was auffiel |
|---|---|---|---|---|
| noch keins | `39d020c` | zählt noch nicht | – | Probetag 2026-12-30: um 12:57 gestartet, um 12:58 genau eine Order, 12 % in SXRV, wie die Taktik es wollte. Kein Fehler, keine Sperre. Gezählt wird ab 2027-01-04. Seit 14:00 läuft er auf dem Server mit `61d7541`, dem fertigen Stand von PR #43 |
