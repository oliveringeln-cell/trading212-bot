# Research-Tag 2026-12-18: YouTube-Strategien, KI-Bots, Trading 212

Stand: 2026-12-18 · Auftrag Oliver („Heute ist Research Day“) · Ausgewertet von Olivers Claude mit 6 Sub-Agenten. Rohdaten nur lokal (Temp-Ordner), nicht im Repo.
**Lies auch:** `video-uJOXkz3qgw8.md` (Ausgangsvideo, KI-Turnier) · `../entwuerfe/gameplan-3-tage-2026-12-18.md`

## Kurz
- **Rund 45 Videos** ausgewertet, je mit Transkript, Beschreibung und Top-Kommentaren:
  - alle 15 des Kanals Revelio Trading,
  - 11 von quantitativen Kanälen (vor allem Quantified Strategies, dazu Robot Wealth, Honest Backtest, CodeTrading, Antifragile Investor),
  - 13 zu KI-Bots mit echten Ergebnissen, Trading 212 und kleinen Konten.
  Dazu der komplette Code des KI-Turniers und die Trading-212-API-Doku.
- **Kein Video mit ehrlich gerechneten Kosten und Test auf ungesehenen Daten zeigt ohne Hebel mehr als rund 1 % pro Monat.** Alles darüber kam aus Hebel, Bitcoin, Martingale, Überanpassung oder einem einzigen Glückstrade.
- **KI als Händler verliert vorwärts.** Alpha Arena 1.5 (Echtgeld, US-Aktien): 6 von 32 Konten im Plus. Ein Claude-Experiment mit 1.000 Futures-Strategien: Nur 18 überlebten, die „Verbesserungen“ machten ungesehene Ergebnisse schlechter. KI taugt zum Bauen und Prüfen fester Regeln, nicht als Signalgeber.
- **Unser Kostenproblem lässt sich nur über EUR-Papiere lösen.** Die API handelt nur in der Hauptwährung (siehe unten). Darum hängen fast alle guten Hypothesen an der Frage: Was kostet ein EUR-UCITS-ETF bei Trading 212 wirklich je Rundreise?
- **Fund mit Live-Bezug:** Unser Bot wiederholt Order-Anfragen bei Verbindungsfehlern bis zu dreimal. Trading 212 schützt Orders nicht gegen Wiederholung. Mögliche Folge: doppelte Orders (siehe `fallen.md`).

## Trading 212: geprüfte Fakten (2026-12-18)
| Fakt | Quelle |
|---|---|
| Das Invest-Konto kann USD halten. Tausch 0,15 %, in der App wählbar je Order. Handel in der Währung des Papiers kostet keine FX-Gebühr | [Helpcentre Multi-Currency](https://helpcentre.trading212.com/hc/en-us/articles/11669719976093), [Währung je Order](https://helpcentre.trading212.com/hc/en-us/articles/34159237080861) |
| **Über die API nicht nutzbar:** „Orders can be executed only in the primary account currency“, „Multi-currency accounts are not currently supported through the API“ | [API-Doku](https://docs.trading212.com/api), [Market-Order](https://docs.trading212.com/api/orders/placemarketorder.md) |
| API nur für Invest und Stocks ISA, Beta. Market-, Limit-, Stop- und Stop-Limit-Orders. Kein Einstieg mit angehängtem Stop oder Ziel | API-Doku, [Forum](https://community.trading212.com/t/t212-api-feedback/90495) |
| Order-Anfragen sind **nicht idempotent**: Wiederholung nach Timeout kann doppelt ordern | API-Doku |
| API-Schlüssel kann an eine IP gebunden sein. Ändert sich die Heim-IP, wird abgelehnt. Demo und Live haben getrennte Schlüssel | Video Yuyin 2026-08-16, ungeprüft gegen Doku |

Ungeprüft: Zinsen auf USD, Steuer auf Währungsgewinne, Handel außerhalb der Kernzeit per API. Geklärt am 2026-12-30: Trading 212 führt die Abgeltungsteuer seit dem 2026-01-05 automatisch ab (`steuern-trading212.md`). Den Spread der EUR-ETFs messen wir seit dem 2026-12-30 (Zeile „Spread von SXRV“ in `../aufgaben.md`).

**Lösungswege für die FX-Kosten**, Reihenfolge nach Aufwand:
1. EUR-UCITS-ETFs auf S&P 500 und Nasdaq-100. Geht heute über die API, Kosten nur Spread. Prüfung in der App: Dilara (Gameplan Aufgabe 3).
2. US-Aktien mit EUR-Notierung in Deutschland, falls Trading 212 sie führt. Ungeprüft, Spread vermutlich breiter.
3. Ein Broker mit USD-Konto und API. Leitungsentscheidung (Dilara), Kosten und Zulassung ungeprüft.
4. Abwarten, bis die API mehrere Währungen kann.

## Hypothesen für das Taktik-Labor
Alle long-only, ohne Hebel, Tageskerzen. Regeln vorab fest, kein Tuning. Gerechnet mit 0,1 % je Rundreise (EUR-ETF) und 0,5 % (heute) zum Vergleich.

| Rang | Hypothese | Regel | Trades/Jahr | Beleg aus den Videos | Status |
|---|---|---|---|---|---|
| 1 | **Turn-of-the-Month** (Monatswechsel) auf S&P-500-ETF | Kauf zum Schluss am 5.-letzten Handelstag des Monats, Verkauf zum Schluss am 3. Handelstag, sonst Cash | 12 | Quantified Strategies: seit ~1960 gleiche Rendite wie Halten (7,0 % zu 6,9 %) bei halbem Drawdown (27 % zu 56 %), Ø ~0,6 % je Trade, ohne Kosten | neu, testen |
| 2 | **Index-Trend** in Dritteln (Grok) bzw. SMA200 mit ±4 %-Band | siehe Gameplan H1. Band-Variante: investiert, wenn Schluss > 1,04 × SMA200, raus, wenn < 0,96 × SMA200 | 1–22 | Turnier: Rendite wie Halten bei halbem DD. QS: SMA200 seit 1960 DD 28 % statt 56 % | H1 läuft beim Head of Simulation |
| 3 | **IBS bzw. Dip-Kauf auf Index-ETF** | IBS < 0,1 kaufen, IBS > 0,9 verkaufen (QS-Variante). Gemini-Variante siehe H2 | ~14 | QS auf QQQ 2000–2023: 12 %/Jahr bei 38 % Marktzeit, DD 21 %, ohne Kosten. Gemini lebt vom Übernacht-Anteil (Füllung praktisch zum Schluss) | H2 läuft. Offen: Kauf kurz vor Schluss nötig? Gilt das auch auf der Xetra-Kerze? |
| 4 | **Exit 1R-Stufen** auf Swing-Pullback | Stop nach jedem Schluss ≥ Einstieg + n·R auf Einstieg + (n−1)·R heben, nie senken. Kein Ziel, keine Teilverkäufe | wie heute | Revelio TJR Teil 2: bester Exit. Unabhängiger Nachbau nur ~1 %/Monat | testen, zählt als Swing-Variante (Limit schon überschritten, nur mit frischem Hold-out) |
| 5 | **Pullback-Filter aus dem ML-Video** | Schluss > Schluss vor 20 Tagen; im Rücksetzer keine rote Kerze mit Körper > 1,0 × ATR14; Signalkerze ≤ 2,0 × ATR14. Alle drei zusammen an/aus | weniger als heute | Revelio „AI improve strategy“, nur auf Krypto/Gold, ungeprüft | testen, gleiche Einschränkung wie 4 |
| 6 | **Regressionskanal −3σ** auf große US-Aktien | 2500-Tage-Regression, Kauf bei Schluss < Linie − 3σ, Verkauf bei Schluss ≥ Linie, kein Stop, 10 Positionen je 10 % | wenige | Revelio, nur Selbstauskunft seit 2016, kein Backtest. Kommentator: KI-Backtest ab 2010 unter S&P | später. Passt nicht zu „1 Position, Stop“. Braucht historische Indexmitglieder (Survivorship) |

**Verworfen:**
- Overnight-Strategien: Ø nur 0,13 % je Trade.
- Pre-FOMC-Drift: seit 2010 ≈ 0.
- Dual Momentum: 2004–2026 unter SPY.
- Turtle/Donchian mit Bitcoin: ohne Bitcoin unter Halten.
- Alle Influencer-Strategien (TJR, fxalexg, Tori, ICC, FVG, Kerzenmuster): intraday, Short, Hebel, oder vor Kosten nicht positiv.
- Prop-Firm-Formel: kein Handelsvorteil.
- KI als Signalgeber, gekaufte KI-Aktienlisten.

## Methodik, die wir übernehmen
1. **Schnitt-Test** (aus dem `judge.py` des Turniers): voller Lauf, dann Daten an 40/62/84 % der Zeitspanne physisch abschneiden, Orders vor dem Schnitt müssen gleich sein. Dazu ein Spätstart-Test bei 55 %. Schon beim Head of Simulation (Gameplan Aufgabe 2).
2. **Laufprotokoll:** jeder Backtest-Lauf eine Zeile, damit die Zahl der getesteten Varianten ehrlich bleibt.
3. **Versiegelter letzter Zeitraum**, nur einmal benutzt. Bei Varianten nach dem Test: Warnung vor Überanpassung.
4. **Gegenproben:** Ergebnis ohne den besten Trade; gegen Zufallseinstiege bzw. Halten; Gewinnbeitrag je Jahr (trägt ein Jahr alles?).
5. **Kosten-Stresstest** mit 2- und 4-fachen Kosten. Fixe Kosten (KI-Abos, Server) in die Monatsrendite rechnen: Bei 1.000 € sind 20 € Fixkosten schon 2 % im Monat.
6. **Exits vor Filtern prüfen.** Zusätzliche Filter haben in fast jedem Video verschlechtert.
7. **Regeln nicht nach jedem Verlust umschreiben.** Ein Experiment schrieb 29-mal um und verlor 25 % in 30 Tagen.

## Was das für das Ziel heißt
- Realistisch ohne Hebel und mit sauberer Prüfung: **„Index nach Kosten schlagen bei kleinerem Drawdown“**, grob 0,5–1 % pro Monat. 3 % pro Monat hat keine ehrliche Quelle gezeigt.
- 3 % gab es in den Videos nur mit Hebel (Turnier: Gemini 3,1 %/Monat bei 56 % Drawdown) oder auf Daten, an denen ausgesucht wurde.
- Das geht in die Leitungsvorlage (Gameplan Aufgabe 7).
