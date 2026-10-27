"""Bequemer Startpunkt: `python run.py` startet das Dashboard/Backend."""
import uvicorn

from app.config import env_settings

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=env_settings.dashboard_host, port=env_settings.dashboard_port, reload=False)
