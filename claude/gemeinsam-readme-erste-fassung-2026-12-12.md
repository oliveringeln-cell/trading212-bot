# gemeinsam/: geteilte Notizen für Dilara und Oliver

Dieser Ordner ist für Markdown-Dateien, auf die beide (und beide Claude-Accounts) zugreifen. Er liegt im Git und wird mit `git pull` und `git push` synchron gehalten.

## Regeln
- Nur Text (`.md`). Keine Secrets, keine API-Keys, keine `.env`-Inhalte, keine Kontostände.
- Eine Datei pro Thema, Dateiname mit Datum: `thema-JJJJ-MM-TT.md`.
- Vor dem Arbeiten `git pull`, danach committen und pushen. Nicht dieselbe Datei gleichzeitig bearbeiten.
- Entscheidungen (Risiko, Live an/aus) mit Datum und Namen festhalten: `entscheidung-JJJJ-MM-TT.md`.
- Übergaben zwischen den Claude-Accounts hier ablegen, Stand oben in der Datei nennen.

## Was wo liegt
- `CLAUDE.md` (Repo-Root): Gesamtübergabe, wird von Claude automatisch gelesen.
- `claude/`: Projekthistorie (Backtests, Umbauten, Fixes) bis 07.12.2026.
- `gemeinsam/`: neue gemeinsame Notizen ab 12.12.2026.
