"""Tests Kerzen-Archiv (ohne Netz): Speichern nur fertiger Kerzen, Ersetzen statt Doppeln, Lesen, Stuecke."""
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd

from sim.kerzen import archiv as ka

db = Path(tempfile.mkdtemp()) / "k.db"
con = ka.verbindung(db)
jetzt = datetime(2026, 12, 18, 15, 0, 30, tzinfo=timezone.utc)
idx = pd.date_range("2026-12-18 14:57", periods=4, freq="1min", tz="UTC")       # 14:57..15:00
df = pd.DataFrame(dict(open=1.0, high=2.0, low=0.5, close=1.5, volume=10.0), index=idx)
assert ka.speichern(con, "X", "1m", df, "yahoo", jetzt) == 3                     # 15:00-Kerze laeuft noch
df2 = df.assign(close=1.6)
assert ka.speichern(con, "X", "1m", df2, "yahoo", jetzt) == 3
assert con.execute("SELECT COUNT(*), MAX(close) FROM kerzen").fetchone() == (3, 1.6)   # ersetzt, nicht doppelt
# andere Quelle derselben Kerze bleibt getrennt
assert ka.speichern(con, "X", "1m", df, "alpaca", jetzt) == 3
assert con.execute("SELECT COUNT(*) FROM kerzen").fetchone()[0] == 6
# Tageskerze von heute ist noch offen
dd = pd.DataFrame(dict(open=1.0, high=2.0, low=0.5, close=1.5, volume=1.0),
                  index=pd.to_datetime(["2026-12-17", "2026-12-18"]))
assert ka.speichern(con, "X", "1d", dd, "yahoo", jetzt) == 1
assert ka._letzte(con, "1m", ["X", "Y"]) == {"X": int(idx[2].timestamp())}
con.close()
r = ka.lesen(["X"], "1m", db=db)
assert len(r["X"]) == 3 and str(r["X"].index.tz) == "America/New_York" and r["X"]["close"].iloc[-1] == 1.6
assert list(ka.lesen(["X"], "1d", db=db)["X"].index) == [pd.Timestamp("2026-12-17")]
# Stuecke fuer 1m: hoechstens 7 Tage
st = ka.abschnitte(datetime(2026, 11, 1, tzinfo=timezone.utc), datetime(2026, 11, 20, tzinfo=timezone.utc), 7)
assert len(st) == 3 and st[-1][1].day == 20 and all((b - a).days <= 7 for a, b in st)
# Pfad aus der Umgebung
os.environ["KERZEN_DB"] = str(db)
assert ka.db_pfad() == db
assert "app.trading212_client" not in sys.modules
print("ALLE KERZEN-TESTS BESTANDEN")
