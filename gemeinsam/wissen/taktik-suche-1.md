# Taktik-Suche 1: drei Familien („simulieren – mutieren“)

Stand: 2026-12-27 · Oliver · Werkzeug: `sim/suche/` · Regeln: `suchregeln.md`

**Diese Fassung wurde vor der ersten Rechnung committet.** Hier steht, was vorab festgelegt ist. Ergebnisse folgen.

## Vorab festgelegt (vor der ersten Rechnung)

**Zeiträume:** Lernen bis 2012, Prüfen 2013–2020, versiegelt ab 2021 (ein Blick je Familie).

**Bewertungsformel** (`sim/suche/wertung.py`). Frage: Wie viel Prozent pro Jahr bringt die Taktik mehr als jemand, der einfach hält, aber mit so viel weniger Einsatz, dass er denselben größten Rücksetzer erlebt?
1. Zelle = Marktgruppe (USA, Europa, Asien, Korb in Euro, Korb in Dollar) mal Zeitblock (Lernen je 5 Jahre ab 1928, Prüfen 2013–2016 und 2017–2020). Märkte einer Gruppe werden gemittelt.
2. Mehrwert je Zelle in %-Punkten pro Jahr = Rendite der Taktik − max(0, Rendite Halten) × min(1, Rücksetzer Taktik / Rücksetzer Halten). Gekappt bei ±15. Immer halten und nie investieren ergeben beide höchstens 0.
3. Wert = ½ Mittel aller Zellen + ½ unteres Viertel − 0,05 je frei wählbare Zahl.
4. Glatter Wert = Mittel aus der Variante und allen direkten Nachbarn (jede Zahl einen Schritt höher und tiefer).

**Auswahl:** Die 20 Varianten mit dem höchsten glatten Wert auf „Lernen“ gehen durch die Gates auf „Prüfen“ (echte Euro-ETFs an Xetra). Unter denen, die alle Gates bestehen, gewinnt der höchste glatte Wert über beide Zeiträume. Besteht keine: Familie gescheitert, Siegel bleibt zu.

**Gates:** wie in `suchregeln.md`. Dazu: Familien mit mehreren Anlagen müssen nicht nur den Nasdaq-ETF schlagen, sondern auch die feste Mischung ihrer Anlagen (gleiche Teile, jährlich angeglichen). Ein Trade = ein Verkauf, auch ein Teilverkauf. Nachbarn = auch der nächste Eintrag bei Auswahl-Feldern (z. B. Gold statt Gold und Anleihen).

**Zufallsvergleich** (`sim/suche/zufall.py`): dieselbe Suche auf Zufallsmärkten aus 4-Wochen-Stücken der echten Kurse. Mittelwert und Schwankungs-Schübe bleiben, längere Trends sind zerstört. Verglichen wird der glatte Wert des Kandidaten mit dem besten glatten Wert jeder Zufalls-Suche (die hat keine Gates, das macht es dem Kandidaten schwerer). Bestanden bei p ≤ 5 %. Zahl der Zufalls-Suchen: A und B je 500, C mindestens 300. Die Stücklänge ist vorab an künstlichen Märkten gewählt. Zusatzprobe mit 12-Wochen-Stücken nur zur Information.

**Familien und Umfang**

| Familie | Prüfwelten | Varianten |
|---|---|---|
| A Trend mit Schwankungs-Steuerung | 9 Aktienmärkte einzeln, der S&P 500 ab 1928 | 540: 6 Durchschnitts-Trios × 5 Messfenster × 6 Zielschwankungen × 3 Handelsschwellen |
| B ETF-Rotation mit Ausweich-Anlagen | 8 Körbe: Euro-Anleger ab 1971, Dollar-Anleger ab 1962, je mit allen Anlagen, ohne Gold, ohne Anleihen, ohne Nasdaq | 366: Rotation 216, „H1 plus Ausweichen“ 150 |
| C Evolution | alle 17 Welten aus A und B | 25 Generationen × 60 = 1.500, dazu alle Nachbarn der 20 besten |

**Kosten:** 0,1 % je Rundreise. Bargeld bringt 0 %. Geldmarkt ist eine eigene Anlage mit Kosten.

**Daten vorab geprüft (nur bis 2020 angesehen):**
- Alte Eröffnungskurse sind oft keine. Beim S&P 500 bis 2007 und 2011–2013, beim Nasdaq-100 bis 2000 steht dort der Vortagesschluss. Wer damit „zur nächsten Eröffnung“ rechnet, handelt heimlich zum Kurs des Signals. In diesen Jahren wird hier zum nächsten Schluss gehandelt.
- Index-Nachbau in Euro gegen echten ETF, 2013–2020, Rendite pro Jahr: Nasdaq 23,7 gegen 23,4 %, S&P 500 15,9 gegen 15,5 %, Gold 2,4 gegen 2,2 %, US-Anleihen 10 Jahre 4,2 gegen 4,0 %, DAX 7,4 gegen 6,6 %, Geldmarkt −0,2 gegen −0,4 %.
- H1 nachgerechnet: alle fünf Zahlen aus `h1-nachrechnung-2026-12-27.md` stimmen.
- Geschätzt sind nur Dividenden: S&P 500 vor 1988, Nasdaq vor 1999, FTSE, CAC, SMI, AEX, Nikkei, Hang Seng.
