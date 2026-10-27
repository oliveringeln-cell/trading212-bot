"""
Desktop-Benachrichtigungen (nur macOS) für wichtige Bot-Ereignisse:
Kauf, Verkauf, Kill-Switch-Auslösung, Daily-Drawdown-Limit erreicht, Fehler.

Auf anderen Betriebssystemen wird automatisch nichts unternommen (kein Fehler,
kein Absturz) – der Bot funktioniert dort weiter, nur ohne Popups/Sound.

Falls die Benachrichtigungen bei dir nicht ankommen, obwohl macOS läuft:
  1. Systemeinstellungen -> Benachrichtigungen -> prüfen, ob "Terminal" bzw.
     "Script Editor" / "osascript" erlaubt ist und nicht auf "Keine" steht.
  2. Fokus/Nicht-stören-Modus in der Menüleiste (Mond-Symbol) ausschalten.
  3. Direkt im Terminal testen (unabhängig vom Bot):
     osascript -e 'display notification "Testnachricht" with title "Test"'
     Kommt die nicht an, ist es ein macOS-Einstellungsproblem, kein Bug hier.
"""
from __future__ import annotations

import logging
import platform
import subprocess

logger = logging.getLogger("notifications")


def notify(title: str, message: str, enabled: bool = True, sound: bool = True) -> None:
    """Loggt die Nachricht immer; zeigt zusätzlich eine macOS-Notification an,
    wenn `enabled=True` und wir auf macOS laufen."""
    logger.info("%s: %s", title, message)

    if not enabled or platform.system() != "Darwin":
        return

    safe_title = title.replace('"', "'")
    safe_message = message.replace('"', "'")
    script = f'display notification "{safe_message}" with title "{safe_title}"'
    if sound:
        script += ' sound name "Glass"'

    try:
        subprocess.run(["osascript", "-e", script], check=False, capture_output=True, text=True, timeout=5)
    except Exception as exc:
        logger.warning("Desktop-Benachrichtigung fehlgeschlagen: %s", exc)
