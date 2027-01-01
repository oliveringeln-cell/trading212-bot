# Generalprobe: das echte Programm gegen ein nachgebautes Trading 212

Stand: 2027-01-01 · Oliver · Code: `sim/generalprobe/` · Tests: `tests/test_generalprobe.py` (Nachbau), `tests/test_generalprobe_regie.py` (Regie)

**Kurz:** Die Probe startet den Bot so, wie er auf dem Server läuft, und spielt ihm in echter Zeit Handelstage mit Störungen vor. Sie braucht kein Konto und keinen Schlüssel. Trading 212 ist dabei gesperrt, statt dessen antwortet ein Server auf dem eigenen Rechner. Vor jedem neuen Stand für das Übungskonto oder den Server einmal laufen lassen, dazu vor jedem Update auf dem Server die Umstiegsprobe.

## Wozu, wenn es schon die Zufallstests gibt?
Die Zufallstests (`tests/nachbau_etf.py`) spielen Tausende Handelstage in Sekunden durch, aber mit einer erfundenen Uhr und ohne das eigentliche Programm. Was dort nicht vorkommt, prüft diese Probe: Programmstart, Dashboard, echte Verbindungen und Zeitgrenzen, der Kursabruf bei Yahoo, Absturz und Neustart, ein Rechner, der einschläft.

## Starten
```
python -m sim.generalprobe --stand origin/main --plan kurz                rund 55 Minuten, zu jeder Tageszeit
python -m sim.generalprobe --stand origin/main --plan tag --ab 08:50      ein Handelstag in echter Zeit, 9 bis 14 Uhr

python -m sim.generalprobe --plan umstieg --von ALT --stand NEU                    rund 14 Minuten: ein Update, während der Bot Stücke hält
python -m sim.generalprobe --plan umstieg --von ALT --stand NEU --daten ORDNER     rund 9 Minuten: Kommt die neue Fassung mit den echten Daten zurecht?
```
**Vor einem Update auf dem Server beide Umstiegsläufe machen, den langen ohne `--daten` und den kurzen mit.** Im kurzen handelt der Bot nicht, alles rund um Kauf und Verkauf zeigt nur der lange. Grün zählt nur, wenn im Ergebnis nicht „Nicht geprüft“ steht.

Auf dem Mac nicht aus dem Ordner starten, in dem der echte Bot läuft, sondern aus einem eigenen Worktree, und mit `nice -n 15` davor.

| Angabe | Bedeutung |
|---|---|
| `--stand` | der Commit oder Branch, der geprüft wird. Er kommt in einen eigenen Ordner, der eigene Arbeitsordner bleibt, wie er ist. Er muss den ETF-Modus kennen: `main` erst nach dem Merge von PR #43, bis dahin `origin/oliver/uebungsbot-stand` |
| `--plan kurz` | bis zu drei Handelstage. Die Uhr des Bots wird verstellt: Er glaubt, es sei 10:02 Uhr an einem der letzten 15 Handelstage. Die Regie nimmt die letzten drei, an denen die Taktik kaufen wollte. Waren es weniger, spielt sie mit der Ersatztaktik `halten_nasdaq` (siehe Grenzen). Die Kurse sind die heutigen |
| `--plan tag` | ein Handelstag in echter Zeit. Geht nur an einem Handelstag und nur vor 9:10 Uhr los. Mit `--bis-abend` läuft er bis 17:40 statt bis 14:10 Uhr |
| `--plan umstieg` | ein Update wie auf dem Server: neue Fassung, zurück auf die alte, wieder vor. `--von` ist der Stand, der bisher läuft, `--stand` der neue. Siehe unten |
| `--daten` | nur bei `umstieg`: ein Ordner mit einer Kopie von `data/` des echten Übungs-Bots. Mit ihr und der echten Uhrzeit geht es los. Das nachgebaute Konto bekommt denselben Bestand und genauso viel Geld. Die Kopie selbst bleibt, wie sie ist |
| `--ab 08:50` | wartet bis zu dieser Uhrzeit, heute oder morgen |
| `--python` | die Python-Umgebung, mit der der Bot später auch läuft |
| `--port` | Port für das Dashboard des Probe-Bots, sonst 8020. 8000 (echter Bot) und 8010 (Übungsbot) lehnt sie ab. Antwortet auf dem Port schon jemand, geht nichts los |
| `--bar` | Startgeld im nachgebauten Konto, sonst 1.000 € |
| `--ziel` | Ordner für das Ergebnis, sonst `data/generalprobe/<Zeit>/` |

Im Ordner liegt danach `bericht.md`, daneben der Ordner des Bots mit Log und Journal. Exit-Code 0 = alles in Ordnung, 1 = Fehler gefunden, 2 = nicht spielbar, weil die Taktik gerade nicht kaufen will und die Ersatztaktik nicht geht.

## Was sie prüft
| Baustein | Erwartet wird |
|---|---|
| erster Kauf | genau eine Order, der Anteil trifft das Ziel, alle Seiten des Dashboards antworten |
| Programm abgewürgt (Stromausfall) | nach 15 Sekunden wieder da, nichts doppelt gekauft |
| Einstellungen im Dashboard speichern, ohne etwas zu ändern | alles bleibt, wie es war |
| Pause, dann Absturz | nach dem Neustart immer noch pausiert |
| Rechner schläft | danach läuft der Bot normal weiter |
| Trading 212 antwortet mit 502, gar nicht, bricht ab oder schickt ein leeres Depot | keine Order, danach normal weiter |
| Mensch verkauft Stücke des Bots, hat selbst keine | der Bot findet den Verkauf, trägt ihn aus und sperrt Käufe |
| Mensch kauft im selben ETF | der Bot meldet unbekannte Stücke und sperrt Käufe, bis sie eingetragen sind |
| Mensch verkauft Stücke des Bots und hat auch eigene | der Bot fragt nach rund 10 Minuten und rät nicht |
| Kill-Switch | alles vom Bot verkauft, nichts vom Menschen, der Bot bleibt nach dem Neustart aus und sagt es |
| nächster Tag: Programm mitten im Kauf abgewürgt (nur `kurz`) | der Bot findet die Order wieder, kein zweiter Kauf |
| nächster Tag: die Antwort auf die Order geht verloren (nur `kurz`) | genau ein Kauf |
| Start am selben Tag nach dem Kill-Switch | kein Kauf mehr an diesem Tag |

Nach jedem Baustein wird verglichen:
- **Journal gegen Konto:** Stücke laut Journal gegen Stücke, die dem Bot im nachgebauten Konto wirklich gehören.
- **Zahl der Orders seit Beginn der Probe.** Jede abgeschickte zählt, auch wenn sie nicht ankam oder abgelehnt wurde. Ein zweiter Kauf fällt so auf, egal wann er kommt.
- **Läuft er wirklich?** Der Status RUNNING genügt nicht. Es muss ein neuer Durchlauf ohne Fehler zu Ende gegangen sein.

## Ergebnisse
| Datum | Bot-Stand | Plan | Ergebnis |
|---|---|---|---|
| 2026-12-29 | `3835d88` (PR #35) | kurz, ein Handelstag | Bot in Ordnung. Vier Prüfungen schlugen an, weil die Regie etwas Falsches erwartete (Mensch mit eigenen Stücken: Da fragt der Bot, statt zu buchen). Seitdem berichtigt |
| 2026-12-29 | `3835d88` (PR #35) | kurz, zwei Handelstage | alles in Ordnung, noch mit den lockeren Prüfungen (siehe unten) |
| 2026-12-30 | `daf02b2` (PR #35) | kurz, drei Handelstage | **alles in Ordnung**, mit den strengen Prüfungen: 72 Prüfungen, 8 Programmstarts, 54 Minuten |
| 2026-12-30 | `17a026c` (PR #35), **Mac** (venv des Live-Bots, Python 3.14, numpy 1.26.4), Dilaras Claude | kurz, drei Handelstage | **alles in Ordnung**, Exit 0: 72 Prüfungen, 8 Programmstarts, 53 Minuten, eigener Worktree, `nice -n 15` |
| 2026-12-30 | `34e0f4a` (PR #43 = `39d020c` + `main`), **Mac** (venv des Live-Bots), Dilaras Claude | kurz, drei Handelstage | **alles in Ordnung**, Exit 0: 72 Prüfungen, 8 Programmstarts, 53 Minuten, eigener Worktree, `nice -n 15` |
| 2026-12-30 | `c0152d3` (PR #30, #35, #36, #38 zusammen, Probe-Merge), Windows | kurz, drei Handelstage | **alles in Ordnung**: 72 Prüfungen, 8 Programmstarts, 54 Minuten |
| 2026-12-30 | `c0152d3`, **Ubuntu 24.04** (Rechner von GitHub, gleiches System wie der Server, Python 3.12) | kurz, drei Handelstage | **alles in Ordnung**: 72 Prüfungen, 8 Programmstarts, 53 Minuten |
| 2026-12-30 | `8acf219` (PR #30, #35, #36, #38, #40 zusammen, Probe-Merge), Windows | kurz, drei Handelstage | **alles in Ordnung**: 72 Prüfungen, 8 Programmstarts, 54 Minuten |
| 2026-12-30 | `abc847a` (wie oben, #35 jetzt mit `4fcce84`), Windows. Gleicher Bot-Code wie `39d020c`, der Stand für den Übungslauf (PR #43) | kurz, drei Handelstage | **alles in Ordnung**: 72 Prüfungen, 8 Programmstarts, 55 Minuten |
| 2026-12-30 | `1cadc76`, `bdaa004` und `d5d6ed8` (wie oben, #35 mit Teil 15, 17 und 18), Windows | kurz, drei Handelstage | dreimal **alles in Ordnung**: je 72 Prüfungen, 8 Programmstarts, 56 Minuten |
| 2026-12-30 | `f5f655a` (wie oben, #35 mit Teil 19), Windows. Gleicher Bot-Code wie `61d7541`, **der fertige Stand von PR #43** | kurz, drei Handelstage | **alles in Ordnung**: 72 Prüfungen, 8 Programmstarts, 56 Minuten |
| 2026-12-30 | `39d020c` (PR #43, Stand vom Morgen), Windows | **ein Handelstag in echter Zeit**, 8:50 bis 14:12 Uhr | **alles in Ordnung**: 54 Prüfungen, 5 Programmstarts. Vor 9:15 kein Handel, Kauf um 9:20 Uhr, danach in fünf Stunden keine einzige unerwünschte Order |

Gemessen in diesen Läufen: Verkauf eines Menschen nach 2 bis 3 Minuten ausgetragen, unbekannte Stücke nach 1 bis 2 Minuten gemeldet, Rückfrage nach 11 Minuten, Kill-Switch fertig nach 10 bis 47 Sekunden. Eine Order ohne Antwort fand der Bot nach einer Minute wieder. Anfragen an Trading 212: rund 4 in der Minute.

## Prüft die Probe selbst richtig?
Ein Prüf-Agent hat ihr am 2026-12-29 absichtlich kaputte Bots vorgesetzt. Mehrere kamen durch: Ein doppelter Kauf gleich nach dem Neustart fiel nicht auf, ein hängender Bot galt als „läuft normal weiter“. Seitdem prüft sie strenger (Liste oben), und dieselben kaputten Bots fallen durch:

| Absichtlicher Fehler | Woran die Probe ihn merkt |
|---|---|
| kauft nach dem Neustart, nach der Pause und bei leer angezeigtem Depot noch einmal nach und bucht es sauber ins Journal | „Orders bisher 2 statt 1“ gleich nach dem ersten Neustart, danach noch zweimal |
| hängt nach dem ersten Kauf für immer, der Status bleibt RUNNING | nach der ersten Störung 180 Sekunden lang kein neuer Durchlauf |
| nach dem Kauf scheitert jeder Durchlauf | nach dem ersten Neustart kein Durchlauf ohne Fehler |
| vergisst die Pause beim Neustart, sendet eine Order ohne Antwort blind noch einmal, der Kill-Switch lässt ein Drittel liegen | alle drei gefunden: nicht mehr pausiert, zwei Orders statt einer, Rest im Depot |

## Umstieg vom alten auf den neuen Stand (ETF-Modus)
So läuft ein Update auf dem Server ab: Der Bot hält Stücke, wird sauber beendet, bekommt den neuen Code in denselben Ordner und startet wieder. Läuft die neue Fassung nicht, holt das Skript auf dem Server von selbst die alte zurück. Genau das spielt `--plan umstieg` durch:
1. Der alte Stand kauft. Dann neue Fassung (vier Minuten lang beobachtet), zurück auf die alte, wieder vor.
2. Nächster Handelstag, der Einsatz sinkt auf 10 %: Die neue Fassung verkauft genau einmal. Danach noch einmal zurück und vor.
3. Kill-Switch, dann beide Fassungen: Der Bot muss aus bleiben.
4. Nächster Handelstag, der Einsatz steigt auf 50 %, jemand drückt auf Start: Die neue Fassung kauft genau einmal. Kennt sie `halten_nasdaq`, gilt an diesem Tag diese Taktik, wie im Fahrplan „Halten“.
5. **Der nächste echte Handelstag, vorab durchgespielt**, mit 10 % Einsatz und den Schlusskursen von jetzt. Das geht nur, wenn diese Kurse schon feststehen: ab 22:15 Uhr, nachts, früh vor 9 Uhr und am Wochenende. Sonst steht ein Hinweis im Bericht. Steht er auch am Wochenende da, fehlt bei Yahoo ein Tag. Danach sieht die Regie noch gut eine Minute zu: Auch nach „alles verkaufen“ muss der Bot weiterlaufen.

Vor den Schritten 2 und 5 startet der Bot nicht neu, nur seine Uhr springt weiter. So läuft es auch auf dem Server: Der Fahrplan stellt um, während der Bot läuft.

Nach jedem Wechsel muss alles sein wie vorher: Journal, Bestand, Ziel, Einstellungen, Not-Aus. Keine Order, keine Kaufsperre, kein Fehler im Log. Der Höchststand für den Not-Aus darf steigen, aber nie über das hinaus, was im Konto ist. Das Ziel für jeden neuen Tag rechnet die Regie selbst nach, mit der Taktik-Datei der neuen Fassung. Kommt die alte Fassung auf ein anderes Ziel, steht das als Hinweis im Bericht: Entweder wurde die Taktik mit Absicht geändert, oder in der Formel steckt ein Fehler. Am Ende müssen die Preise im Journal die sein, zu denen das Konto gehandelt hat.

Mit `--daten` fängt die Probe mit einer Kopie der echten Daten und der echten Uhrzeit an und spielt nur Schritt 1. Abends und am Wochenende handelt der Bot nicht, also fällt dort nur auf, was die neue Fassung mit den Daten falsch macht. Dazu fragt sie das Prüfprogramm `server/uebung_status.py`, nach dem auch der Server entscheidet, ob die neue Fassung bleibt.

| Datum | von → auf | Ergebnis |
|---|---|---|
| 2026-12-31 | `61d7541` (läuft auf dem Server) → `12eb7fc` (alle offenen PRs zusammen: #49, #52, #54, #58, #61 und die ohne Bot-Code) | **alles in Ordnung**, 62 Prüfungen, 8 Minuten |
| 2026-12-31 | dasselbe, mit einer Kopie der Daten vom Server (Stand 2026-12-30, 17:09 Uhr) | **alles in Ordnung**, 24 Prüfungen, 5 Minuten |
| 2026-12-31 | `61d7541` → `f21105e` (dazu #66, #68 und der zweite Fahrplan in #52), schon mit den Verbesserungen nach der Prüfung | **alles in Ordnung**, zweimal lang mit je 63 Prüfungen, einmal mit den Daten vom Server mit 24 |
| 2026-12-31 | dasselbe mit den Schritten 2 bis 5 von oben | **alles in Ordnung**: lang 81 Prüfungen in 14 Minuten, mit den Daten vom Server 29 in 9 Minuten. **Montag, 2027-01-04, vorab gespielt:** Die Taktik will 0 %, der Bot verkauft alles mit einer einzigen Order |
| 2027-01-01 | `61d7541` → `837ce0e` (dazu #63, #67 und #69) | **alles in Ordnung**, 81 Prüfungen |
| 2027-01-01 | `f21105e` → `837ce0e` mit der Ersatztaktik, so als wollte die eigentliche seit Wochen nichts halten | **alles in Ordnung**, 81 Prüfungen. `--plan kurz` geht damit auch: 72 Prüfungen, alles in Ordnung |
| 2027-01-01 | `61d7541` → `e4bf1f8`, jetzt ohne Neustart zwischen den Tagen und mit einem Tag „Halten“ | **alles in Ordnung**, 79 Prüfungen in 16 Minuten. Mit der Ersatztaktik (`f21105e` → `e4bf1f8`) 79 Prüfungen, mit den Daten vom Server 29 in 7 Minuten, alle in Ordnung |

Ein Prüf-Agent hat der Umstiegsprobe am 2026-12-31 fünfzehn absichtlich kaputte Fassungen vorgesetzt. Vier davon merkte sie nicht (kauft nie wieder, bucht den Verkauf zum halben Kurs, bleibt nach drei Minuten stehen, Prüfprogramm des Servers kaputt), eine fünfte nur durch Zufall (rechnet mit dem alten Einsatz weiter). Danach kamen die Schritte 2 bis 5 dazu. Jetzt fällt jede auf, aber nur mit beiden Läufen:

| Was kaputt ist | langer Lauf | kurzer Lauf |
|---|---|---|
| anderes Journal, Stückzahl gerundet, Höchststand für den Not-Aus vergessen oder zu hoch, Kaufsperre angelegt, bleibt nach drei Minuten stehen | gemerkt | gemerkt |
| kauft nach dem Neustart noch einmal, kauft nie wieder, verkauft zu viel, rechnet mit dem alten Einsatz weiter, bucht den Verkauf zum halben Kurs, startet nach dem Kill-Switch wieder, Zustandsdatei für die alte Fassung unlesbar | gemerkt | nicht gemerkt, dort handelt der Bot nicht |
| liest Einsatz und Taktik nur beim Start, plant nur einmal je Start, stolpert nach „alles verkaufen“, sperrt „Halten“ am Übungskonto (vier weitere vom 2027-01-01) | gemerkt, seit der Bot zwischen den Tagen durchläuft | nicht gemerkt |
| handelt auch nachts und am Wochenende | nicht gemerkt, er spielt nur tagsüber | gemerkt |
| das Prüfprogramm des Servers sagt immer „läuft nicht“, das Update käme nie durch | nicht gemerkt, er fragt es nicht | gemerkt |

Außerdem schlug der lange Lauf manchmal bei einem gesunden Bot an: Der hatte schon verkauft, bevor die Regie den Anteil von vorher gelesen hatte. Auch das ist behoben.

Grenzen: Windows statt Ubuntu und nachgebautes Trading 212. Das Update-Skript selbst prüft `server/probe.sh`. Ändert sich `requirements.txt`, braucht `--python` eine Umgebung mit den neuen Paketen. `konto.json` wird nicht mitkopiert, darin steht der Fingerabdruck des echten Kontos.

## Umstieg vom alten auf den neuen Stand (Swing-Modus)
Am 2026-12-30 einmal geprobt, weil der Live-Bot auf dem Mac genau diesen Weg geht. Der alte Stand (`292a022`) lief gegen das nachgebaute Trading 212, wurde beendet, bekam den neuen Code (`f5f655a`) in denselben Ordner und startete wieder. Danach ein zweiter Neustart, zurück auf den alten Stand und wieder vor.

| Fall | Ergebnis |
|---|---|
| Kein offener Trade, so steht das Konto auf dem Mac zurzeit | **alles in Ordnung**, 36 Prüfungen, keine einzige Order |
| Ein offener Trade mit Stop-Order bei Trading 212, die US-Börse ist gerade offen | **alles in Ordnung**, 36 Prüfungen: Der Stop bleibt liegen, kein zweiter kommt dazu |

Nach jedem der fünf Starts wurde verglichen: Programm läuft, Status „läuft“, keine Sperre, alle Seiten des Dashboards antworten, keine neue und keine stornierte Order, gleicher Bestand, gleiches Journal, gleiche Einstellungen. Neu sind nur die Werte für ETF-Modus und Tagesmeldung, die im Swing-Modus nichts tun.

Im Ordner `data/` legt der neue Code `konto.json` (mit Kopie `.bak`), `tagesstart.json` und `equity_guard.json.bak` an. Nicht löschen. Der alte Code stört sich nicht daran, der Rückweg geht also jederzeit.

Grenzen: Windows statt Mac, je Start nur zweieinhalb Minuten, nachgebautes Trading 212.

## Grenzen
- Das nachgebaute Trading 212 antwortet so, wie wir die Schnittstelle gemessen haben (`architektur.md`). Verhält sich die echte anders, merkt es die Probe nicht. Das zeigt erst das Übungskonto.
- Ohne Kauf gibt es nichts zu prüfen. Will die Taktik an weniger als drei der letzten 15 Handelstage kaufen, etwa weil der Nasdaq seit Wochen unter allen Durchschnitten liegt, spielt die Probe mit der Ersatztaktik `halten_nasdaq` und sagt es am Anfang. Der nächste echte Handelstag läuft trotzdem mit der eigentlichen. Lässt er sich gerade nicht vorspielen, steht „Nicht geprüft“ im Ergebnis, denn dann kam die eigentliche nie dran. Abends ab 22:15 Uhr noch einmal. Kennt eine der Fassungen die Ersatztaktik nicht (sie kommt mit PR #54), meldet die Probe „nicht spielbar“ oder schreibt dazu, was nicht geprüft ist.
- Weiter als 15 Handelstage zurück geht es nicht: Der Bot prüft den Kurs am letzten Schluss und fragt dafür nur einen Monat ab.
- Die Sperre von Trading 212 gilt für das Programm selbst, nicht für die kleinen Prozesse, die Kurse abrufen. Die fragen nur Yahoo und bekommen weder die Adresse noch einen Schlüssel.
- Depot und Historie zeigen eine Ausführung hier nach 2 und 4 Sekunden. Im Übungskonto waren es bei der ersten Order höchstens 3 und 4 Sekunden (2026-12-30).
- Nur der ETF-Modus. Der Swing-Modus hat dafür den Replay (`replay.md`).
- Zwischen 9:00 und 9:20 Uhr nicht mit `--plan kurz` starten: Yahoo zeigt dann noch keinen Kurs von heute, und die Probe bricht ab.
- Bei `--plan kurz` ist nur die Uhr des Bots verstellt. Pausen und Zeitgrenzen sind echt.
