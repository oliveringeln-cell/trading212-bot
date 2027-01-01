# Vorschläge (nicht entschieden)

Je Eintrag: Datum, von wem, worum es geht, wer entscheiden müsste. Entschieden? Dann Zeile in `entscheidungen.md` und hier „→ entschieden am …“ oder „→ verworfen, weil …“ ergänzen.
Gegliedert nach den Abteilungen aus `organisation.md`. Ziel, OKRs, Organisation, Geld und Risiko stehen unter Leitung.

## Leitung
- 2026-12-19 Oliver: 3 % pro Monat ansteuern. Hebel nur, wenn wir uns sehr sicher sind, und nur mit klarem Signal. Entscheidet Dilara (Risiko), Übergabe `uebergaben/offen/2026-12-19-oliver-an-dilara-server-und-hebel.md`.

- 2026-12-28 COS (Oliver): **Zinsen auf freies Guthaben bei Trading 212 einschalten.** Gibt es auch für Invest-Konten, muss in der App eingeschaltet werden. Fremde Seiten nennen für Dezember 2026 rund 2,8 % im Jahr auf EUR (die offizielle Seite ließ sich nicht abrufen, der gültige Satz steht in der App). Kandidat A hat mit halbem Einsatz im Schnitt zwei Drittel des Kontos in bar (gerechnet 1991–2026), das wären rund 0,15 % pro Monat zusätzlich, ganz ohne Handel. Der Live-Bot hält zurzeit alles in bar. Haken: Das Geld liegt dann zum Teil in Geldmarktfonds, dafür gilt keine Einlagensicherung. Entscheidet Dilara.
- 2026-12-30 COS (Oliver): **Freistellungsauftrag bei Trading 212 einrichten**, bevor der Bot dort mit echtem Geld verdient. Trading 212 zieht die Steuer seit Januar 2026 selbst ab, ohne den Auftrag vom ersten Euro an. In der App rund zwei Minuten, spart bis zu 264 € im Jahr. Weg und Einzelheiten: `wissen/steuern-trading212.md`. Kann nur Dilara, es ist ihr Konto.

## Strategie
- 2026-10-05 Dilara: Zweiter, abschaltbarer Modus für Seitwärtsmärkte. Damals bewusst zurückgestellt, Bedenken in `claude/naechste-schritte-2026-10-05.md`.
- 2026-11-24 Claude: Pullback-Variante mit kürzerer Haltedauer, oder 2 Positionen bei mehr Kapital (`claude/backtest-us-universum-2026-11-24.md`). Erst nach einem frischen Hold-out.
- 2026-12-27 Olivers Claude: Mit der Swing-Taktik kein echtes Geld mehr. Der echte Bot verdient damit über zehn Jahre nichts (im Mittel −1,7 %, `wissen/replay.md`). Entscheidet Dilara.
- 2026-12-30 Dilara: Dilaras Handjournal (Stonk Journal, Apr–Jun 2026, 57 Trades) gelesen. Muster: Verluste schnell schließen (Ø 8 Std.), Gewinne länger halten (Ø 1,8 Tage), Profit-Faktor 2,7. Größter Gewinn kam aus großen US-Aktien (GOOGL, KO), die größten Verluste aus kleinen spekulativen Werten (BIRD, BYND). Meist Kurzzeit-CFDs (GER40, Gold, BTC), die der Bot nicht handelt. Für den Bot nur ein Prüfpunkt: sicherstellen, dass kleine spekulative Werte nie auf die Watchlist kommen. Zu wenige Trades für eine Regeländerung. · Nachgesehen am 2026-12-30: Auf der Watchlist stehen 89 Titel, alles große Werte (DAX, MDAX und US-Konzerne), kein kleiner spekulativer. Der ETF-Modus benutzt sie gar nicht. Eine feste Grenze (Mindest-Börsenwert) lohnt erst, wenn jemand Titel ergänzt.

## Simulation
- 2026-12-30 Olivers Claude (Suche 6): Das Gate „Calmar besser als Halten“ künftig bei gleichem größten Rücksetzer rechnen. Heute fällt eine Taktik schon wegen eines kleinen Einsatzes schlechter aus: A besteht 2013–2020 bei doppelten Kosten mit vollem Einsatz (0,846 gegen 0,835), mit halbem nicht (0,825). Nur für neue Familien, nicht rückwirkend und nicht für Ideen, deren Ergebnis bis 2020 bekannt ist, also auch nicht für Trendfonds. Freies Geld wird auf beiden Seiten gleich verzinst. Die Latte sinkt damit von 0,835 auf 0,77 bis 0,79 (`wissen/taktik-suche-6.md`). Entscheidet Oliver.

## Entwicklung
- 2027-01-01 COS (Oliver): **US-Börse außer der Reihe zu** (Staatstrauer, Sturm, zuletzt am 2025-01-09). Der Bot kennt nur den normalen Kalender und wartet auf einen Schlusskurs, den es nie gab: Am Tag danach handelt er nicht und meldet es, danach 21 Handelstage lang erst ab 12 Uhr. Kostet fast nichts, im Übungslauf fällt aber ein geplanter Neustart aus. Idee: Fehlt der Tag bei beiden Kursquellen, war die Börse zu, und der Bot rechnet normal weiter. Erst nach dem Übungslauf.
- 2026-11-24 Dilara: Bezahlter Echtzeit-Datenfeed, sie hat Bereitschaft signalisiert. Vorher klären, ob das kostenlose Twelve Data für US-Aktien reicht.

## Review
- noch nichts

## Nachrichten
- 2026-12-28 COS (Oliver): Meldungen des Bots aufs Handy über ntfy.sh (PR #16, aus, solange `PUSH_URL` fehlt). Auf dem Server gibt es sonst keinen Weg, von einem Kauf oder einer Sperre zu erfahren. Verschickt wird nur die Überschrift, nie Beträge. Entscheidet jeder für sein Handy. **Stand 2027-01-01:** ntfy.sh verliert zurzeit Meldungen aus der ersten Hälfte jeder Stunde, auf iPhones und auf Android ohne „Sofortnachrichten“ ([Fehlerbericht](https://github.com/binwiederhier/ntfy/issues/2249)). Auf Android hilft es, in der App „Sofortnachrichten“ einzuschalten. Fürs iPhone ist eine neue Fassung der App in Arbeit.

## Betrieb
- 2027-01-01 COS (Oliver): **Backups für den Server bei Hetzner einschalten, vor echtem Geld.** Jeden Tag eine Kopie des ganzen Servers, sieben werden aufgehoben. Kostet 20 % des Serverpreises. Bisher ist keine vermerkt: Geht der Server kaputt, wären Journal, Einstellungen und Schlüssel weg, und alles müsste neu aufgesetzt werden. Einschalten kann es Oliver in der Hetzner-Konsole (Server → Backups). **Dilara entscheidet** (Ausgabe). Was danach zu tun ist: `wissen/server-verloren.md`
- 2026-12-12 Claude: Dauerhaft nur eine Live-Maschine, und zwar der Server. Mac und Windows-PC nur für Entwicklung mit `ENABLE_LIVE_TRADING=false`. Dilaras Übergabe schlug dafür noch den Windows-PC vor, da gab es den Server nicht.
- 2026-12-19 Oliver: Der Bot soll künftig auf dem Server laufen, auf Dilaras Mac wird nichts mehr getestet. Umschaltung entscheidet Dilara (Live), Übergabe wie oben.
- 2026-12-27 Olivers Claude: Vor jedem Neustart mit neuem Bot-Code Störungsläufe rechnen (`wissen/replay.md`). Kein Neustart, solange ein schwerer Verstoß ungemeldet bleibt. Entscheidet Dilara.
