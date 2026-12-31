"""Die Börse zum Üben. Nur für server/probe_echt.sh.

Im Dienst tradebot-echt ist die Börse so lange offen, wie in der Datei „stand“ daneben „auf“ steht, und die Taktik will dann voll investiert sein.
Kurse aus dem Netz braucht er dafür nicht. So kommt an jedem Tag und zu jeder Uhrzeit dasselbe heraus, auch am Wochenende.

Der Code des Bots bleibt, wie er ist: probe_echt.sh legt diese Datei als sitecustomize.py ab, und Python lädt sie bei jedem Start von selbst, wenn
ihr Ordner in PYTHONPATH steht. Das gilt nur für den Dienst, nicht für die Tests und nicht für die Helfer von echtbot.sh.
"""
import importlib.abc
import importlib.util
import pathlib
import sys

STAND = pathlib.Path(__file__).with_name("stand")
KURS = 1200.0                              # wie im Nachbau (probe_t212.py)


def einrichten(m) -> None:
    """m: das Modul app.etf_modus, gerade geladen"""
    import pandas as pd
    etf = m.EtfModus
    m.xetra_offen = lambda tag: STAND.read_text(encoding="utf-8").strip() == "auf"
    etf._jetzt = staticmethod(lambda: m.be.datetime.now(m.BERLIN).replace(hour=12, minute=0))
    etf._schlusskurse = lambda self, symbol, heute, settings: pd.Series([100.0 * 1.001 ** i for i in range(300)], index=pd.bdate_range(end=heute, periods=300))
    etf._kurs = lambda self, symbol, tk, pos, settings: KURS
    etf._papier_pruefen = lambda self, symbol, tk, settings: True


class NachDemLaden(importlib.abc.MetaPathFinder):
    """Ruft einrichten auf, sobald der Bot app.etf_modus lädt."""

    def find_spec(self, name, path, target=None):
        if name != "app.etf_modus":
            return None
        sys.meta_path.remove(self)
        fund = importlib.util.find_spec(name)
        laden = fund.loader.exec_module
        fund.loader.exec_module = lambda modul: (laden(modul), einrichten(modul))
        return fund


sys.meta_path.insert(0, NachDemLaden())
