"""Letzte Kontrolle vor jedem Start des Übungs-Bots. Passt etwas nicht, startet er nicht.

Aufruf (macht der Dienst tradebot-uebung von selbst):   python server/pruefe_uebung.py [DATEI]
DATEI: neue Zugangsdaten prüfen, bevor sie als .env gelten. Ohne sie gilt die .env. Liest nur. Zeigt nie Schlüssel an, nur ob welche da sind.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
UEBUNG = "https://demo.trading212.com/api/v0"          # nur diese Adresse ist erlaubt


def maengel(env, einstellungen: dict) -> list[str]:
    """Alles, was gegen einen Start spricht. Leere Liste = in Ordnung."""
    m = []
    if env.t212_environment.strip().lower() != "practice":
        m.append("T212_ENVIRONMENT ist nicht practice")
    if env.is_live or env.t212_base_url != UEBUNG:
        m.append("der Bot würde nicht das Übungskonto benutzen")
    for name, wert in (("T212_API_KEY", env.t212_api_key), ("T212_API_SECRET", env.t212_api_secret)):
        if not wert.strip() or wert.startswith("dein_"):
            m.append(f"{name} fehlt in der .env")
    if env.dashboard_host != "127.0.0.1":
        m.append("das Dashboard wäre von außen erreichbar (DASHBOARD_HOST ist nicht 127.0.0.1)")
    if einstellungen.get("strategy_mode") != "etf":
        m.append(f"strategy_mode ist {einstellungen.get('strategy_mode')!r}, erwartet 'etf' (settings.local.json)")
    return m


def main() -> int:
    from app.config import EnvSettings, env_settings, load_settings
    env = EnvSettings(_env_file=sys.argv[1]) if len(sys.argv) > 1 else env_settings
    try:
        s = load_settings()
    except Exception as exc:
        print(f"NICHT GESTARTET: Einstellungen nicht lesbar ({type(exc).__name__}: {exc})")
        return 1
    m = maengel(env, s)
    if m:
        print("NICHT GESTARTET: " + "; ".join(m))
        return 1
    print(f"Geprüft: Übungskonto, Taktik {s.get('etf_taktik')}, Einsatz {s.get('etf_einsatz_pct')} %, auto_start {s.get('auto_start')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
