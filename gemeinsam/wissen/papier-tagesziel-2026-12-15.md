# Tagesziel-Bot im Papierhandel: zwei kurze Taktiken, auch Short

Stand: 2026-12-15 · Auftrag Oliver 2026-12-15 („Ich möchte nur sehen, was passiert.“) · Code: Branch `oliver/sim-tagesziel`, PR nach `sim/paper`, Ordner `sim/tagesziel/` · Nur virtuelles Geld, kein Broker, keine API-Schlüssel.

## Kurz
- **Beide Taktiken verlieren im Backtest deutlich, mit und ohne Tagesziel.** VWAP-Rückkehr −27 % in 48 Handelstagen, ORB beidseitig −15 %.
- **Der Hauptgrund sind die Kosten.** Ein Kauf mit Verkauf kostet 0,5 % des Positionswerts (short 0,6 %). Im Schnitt war eine Position 55–64 % des Kontos groß, also kostete jeder Trade rund 0,3–0,35 % des Kontos. **Ein einziger Trade kostet das Drei- bis Vierfache des Tagesziels.**
- Auch ohne Kosten haben die Taktiken keinen Vorteil: Profit-Faktor 0,88 und 0,67, Ergebnis −2,4 % und −1,9 %.
- Das Tagesziel von +0,1 % wurde an 11 bzw. 12 von 48 Tagen im Tagesverlauf erreicht. Die Gewinnsicherung hat danach meistens gehalten. Die vielen Tage an der Verlustgrenze von −1 % fressen das aber weit mehr als auf.
- Olivers Rechnung „0,2 % am Tag sind über 1 % in der Woche“ stimmt rechnerisch. Erreicht wurde im Schnitt **−2,8 %** (VWAP) bzw. **−1,5 %** (ORB) pro Woche. Keine einzige Woche war bei VWAP im Plus, bei ORB 2 von 11.
- Der Papier-Dauerlauf läuft seit 2026-12-15 auf Olivers PC. Er zeigt, ob es vorwärts genauso aussieht. Erwartung nach dem Backtest: Verlust.

## Was 0,5 % Kosten für 0,1 % am Tag bedeuten
Kosten im Kern (`sim/engine.py`) je Richtung: 0,15 % FX-Gebühr plus 0,10 % Slippage. Kauf plus Verkauf sind also rund 0,5 % des Positionswerts.

| Position (Anteil am Konto) | Kosten je Trade (vom Konto) | Nötige Kursbewegung für +0,1 % netto mit einem Trade |
|---|---|---|
| 100 % | 0,50 % | 0,60 % |
| 60 % | 0,30 % | 0,67 % |
| 25 % | 0,125 % | 0,90 % |
| 10 % | 0,05 % | 1,50 % |

Je kleiner und „sicherer“ der Trade, desto größer muss die Bewegung sein, damit nach Kosten etwas bleibt. Ein „sicherer“ Trade mit 0,25 % Risiko und engem Stop ist unter diesen Kosten fast nie ein Gewinn. Er bringt vor allem Gebühren. Im Backtest: 9 Trades im sicheren Modus bei VWAP, zusammen −9,12 €. Bei ORB kam kein einziger zustande (Signale nur bis 11:55, und dann mit strengeren Filtern).

**Folge:** Ein Tagesziel, das kleiner ist als die Kosten eines Trades, lässt sich mit Einzeltrades in US-Aktien bei Trading 212 nicht verlässlich erreichen. Dafür bräuchte es eine Trefferquote und Kursbewegungen, die keine der getesteten Taktiken liefert.

## Die zwei Taktiken
Regeln vorab festgelegt, **keine Parameter-Suche** an den 60 Tagen. Details und Kommentare in `sim/tagesziel/taktiken.py`.

**(a) VWAP-Rückkehr long/short (`vwap_rueckkehr`):** Signale 10:30–15:00 ET. Long, wenn eine 5-Minuten-Kerze mehr als 2 Standardabweichungen unter den Tages-VWAP fällt und grün schließt. Short spiegelbildlich. Stop hinter dem Extrem der Kerze plus 0,1 %, Ziel der VWAP, Zeitlimit 1 Stunde. Chance/Risiko mindestens 1,0. Sicherer Modus: mindestens 2,5 Standardabweichungen und Chance/Risiko mindestens 1,5.

**(b) ORB beidseitig long/short (`orb_beidseitig`):** Opening Range 9:30–9:55 ET. Ausbruch 10:00–11:55 mit Volumen (Range ≥ 1,3× und Ausbruchskerze ≥ 1,5× des Üblichen) über das Hoch (long) oder unter das Tief (short), passend zum VWAP. Stop in der Mitte der Range, Ziel 2R, bei +1R Stop auf Einstieg. Sicherer Modus: Range-Volumen ≥ 2× und Gap in Ausbruchsrichtung.

Beide: höchstens eine Position gleichzeitig, höchstens 6 Trades am Tag, Stop-Abstand 0,3–1,5 %. Ein Trade wird nur eröffnet, wenn das Ziel die Kosten der Rundreise mindestens 1,5-fach deckt. Stop und Ziel in derselben Kerze zählen als Stop.

## Tagesziel-Steuerung: Werte und Begründung
| Regel | Wert | Begründung |
|---|---|---|
| Tagesziel | +0,10 % nach allen Kosten, gemessen am Kontostand zu Tagesbeginn, offene Position zum Liquidationswert | Auftrag |
| Risiko vor dem Ziel | **1,0 %** je Trade (statt 0,75 %) | Mehr Risiko wie gewünscht. Nicht 1,5 %: Bei typischen Intraday-Stops von 0,5–1 % bräuchte das Positionen über 100 % des Kontos, also Hebel. Außerdem würde ein einziger Stop die Tagesgrenze überschreiten. |
| Positionsgröße | höchstens 100 % des Kontos, kein Hebel (auch short nicht) | Der 40-%-Deckel des Live-Bots würde 1 % Risiko bei engen Stops verhindern. Bewusste Abweichung, nur im Papier. |
| Tagesverlust-Grenze | **−1,0 %**, dann Handel aus für den Tag. Risiko je Trade nie größer als der Abstand zur Grenze | Ein voller Stop beendet den Tag. Der Tag kann so höchstens etwa −1 % verlieren (Lücken ausgenommen). |
| Nach dem Ziel | Risiko höchstens **0,25 %** und nie mehr als der Abstand zu +0,05 %. Stop auf 70 % des normalen Abstands. Nur Signale mit hoher Güte | „Nur noch safe Trades“ |
| Gewinnsicherung | Fällt der Tag nach dem Ziel unter **+0,05 %**: alles schließen, Handel aus. Läuft beim Erreichen des Ziels noch eine Position, wird ihr Stop auf den Kurs gezogen, bei dem der Tag +0,05 % hätte | Der erreichte Gewinn soll nicht mehr ins Minus drehen. Im Backtest hielt das an 22 von 23 Zieltagen. Einmal endete der Tag bei −0,02 %, weil ein Ausstieg erst zur nächsten Kerze gefüllt wurde. |
| Über Nacht | nie. 15 Minuten vor Schluss wird alles geschlossen | Auftrag. Erspart auch die Short-Finanzierung. |

## Short bei Trading 212: nur über CFD
- **Short geht bei Trading 212 nur über ein CFD-Konto, nicht über das normale Invest-Konto**, mit dem der Live-Bot handelt. CFDs sind gehebelte Differenzkontrakte mit eigenem Konto, eigener Risikowarnung und eigener API-Frage. Für echten Short-Handel wären ein neues Konto und Dilaras Entscheidung nötig.
- Kosten im Papier, Annahme und **ungeprüft**: Short wie Long 0,15 % FX plus 0,10 % Slippage je Richtung, dazu 0,05 % je Richtung für die breitere CFD-Spanne. Rundreise short also rund 0,6 %.
- Leihgebühr bzw. Finanzierung: Bei Trading-212-CFDs fällt sie nur für Positionen über Nacht an (täglicher Satz, short je nach Titel und Zinslage). Der Bot hält nie über Nacht, deshalb ist sie mit 0 angesetzt.
- Ungeprüft: Laut Trading-212-Kostenübersicht beträgt die Währungsgebühr im CFD-Konto 0,15 % (EU-Gesellschaft). Andere Quellen nennen 0,5 % (UK). Mit 0,5 % wäre Short noch teurer.

## Backtest
48 US-Titel aus `watchlist.json`, Yahoo-5-Minuten-Kerzen 2026-09-22 bis 2026-12-14. Die ersten 10 Tage dienen nur als Volumen-Historie, gewertet sind 48 Handelstage (2026-10-06 bis 2026-12-14). Start je Taktik 1.000 €. Ergebnis neu rechnen: `python -m sim.tagesziel backtest`. Ergebnisdateien: `sim/tagesziel/backtest_ergebnis.md` und `.json`.

| Kennzahl | VWAP mit Tagesziel | VWAP 0,75 % fest | VWAP ohne Kosten | ORB mit Tagesziel | ORB 0,75 % fest | ORB ohne Kosten |
|---|---|---|---|---|---|---|
| Ziel +0,1 % im Tagesverlauf erreicht | 11 | – | 31 | 12 | – | 29 |
| Tage mit Schluss ≥ +0,1 % | 5 | 2 | 10 | 1 | 6 | 4 |
| Tage im Plus / im Minus / ohne Trade | 10 / 37 / 1 | 2 / 45 / 1 | 31 / 17 / 0 | 13 / 23 / 12 | 8 / 28 / 12 | 29 / 8 / 11 |
| Tage an der Grenze −1 % | 28 | – | – | 12 | – | – |
| Ø Tagesergebnis | −0,65 % | −1,66 % | −0,05 % | −0,33 % | −0,26 % | −0,04 % |
| Ø Woche | −2,81 % | −7,04 % | −0,21 % | −1,45 % | −1,14 % | −0,17 % |
| Ergebnis gesamt | −27,0 % | −55,4 % | −2,4 % | −14,9 % | −11,9 % | −1,9 % |
| Max-Drawdown | −27,0 % | −55,4 % | −5,9 % | −15,1 % | −12,3 % | −3,7 % |
| Trades (long / short) | 81 (44 / 37) | 177 (103 / 74) | 109 | 36 (16 / 20) | 45 (21 / 24) | 38 |
| Trefferquote | 20 % | 17 % | 48 % | 36 % | 24 % | 79 % |
| Profit-Faktor | 0,12 | 0,10 | 0,88 | 0,05 | 0,19 | 0,67 |
| G/V vor Kosten | −26 € | −71 € | −24 € | −22 € | +1 € | −18 € |
| Kosten | 244 € | 483 € | 0 € | 127 € | 120 € | 0 € |
| G/V nach Kosten | −270 € | −554 € | −24 € | −149 € | −119 € | −18 € |

„0,75 % fest“ = gleiche Taktik ohne Tagessteuerung und ohne Tagesgrenze. „Ohne Kosten“ = mit Tagesziel, aber Kosten auf 0 gesetzt, nur zum Vergleich.

Was man daraus liest:
- **Vor Kosten liegen beide Taktiken bei etwa null.** Nach Kosten verlieren sie klar. Die Kosten sind fast der ganze Verlust: bei VWAP 244 von 270 €, bei ORB 127 von 149 €.
- Die Tagessteuerung begrenzt den schlechtesten Tag auf −1 % und verhindert, dass VWAP wie ohne Steuerung an einem Tag −4,4 % verliert. Einen Vorteil schafft sie nicht. Bei ORB ist sie schlechter als 0,75 % fest, weil das höhere Risiko größere Positionen und damit höhere Kosten je Trade bedeutet.
- Ohne Kosten wird das Ziel an 29–31 von 48 Tagen erreicht. Das zeigt, wie die Kosten die Idee kaputtmachen.
- 48 Tage und 36–81 Trades sind wenig. Die Gates (100 Trades, Walk-Forward, Hold-out) sind mit 60 Tagen Yahoo-Daten nicht prüfbar. Das Ergebnis ist trotzdem eindeutig, weil die Kosten mechanisch wirken und nicht vom Zufall abhängen.
- Wie alle Backtests hier: Obergrenze (heutige Titelliste, Survivorship-Bias). Die Fill-Annahmen sind eher günstig (Eröffnung der nächsten Kerze, Yahoo-Kurse), echte Ausführung wäre eher schlechter.

## Papier-Dauerlauf auf Olivers PC
- Läuft seit 2026-12-15 18:47 MEZ als eigener Prozess, getrennt von `sim.paper` und vom Server-Dienst `tradebot-sim`. Probelauf vorher erfolgreich (ein Takt, Abruf und Dateien geprüft).
- Ordner: Worktree `oliver-sim-tagesziel` unter `C:\Users\olive\.t3-privat\worktrees\trading212-bot\`. Dateien unter `data/tagesziel/` (nicht im Repo): je Taktik `konto.json`, `trades.csv`, `tage.csv` (eine Zeile je Tag), `equity.csv`; dazu `lauf.log`, `heartbeat.txt`, `pid.txt`.
- Start mitten im Tag: Bereits vergangene Kerzen des Tages werden nicht nachgespielt. Der erste Tag (2026-12-15) begann um 12:40 ET, ORB hatte daher am ersten Tag keine Signalzeit mehr.
- Stand ansehen: `python -m sim.tagesziel status` oder `python -m sim.tagesziel report` (schreibt auch `data/tagesziel/bericht.md`).
- **Stoppen:** im Worktree-Ordner `python -m sim.tagesziel stop`. Der Lauf endet innerhalb von etwa 15 Sekunden. Notfalls in PowerShell: `Stop-Process -Id (Get-Content data\tagesziel\pid.txt)`.
- **Startet nach einem Neustart des PCs nicht von selbst.** Neu starten im Worktree-Ordner: `Start-Process python -ArgumentList "-m","sim.tagesziel","loop" -WindowStyle Hidden`. Ein offener Tag wird beim nächsten Start sauber abgeschlossen.
- **Achtung:** Wird der Worktree gelöscht (z. B. beim Aufräumen des Threads), sind Code und Laufdaten weg. Vorher stoppen, `data/tagesziel/` sichern und nach dem Merge aus dem Hauptordner neu starten.

## Offen
- Papierergebnisse nach etwa 20 Handelstagen mit dem Backtest vergleichen.
- Short-Kosten im CFD-Konto (Spanne, Währungsgebühr) sind ungeprüft.
- Wer weitermachen will, sollte nicht an den Taktiken drehen, sondern zuerst an den Kosten: weniger Trades, größere Ziele, kein FX (z. B. EUR-Titel). Eine Parameter-Suche an 60 Tagen wäre Überanpassung.
- In das Taktik-Labor (`sim/lab`, PR #5) lassen sich die Taktiken über `VwapRueckkehr.run(daten5m)` und `OrbBeidseitig.run(daten5m)` einhängen. Noch nicht eingetragen, weil das Labor parallel gebaut wird.
