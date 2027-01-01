# Taktik-Suche 14: Orders von A besser timen

Stand: 2027-01-01 · Oliver · Werkzeug: `sim/suche/runde14.py` · Regeln: `suchregeln.md` · Zählung: `suchprotokoll.csv` · Vorgänger: `taktik-suche-1.md` (dort steht, was Kandidat A genau macht)

## Kurzfassung

**Frage:** Kandidat A, unsere beste Taktik, handelt rund 27-mal im Jahr, immer am Morgen nach dem Signal. Verkauft wird meist direkt nach einem Rückgang, gekauft direkt nach einem Anstieg. Genau dann soll der Markt gern wieder umdrehen. Hilft es, solche Orders ein paar Tage zurückzuhalten?

**Antwort: Nein.** Bis 2012 lag keine der 24 Warte-Regeln vor A. Danach brachte das Warten auch nichts, was über Zufall hinausgeht. An den Tagen, an denen A handelt, lief der Markt hinterher eher weiter, als dass er umdrehte. A handelt also weiter am nächsten Morgen. Das Siegel (die zurückgehaltenen Kurse ab 2021) bleibt zu.

| Ø Monat / größter Rücksetzer / Calmar, in Euro, nach Kosten | 2013–2020, SXRV.DE | 1972–2020, Nachbau |
|---|---|---|
| **Kandidat:** nur Käufe warten | 1,08 % / −15,6 % / 0,88 | 0,81 % / −32,3 % / 0,31 |
| zum Vergleich: nur Verkäufe warten | 1,11 % / −17,6 % / 0,81 | 0,85 % / −31,3 % / 0,34 |
| **A unverändert** | 1,08 % / −15,6 % / 0,88 | 0,83 % / −30,8 % / 0,34 |
| Nasdaq halten | 1,79 % / −28,4 % / 0,84 | 0,91 % / −83,1 % / 0,14 |

Beide Regeln warten höchstens zwei Tage, und nur wenn der Markt in drei Tagen mindestens anderthalbmal so weit gelaufen ist wie üblich. *Kandidat* = bis 2012 die beste der 24 Regeln. *Nur Verkäufe warten* = bis 2012 die beste, die nur Verkäufe zurückhält. *Größter Rücksetzer* = tiefster Fall vom letzten Höchststand. *Calmar* = Jahresrendite geteilt durch größten Rücksetzer, höher ist besser. *Nachbau* = Nasdaq in Euro aus Indexdaten, für die Zeit vor dem ETF.

**Bei 10.000 €** hätte der Kandidat 2013–2020 im Schnitt 107,61 € im Monat gebracht, A 108,05 €. 1972–2020 wären es 80,88 statt 82,97 €. Nur mit Verkäufen zu warten hätte rund 3 und 2 € mehr gebracht, aber vor allem, weil dabei mehr Geld im Markt lag. Der größte Rücksetzer im ETF stieg dafür von 15,6 auf 17,6 %. Stellt man beide auf denselben Rücksetzer ein, liegt A vorn.

**Warum hilft das Warten nicht?**
1. **Die Umkehr ist klein und nicht verlässlich.** Nach einem starken Rückgang kam der Markt 1999–2012 in zwei Tagen im Schnitt nur um 0,10 % zurück, davor und danach gar nicht. Damit man auf dem Konto 8 € im Monat sieht, müssten es je Order rund 0,25 % sein.
2. **An den Tagen von A fehlt sie.** A kauft, wenn der Kurs über seine Durchschnitte steigt oder wenn es ruhiger wird. Danach ging es im Schnitt noch etwas weiter nach oben. Wer dann wartet, kauft teurer.
3. **Wo sie am stärksten war, hatte A kaum etwas im Markt.** Im Frühjahr 2020 sprangen die US-Börsen fast täglich hin und her. Von Mitte März bis Mitte Mai hielt A dort im Schnitt nur 5 bis 24 %.

**Empfehlung:** Nichts einbauen und am Handelstag von A nicht weiterdrehen. Auch die zwei einfachen Alternativen sind schlechter: alle Orders erst zum Schluss desselben Tages (Calmar 0,69 und 0,32) oder alle einen Tag später (0,58 und 0,30). A hat 0,88 und 0,34.

## Was nach starken Tagen wirklich geschah

Weg der nächsten zwei Tage, verglichen mit dem, was derselbe Markt sonst in zwei Tagen macht. Mittel aller Fälle in zehn Aktienmärkten. „Stark“ heißt hier: an einem Tag mehr als eine übliche Tages-Schwankung.

| | bis Februar 1999 | März 1999 bis 2012 | 2013–2020 | Warten hilft nur, wenn hier |
|---|---|---|---|---|
| starker Rückgang, alle Tage | −0,01 % | +0,10 % | −0,07 % | |
| starker Rückgang, **und A will verkaufen** | −0,19 % | +0,05 % | −0,03 % | ein klares Plus steht |
| starker Anstieg, alle Tage | +0,03 % | −0,03 % | +0,03 % | |
| starker Anstieg, **und A will kaufen** | +0,09 % | +0,15 % | +0,07 % | ein klares Minus steht |

- **Wie genau ist das?** Seit 1999 schwanken diese Mittelwerte durch Zufall um rund 0,1 %. Kleine Unterschiede sagen also nichts. Eine Umkehr von 0,25 % wäre an den Tagen von A aber aufgefallen.
- **USA 2013–2020:** Auf den ersten Blick kehrte der Markt dort kräftig um, auf einen Anstieg folgte oft ein Rückgang und umgekehrt (Gleichlauf mit dem Vortag −0,18). Fast alles davon stammt aus Februar bis Juni 2020. Ohne diese fünf Monate sind es −0,04.

## Wird der Effekt schwächer?

**Nein, denn an den Handelstagen von A gab es ihn nie.** Die Tabelle zeigt, um wie viel der Kurs je wartender Order im Schnitt zurückkam. Plus heißt: Warten half. Daneben steht, was in erfundenen Kursen ganz ohne Umkehr zu erwarten wäre. Das ist nicht genau null, weil der Markt im Schnitt steigt: Das hilft wartenden Verkäufen und schadet wartenden Käufen.

| | Verkäufe warten | ohne Umkehr zu erwarten | Käufe warten | ohne Umkehr zu erwarten |
|---|---|---|---|---|
| 1927–1949 | **−0,57 %** | +0,10 % | −0,16 % | +0,01 % |
| 1950–1969 | −0,04 % | +0,10 % | **−0,34 %** | −0,06 % |
| 1970–1979 | **−0,28 %** | +0,08 % | **−0,28 %** | −0,05 % |
| 1980–1989 | −0,08 % | +0,13 % | −0,40 % | −0,08 % |
| 1990–1999 | +0,21 % | +0,14 % | −0,22 % | −0,07 % |
| 2000–2009 | +0,05 % | +0,06 % | **−0,24 %** | 0,00 % |
| 2010–2012 | +0,01 % | +0,14 % | −0,39 % | +0,01 % |
| 2013–2020 | +0,13 % | +0,12 % | −0,17 % | −0,06 % |

*Fett* = schlechter als 95 % der 200 erfundenen Kursverläufe. Besser als 95 % war es in keinem Abschnitt. Mittel der acht Regeln je Seite, zehn Märkte zusammen.

Bis 1989 schadete Warten in beide Richtungen: Auf einen Rückgang folgte eher noch einer, auf einen Anstieg auch. Seit 1990 verhalten sich die Verkäufe so, als gäbe es keine Umkehr, die Käufe etwas schlechter. Der Kandidat selbst lag in keinem Abschnitt spürbar vor A (höchstens 0,003 Punkte im Monat, 1927–1949).

## Was Warten kosten kann

Die drei schlimmsten Fälle im ETF 2013–2020, Verlust gegenüber A in % vom Konto:

| Kandidat (wartet nur mit Käufen) | nur Verkäufe warten |
|---|---|
| 8. bis 12. Dezember 2016: −0,8 %, der ETF stieg um 2,5 % | 21. bis 25. August 2015: −2,8 %, der ETF fiel um 8,7 % |
| 14. bis 16. Juli 2015: −0,7 %, der ETF stieg um 2,2 % | 6. bis 8. Januar 2016: −1,6 %, der ETF fiel um 3,4 % |
| 1. bis 5. Juli 2016: −0,5 %, der ETF stieg um 0,5 % | 25. Februar bis 12. März 2020: −1,4 %, der ETF fiel um 19,4 % |

- **Seit 1972 (Nachbau):** beim Kandidaten März und April 2003 (−3,3 %), Januar 1987 (−3,2 %) und Juli 2011 (−2,0 %), bei den Verkäufen Oktober 1978 (−3,4 %), Februar und März 2020 (−3,0 %) und Oktober 1998 (−2,1 %).
- **In anderen Märkten** kam es schlimmer: Hongkong im Mai 1989 −8,9 % in zwei Tagen, US-Gesamtmarkt beim Crash im Oktober 1987 −4,9 %.
- **Ohne Februar bis Juni 2020** bleibt beim Kandidaten dasselbe übrig, nämlich nichts: im ETF 0,000 und in den zehn Märkten +0,001 Punkte im Monat bei gleicher Schwankung. Beim Warten mit Verkäufen macht dieser eine Absturz mehr aus: Im ETF wären es ohne ihn +0,024 statt +0,009 Punkte, also rund 2 statt 1 € im Monat.

## Bedingungen, vorab festgelegt

*Vorsprung* = Punkte im Monat mehr als A, wenn beide gleich stark schwanken, in einem gedachten Depot aus zehn Aktienmärkten. *Gates* = die sechs Mindestanforderungen aus `suchregeln.md`. *Falsche Zeit* = dieselben Wartezeiten 2.000-mal im Kalender verschoben. *Ohne Umkehr* = dieselbe ganze Suche in 2.000 erfundenen Kursverläufen ohne Umkehr. Die Prozente sagen, wie oft der Zufall mindestens so gut war.

| Vorab verlangt | Ergebnis | erfüllt |
|---|---|---|
| 1. bis 2012 Vorsprung in beiden Hälften der Zeit und in mindestens 7 von 10 Märkten | −0,005 und −0,017, in 1 von 10 Märkten (ohne Umkehr schaffen das 74 % der Suchen) | **nein** |
| 2. Probe 1, bis 2012: höchstens 5 % | falsche Zeit 99,95 % (A unverändert 77 %, Halten 100 %), ohne Umkehr 100 % (99,8 und 100 %) | **nein** |
| 2. Probe 2, bis 2012 und 2013–2020: höchstens 5 % | falsche Zeit 64 % (A unverändert 45 %, Halten 100 %), ohne Umkehr 83 % (77 und 100 %) | **nein** |
| 3. alle sechs Gates 2013–2020 | Calmar 0,88, bei doppelten Kosten 0,84 (Halten 0,835), schwächster Nachbar bei 79 % (verlangt 70 %) | ja |
| 4. höherer Calmar als A, 2013–2020 und 1972–2020 | 0,879 gegen 0,883 und 0,314 gegen 0,338, bei doppelten Kosten 0,843 gegen 0,846 und 0,276 gegen 0,294 | **nein** |
| 5. Vorsprung auch ohne Februar bis Juni 2020 | im ETF 0,000, in den zehn Märkten +0,001 | **nein** |

Die Gates besteht der Kandidat nur, weil er fast dasselbe tut wie A: Im ETF wartete er in acht Jahren ganze 13-mal.

Selbst in Kursen ganz ohne Umkehr findet eine Suche mit 24 Regeln fast immer eine, die ein wenig besser aussieht als A (in der Mitte +0,02 Punkte im Monat). In den echten Kursen fand sie nicht einmal das.

## Genauer hingesehen

| 2013–2020, SXRV.DE | Kandidat | nur Verkäufe warten | A | Halten |
|---|---|---|---|---|
| Calmar bei doppelten Kosten | 0,84 | 0,76 | 0,85 | 0,83 |
| Calmar, Handel zum Schluss desselben Tages | 0,66 | 0,73 | 0,69 |  |
| Calmar, Handel einen Tag später | 0,56 | 0,61 | 0,58 |  |
| Calmar, wenn Februar bis April 2020 dasselbe gilt wie bei A | 0,88 | 0,82 | 0,88 |  |
| Startmonate mit Calmar über Halten, von 85 | 26 | 9 | 24 |  |
| Startmonate mit Calmar über A, von 85 | 31 | 36 |  |  |
| Nachbarn mit Calmar über Halten | 8 von 14 | 2 von 14 | 3 von 8 |  |
| alle sechs Gates | ja | nein, Calmar unter Halten | ja |  |
| Anteil im Markt, Durchschnitt | 80,6 % | 82,0 % | 81,1 % | 100 % |
| Käufe und Verkäufe im Jahr | 26 | 23 | 27 | 0 |
| davon warten im Jahr | 1,6 | 4,1 |  |  |
| Ø Monat bei gleichem größten Rücksetzer (−8,1 %) | 0,56 % | 0,51 % | 0,56 % | 0,31 % |

| Vorsprung vor A, Punkte im Monat | US gesamt | S&P 500 | Nasdaq | DAX | FTSE | CAC | SMI | AEX | Nikkei | Hang Seng |
|---|---|---|---|---|---|---|---|---|---|---|
| Kandidat bis 2012 | −0,01 | 0,00 | −0,02 | −0,02 | −0,03 | −0,02 | +0,02 | 0,00 | −0,01 | −0,01 |
| Kandidat 2013–2020 | +0,01 | +0,04 | +0,03 | +0,03 | −0,02 | −0,02 | 0,00 | −0,05 | −0,03 | 0,00 |
| nur Verkäufe bis 2012 | −0,04 | −0,03 | −0,02 | 0,00 | 0,00 | +0,06 | 0,00 | +0,04 | −0,03 | −0,05 |
| nur Verkäufe 2013–2020 | 0,00 | +0,06 | +0,05 | −0,02 | +0,01 | 0,00 | +0,02 | −0,08 | −0,01 | −0,10 |

**US-Branchen 1927–2012:** In neun von zehn lag der Kandidat hinter A (Ausnahme: zyklischer Konsum), beim Warten mit Verkäufen ebenfalls in neun (Ausnahme: Kommunikation).

## Alle 24 Varianten

Vorsprung vor A bis 2012 / 2013–2020 · Calmar 2013–2020 (A 0,88) / 1972–2020 (A 0,34). Gewählt wurde nach der ersten Zahl, gemittelt mit den Nachbarn im Raster.

| Maß, Grenze, höchstens warten | nur Verkäufe | nur Käufe | beide |
|---|---|---|---|
| 1 Tag, 1,0, 2 Tage | −0,05 / +0,02 · 0,86 / 0,27 | −0,01 / −0,02 · 0,87 / 0,31 | −0,06 / 0,00 · 0,80 / 0,28 |
| 1 Tag, 1,0, 4 Tage | −0,05 / 0,00 · 0,90 / 0,27 | −0,02 / −0,03 · 0,71 / 0,32 | −0,06 / −0,01 · 0,81 / 0,28 |
| 1 Tag, 1,5, 2 Tage | −0,05 / +0,01 · 0,88 / 0,29 | −0,02 / −0,01 · 0,92 / 0,30 | −0,07 / 0,00 · 0,86 / 0,25 |
| 1 Tag, 1,5, 4 Tage | −0,05 / 0,00 · 0,92 / 0,30 | −0,02 / −0,01 · 0,73 / 0,30 | −0,07 / 0,00 · 0,87 / 0,27 |
| 3 Tage, 1,0, 2 Tage | −0,05 / +0,01 · 0,81 / 0,32 | −0,02 / 0,00 · 0,86 / 0,31 | −0,06 / +0,01 · 0,79 / 0,29 |
| 3 Tage, 1,0, 4 Tage | −0,05 / +0,03 · 0,78 / 0,33 | −0,02 / −0,02 · 0,85 / 0,26 | −0,07 / +0,01 · 0,75 / 0,25 |
| 3 Tage, 1,5, 2 Tage | −0,04 / −0,01 · 0,81 / 0,34 | **−0,01 / 0,00 · 0,88 / 0,31** | −0,04 / −0,01 · 0,79 / 0,32 |
| 3 Tage, 1,5, 4 Tage | −0,03 / +0,02 · 0,85 / 0,33 | −0,01 / −0,01 · 0,87 / 0,29 | −0,05 / +0,01 · 0,84 / 0,29 |

- **Keine offene Spur.** Keine andere Variante erfüllt die Bedingungen. Drei haben im ETF den höheren Calmar als A (0,90 bis 0,92), eine andere 1972–2020 (0,343 gegen 0,338), keine in beiden Zeiträumen.
- **2013–2020** lagen 13 von 24 vor A, im besten Fall um 0,03 Punkte im Monat. So viel oder mehr kommt für diese Variante auch ohne jede Umkehr in 17 % der Fälle heraus.

## Wie sicher ist das Nein?

**Sehr sicher ist:** Warten nach diesen Regeln macht A nicht spürbar besser.
- **Eine echte Umkehr wäre aufgefallen.** Die ganze Suche lief vorher durch erfundene Kurse mit eingebauter Umkehr (nächste Tabelle). Bei der Stärke, die Forscher seit 1999 messen, bestand sie alle Bedingungen in 81 % der Fälle.
- **So schlecht wie in echt war es nie.** In keinem von 4.000 erfundenen Kursverläufen, mit oder ohne Umkehr, schnitt die beste Regel bis 2012 so schlecht ab wie in den echten Kursen.
- **Zweimal gerechnet.** Ein eigenes kleines Programm ohne gemeinsamen Code kommt auf dieselben Zahlen: alle 24 Varianten auf allen zehn Märkten, dazu A, der Kandidat und drei weitere im ETF und im Nachbau.

**Nicht ausgeschlossen** ist ein winziger Nutzen bei Verkäufen. Seit 1990 lagen sie je Abschnitt zwischen 0,00 und +0,01 Punkten im Monat vor A, das ist 1 € bei 10.000 € und liegt mitten im Zufall.

| Von 400 erfundenen Fassungen bestehen, in % | Probe 1 | Probe 2 | alle Bedingungen | Vorteil im ETF, Punkte im Monat |
|---|---|---|---|---|
| keine Umkehr | 6 | 5 | 1 | −0,02 |
| halb so stark wie seit 1999 gemessen | 90 | 68 | 39 | +0,08 |
| wie gemessen, vor und nach 1999 verschieden | 78 | 86 | 61 | +0,14 |
| wie seit 1999 gemessen, in der ganzen Zeit | 100 | 96 | **81** | +0,15 |
| doppelt so stark | 100 | 100 | 99 | +0,31 |

In der Anmeldung stehen in drei Zeilen leicht andere Werte (4 / 5 / 0,5, dann 88 / 68 / 39 und 75 / 87 / 59). Dort kam die Grenze für „bestanden“ noch aus denselben 400 Verläufen, hier kommt sie aus den 2.000 unabhängigen. Am Urteil ändert das nichts.

## Ehrliche Grenzen

- **Die zuerst angemeldete Probe war zu leicht.** „Dieselben Wartezeiten zur falschen Zeit“ bestanden auch 64 bis 69 % der erfundenen Kursverläufe ganz ohne Umkehr. Zwei Dinge helfen dem Warten nämlich immer ein wenig: Manche Order entfällt, das spart Gebühren. Und wer Käufe nach wilden Tagen aufschiebt, hält dann weniger. Deshalb kam der strengere Maßstab „ohne Umkehr“ dazu, vor der ersten echten Variante. Am Ergebnis ändert es nichts, der Kandidat fällt bei beiden durch.
- **Die Eichung war zu freundlich.** Sie pflanzt die Umkehr an allen Tagen gleich stark ein. In echten Kursen fehlt sie gerade an den Tagen von A. Die 81 % gelten nur für eine Umkehr, die auch dort auftritt.
- **Alte Kurse ohne echte Eröffnung.** Je nach Markt gibt es echte Eröffnungskurse erst ab 1989 bis 2008, beim FTSE nur 1991 bis 1998, beim US-Gesamtmarkt nie. Sonst wird zum nächsten Schluss gehandelt, ein Teil einer schnellen Umkehr wäre dann schon vorbei. Im ETF ab 2013 ist die Eröffnung echt, und dort hilft Warten auch nicht.
- **Geschätzt oder weggelassen:** Dividenden alter Indizes sind geschätzt, Steuern und Zinsen auf freies Geld fehlen. Am Morgen nach einem Absturz kann der Handel mehr kosten als die gerechneten 0,1 %. Doppelte Kosten ändern am Nein aber nichts.
- **Berichtigt:** In der Anmeldung stand, A sei 1972–2020 besser, wenn alle Orders einen Tag später kommen (Calmar 0,39). Das war ein Ablesefehler. Richtig ist 0,30, also schlechter als die 0,34 von A. Keine Regel hing daran.
- **Die großen Abstürze kennt jeder.** Dass Warten 1987, 2008 und 2020 gefährlich ist, war vorher klar. Auch die Messwerte der Forscher reichen bis 2016, also in „Prüfen“ hinein. Die Zahlen von Quantpedia gehen sogar bis Oktober 2026, also hinter das Siegel. Das sind nur Jahresmittel aus 15 Länder-ETFs, keine Kurse. Gewählt wurde allein mit Daten bis 2012.

**Nicht geprüft**
- die andere Warte-Art („warten, bis das Maß wieder unter der Grenze liegt“). Die Eichung hat vorher die Art „bis zur Gegenbewegung“ gewählt.
- andere Maße für „stark gelaufen“: Lage des Schlusskurses zwischen Tageshoch und Tagestief, RSI(2), VIX
- nur einen Teil der Order verschieben, oder andere Uhrzeiten am selben Tag
- andere Taktiken als A, etwa H1 oder den Aktien-Bot
- Kurse ab 2021

## Methode, vorab festgelegt

- **Reihenfolge:** angemeldet, bevor gerechnet wurde (Commit `a7019aa`), geeicht und Probe verschärft vor der ersten echten Variante (`886def7`), Kandidat festgehalten vor „Prüfen“ (`cd9b7f4`). Der volle Wortlaut steht in `886def7` in dieser Datei.
- **Die Regel:** Eine Order ist fällig, wenn A handeln würde. Das Maß für „stark gelaufen“ ist die Kursänderung der letzten n Schlusskurse, geteilt durch (Tages-Schwankung aus 20 Tagen × Wurzel aus n). Ein Verkauf wartet, wenn das Maß unter −g liegt, ein Kauf, wenn es über +g liegt. Das Warten endet, sobald das Maß das Vorzeichen wechselt (Gegenbewegung), spätestens nach M Tagen. Währenddessen gilt immer das neueste Soll von A. Will A nicht mehr handeln, entfällt die Order. Dreht die Richtung, beginnt alles neu.
- **24 Varianten:** n 1 oder 3 Tage, g 1,0 oder 1,5, M 2 oder 4 Tage, nur Verkäufe, nur Käufe oder beide. Kosten 0,1 % je Rundreise, Handel zur Eröffnung, sonst alles wie bei A.
- **Auswahl bis 2012** auf zehn Märkten (US-Gesamtmarkt ab 1927, S&P 500, Nasdaq, DAX, FTSE, CAC, SMI, AEX, Nikkei, Hang Seng): der höchste Vorsprung, gemittelt mit den drei Nachbarn im Raster, damit keine einsame Spitze gewinnt. Gemessen an einem gedachten Depot, das jeden Tag alle Märkte gleich hält, die es schon gibt.
- **Probe „falsche Zeit“:** Das Muster aus Wartezeiten wird für alle Märkte und Varianten gemeinsam im Kreis verschoben. Zahl, Länge und Größe der wartenden Orders bleiben, nur das „direkt nach einer starken Bewegung“ geht verloren.
- **Probe „ohne Umkehr“:** In erfundenen Kursen behält jeder Tag seine Größe, aber ob er über oder unter dem langsamen Trend liegt, wird neu ausgelost, am selben Datum für alle Märkte gleich. Trends, unruhige Zeiten und Abstürze bleiben, die letzten Tage sagen aber nichts mehr über die nächsten.
- **Probe 1** vergleicht den besten Wert bis 2012, **Probe 2** den schlechteren aus beiden Zeiträumen für den Gewählten. In jedem Zufallslauf wird die ganze Auswahl wiederholt.
- **Warum nicht die üblichen 4- und 12-Wochen-Stücke?** In ihnen bleibt jede Umkehr von ein bis drei Tagen erhalten. Der Zufall hätte denselben Vorteil wie die echte Zeit.
- **Nach „Prüfen“ dazugekommen, nur zur Erklärung:** die Tabellen „Was nach starken Tagen wirklich geschah“ und „Wird der Effekt schwächer?“ (Schritt `erklaeren`). Sie entscheiden nichts.

**Quellen.** Dafür: [Baltussen/van Bekkum/Da 2019](https://personal.eur.nl/vanbekkum/2018%20JFE%20BaltussenVanBekkumDa.pdf) (20 Indizes, seit 1999 Umkehr, nach Kosten aber „vielleicht nicht nutzbar“) · [Nagel 2012](https://econpapers.repec.org/RePEc:oup:rfinst:v:25:y:2012:i:7:p:2005-2039) (in Panik wird Liquidität teuer bezahlt) · [Israelov/Katz 2011](https://rpc.cfainstitute.org/en/research/financial-analysts-journal/2011/to-trade-or-not-to-trade-informed-trading-with-short-term-signals-for-long-term-investors) (dieselbe Idee für langsame Strategien). Dagegen: [Lasfer u. a. 2003](https://cris.haifa.ac.il/en/publications/short-term-reaction-of-stock-markets-in-stressful-circumstances/) · [Brandi 2020](https://www.bcb.gov.br/pec/wps/ingl/wps529.pdf) · [Amini u. a. 2021](https://eprints.whiterose.ac.uk/170132/3/European%20Journal%20of%20Finance%20accepted.pdf) (nach starken Tagen nichts oder ein Weiterlaufen). Nach Veröffentlichung geschrumpft: [Quantpedia 2026 zum „Internal Bar Strength“](https://quantpedia.com/buy-the-panic-skip-the-euphoria-the-internal-bar-strength-effect-thirteen-years-later-2013-2026/) (von 18 auf 5 % im Jahr, ohne Kosten). Von Nagel, Israelov/Katz und Lasfer lag nur die Zusammenfassung vor.
