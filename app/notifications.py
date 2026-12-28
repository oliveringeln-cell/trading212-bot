"""
Benachrichtigungen für wichtige Bot-Ereignisse: Kauf, Verkauf, Kill-Switch-Auslösung, Daily-Drawdown-Limit erreicht, Fehler.

  - Immer:  eine Zeile in data/notifications.jsonl.
  - macOS:  Popup auf dem Desktop.
  - Handy:  nur wenn PUSH_URL in der .env steht (z. B. https://ntfy.sh/<geheimes Thema>, für den Server ohne Bildschirm).
            Unabhängig vom Schalter `desktop_notifications_enabled`, der gilt nur für das Popup.
            Verschickt wird NUR die Überschrift, nie Stückzahlen, Beträge oder Kontostände: Der Dienst gehört einem Fremden.

Falls die Benachrichtigungen bei dir nicht ankommen, obwohl macOS läuft:
  1. Systemeinstellungen -> Benachrichtigungen -> prüfen, ob "Terminal" bzw.
     "Script Editor" / "osascript" erlaubt ist und nicht auf "Keine" steht.
  2. Fokus/Nicht-stören-Modus in der Menüleiste (Mond-Symbol) ausschalten.
  3. Direkt im Terminal testen (unabhängig vom Bot):
     osascript -e 'display notification "Testnachricht" with title "Test"'
     Kommt die nicht an, ist es ein macOS-Einstellungsproblem, kein Bug hier.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import ssl
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

logger = logging.getLogger("notifications")
ENV_DATEI = Path(__file__).resolve().parent.parent / ".env"


def _push_url() -> str:
    """Adresse für Handy-Nachrichten aus der Umgebung oder der .env. Leer = keine. Ohne https ginge alles lesbar durchs Netz."""
    url = (os.environ.get("PUSH_URL") or dotenv_values(ENV_DATEI).get("PUSH_URL") or "").strip()
    if url and not url.lower().startswith("https://"):
        logger.warning("PUSH_URL wird nicht benutzt: Die Adresse muss mit https:// anfangen.")
        return ""
    return url


def _push(url: str, titel: str) -> None:
    """Läuft in einem eigenen Thread: Ein langsames Netz darf den Handel nie aufhalten.
    Mit urllib statt httpx, weil httpx jede Adresse ins Log schreibt."""
    try:
        import certifi      # kommt mit httpx. Erst hier geladen: Fehlt es, soll nur die Handy-Nachricht ausfallen, nicht der Bot
        anfrage = urllib.request.Request(url, data=titel.encode("utf-8"), method="POST")
        urllib.request.urlopen(anfrage, timeout=10.0, context=ssl.create_default_context(cafile=certifi.where())).close()
    except Exception as exc:
        logger.warning("Handy-Nachricht nicht verschickt: %s", type(exc).__name__)      # ohne Text, dort stünde die Adresse


def notify(title: str, message: str, enabled: bool = True, sound: bool = True) -> None:
    """Loggt die Nachricht immer und schickt sie aufs Handy, falls PUSH_URL gesetzt ist. `enabled` gilt nur für das macOS-Popup."""
    logger.info("%s: %s", title, message)
    try:  # Ereignisprotokoll fuer den Wächter-Agenten (eine JSON-Zeile je Nachricht)
        path = Path(__file__).resolve().parent.parent / "data" / "notifications.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": int(time.time()), "title": title, "message": message}, ensure_ascii=False) + "\n")
    except Exception:
        logger.debug("notifications.jsonl nicht schreibbar", exc_info=True)

    try:
        url = _push_url()
        if url:
            threading.Thread(target=_push, args=(url, title), daemon=True).start()
    except Exception:
        logger.warning("Handy-Nachricht nicht möglich", exc_info=True)
    if not enabled or platform.system() != "Darwin":
        return

    # AppleScript kennt den Backslash vor ". Einfach ' statt " zu schreiben, machte Zeilen wie {"AAPL_US_EQ": 3.5} unbrauchbar: So aus
    # der Meldung abgeschrieben, waere data/eigene_bestaende.json unlesbar.
    safe_title, safe_message = (text.replace("\\", "\\\\").replace('"', '\\"') for text in (title, message))
    script = f'display notification "{safe_message}" with title "{safe_title}"'
    if sound:
        script += ' sound name "Glass"'

    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, text=True, timeout=5)
    except Exception as exc:
        logger.warning("Desktop-Benachrichtigung fehlgeschlagen: %s", exc)
