"""
FastAPI-Backend + Dashboard-Ausliefe­rung für den Trading212-Daytrading-Bot.

Start (siehe README.md für vollständige Anleitung):
    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import io
import json
import logging
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles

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
from app.schemas import KillSwitchRequest, SettingsUpdate, WatchlistItem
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

app = FastAPI(title="Trading212 Daytrading-Bot")

state = BotState()

# Trading212-Client wird lazy erstellt, damit die App auch ohne gültige API-Keys
# startet (z.B. um nur das Dashboard/Settings anzusehen) – Fehler werden dann
# erst beim tatsächlichen Start des Bots sichtbar.
_client: Trading212Client | None = None
_engine: BotEngine | None = None


def get_client() -> Trading212Client:
    global _client
    if _client is None:
        _client = Trading212Client(
            api_key=env_settings.t212_api_key,
            api_secret=env_settings.t212_api_secret,
            base_url=env_settings.t212_base_url,
        )
    return _client


def get_engine() -> BotEngine:
    global _engine
    if _engine is None:
        _engine = BotEngine(
            client=get_client(),
            state=state,
            settings_getter=load_settings,
            watchlist_getter=load_watchlist,
            dry_run=False,
        )
    return _engine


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


@app.on_event("shutdown")
def _sauber_beenden() -> None:
    """Das Programm wird beendet (Dienst gestoppt, Strg+C): erst eine laufende Order fertig werden lassen (siehe BotEngine.herunterfahren)."""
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
    try:
        get_engine().start()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/pause", dependencies=[Depends(require_auth)])
def api_pause():
    get_engine().pause()
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/resume", dependencies=[Depends(require_auth)])
def api_resume():
    get_engine().resume()
    return {"ok": True, "status": state.snapshot()["status"]}


@app.post("/api/kill", dependencies=[Depends(require_auth)])
def api_kill(body: KillSwitchRequest):
    try:
        result = get_engine().kill(liquidate_all=body.liquidate_all)
    except Trading212ApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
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
    journal = get_engine().journal
    rows = journal.get_trades(limit=limit, offset=offset)
    return journal.to_dict_list(rows)


@app.get("/api/stats", dependencies=[Depends(require_auth)])
def api_stats():
    """Aggregierte Erfolgs-Kennzahlen (Win-Rate, Erwartungswert, Profit-Faktor, ...)
    über alle bisher geschlossenen Trades - siehe Journal.get_stats()."""
    return get_engine().journal.get_stats()


@app.get("/api/stats/detail", dependencies=[Depends(require_auth)])
def api_stats_detail(since_trade_id: int = 0):
    """Auswertung nach Uhrzeit, Einstiegs-/Ausstiegsart, Ticker, letzte 7 Tage + Messwerte."""
    return get_engine().journal.get_breakdowns(since_trade_id=since_trade_id)


@app.get("/api/journal/export", dependencies=[Depends(require_auth)])
def api_journal_export():
    journal = get_engine().journal
    csv_data = journal.export_csv()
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
