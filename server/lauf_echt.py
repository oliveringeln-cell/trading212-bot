"""Startet den echten Bot (run.py) mit einer Kontrolle mehr. Macht der Dienst tradebot-echt, nie von Hand.

pruefe_echt.py sieht nur vor dem Start nach. Der Bot liest seine Einstellungen aber in jedem Durchlauf neu. Fehlt settings.local.json dann (gelöscht,
verschoben), gelten die Werte aus settings.json, und das ist der Swing-Modus: Er handelte Aktien mit echtem Geld, auch in Stufe 1.

Deshalb gilt hier bei jedem Lesen dieselbe Prüfung wie vor dem Start. Passt etwas nicht, arbeitet der Bot mit dem letzten guten Stand weiter
(BotEngine._einstellungen), und aufs Handy kommt „Einstellungen fehlerhaft“.

Den letzten guten Stand zeigen dann auch Status, Dashboard und Tagesmeldung. Sonst antwortete er dort nur noch mit „Fehler 500“, und der Wächter
(waechter.py) hielte einen Bot für tot, der weiter handelt.

Und jede Meldung aufs Handy fängt mit ECHTES GELD an. Sonst sähe sie genauso aus wie eine vom Übungs-Bot, der mit Absicht gestört wird.
"""
import pathlib
import runpy
import sys

BOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BOT), str(BOT / "server")]
import app.bot_engine  # noqa: E402
import app.config  # noqa: E402
import app.notifications  # noqa: E402
import pruefe_echt  # noqa: E402

lesen, verschicken = app.config.load_settings, app.notifications._push
letzter_guter: dict = {}


def geprueft() -> dict:
    global letzter_guter
    s = lesen()
    m = pruefe_echt.maengel(app.config.env_settings, s, pruefe_echt.GRENZE.read_text(encoding="utf-8").strip(), app.config.DEFAULT_SETTINGS["etf_ticker"])
    if m:
        raise ValueError("; ".join(m))
    letzter_guter = dict(s)
    return s


def zum_ansehen() -> dict:
    """Für alles außer dem Handel. Den Fehler verschweigt das nicht: Der Handel meldet ihn, und im Status steht er als „Letzter Fehler“."""
    try:
        return geprueft()
    except Exception:
        if not letzter_guter:
            raise
        return dict(letzter_guter)


class Handel(app.bot_engine.BotEngine):
    """Nur der Handel muss den Fehler sehen: Dann meldet er ihn und kauft nichts mehr."""

    def __init__(self, **k):
        super().__init__(**{**k, "settings_getter": geprueft})


def mit_namen(url: str, titel: str) -> None:
    verschicken(url, titel.replace("Trading212-Bot", "ECHTES GELD", 1))


def einhaengen() -> None:
    """Muss geschehen, bevor app.main geladen wird, denn dort steht „from app.config import load_settings“ und „from app.bot_engine import BotEngine“."""
    app.config.load_settings = zum_ansehen
    app.bot_engine.BotEngine = Handel
    app.notifications._push = mit_namen


if __name__ == "__main__":
    einhaengen()
    runpy.run_path(str(BOT / "run.py"), run_name="__main__")
