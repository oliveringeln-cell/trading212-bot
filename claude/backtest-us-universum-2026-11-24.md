# Test: erweitertes US-Universum (2026-11-24)

Setup: Swing-Strategie unverändert, markets=US, maxpos=1, Konto 87 €, Daten 2017-06 bis heute, Kosten wie bisher.
Universum: 89 → 239 Watchlist-Einträge (+150 liquide US-Aktien, S&P-500/Nasdaq-Large-Caps). Survivorship-Bias: heutiges Universum = Obergrenze.

| Variante | Trades | Profit-Faktor | Erwartung/Trade | Konto | Max-DD |
|---|---|---|---|---|---|
| Aktuelle Watchlist (US) | 160 | 1,26 | +0,17 R | +11,7 % | −15,9 % |
| Erweitert (+150 US) | 196 | 1,08 | +0,11 R | +4,8 % | −10,9 % |

Ergebnis: nur +22 % mehr Trades (bei maxpos=1 blockiert eine offene Position ~10 Tage lang alle weiteren Signale), dafür deutlich schlechtere Qualität. Nicht live übernehmen. watchlist.json im Bot-Ordner unverändert.

Folgerung: Trade-Anzahl ist durch 1 Position begrenzt, nicht durch das Universum. Mehr Trades ohne Edge-Verlust gibt es mit dieser Strategie nicht. Nächste Hebel (ungetestet): Pullback-Variante mit kürzerer Haltedauer, höhere Kapitalbasis mit 2 Positionen.
