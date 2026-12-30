"""Schirmt die Tests vom echten Bot ab. Selbst kein Test, nur eine Zeile vor dem ersten „import app…“:

    import abschirmen

Warum: Vor einem Neustart laufen die Tests auch im Ordner des Live-Bots. Dort liegen seine .env (echte Schlüssel, Live-Handel an), seine
Einstellungen und seine Daten. Am 30.12.2026 übernahmen die Tests auf dem Mac „live“ aus der .env, fünf wurden rot, und Fehler, die sie
absichtlich auslösen, standen im echten Log. Mit dieser Zeile gilt:

  .env                  zählt nicht: keine Schlüssel, Übungskonto, kein Live-Handel, keine Nachricht aufs Handy, kein Popup auf dem Mac.
  settings.local.json   zählt nicht, watchlist.json auch nicht. settings.json schon, die kommt aus dem Repo und ist überall gleich.
  data/                 ist ein leerer Wegwerf-Ordner, der am Ende verschwindet.

Braucht ein Test etwas anderes, stellt er es danach selbst ein. Ob die Zeile überall steht und wirkt, prüft test_abgeschirmt.py.
"""
import atexit
import logging
import os
import pathlib
import shutil
import sys
import tempfile
from types import SimpleNamespace

schon_geladen = sorted(name for name in sys.modules if name.startswith("app.") and name != "app.config")
if schon_geladen:
    raise RuntimeError(f"import abschirmen kommt zu spät, geladen ist schon: {', '.join(schon_geladen)}")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import app.config as config
import app.notifications as meldungen

for name, feld in config.EnvSettings.model_fields.items():
    os.environ[feld.alias] = str(feld.default)            # für Programme, die ein Test startet: Die Umgebung geht vor der .env. (Windows gibt
                                                          # leere Werte nicht weiter. Dort sähen sie noch die Schlüssel, aber nie „live“)
    setattr(config.env_settings, name, feld.default)      # für diesen Prozess, er hat die .env gerade schon gelesen
os.environ.pop("PUSH_URL", None)

ORDNER = pathlib.Path(tempfile.mkdtemp(prefix="bot-test-daten-")).resolve()
(ORDNER / "data").mkdir()
config.DATA_DIR = ORDNER / "data"
config.JOURNAL_DB_FILE = config.DATA_DIR / "journal.db"
config.LOCAL_SETTINGS_FILE = ORDNER / "settings.local.json"             # gibt es nicht, also keine Abweichungen
config.WATCHLIST_FILE = ORDNER / "watchlist.json"                       # gibt es nicht, also die Standardliste

meldungen.ENV_DATEI = ORDNER / ".env"                                   # gibt es nicht, also keine Adresse fürs Handy
meldungen.__file__ = str(ORDNER / "app" / "notifications.py")           # daraus bildet notify() den Ort von data/notifications.jsonl
meldungen.platform = SimpleNamespace(system=lambda: "Test")             # sonst käme auf dem Mac ein Popup je Meldung


@atexit.register
def _wegwerfen() -> None:
    logging.shutdown()                                                  # schließt bot.log, sonst lässt sich der Ordner unter Windows nicht löschen
    shutil.rmtree(ORDNER, ignore_errors=True)
