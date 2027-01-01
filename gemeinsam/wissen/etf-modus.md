# ETF-Modus

Stand: 2026-12-30 · Oliver · Code: `app/etf_modus.py`, `app/strategy/etf_ziel.py`, `app/kalender.py` · Tests: `tests/test_etf_modus.py`, `tests/test_etf_befunde.py`, `tests/test_zweite_quelle.py`, `tests/test_zufall.py` · Regel und Zahlen der Taktik: `taktik-suche-1.md`

**Kurz:** Mit `strategy_mode = "etf"` handelt der Bot keine Aktien mehr, sondern stellt einmal am Tag den Anteil eines Nasdaq-100-ETF auf das Ziel der Taktik. Ohne diese Einstellung ändert sich am Bot nichts. Erlaubt ist der Modus bisher nur im Übungskonto (Dilara, 2026-12-27). Mit echtem Geld handelt er nur, wenn zusätzlich `etf_echtgeld` auf `true` steht. Das entscheidet nur Dilara.

## Ablauf an einem Handelstag
1. Ab 09:15 holt der Bot die Schlusskurse des Nasdaq-100 bis zum letzten US-Handelstag und rechnet das Ziel aus. Er fragt zwei Quellen: Yahoo und die US-Notenbank, die ihre Zahlen direkt von der Nasdaq bekommt.
   - Sagen beide dasselbe, gilt Yahoo. Das ist der Normalfall.
   - Fehlen die Kurse bei Yahoo oder sind sie dort unglaubwürdig, gelten die der Notenbank.
   - Liegen die beiden bei einem der letzten 21 Schlusskurse mehr als 0,2 % auseinander, gelten ebenfalls die der Notenbank, und es kommt eine Meldung, je falschem Schluss eine.
   - Ist die Notenbank nicht zu erreichen oder hat sie den letzten Tag noch nicht, gilt Yahoo allein. Passiert das an fünf Handelstagen in Folge, kommt eine Meldung.
   - Taugen beide nicht, versucht er es alle 10 Minuten neu, bis das Handelsfenster zu ist. Fehlt nur ein Tag mitten in den letzten vier Wochen, wartet er bis 12 Uhr darauf und rechnet dann ohne ihn.
2. Liegt der Anteil im Konto mehr als die Schwelle neben dem Ziel, kauft oder verkauft er die Differenz per Marktorder an Xetra. Die Schwelle ist 10 Punkte, bei halbem Einsatz 5. Ist das Ziel 0, verkauft er alles.
3. Höchstens ein Kauf je ETF und Tag. Geht ein Verkauf nur zum Teil durch, folgt der Rest am selben Tag. Nach drei Fehlversuchen ist Schluss bis morgen.
4. Letzte Order vor 17:00, am letzten Handelstag des Jahres vor 13:30. Ist der Plan dann nicht erledigt, kommt eine Meldung mit dem Grund.

Bot-Kapital = freies Bargeld + ETF-Stücke aus dem Journal des Bots. Es gibt keinen Stop beim Broker. Das gehört zur Taktik, die Grenze ist der Einsatz.

## Einstellungen (`settings.local.json`)
| Wert | Standard | Bedeutung |
|---|---|---|
| `strategy_mode` | `swing` | `etf` schaltet den Modus ein |
| `etf_taktik` | `h1_bremse` | H1 mit Schwankungs-Bremse. `h1_nasdaq` = H1 ohne Bremse. `halten_nasdaq` = immer der volle Einsatz, nur für den Übungslauf: Am echten Konto verweigert der Bot diese Taktik |
| `etf_einsatz_pct` | 50 | höchster Anteil am Bot-Kapital. 100 = voll, mehr geht nicht (kein Hebel) |
| `etf_ticker` | `SXRV.DE` → `SXRVd_EQ` | Yahoo-Symbol → Trading-212-Ticker. Der Bot prüft ISIN und Währung selbst |
| `etf_handel_von`, `etf_handel_bis` | 09:15, 17:00 | Handelsfenster, deutsche Zeit. Vor 9 Uhr geht nie eine Order raus |
| `etf_echtgeld` | `false` | `true` = der Modus darf mit echtem Geld handeln. Nur auf Dilaras Wort. Auf dem Server nie von Hand, sondern mit `sudo echtbot scharf` (`betrieb.md`) |

Not-Aus bei 10 % unter dem Hoch, Tagesgrenze und Pause gelten wie sonst: Dann verkauft der Bot noch, kauft aber nicht. Achtung: Auch eine Auszahlung zählt wie ein Verlust und kann den Not-Aus auslösen (`betrieb.md`).

Der Kill-Switch-Knopf verkauft auch die ETF-Stücke. Eine Kauf-Order, die gerade beim Broker wartet, storniert er. Geht nur ein Teil durch oder wird abgelehnt, versucht er es bis zu dreimal. War der letzte Kauf noch nirgends oder nur in der Historie zu sehen, wartet er bis zu 40 Sekunden, bis die Stücke im Depot stehen, und verkauft sie mit. Seine Antwort dauert dann entsprechend. So lange steht im Dashboard „Kill-Switch läuft“, bitte das Programm nicht beenden. Tauchen sie nicht auf, nennt er die Stückzahl, und sie bleiben im Journal. Zeigt das Depot weniger als das Journal, verkauft er nur, was sicher dem Bot gehört, und nichts zweimal. Das gilt auch, wenn das Depot gerade nicht abrufbar ist und er schon nach fehlenden Stücken gefragt hat. Ist `journal.db` unlesbar, verkauft er höchstens, was er sich in `data/etf_modus.json` gemerkt hat. Ist die Börse zu, liegt der Verkauf bis zum nächsten Morgen beim Broker. Dann nichts zusätzlich in der App verkaufen. Seine Antwort sagt, was offen ist, der nächste Start bucht es nach. Wer danach wieder auf Start drückt: Hat der Bot an dem Tag schon gehandelt, kauft er erst am nächsten Handelstag wieder.

## Meldungen und was zu tun ist
| Meldung | Heißt | Tun |
|---|---|---|
| „KAUF … unklar“, „VERKAUF … unklar“ | Die Antwort von Trading 212 fehlte. Der Bot handelt nicht, bis der Ausgang feststeht | Nichts, er sieht jede Minute nach. Findet er bis zum nächsten Handelstag nichts, entscheidet der Bestand im Depot |
| „… geklärt“ | Die Order kam nie an oder wurde abgelehnt | Nichts, er versucht es noch einmal |
| „… wartet noch“ | Die Order liegt beim Broker und ist nicht ausgeführt | Nichts, der Bot sendet keine zweite |
| „… noch ungeklärt“ | Trading 212 zeigt die Order oder die Historie gerade nicht. Oder das Programm endete genau beim Senden, und der Bot weiß nicht, ob die Order ankam | Nichts, er handelt so lange nicht. Kommt es am nächsten Handelstag wieder: in der App nachsehen |
| „… zu anderem Kurs gekauft“ | Der Kauf lief mehr als 2 % neben dem Kurs, mit dem der Bot gerechnet hat. Entweder war der von Yahoo falsch, oder die Order hat gewartet. Die Stückzahl passt nicht ganz zum Ziel | Nichts, die nächste Umschichtung gleicht es aus |
| „zwei Kursquellen widersprechen sich“ | Yahoo und die US-Notenbank nennen für einen der letzten 21 Handelstage verschiedene Schlusskurse. Der Text nennt den Tag und beide Zahlen. Gerechnet wird immer mit der Notenbank, auch wenn einmal sie danebenliegt | **Beide Zahlen selbst prüfen**, den Schluss dieses Tages zum Beispiel bei nasdaq.com. Stimmt die der Notenbank: nichts tun. Stimmt die von Yahoo: Das Ziel ist falsch, bis beide wieder gleich sind oder der Tag mehr als 21 Handelstage her ist. Dann „Pause“ drücken, damit der Bot nichts kauft, und Claude fragen. Je falschem Schluss kommt nur eine Meldung |
| „zweite Kursquelle fehlt“ | Die US-Notenbank war an fünf Handelstagen in Folge nicht zu erreichen oder nicht zu gebrauchen. Der Text sagt, woran es zuletzt lag. Gehandelt wird mit Yahoo allein, ohne Gegenprobe | Handeln geht weiter. Nachsehen, ob https://fred.stlouisfed.org/series/NASDAQ100 geht. Die Meldung kommt alle fünf Handelstage wieder |
| „zweite Kursquelle unbrauchbar“ | Die Zahlen der Notenbank passen an mehr als jedem zehnten Tag nicht zu Yahoo, vermutlich steht dort inzwischen etwas anderes. Gerechnet wird mit Yahoo | Handeln geht weiter. `ZWEITE_QUELLE` in `app/etf_modus.py` prüfen |
| „heute nicht gehandelt“ | Das Handelsfenster ist zu, der Plan nicht erledigt. Der Grund steht dabei | Nichts. Kommt es mehrere Tage hintereinander: nachsehen |
| „… von Hand verkauft“ | Jemand hat in der App Stücke des Bots verkauft. Sie sind ausgetragen, Käufe ruhen | War das gewollt? Zum Weiterhandeln `data/order_unklar.json` löschen |
| „Käufe bleiben gesperrt“ | Vorher wurden Stücke von Hand verkauft, in `data/order_unklar.json` stand aber gerade eine andere Sperre. Die ist erledigt, die Freigabe für den Verkauf fehlt noch | Die Datei noch einmal löschen |
| „Verkauf von … nachgetragen“ | Bei Trading 212 steht ein Verkauf des Bots, den er nach einem Neustart nicht mehr kannte, vermutlich vom Kill-Switch bei voller Platte | Platz auf der Platte prüfen, sonst nichts |
| „Bestand in … unklar“ | Es liegen weniger Stücke da als erwartet, und kein Verkauf ist zu finden. Käufe ruhen. Steht ein Verkauf an, verkauft der Bot nur, was sicher ihm gehört | In der App nachsehen. Der Text sagt, welche Datei zu berichtigen oder zu löschen ist. Handelst du danach noch einmal, bevor er sich gemeldet hat, fragt er neu. Die Sperre nur löschen, wenn die Zahl in der letzten Meldung zur App passt |
| „unbekannte Stücke …“ | Im Konto liegen mehr Stücke des ETF, als der Bot gekauft hat | Der Bot fasst sie nicht an, kauft aber nichts. Gehören sie dir: die Zeile aus der Meldung in `data/eigene_bestaende.json` speichern. Hast du kurz vorher Stücke des Bots verkauft, gehören dir so viele mehr, also die Zahl erhöhen |
| „Aktiensplit …“ | Andere Stückzahl, gleicher Wert. Das Journal ist angepasst | Nichts |
| „Zustandsdatei unlesbar“ | `data/etf_modus.json` ist kaputt. Käufe ruhen | Bestand in der App mit dem Journal vergleichen, dann `data/order_unklar.json` löschen |
| „… klappt nicht“ | Trading 212 hat dieselbe Order dreimal abgelehnt, storniert oder nur zum Teil ausgeführt | Grund lesen. Am nächsten Tag plant der Bot neu |
| „Journal nicht beschreibbar“ | Die Order ist ausgeführt, `data/journal.db` aber gerade gesperrt | Anderes Programm schließen. Der Bot trägt es nach |
| „kein Handel mit echtem Geld“ | Der Bot läuft mit echten Schlüsseln, `etf_echtgeld` steht nicht auf `true` | Nichts, so ist es gewollt |
| „nicht prüfbar“ | Trading 212 nennt keine ISIN zu dem ETF. Der Bot kauft ihn nicht neu, einen gehaltenen handelt er weiter | Nichts. Bleibt es dabei: `python check_tickers.py` |
| „falsches Papier“, „handelt in …“, „Ticker … unbekannt“, „Einstellung falsch“ | `etf_ticker` oder eine andere Einstellung passt nicht | `python check_tickers.py`, Einstellung berichtigen |
| „anderes Konto als bisher“ | Die Schlüssel gehören zu einem anderen Konto als der Ordner `data/`. Der Bot handelt nicht | `betrieb.md`, Abschnitt „Neues Konto“ |
| „Kontonummer fehlt, der Bot ruht“ | Die Schlüssel sind neu, und Trading 212 nennt die Kontonummer dazu nicht. Der Bot handelt nicht, auch der Kill-Switch verkauft nichts. Er fragt jede Minute wieder | `betrieb.md`, Tabelle „Meldungen“ |
| „Uhr des Rechners geht falsch“ | Mehr als 100 Sekunden Abstand zur Uhr bei Trading 212 | Uhr automatisch stellen lassen |
| „ohne Verwaltung“ | Der Bot hält Stücke eines ETF, den die Taktik nicht mehr handelt, oder er läuft in einem anderen Modus | Einstellung zurückstellen oder die Stücke von Hand verkaufen |

## Nie doppelt senden: wie der Bot das sicherstellt
- Vor jeder Order schreibt er seine Absicht in `data/etf_modus.json`. Diese Datei nie von Hand löschen oder ändern. Nach einem Absturz oder einer verlorenen Antwort zählt nur, was der Broker zeigt: Bestand, offene Orders, Order-Historie.
- „Nirgends zu finden“ heißt für ihn nicht „nichts passiert“. Dieselbe Order sendet er am selben Tag nie noch einmal, auch wenn er nicht weiß, ob sie ankam (Antwort verloren, Programm beim Senden beendet). Erst am nächsten Handelstag entscheidet der Bestand, gezählt ab dem letzten Lebenszeichen der Order. Eine aus der letzten halben Stunde vor Börsenschluss zählt schon zum nächsten Tag. Kam sie wirklich nie an, kostet das einen Tag. Wer `data/order_unklar.json` löscht, beschleunigt das nicht.
- Nur der Kill-Switch wartet nicht so lange: Zeigt Trading 212 einen Verkauf ohne Antwort nach mehr als 10 Minuten noch nirgends, sendet er ihn beim nächsten Druck neu. War der erste doch angekommen, lehnt Trading 212 den zweiten ab, weil nichts mehr da ist. Außer dort liegen auch Stücke von dir: Dann träfe es die, und seine Antwort bittet dich, in der App nachzusehen. Kommt das Depot ganz leer an, obwohl Stücke von dir darin liegen müssten, wartet er und sagt es: Dann stimmt das Depot sicher nicht.
- Nach jedem Programmstart, und wenn der Kill-Switch einen Verkauf verloren gab, vergleicht er die Order-Historie mit seinem Journal. Hat er mehr verkauft, als dort steht, trägt er den Verkauf nach. So etwas bleibt übrig, wenn der Kill-Switch bei voller Platte verkauft und das Programm danach endet. Ist die Historie nicht abrufbar, handelt er so lange nicht.
- Jede Order beim Broker zählt höchstens einmal, auch wenn er kurz nacheinander zweimal gleich viel verkauft (Teilverkauf und Kill-Switch).
- Ein Titel, der plötzlich nicht mehr im Depot steht, gilt erst als verkauft, wenn die Historie es zeigt. Hatte Trading 212 die Order angenommen, reicht es auch, dass er fünfmal nacheinander fehlt, mit mindestens 30 Sekunden Abstand. Der Kill-Switch kann nicht Minuten warten, ihm reichen drei Blicke in rund 10 Sekunden. Fehlte die Antwort und lag die Order auch nie offen da, zählt nur die Historie, der Kill-Switch meldet den Ausgang so lange als ungeklärt. Bei einer Störung kommt das Depot auch mehrmals leer an.
- Bucht er eine Order nach dem Bestand, kennt er ihre Nummer nicht. Er sucht sie noch drei Tage in der Historie. Auch danach hält er sie nicht für den Verkauf eines Menschen, denn sie kam über die API.
- Geht die Uhr des Rechners mehr als 100 Sekunden falsch, handelt er nicht. Der Kill-Switch verkauft trotzdem. Er merkt sich, wie weit die Uhr falsch ging, und findet seine Order so in der Historie wieder. Auch die Fristen hier zählen nach der Uhr von Trading 212, egal wann jemand die eigene stellt.
- Was ein Mensch in der App kauft oder verkauft, erkennt der Bot in der Order-Historie am Feld `initiatedFrom`. Dort sieht er nach, wenn im Depot weniger liegt als erwartet, und auch, wenn mehr da liegt: Vielleicht hat jemand erst Stücke des Bots verkauft und dann selbst mehr gekauft. Weiß er von einer eigenen Order nicht, ob sie ankam, und bewegt sich im Depot genau ihre Menge, sieht er deshalb erst fünfmal dort nach, mit mindestens 30 Sekunden Abstand (Kill-Switch: dreimal in rund 10 Sekunden). Steht dort so lange nichts, gilt es als seine Order. Handelt der Mensch in derselben Minute wie der Bot, ist offen, was das Depot beim Senden schon zeigte. Dann rechnet der Bot beides durch. Dasselbe gilt für einen eigenen Kauf, der noch offen war, als der Kill-Switch verkaufte.
- Ein anderer Verkauf oder der Kill-Switch läuft nie gleichzeitig (gemeinsame Sperre mit dem Rest des Bots).

## Grenzen
- Fehlen Stücke im Wert von weniger als 1 Euro, trägt der Bot sie ohne Rückfrage aus. So kleine Reste entstehen beim Runden.
- Fehlt mehr, aber höchstens 0,2 % der Position, und findet der Bot keinen Verkauf dazu, handelt er nach zehn Durchläufen ohne Rückfrage weiter. Beim Aussteigen verkauft er nur, was da ist.
- Zwei Quellen gibt es nur für die Schlusskurse des Nasdaq-100, aus denen das Ziel folgt. Dass das Ziel aus denen der Notenbank kommt, steht dabei: „, Kurse von der US-Notenbank“ im Grund der Order und in der Tagesmeldung.
- Der Kurs des ETF kommt von Yahoo (rund 15 Minuten alt), nach dem ersten Kauf vom Broker. Weicht der Kurs mehr als 15 % vom letzten Schluss ab, handelt der Bot nicht. Für den ersten Kauf gilt es strenger, weil seine Stückzahl aus dem Kurs von Yahoo folgt: Der Schluss muss vom letzten Handelstag sein, der Kurs höchstens 7 % davon weg und höchstens 2 % neben der Mitte der letzten fünf 5-Minuten-Kerzen. Sonst versucht er es jede Minute neu. Fehlt bei Yahoo die Tageskerze von gestern (so am 18., 21. und 28.12.2026), gilt der letzte 5-Minuten-Kurs von gestern.
- Außerordentliche US-Feiertage kennt der Kalender nicht. Dann wartet der Bot vergeblich auf Kurse und handelt an dem Tag nicht.
- Gerechnet ist die Taktik mit dem Eröffnungskurs. Der Bot handelt gegen 09:15. Hält er noch keinen ETF, fehlt ihm um diese Zeit der Kurs: Yahoo zeigt den ersten von heute erst gegen 09:20 (gemessen am 2026-12-30: erster Handel an Xetra 09:04:52, zu sehen ab 09:20). Bis dahin steht im Dashboard „Keine Kursdaten“, das ist normal. Der Unterschied zur Eröffnung wird im Übungskonto gemessen.
- So steht eine ausgeführte Order in der Historie (gemessen am 2026-12-28 an 50 Orders des echten Kontos): eine Zeile je Order, Verkäufe mit Minuszeichen. Eine in mehreren Teilen ausgeführte war nicht dabei. Der Bot kommt mit allen acht Formen zurecht, die wir uns denken konnten (`formen_der_historie`). Offen für den Übungslauf: Nach wie vielen Sekunden zeigen Depot und Historie eine Ausführung?
