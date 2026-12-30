"""Tests für die Nachrichten aufs Handy (app/notifications.py). Kein Netzwerk: Der Versand ist nachgebaut.
Start:  python tests/test_push.py   (aus dem Projektordner)"""
import io, json, os, pathlib, sys, tempfile, threading, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.notifications as n

ordner = pathlib.Path(tempfile.mkdtemp())
(ordner / "app").mkdir(); (ordner / "data").mkdir()
n.__file__ = str(ordner / "app" / "notifications.py")        # notifications.jsonl landet im Testordner
n.ENV_DATEI = ordner / ".env"
n.platform.system = lambda: "Linux"
os.environ.pop("PUSH_URL", None)
gesendet = []


def fertig():
    for t in threading.enumerate():
        if t is not threading.current_thread():
            t.join(5)


def fake_urlopen(anfrage, timeout, context):
    assert anfrage.get_method() == "POST" and context.verify_mode == n.ssl.CERT_REQUIRED
    gesendet.append((anfrage.full_url, anfrage.data.decode("utf-8")))
    return io.BytesIO()


def protokoll():
    return [json.loads(z) for z in (ordner / "data" / "notifications.jsonl").read_text(encoding="utf-8").splitlines()]


n.urllib.request.urlopen = fake_urlopen

# 1. Ohne Adresse geht nichts raus, die Zeile im Protokoll steht trotzdem.
n.notify("Titel", "Text"); fertig()
assert not gesendet and protokoll()[-1]["message"] == "Text"
(ordner / ".env").write_text("PUSH_URL=\nT212_API_KEY=geheim\n", encoding="utf-8")
n.notify("Titel", "Text"); fertig()
assert not gesendet

# 2. Mit Adresse in der .env: nur die Überschrift, kein Betrag, kein Schlüssel.
(ordner / ".env").write_text("T212_API_KEY=geheim\nPUSH_URL=https://beispiel.invalid/thema\n", encoding="utf-8")
n.notify("Trading212-Bot: Kauf SXRVd_EQ – prüfen", "3 Stück zu 1.490 €, Eigenkapital 4.900 €"); fertig()
assert gesendet == [("https://beispiel.invalid/thema", "Trading212-Bot: Kauf SXRVd_EQ – prüfen")], gesendet
assert "4.900" in protokoll()[-1]["message"], "im Protokoll auf dem Rechner steht alles"

# 3. Der Schalter für das Mac-Popup stellt das Handy nicht ab: Auf dem Server ist er wahrscheinlich aus. Die Umgebungsvariable gewinnt
#    gegen die Datei. Ohne https geht nichts raus.
n.notify("Titel", "Text", enabled=False); fertig()
assert len(gesendet) == 2
os.environ["PUSH_URL"] = "https://andere.invalid/x"
n.notify("Titel", "Text"); fertig()
assert gesendet[-1][0] == "https://andere.invalid/x" and len(gesendet) == 3
os.environ["PUSH_URL"] = "http://andere.invalid/x"
n.notify("Titel", "Text"); fertig()
assert len(gesendet) == 3
os.environ["PUSH_URL"] = "https://andere.invalid/x"


# 4. Dienst hängt oder ist kaputt: Der Bot merkt davon nichts, und die Adresse steht nicht im Log.
def haengt(anfrage, timeout, context):
    time.sleep(1.0)
    raise RuntimeError(f"keine Verbindung zu {anfrage.full_url}")


log = []
n.logger.warning = lambda text, *a, **k: log.append(text % a)
n.urllib.request.urlopen = haengt
start = time.time()
n.notify("Titel", "Text")
assert time.time() - start < 0.5, "notify wartet nicht auf das Netz"
fertig()
assert len(log) == 1 and "andere.invalid" not in log[0], log
print("ALLE TESTS BESTANDEN")
