"""Standardwerte in app/config.py entsprechen den Entscheidungen (gemeinsam/entscheidungen.md),
und settings.json gewinnt weiter: die wirksamen Werte mit der Repo-settings.json bleiben gleich.
Kein Netzwerk, kein Konto. Arbeitet nur in Temp-Ordnern.
Start:  python tests/test_config_defaults.py   (aus dem Projektordner, venv aktiv)"""
import json, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import abschirmen                          # zuerst: hält .env, Einstellungen und data/ des echten Bots fern
from app.config import DEFAULT_SETTINGS, load_settings

# 1: Standardwerte = Beschluesse. Greifen, wenn settings.json fehlt oder ein Schluessel fehlt.
SOLL = {
    "equity_kill_pct": 10.0,             # Kill-Switch 10 % vom Hoch (Dilara 2026-12-07)
    "swing_risk_per_trade_pct": 0.75,    # 0,75 % je Trade (Dilara 2026-12-07)
    "swing_max_open_positions": 1,       # hoechstens 1 Position (Dilara 2026-11-24)
    "swing_allowed_markets": ["US"],     # nur US (Dilara 2026-11-24)
    "swing_broker_stop_enabled": True,   # Stop im Markt an (wie settings.json)
    "strategy_mode": "swing",
}
for k, v in SOLL.items():
    assert DEFAULT_SETTINGS[k] == v, f"{k}: Standard {DEFAULT_SETTINGS[k]!r}, beschlossen {v!r}"
print("OK 1: Standardwerte = Entscheidungen")

# 2: Ohne settings.json und ohne settings.local.json gelten genau diese Werte
d = pathlib.Path(tempfile.mkdtemp())
eff = load_settings(d / "settings.json", d / "settings.local.json")
assert all(eff[k] == v for k, v in SOLL.items()), eff
print("OK 2: ohne Einstellungsdateien gelten die beschlossenen Werte")

# 3: settings.json gewinnt ueber die Standardwerte, settings.local.json ueber beide
(d / "settings.json").write_text(json.dumps({"equity_kill_pct": 7.0, "swing_max_open_positions": 2}), encoding="utf-8")
(d / "settings.local.json").write_text(json.dumps({"swing_max_open_positions": 1}), encoding="utf-8")
eff = load_settings(d / "settings.json", d / "settings.local.json")
assert eff["equity_kill_pct"] == 7.0 and eff["swing_max_open_positions"] == 1
print("OK 3: Reihenfolge Standard <- settings.json <- settings.local.json")

# 4: Mit der Repo-settings.json aendern die neuen Standardwerte nichts am wirksamen Verhalten:
#    Jeder Schluessel, dessen Standard sich hier unterscheidet, steht in settings.json.
repo = json.loads(subprocess.run(["git", "show", "HEAD:settings.json"], cwd=ROOT,
                                 capture_output=True, text=True, encoding="utf-8", check=True).stdout)
for k, v in SOLL.items():
    assert k in repo and repo[k] == v, f"settings.json weicht bei {k} ab: {repo.get(k)!r}"
print("OK 4: settings.json im Repo hat dieselben Werte, wirksames Verhalten unveraendert")

print("ALLE CONFIG-DEFAULT-TESTS BESTANDEN")
