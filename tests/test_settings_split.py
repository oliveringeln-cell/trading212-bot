"""Tests fuer die Trennung settings.json (gemeinsam, im Repo) / settings.local.json (je Rechner).
Zeigt: gleiche wirksame Werte vor und nach der Umstellung, auch ohne lokale Datei.
Kein Netzwerk, kein Konto. Arbeitet nur in Temp-Ordnern, die echte settings.json bleibt unberuehrt.
Start:  python tests/test_settings_split.py   (aus dem Projektordner, venv aktiv)"""
import copy, json, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
import app.config as cfg
from app.config import DEFAULT_SETTINGS, load_settings, save_settings

REPO_SETTINGS = json.loads(subprocess.run(
    ["git", "show", "HEAD:settings.json"], cwd=ROOT, capture_output=True, text=True,
    encoding="utf-8", check=True).stdout)


def old_load_settings(path: pathlib.Path) -> dict:
    """So rechnete der Bot VOR der Umstellung (nachgebaut, ohne das Zurueckschreiben):
    fehlt die Datei: DEFAULT_SETTINGS, sonst Datei + fehlende Schluessel aus DEFAULT_SETTINGS."""
    if not path.exists():
        return copy.deepcopy(DEFAULT_SETTINGS)
    s = json.loads(path.read_text(encoding="utf-8"))
    for k, v in DEFAULT_SETTINGS.items():
        s.setdefault(k, v)
    return s


def tmpdir() -> pathlib.Path:
    return pathlib.Path(tempfile.mkdtemp())


def write(path, data):
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# 1: Repo-settings.json ohne lokale Datei -> exakt die alten wirksamen Werte
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
write(shared, REPO_SETTINGS)
before = shared.read_bytes()
assert load_settings(shared, local) == old_load_settings(shared)
assert shared.read_bytes() == before, "load_settings darf settings.json nie beschreiben"
assert not local.exists(), "load_settings darf keine lokale Datei anlegen"
eff = load_settings(shared, local)
for k, v in {"swing_risk_per_trade_pct": 0.75, "equity_kill_pct": 10.0, "swing_broker_stop_enabled": True,
             "swing_max_open_positions": 1, "swing_allowed_markets": ["US"], "strategy_mode": "swing"}.items():
    assert eff[k] == v, (k, eff[k])
print("OK 1: ohne settings.local.json gelten die Repo-Werte unveraendert (Risiko 0.75, Kill 10, Broker-Stop an)")

# 2: Fehlende Schluessel in settings.json -> aus DEFAULT im Speicher, Datei bleibt unveraendert
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
partial = {k: v for k, v in REPO_SETTINGS.items() if k != "swing_trail_atr"}
write(shared, partial); before = shared.read_bytes()
assert load_settings(shared, local) == old_load_settings(shared)
assert shared.read_bytes() == before
print("OK 2: fehlender Schluessel kommt aus dem Code-Standard, settings.json wird nicht mehr nachgetragen")

# 3: Weder settings.json noch lokale Datei -> wie frueher DEFAULT_SETTINGS, aber keine Datei wird angelegt
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
assert load_settings(shared, local) == DEFAULT_SETTINGS
assert not shared.exists() and not local.exists()
print("OK 3: ohne beide Dateien dieselben Werte wie frueher, es wird nichts angelegt")

# 4: Mac-Umstieg: per Dashboard veraenderte settings.json -> Abweichungen nach lokal, dann Repo-Stand
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
mac = copy.deepcopy(REPO_SETTINGS)
mac.update({"swing_max_chase_atr": 0.8, "desktop_notifications_enabled": False, "neuer_schluessel": 1})
write(shared, mac)
vorher = old_load_settings(shared)
# Basis fuer die Abweichungen ist die Repo-Fassung (nach git checkout -- settings.json):
repo_file = d / "repo_settings.json"; write(repo_file, REPO_SETTINGS)
lokal = cfg.local_differences(vorher, shared_file=repo_file)
assert lokal == {"swing_max_chase_atr": 0.8, "desktop_notifications_enabled": False, "neuer_schluessel": 1}, lokal
write(local, lokal)
assert load_settings(shared, local) == vorher            # vor git checkout
write(shared, REPO_SETTINGS)                              # = git checkout -- settings.json
assert load_settings(shared, local) == vorher            # nach git checkout
print("OK 4: Mac-Umstieg: nur echte Abweichungen landen lokal, wirksame Werte vorher == nachher")

# 5: Server: nur auto_start=false lokal, alles andere wie im Repo
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
write(shared, REPO_SETTINGS); write(local, {"auto_start": False})
eff = load_settings(shared, local)
assert eff["auto_start"] is False
assert {k: v for k, v in eff.items() if k != "auto_start"} == \
       {k: v for k, v in old_load_settings(shared).items() if k != "auto_start"}
print("OK 5: Server: auto_start=false aus settings.local.json, sonst Repo-Werte")

# 6: Dashboard speichert ueber die echte API-Funktion -> nur lokal, nur die Aenderung
import app.main as main
from app.schemas import SettingsUpdate
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
write(shared, REPO_SETTINGS); before = shared.read_bytes()
orig = (cfg.SETTINGS_FILE, cfg.LOCAL_SETTINGS_FILE)
cfg.SETTINGS_FILE, cfg.LOCAL_SETTINGS_FILE = shared, local
try:
    result = main.api_update_settings(SettingsUpdate(poll_interval_seconds=90))
    assert shared.read_bytes() == before, "Dashboard darf settings.json nicht beschreiben"
    assert json.loads(local.read_text(encoding="utf-8")) == {"poll_interval_seconds": 90}
    assert main.api_get_settings() == result and result["poll_interval_seconds"] == 90
    # zurueck auf den Repo-Wert -> Schluessel verschwindet aus der lokalen Datei
    main.api_update_settings(SettingsUpdate(poll_interval_seconds=REPO_SETTINGS["poll_interval_seconds"]))
    assert json.loads(local.read_text(encoding="utf-8")) == {}
    assert main.api_get_settings() == old_load_settings(shared)
finally:
    cfg.SETTINGS_FILE, cfg.LOCAL_SETTINGS_FILE = orig
print("OK 6: Dashboard schreibt nur settings.local.json und nur Abweichungen; settings.json bleibt byte-gleich")

# 7: Umstiegs-Skript rechnet dasselbe wie Test 4 und bricht bei Unstimmigkeit ab
import settings_trennen as st
st.working_settings = lambda: mac
st.repo_settings = lambda: copy.deepcopy(REPO_SETTINGS)
v, l = st.plan()
assert v == vorher and l == lokal
st.repo_settings = lambda: {**REPO_SETTINGS, "nur_im_repo": 5}
assert st.plan() is None
print("OK 7: settings_trennen.py: gleiche Abweichungen wie Test 4, bricht ab, wenn es nicht verlustfrei geht")

# 8: Kaputte lokale Datei -> Fehler statt stillem Rueckfall (die Bot-Schleife faengt ihn je Zyklus ab)
d = tmpdir(); shared, local = d / "settings.json", d / "settings.local.json"
write(shared, REPO_SETTINGS); local.write_text("{kaputt", encoding="utf-8")
try:
    load_settings(shared, local); raise AssertionError("haette scheitern muessen")
except json.JSONDecodeError:
    pass
print("OK 8: kaputte settings.local.json -> Fehler, kein stiller Rueckfall auf andere Werte")

print("ALLE SETTINGS-TESTS BESTANDEN")
