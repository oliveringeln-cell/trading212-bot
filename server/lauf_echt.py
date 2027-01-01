"""Startet den echten Bot (run.py) mit einer Kontrolle mehr. Macht der Dienst tradebot-echt, nie von Hand.

pruefe_echt.py sieht nur vor dem Start nach. Der Bot liest seine Einstellungen aber in jedem Durchlauf neu. Fehlt settings.local.json dann (gelöscht,
verschoben), gelten die Werte aus settings.json, und das ist der Swing-Modus: Er handelte Aktien mit echtem Geld, auch in Stufe 1.

Deshalb gilt hier bei jedem Lesen dieselbe Prüfung wie vor dem Start. Passt etwas nicht, arbeitet der Bot mit dem letzten guten Stand weiter
(BotEngine._einstellungen), und aufs Handy kommt „Einstellungen fehlerhaft“.
"""
import pathlib
import runpy
import sys

BOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BOT), str(BOT / "server")]
import app.config  # noqa: E402
import pruefe_echt  # noqa: E402

lesen = app.config.load_settings


def geprueft() -> dict:
    s = lesen()
    m = pruefe_echt.maengel(app.config.env_settings, s, pruefe_echt.GRENZE.read_text(encoding="utf-8").strip(), app.config.DEFAULT_SETTINGS["etf_ticker"])
    if m:
        raise ValueError("; ".join(m))
    return s


if __name__ == "__main__":
    app.config.load_settings = geprueft                 # bevor app.main geladen wird, denn dort steht „from app.config import load_settings“
    runpy.run_path(str(BOT / "run.py"), run_name="__main__")
