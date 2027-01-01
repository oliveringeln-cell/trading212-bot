"""
FastAPI-Backend + Dashboard-Ausliefe­rung für den Trading212-Daytrading-Bot.

Start (siehe README.md für vollständige Anleitung):
    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import io
import ipaddress
import json
import logging
import secrets
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

from app import bot_engine as _bot_engine
from app.bot_engine import BotEngine
from app.config import (
    BASE_DIR,
    DATA_DIR,
    env_settings,
    load_settings,
    load_watchlist,
    save_settings,
    save_watchlist,
)
from app.notifications import notify
from app import tagesbericht
from app.schemas import KillSwitchRequest, SettingsUpdate, WatchlistItem
from app.journal import Journal
from app.state import BotState
from app.trading212_client import Trading212ApiError, Trading212Client

logging.basicConfig(level=env_settings.log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
try:  # Logdatei fuer Auswertung (rotierend, max. ca. 6 MB)
    from logging.handlers import RotatingFileHandler
    from app.config import DATA_DIR
    _fh = RotatingFileHandler(DATA_DIR / "bot.log", maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    _fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logging.getLogger().addHandler(_fh)
except Exception:
    pass
logger = logging.getLogger("main")


def _nur_eigene_seite(request: Request) -> None:
    """Jede Webseite, die im selben Browser offen ist, kann Anfragen an 127.0.0.1 schicken. Die Antwort sieht sie nicht, aber „Start“ oder „Pause“
    wäre gedrückt, und niemand merkte es. Der Browser schreibt dazu, von welcher Seite eine Anfrage kommt (Origin). Programme wie curl und die
    Skripte auf dem Server schicken das nicht mit, für sie ändert sich nichts.

    Es gibt noch einen zweiten Weg: Der Name einer fremden Seite zeigt auf einmal auf 127.0.0.1, dann hält der Browser sie für das Dashboard, und sie
    dürfte alles. Deshalb muss die Adresse eine Zahl sein (127.0.0.1), „localhost“ oder ein Name aus dem eigenen Netz (ohne Punkt oder mit .local)."""
    name = (request.url.hostname or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(name)
        eigener_name = True
    except ValueError:
        eigener_name = "." not in name or name.endswith(".local")
    herkunft = request.headers.get("origin")
    fremd = request.method not in ("GET", "HEAD") and herkunft is not None and herkunft.split("://")[-1].lower() != request.headers.get("host", "").lower()
    if fremd or not eigener_name:
        logger.warning("Abgelehnt, kommt nicht vom Dashboard: %s %s, Adresse %.80s, Seite %.80s", request.method, request.url.path, name, herkunft)
        raise HTTPException(status_code=403, detail="Abgelehnt: Diese Anfrage kommt nicht vom Dashboard des Bots. Bitte über http://127.0.0.1 und den Port des Bots öffnen.")


app = FastAPI(title="Trading212 Daytrading-Bot", dependencies=[Depends(_nur_eigene_seite)])      # gilt für jede Adresse unter /api

state = BotState()

# Trading212-Client wird lazy erstellt, damit die App auch ohne gültige API-Keys
# startet (z.B. um nur das Dashboard/Settings anzusehen) – Fehler werden dann
# erst beim tatsächlichen Start des Bots sichtbar.
_client: Trading212Client | None = None
_engine: BotEngine | None = None
_nur_journal: Journal | None = None
# Zwei gleichzeitige erste Anfragen (Auto-Start und Dashboard) duerfen nicht zwei Engines anlegen: Sonst landet der Kill-Switch auf
# der, die nicht handelt. RLock, weil get_engine() get_client() unter derselben Sperre aufruft.
_anlegen = threading.RLock()


def get_client() -> Trading212Client:
    global _client
    with _anlegen:
        if _client is None:
            _client = Trading212Client(
                api_key=env_settings.t212_api_key,
                api_secret=env_settings.t212_api_secret,
                base_url=env_settings.t212_base_url,
            )
        return _client


def get_engine() -> BotEngine:
    global _engine
    if _engine is not None:
        return _engine
    with _anlegen:
        if _engine is None:
            _engine = BotEngine(
                client=get_client(),
                state=state,
                settings_getter=load_settings,
                watchlist_getter=load_watchlist,
                dry_run=False,
            )
        return _engine


def _engine_fuer(was: str) -> BotEngine:
    """get_engine() fuer einen Knopf im Dashboard. Statt Fehler 500 eine Meldung, die sagt, woran es liegt."""
    try:
        return get_engine()
    except ValueError as exc:                 # Trading212Client: Schluessel fehlt
        raise HTTPException(status_code=400, detail=f"{was} geht nicht: {exc}")
    except Exception as exc:                  # meist ist data/journal.db nicht lesbar
        logger.exception("%s: Bot-Engine nicht anlegbar.", was)
        raise HTTPException(status_code=503, detail=f"{was} geht nicht, der Bot lässt sich nicht anlegen ({type(exc).__name__}: {exc}). "
                                                    "Meist ist data/journal.db beschädigt. Offene Positionen in der Trading-212-App prüfen.")


def _journal_lesen(lesen):
    """Journal und Statistik fuers Dashboard. Ohne Engine (z. B. ohne API-Schluessel) direkt aus der Datei, ohne Broker.
    Ist das Journal nicht lesbar: Fehler 503 mit Grund statt 500."""
    global _nur_journal
    try:
        if _engine is not None:
            journal = _engine.journal
        else:
            with _anlegen:
                if _nur_journal is None or _nur_journal.db_path != _bot_engine.JOURNAL_DB_FILE:
                    _nur_journal = Journal(_bot_engine.JOURNAL_DB_FILE)
                journal = _nur_journal
        return lesen(journal)
    except Exception as exc:
        logger.exception("Journal nicht lesbar.")
        raise HTTPException(status_code=503, detail=f"Journal nicht lesbar ({type(exc).__name__}: {exc}).")


@app.on_event("startup")
def _auto_start_if_configured() -> None:
    """Startet die Bot-Engine automatisch beim Server-Start, falls in den
    Settings 'auto_start': true gesetzt ist. Ohne dies bleibt der Bot nach
    jedem (Neu-)Start des uvicorn-Prozesses im Status STOPPED haengen, bis
    jemand manuell im Dashboard auf "Start" klickt bzw. POST /api/start
    aufruft - genau das hat am 17.09.2026 dazu gefuehrt, dass nach einem
    Bot-Neustart fuer einen Fix ungewollt tagelang keine Trades mehr kamen."""
    try:
        if load_settings().get("auto_start"):
            get_engine().start(auto=True)      # nach Kill-Switch oder Pause gilt der letzte Knopf weiter (siehe BotEngine.start)
            logger.info("Auto-Start aktiv (auto_start=true): Bot-Engine %s.", "gestartet" if get_engine().is_running() else "bleibt aus")
        else:
            logger.info("Auto-Start deaktiviert (auto_start=false): Bot-Engine bleibt gestoppt, bis manuell gestartet wird.")
            if env_settings.t212_api_key and env_settings.t212_api_secret:
                get_engine().ohne_auto_start()      # meldet sich nur, wenn noch etwas offen ist
    except Exception as exc:
        logger.error("Auto-Start fehlgeschlagen: %s", exc)
        state.set_error(f"Auto-Start fehlgeschlagen, der Bot läuft NICHT: {exc}")
        notify("Trading212-Bot: Auto-Start fehlgeschlagen", f"Der Bot läuft NICHT, offene Trades verwaltet gerade niemand: {exc}")


def _tagesbericht_daten(settings: dict):
    """Für den Wächter der Tagesmeldung: liest nur. Legt keine Engine an (ohne Schlüssel wäre das ein Fehler), nimmt keine Sperre."""
    engine = _engine
    info = {"angelegt": engine is not None, "thread_lebt": bool(engine and engine.is_running()),
            "ruhe_grund": getattr(engine, "ruhe_grund", "") or "", "sperr_text": getattr(engine, "_sperr_text", None),
            "kill_fehler": getattr(engine, "_kill_fehler", None)}
    try:
        trades = _journal_lesen(lambda j: j.to_dict_list(j.get_trades(limit=10_000)))
    except HTTPException:
        trades = []
        info["journal_fehler"] = True
    return state.snapshot(), info, trades, etf_stand(settings, engine)


_waechter = tagesbericht.Waechter(DATA_DIR / "tagesbericht.json", load_settings, _tagesbericht_daten)


@app.on_event("startup")
def _tagesbericht_starten() -> None:
    """Eigener Thread, unabhängig vom Handel: meldet auch, wenn der Handels-Thread hängt. Ohne tagesbericht_enabled tut er nichts."""
    _waechter.starten()


@app.on_event("shutdown")
def _sauber_beenden() -> None:
    """Das Programm wird beendet (Dienst gestoppt, Strg+C): erst eine laufende Order fertig werden lassen (siehe BotEngine.herunterfahren)."""
    _waechter.anhalten()
    if _engine is not None:
        _engine.herunterfahren()


# ---------------------------------------------------------------------------
# Optionaler Basic-Auth-Schutz fürs Dashboard/API (siehe .env: DASHBOARD_USERNAME/PASSWORD)
# ---------------------------------------------------------------------------
security = HTTPBasic(auto_error=False)


def require_auth(credentials: HTTPBasicCredentials | None = Depends(security)) -> None:
    if not env_settings.dashboard_username:
        return  # kein Schutz konfiguriert (nur für lokale Nutzung empfohlen)
    if credentials is None or not (
        secrets.compare_digest(credentials.username, env_settings.dashboard_username)
        and secrets.compare_digest(credentials.password, env_settings.dashboard_password)
    ):
        raise HTTPException(status_code=401, detail="Nicht autorisiert", headers={"WWW-Authenticate": "Basic"})


# ---------------------------------------------------------------------------
# Dashboard (statisches HTML/JS/Tailwind via CDN)
# ---------------------------------------------------------------------------
@app.get("/", dependencies=[Depends(require_auth)])
def dashboard():
    return FileResponse(BASE_DIR / "app" / "static" / "index.html")


app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")


# ---------------------------------------------------------------------------
# Status & Steuerung
# ---------------------------------------------------------------------------
@app.get("/api/status", dependencies=[Depends(require_auth)])
def api_status():
    snap = state.snapshot()
    snap["environment"] = "LIVE (echtes Geld!)" if env_settings.is_live else "PRACTICE (Demo)"
    snap["engine_thread_alive"] = bool(_engine and _engine.is_running())
    etf = etf_stand(load_settings(), _engine)
    if etf is not None:
        snap["etf"] = etf
    return snap


def etf_stand(settings: dict, engine: BotEngine | None) -> dict | None:
    """Feld "etf" in /api/status, nur bei strategy_mode = "etf". Legt nichts an: Ohne Engine (noch nie gestartet) steht nur die
    Taktik da. Ein Fehler beim Lesen darf das Dashboard nicht lahmlegen, dann steht er im Feld."""
    if str(settings.get("strategy_mode", "")) != "etf":
        return None
    taktik = str(settings.get("etf_taktik", "h1_bremse"))
    if engine is None:
        return {"taktik": taktik, "etfs": [], "unterwegs": [], "hindernis": "Die Bot-Engine läuft noch nicht"}
    try:
        return engine._etf_modus().stand(settings)
    except Exception as exc:
        logger.warning("ETF-Stand fürs Dashboard nicht lesbar", exc_info=True)
        return {"taktik": taktik, "etfs": [], "unterwegs": [], "hindernis": f"Stand nicht lesbar: {type(exc).__name__}"}


@app.post("/api/start", dependencies=[Depends(require_auth)])
def api_start():
    engine = _engine_fuer("Start")
    try:
        engine.start()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("Start fehlgeschlagen.")
        raise HTTPException(status_code=500, detail=f"Start fehlgeschlagen ({type(exc).__name__}: {exc}). Status im Dashboard prüfen.")
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/pause", dependencies=[Depends(require_auth)])
def api_pause():
    _engine_fuer("Pause").pause()
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/resume", dependencies=[Depends(require_auth)])
def api_resume():
    _engine_fuer("Fortsetzen").resume()
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/kill", dependencies=[Depends(require_auth)])
def api_kill(body: KillSwitchRequest):
    engine = _engine_fuer("Kill-Switch")
    try:
        result = engine.kill(liquidate_all=body.liquidate_all)
    except Trading212ApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:                  # z. B. Journal beim Eintragen kaputt: verkauft kann trotzdem sein
        logger.exception("Kill-Switch: Fehler.")
        raise HTTPException(status_code=500, detail=f"Kill-Switch mit Fehler beendet ({type(exc).__name__}: {exc}). "
                                                    "Ob verkauft wurde, bitte in der Trading-212-App prüfen.")
    return {"ok": True, "status": state.snapshot()["status"], **result}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@app.get("/api/settings", dependencies=[Depends(require_auth)])
def api_get_settings():
    return load_settings()


@app.post("/api/settings", dependencies=[Depends(require_auth)])
def api_update_settings(update: SettingsUpdate):
    current = load_settings()
    changes = {k: v for k, v in update.model_dump().items() if v is not None}
    current.update(changes)
    save_settings(current)
    return current


# ---------------------------------------------------------------------------
# Watchlist
# ---------------------------------------------------------------------------
@app.get("/api/watchlist", dependencies=[Depends(require_auth)])
def api_get_watchlist():
    return load_watchlist()


@app.post("/api/watchlist", dependencies=[Depends(require_auth)])
def api_set_watchlist(items: list[WatchlistItem]):
    data = [item.model_dump() for item in items]
    save_watchlist(data)
    return data


# ---------------------------------------------------------------------------
# Journal
# ---------------------------------------------------------------------------
@app.get("/api/journal", dependencies=[Depends(require_auth)])
def api_journal(limit: int = 200, offset: int = 0):
    return _journal_lesen(lambda j: j.to_dict_list(j.get_trades(limit=limit, offset=offset)))


@app.get("/api/stats", dependencies=[Depends(require_auth)])
def api_stats():
    """Aggregierte Erfolgs-Kennzahlen (Win-Rate, Erwartungswert, Profit-Faktor, ...)
    über alle bisher geschlossenen Trades - siehe Journal.get_stats()."""
    return _journal_lesen(lambda j: j.get_stats())


@app.get("/api/stats/detail", dependencies=[Depends(require_auth)])
def api_stats_detail(since_trade_id: int = 0):
    """Auswertung nach Uhrzeit, Einstiegs-/Ausstiegsart, Ticker, letzte 7 Tage + Messwerte."""
    return _journal_lesen(lambda j: j.get_breakdowns(since_trade_id=since_trade_id))


@app.get("/api/journal/export", dependencies=[Depends(require_auth)])
def api_journal_export():
    csv_data = _journal_lesen(lambda j: j.export_csv())
    return StreamingResponse(
        io.StringIO(csv_data),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=trading_journal.csv"},
    )


# ---------------------------------------------------------------------------
# Meldungen (dieselben Nachrichten wie die Mac-Popups, aus data/notifications.jsonl)
# ---------------------------------------------------------------------------
_MELDUNGEN_LESEN_BYTES = 256_000  # nur das Dateiende lesen; die Datei wächst unbegrenzt


def letzte_meldungen(pfad: Path, limit: int = 20) -> list[dict]:
    """Die letzten `limit` Meldungen, neueste zuerst. Kaputte Zeilen werden übersprungen,
    eine fehlende Datei ergibt eine leere Liste."""
    limit = max(1, min(int(limit), 100))
    try:
        with open(pfad, "rb") as f:
            f.seek(0, 2)
            groesse = f.tell()
            f.seek(max(0, groesse - _MELDUNGEN_LESEN_BYTES))
            roh = f.read()
    except OSError:
        return []
    zeilen = roh.decode("utf-8", errors="replace").splitlines()
    if groesse > _MELDUNGEN_LESEN_BYTES and zeilen:
        zeilen = zeilen[1:]  # erste Zeile ist meist abgeschnitten
    meldungen: list[dict] = []
    for zeile in reversed(zeilen):
        try:
            d = json.loads(zeile)
            meldungen.append({"ts": int(d["ts"]), "title": str(d.get("title", "")), "message": str(d.get("message", ""))})
        except (ValueError, KeyError, TypeError):
            continue
        if len(meldungen) >= limit:
            break
    return meldungen


@app.get("/api/notifications", dependencies=[Depends(require_auth)])
def api_notifications(limit: int = 20):
    return letzte_meldungen(DATA_DIR / "notifications.jsonl", limit)


@app.get("/api/health")
def health():
    return {"ok": True}
