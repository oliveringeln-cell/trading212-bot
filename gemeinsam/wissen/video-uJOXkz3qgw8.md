# Video: „I put ChatGPT, Claude, Gemini and Grok in a Trading Tournament“

Stand: 2026-12-18 · Auftrag Oliver · Quelle: https://www.youtube.com/watch?v=uJOXkz3qgw8 (Kanal Revelio Trading, 2026-12-04, 19:26 Min., rund 140.000 Aufrufe) · Code und Zahlen: https://github.com/Revelio-Trading/ai-trading-contest (`README.md`, `RESULTS.md`)
Plan daraus: `../entwuerfe/gameplan-3-tage-2026-12-18.md`

## Was erfasst wurde
- Transkript: englische Original-Untertitel, vollständig. Deutsche Untertitel nicht geladen (YouTube: HTTP 429), für den Inhalt nicht nötig.
- Beschreibung mit allen Links: Sponsor Hostinger (Affiliate-Link, Rabattcode), Code der vier Strategien (GitHub, frei), Prompt für „Hermes“ (Werbeprodukt des Sponsors). `README.md` und `RESULTS.md` des Repos gelesen, den Strategie-Code nicht.
- Kommentare: 260 von rund 360 (160 oben, 100 Antworten), nach „Top“ sortiert. Alle gelesen.
- Rohdaten nur lokal in Olivers Temp-Ordner, nicht im Repo.

## Was das Video behauptet
Vier KIs bauen je eine Strategie auf Kursen 2012–2020 („Training“) und werden auf 2021 bis 27.11.2026 („ungesehen“) bewertet, nach **Calmar** (Jahresrendite geteilt durch größten Drawdown). Start 10.000 $, Kosten eingerechnet, keine Slippage. 42 Märkte zur Wahl, fast alles CFDs mit Hebel bis 1:30.

| KI | Strategie | Markt | Ungesehen: Rendite/Jahr (≈ Monat) | Max-DD | Calmar | Trades | Hebel |
|---|---|---|---|---|---|---|---|
| Claude (1.) | Uhrzeit und Kalender: USDJPY kaufen 9:30 Tokio an „Gotobi“-Tagen (5., 10., 15. …), um 9:55 (Tokio-Fixing) drehen auf Short bis 10:30. Täglich EURUSD short 9:00–13:00 London. Stop 0,5 % bzw. 1 % | Forex | +34,7 % (≈ 2,5 %) | 22,7 % | 1,53 | 2.039 | ja, rund 17:1 (1,7 Lots je 10.000 $) |
| Claude, eigene Größe | dieselbe | Forex | +14,7 % (≈ 1,15 %) | 10,3 % | 1,43 | – | weniger |
| Grok (2.) | Nasdaq-100-ETF (QQQ) in drei Dritteln: je ein Drittel investiert, solange über SMA50, SMA150, SMA200. Kein Stop, kein Short | QQQ, Tageskerzen | +13,2 % (≈ 1,0 %) | 14,3 % | 0,92 | 130 | nein |
| Gemini (3.) | Dip kaufen: Tag schließt im untersten Fünftel der Spanne → Kauf, Verkauf bei Schluss in oberer Hälfte oder nach 2 Tagen (wie unser IBS). Gold umgekehrt (Stärke kaufen) | S&P 500, Nikkei, Gold (CFD) | +43,9 % (≈ 3,1 %) | 55,9 % | 0,79 | 713 | ja, rund 2,3-fach |
| S&P 500 halten (4.) | – | Index | +11,9 % (≈ 0,9 %) | 25,3 % | 0,47 | – | nein |
| ChatGPT (5.) | Opening-Range-Breakout, 30 Min., Ausstieg nach 2,5 Std. | S&P 500, DAX (CFD) | +13,0 % | 38,8 % | 0,34 | 619 | ja |

Belege und Lücken:
- **Beleg:** Backtest mit offenem Code (`judge.py`, Füllung zur nächsten Eröffnung, Stops pessimistisch bei Gaps, Test gegen Blick in die Zukunft durch Abschneiden der Daten). **Kein Live- oder Papierergebnis.**
- **Kosten der Sieger sind winzig:** Forex 0,1 Pip Spread plus 3,50 $ je Lot für die Rundreise, also rund **0,005 % je Rundreise**. Index-CFDs 0,003–0,006 % Spread. Unsere Kosten: **rund 0,5 % je Rundreise, also etwa 100-mal mehr.** Laut Repo verliert Claudes Strategie schon bei etwa 4-fachen Kosten ihren Vorteil.
- Die Positionsgröße von Claude, Gemini und ChatGPT wurde nachträglich so skaliert, dass der Trainings-Drawdown dem des S&P 500 entspricht (34 %). Die Renditen der Tabelle sind also gehebelt.
- Preisdaten liegen nicht im Repo (Dukascopy, Yahoo). Ergebnisse nicht nachprüfbar ohne eigene Daten.
- Ein Teil von Claudes Strategie (welcher, steht nicht im Repo) hat 2022 aufgehört zu funktionieren, der Schalter hat ihn pausiert.

Werbung und Hype: Etwa 1,5 Minuten Sponsor (Hostinger „Managed Hermes“, KI-Agent zum Strategiebauen, Affiliate-Link, Black-Friday-Rabatt). Dazu Inszenierung mit „Drohungen“ an die KIs und gespielten Sticheleien. Der Kanal selbst ist vergleichsweise nüchtern (Warnhinweise, Calmar statt Endbetrag, Kostenstress-Test, Hinweis auf Alpha-Zerfall). Ein kostenloser Kurs ist für Januar angekündigt.

## Was die Kommentare sagen
- **Datenleck durch das Training (häufigste Kritik, berechtigt):** Die Modelle kennen die Jahre 2021–2026 aus Texten. „Ungesehen“ ist nur der Kurs, nicht die Welt. Mehrere verlangen einen echten Vorwärtstest. Der Kanal hält dagegen: Claude handelt untertags und der Short-Teil verdiente mehr als der Long-Teil, Rückschau-Wissen hätte eher „USDJPY kaufen und halten“ ergeben. Plausibel, aber kein Beweis.
- **Ein Lauf je KI:** Dieselbe Aufgabe ein zweites Mal ergäbe andere Strategien. Ergebnis ist eher Anekdote als Rangliste.
- **Hebel:** 1,7 Lots je 10.000 $ = rund 17:1 (Kommentar, rechnerisch richtig). Für kleine Konten erst Mindestgröße und Marge prüfen (Kanal stimmt zu).
- **Steuern fehlen:** Viele kurze Trades sind steuerlich schlechter als Halten (US-Sicht). Für uns: Steuern sind in keinem unserer Backtests drin, ungeprüft wie stark das zählt.
- **Calmar statt Endbetrag:** Viele finden Gemini (mehr Geld) besser. Kanal: Mit höherem Calmar kann man größer handeln und kommt bei gleichem Drawdown weiter. Gilt nur mit Hebel.
- **Gegenproben ohne Beleg:** „Habe Claudes Strategie nachgebaut und verloren“, „zwei Monate getestet, EUR verlor 4.000 $“. Kanal widerspricht mit eigenen Zahlen. Beides ungeprüft. Ein Kommentar behauptet, Calmar sei 1,43 statt 1,53: falsch, 1,43 ist die Sharpe-Ratio.
- **Beta nahe null ist auch ohne Index-Schlagen wertvoll** (Kommentar, Kanal stimmt zu).
- **Alpha-Zerfall:** Gotobi- und Fixing-Effekt sind bekannt (Studie Ito/Yamada „Was the Forex Fixing Fixed?“). Mögliche Ursache des Nachlassens: andere kaufen früher.
- **Daten:** Kanal nutzt kostenlose 1-Minuten-Daten von Dukascopy (Forex, Indizes, Gold).
- Rest: Lob, Wünsche nach Teil 2, Fragen zu Kursen, ein paar Werbe- und Fantasieangebote („40–55 % pro Monat“, Bot „zum Verkauf“). Ohne Substanz.

## Lehren für unseren Bot
Rahmen: Trading 212 Invest, kleines Konto, nur Long, kein Hebel, kein Short (Grundsatz in `../entscheidungen.md`), US-Aktien mit 0,15 % FX je Richtung, 0,75 % Risiko, Kill-Switch 10 %, Gates aus `strategie.md`.

| # | Lehre | Urteil | Grund |
|---|---|---|---|
| 1 | **Kosten entscheiden, nicht die Idee.** Alle Gewinner handeln Märkte mit 0,003–0,006 % Kosten. Wir zahlen rund 0,5 %. Claudes Vorteil stirbt schon bei 4-fachen Kosten | **übernehmen** | Bestätigt unseren Befund vom 2026-12-15 von außen. Jede neue Taktik zuerst gegen die Frage prüfen: Wie groß ist der Gewinn je Trade vor Kosten im Verhältnis zu 0,5 %? |
| 2 | **Kosten-Stresstest:** jedes Ergebnis auch mit doppelten und vierfachen Kosten rechnen und die Kosten nennen, bei denen der Vorteil verschwindet | **übernehmen** | Billig, im Taktik-Labor schnell gebaut, macht unsere Kostenfrage messbar |
| 3 | **Wenig Trades auf breiten Index-ETFs mit Trendfilter** (Grok): gleiche Rendite wie Halten, halber Drawdown, kein Hebel, rund 20 Trades im Jahr | **testen** | Passt zu Invest-Konto, Long, wenig Kosten. Mit einem EUR-ETF entfällt die FX-Gebühr. Mit 0,5 % je Rundreise kosten rund 22 Wechsel im Jahr grob 7 % (Original: ganze Position neu) bzw. 3–4 % (nur das Drittel) im Jahr (Schätzung, ungeprüft). Index statt Einzeltitel beseitigt auch unseren Survivorship-Bias. Aber: rund 1 % pro Monat, also weit unter 3 %. Ob passende UCITS-ETFs bei Trading 212 handelbar sind und welcher Spread gilt, ist ungeprüft |
| 4 | **Dip kaufen am Index** (Gemini, dieselbe Idee wie unser IBS-Reversal) | **testen** | Unser IBS auf Einzelaktien scheiterte, weil der Gewinn je Trade kleiner war als 0,5 % Kosten. Auf einem EUR-Index-ETF mit wenig Spread könnte er tragen. Ohne Hebel bleibt nur ein Bruchteil der 44 % im Jahr (grob durch 2,3, ungeprüft). Zählt als neue Variante der IBS-Familie |
| 5 | **Abschalter gegen Alpha-Zerfall:** jede Taktik führt ein Schattenbuch (was hätte sie gemacht, auch wenn sie nicht handelt). Ist die Summe der letzten rund 2 Jahre negativ, pausiert sie, bis es wieder positiv ist | **testen** | Unser Papierhandel ist schon so ein Schattenbuch. Im Backtest des Swing-Pullbacks prüfen, ob der Schalter 2021–2024 die Verlustjahre abgefangen hätte. Erst danach als Vorschlag für den Live-Bot. Wirkt langsam (rund 140 Signale), kein Ersatz für den Kill-Switch |
| 6 | **Ehrliche Trennung Training / ungesehen**, Daten danach physisch wegnehmen, **Blick-in-die-Zukunft-Test** (Daten an drei Stellen abschneiden, gleiche Aufträge?) | **übernehmen** | Wir haben Hold-out, aber keinen automatischen Test auf versehentlichen Zukunftsblick. Als Test ins Taktik-Labor |
| 7 | **Calmar und Vergleich mit dem passenden Index** im Bericht | **übernehmen** | Wir vergleichen schon mit dem S&P 500. Calmar zusätzlich ausweisen, weil unsere Grenze der Drawdown ist (Kill-Switch 10 %), nicht die Rendite |
| 8 | **3 % pro Monat** erreicht im Video nur Gemini, mit rund 2,3-fachem Hebel und 56 % Drawdown | **übernehmen als Einordnung** | Ohne Hebel liegt keine der vier Strategien über rund 1,2 % pro Monat. Mit unserem Kill-Switch von 10 % wäre Gemini nach wenigen Wochen gestoppt. Stärkt die offene Leitungsfrage zum Ziel (`../organisation.md`) |
| 9 | Forex-Uhrzeit-Strategie (Claude) nachbauen | **verwerfen** | Forex gibt es bei Trading 212 nur über CFD (Hebel, eigenes Konto, Short). Widerspricht „kein Short“ und dem Invest-Konto. Die CFD-Kosten bei Trading 212 sind ungeprüft und vermutlich weit über 4-fach. Neuer Markt wäre Dilaras Entscheidung |
| 10 | Opening-Range-Breakout (ChatGPT) | **verwerfen** | Letzter Platz, seit Mitte 2025 kaputt. Unser ORB-RVOL (0 Treffer in 12 Trades) und ORB beidseitig (PF 0,05) zeigen dasselbe |
| 11 | KI-Agent beim Sponsor (Hermes) zum Strategiebauen | **verwerfen** | Werbung. Wir haben mit T3 und dem Taktik-Labor schon dieselbe Arbeitsweise |
| 12 | Mehrere KIs dieselbe Aufgabe lösen lassen und vergleichen | **testen, später** | Kanal: lohnt beim Ideenfinden, nicht beim Umsetzen klarer Regeln. Bei uns machen das schon die vier Sub-Agents der Taktik-Auswahl. Nur sinnvoll, wenn danach jede Idee durch dieselben Gates geht |
| 13 | Kostenlose 1-Minuten-Daten von Dukascopy | **testen, nur falls Alpaca hakt** | Deckt Indizes und Forex, für US-Einzelaktien ungeprüft. Alpaca bleibt der geplante Weg |
| 14 | Steuern | **ungeprüft, offen** | In keinem unserer Backtests. Für den Vergleich „Taktik gegen ETF halten“ wichtig, weil Halten Steuer aufschiebt |

## Kurz für die Leitung
- Das Video bestätigt unseren Befund: Der Gewinner verdient pro Trade sehr wenig und lebt von winzigen Kosten und Hebel. Unter unseren Kosten von 0,5 % je Rundreise wären Claude, Gemini und ChatGPT nicht profitabel. Grok verträgt sie am ehesten: Im Original wird bei jedem Wechsel die ganze Position neu gekauft, das kostet bei uns grob 7 % im Jahr. Wird nur das wechselnde Drittel gehandelt, sind es grob 3–4 %, mit einem EUR-ETF ohne FX deutlich weniger (Schätzung aus der Code-Analyse, ungeprüft).
- Für uns übertragbar ist der Weg „weniger Trades, billige Instrumente (EUR-Index-ETF), Trendfilter, Abschalter“. Das bringt nach dem Video etwa 1 % pro Monat bei kleinem Drawdown, nicht 3 %.
- 3 % pro Monat gibt es im Video nur mit Hebel und 56 % Drawdown. Das passt nicht zu 0,75 % Risiko und 10 % Kill-Switch.
