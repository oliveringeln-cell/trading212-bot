"""Einmaliger Umstieg: lokale Aenderungen aus settings.json nach settings.local.json.

Hintergrund: Frueher schrieb das Dashboard direkt in die versionierte settings.json.
Seit 2026-12-12 stehen gemeinsame Werte in settings.json (im Repo) und die
Abweichungen eines Rechners in settings.local.json (nicht im Repo).

Aufruf (im Repo-Ordner, Bot vorher beenden):
    python settings_trennen.py              Vorschau: was weicht ab, nichts wird geschrieben
    python settings_trennen.py --schreiben  schreibt settings.local.json und ein Abbild
                                            der wirksamen Werte nach data/settings_vorher.json
    git checkout -- settings.json           (von Hand) settings.json auf den Repo-Stand
    python settings_trennen.py              Pruefung: wirksame Werte gleich wie vorher?

Das Skript loescht nichts und aendert settings.json nie.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys

from app.config import (
    BASE_DIR,
    DATA_DIR,
    DEFAULT_SETTINGS,
    LOCAL_SETTINGS_FILE,
    SETTINGS_FILE,
    load_settings,
    save_json,
)

SNAPSHOT_FILE = DATA_DIR / "settings_vorher.json"

# Diese Werte zeigt das Skript immer an, damit ein Mensch sie mit einem Blick prueft.
WICHTIG = [
    "strategy_mode", "auto_start", "swing_risk_per_trade_pct", "swing_max_open_positions",
    "swing_allowed_markets", "equity_kill_pct", "swing_broker_stop_enabled",
    "swing_broker_stop_offset_pct", "swing_max_position_pct",
]


def repo_settings() -> dict:
    """settings.json so, wie sie im letzten Commit (HEAD) steht."""
    out = subprocess.run(["git", "show", "HEAD:settings.json"], cwd=BASE_DIR,
                         capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def working_settings() -> dict:
    """settings.json so, wie sie gerade auf diesem Rechner liegt."""
    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def with_defaults(values: dict) -> dict:
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    merged.update(values)
    return merged


def show_important(settings: dict) -> None:
    print("Wichtige wirksame Werte:")
    for k in WICHTIG:
        print(f"  {k:32} {json.dumps(settings.get(k), ensure_ascii=False)}")


def plan() -> tuple[dict, dict] | None:
    """Rechnet aus, was nach settings.local.json gehoert. None = nicht moeglich."""
    vorher = with_defaults(working_settings())        # so rechnete der Bot bisher
    basis = with_defaults(repo_settings())            # Standard + Repo-settings.json
    lokal = {k: v for k, v in vorher.items() if k not in basis or basis[k] != v}
    nur_im_repo = [k for k in basis if k not in vorher]
    if nur_im_repo:
        print("ABBRUCH: Diese Schluessel stehen nur in der Repo-Fassung und koennen lokal "
              f"nicht entfernt werden: {nur_im_repo}. Bitte Oliver fragen.")
        return None
    nachher = copy.deepcopy(basis)
    nachher.update(lokal)
    if nachher != vorher:
        print("ABBRUCH: Die wirksamen Werte waeren nachher anders. Bitte Oliver fragen.")
        return None
    return vorher, lokal


def main() -> int:
    schreiben = "--schreiben" in sys.argv[1:]

    if LOCAL_SETTINGS_FILE.exists():
        # Pruefmodus: Umstieg ist schon passiert.
        wirksam = load_settings()
        print(f"{LOCAL_SETTINGS_FILE.name} ist vorhanden.")
        if working_settings() != repo_settings():
            print("HINWEIS: settings.json weicht noch vom Repo ab. Wenn settings.local.json "
                  "geprueft ist: git checkout -- settings.json")
        if SNAPSHOT_FILE.exists():
            with open(SNAPSHOT_FILE, "r", encoding="utf-8") as f:
                vorher = json.load(f)
            if wirksam == vorher:
                print("OK: Wirksame Werte sind genau wie vor dem Umstieg.")
            else:
                diff = sorted(k for k in set(vorher) | set(wirksam) if vorher.get(k) != wirksam.get(k))
                print(f"ACHTUNG: Wirksame Werte weichen vom Stand vor dem Umstieg ab: {diff}")
                show_important(wirksam)
                return 1
        show_important(wirksam)
        if schreiben:
            print("Nichts geschrieben: settings.local.json gibt es schon.")
        return 0

    ergebnis = plan()
    if ergebnis is None:
        return 1
    vorher, lokal = ergebnis
    repo = with_defaults(repo_settings())

    if lokal:
        print(f"Abweichungen dieses Rechners von settings.json im Repo ({len(lokal)}):")
        for k, v in lokal.items():
            print(f"  {k:32} Repo: {json.dumps(repo.get(k), ensure_ascii=False):12} "
                  f"hier: {json.dumps(v, ensure_ascii=False)}")
    else:
        print("Keine Abweichungen: settings.json entspricht dem Repo.")
    show_important(vorher)

    if not schreiben:
        print("\nVorschau, nichts geschrieben. Zum Schreiben: python settings_trennen.py --schreiben")
        return 0

    save_json(SNAPSHOT_FILE, vorher)
    save_json(LOCAL_SETTINGS_FILE, lokal)
    if load_settings() != vorher:   # Gegenprobe mit dem echten Lade-Code des Bots
        print("ACHTUNG: Gegenprobe fehlgeschlagen. Bitte Oliver fragen, Bot nicht starten.")
        return 1
    print(f"\nGeschrieben: {LOCAL_SETTINGS_FILE.name} und data/{SNAPSHOT_FILE.name}. Gegenprobe OK.")
    print("Naechster Schritt (von Hand): git checkout -- settings.json, "
          "danach noch einmal: python settings_trennen.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
