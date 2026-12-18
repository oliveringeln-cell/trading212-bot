"""Zukunftsblick-Test: Liest eine Taktik Kerzen aus der Zukunft?

Vorgehen (wie `judge.py check` aus dem Turnier, an unsere Engine angepasst):
  1. Voller Lauf. Nach jedem Tag wird festgehalten, was die Taktik vorhat: offene Kaufauftraege fuer morgen
     (Titel, Art, Trigger, Stop, Hoechstkurs) und die offene Position (Titel, Stop, Ausstiegs-Flag).
  2. Dieselbe Taktik auf Daten, die an einem Stichtag physisch abgeschnitten sind (alles danach geloescht, auch
     beim Index). Stichtage bei 40 / 62 / 84 % der Zeitspanne plus ein fester Versatz von 0-10 % je Taktik
     (aus dem Namen abgeleitet, damit niemand auf die Stichtage hin bauen kann).
     Bis zum Stichtag muss das Protokoll Tag fuer Tag gleich sein. Sonst nutzt die Taktik Daten von spaeter
     (z. B. shift(-1), Normierung ueber die ganze Reihe, Rang ueber alle Tage) oder rechnet nicht reproduzierbar.
  3. Spaetstart: frisches Konto bei 55 % der Spanne (Vorgeschichte ist da). Fehler, wenn die Taktik dort nie
     handelt, obwohl der volle Lauf danach >= 5 Trades hat.
Intraday (ORB): verglichen werden alle Trades, die vor dem Stichtag enden, und der Kontowert je Tag.
Kein Broker, keine Orders, nur Rechnen.
"""
from __future__ import annotations

import hashlib

import pandas as pd

from sim.engine import Account, DailyEngine

ANTEILE = (0.40, 0.62, 0.84)
SPAETSTART = 0.55
ND = 6   # Rundung beim Vergleich (Gleitkomma-Rauschen ausblenden, echte Unterschiede bleiben)


def versatz(key: str) -> float:
    return int(hashlib.sha1(key.encode()).hexdigest()[:6], 16) / float(0xFFFFFF) * 0.10


def _r(x):
    return None if x is None else round(float(x), ND)


def _zustand(eng: DailyEngine) -> tuple:
    orders = tuple(sorted((o.sym, o.kind, _r(o.trigger), _r(o.stop), _r(o.stop_atr), _r(o.max_entry))
                          for o in eng.pending))
    p = eng.acc.pos
    pos = None if p is None else (p.sym, p.entry_date, _r(p.stop), p.flag_exit)
    return orders, pos


def _schneiden(data: dict, idx, bis: pd.Timestamp):
    d = {s: g[g.index <= bis] for s, g in data.items()}
    d = {s: g for s, g in d.items() if len(g)}
    return d, (idx[idx.index <= bis] if idx is not None else None)


def lauf_protokoll(T, data, idx, start) -> tuple[list[tuple], Account]:
    tac = T()
    ind = tac.prepare(data, idx)
    acc = Account()
    eng = DailyEngine(tac, acc)
    log = []
    for d in sorted(set().union(*[set(x.index) for x in ind.values()])):
        if d >= pd.Timestamp(start):
            eng.process_day(d, ind)
            log.append((str(pd.Timestamp(d).date()), *_zustand(eng)))
    return log, acc


def _erste_abweichung(a: list, b: list):
    k = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None)
    if k is None and len(a) != len(b):
        k = min(len(a), len(b))
    if k is None:
        return None
    return dict(nr=k + 1, voll=a[k] if k < len(a) else None, geschnitten=b[k] if k < len(b) else None)


def pruefe_tag(T, data, idx, start: str = "2017-01-01") -> dict:
    voll, acc = lauf_protokoll(T, data, idx, start)
    if not voll:
        return dict(taktik=T.key, ok=False, fehler="kein Handelstag im Zeitraum")
    tage = [pd.Timestamp(x[0]) for x in voll]
    t0, t1 = tage[0], tage[-1]
    v = versatz(T.key)
    res = dict(taktik=T.key, art="daily", tage=len(voll), trades=len(acc.trades), schnitte=[], ok=True)
    for a in ANTEILE:
        cut = max(t for t in tage if t <= t0 + (t1 - t0) * (a + v))
        d, i = _schneiden(data, idx, cut)
        teil, _ = lauf_protokoll(T, d, i, start)
        soll = [x for x in voll if pd.Timestamp(x[0]) <= cut]
        ab = _erste_abweichung(soll, teil)
        res["schnitte"].append(dict(stichtag=str(cut.date()), tage=len(soll), gleich=ab is None, abweichung=ab))
        res["ok"] &= ab is None
    late = max(t for t in tage if t <= t0 + (t1 - t0) * SPAETSTART)
    n_voll = sum(1 for t in acc.trades if pd.Timestamp(str(t["entry_time"])[:10]) >= late)
    _, acc2 = lauf_protokoll(T, data, idx, str(late.date()))
    sp_ok = not (len(acc2.trades) == 0 and n_voll >= 5)
    res["spaetstart"] = dict(ab=str(late.date()), trades=len(acc2.trades), voll_danach=n_voll, ok=sp_ok)
    res["ok"] &= sp_ok
    return res


def _trade_key(t: dict) -> tuple:
    return (t["sym"], str(t["entry_time"]), str(t["exit_time"]), _r(t["entry"]), _r(t["exit"]), _r(t["qty"]), t["why"])


def pruefe_intraday(T, daten5m: dict) -> dict:
    acc = T.run(daten5m, Account())
    tage = sorted({pd.Timestamp(str(k)[:10]) for k, _ in acc.equity})
    if len(tage) < 5:
        return dict(taktik=T.key, ok=False, fehler="zu wenige Tage")
    t0, t1 = tage[0], tage[-1]
    v = versatz(T.key)
    res = dict(taktik=T.key, art="intraday", tage=len(tage), trades=len(acc.trades), schnitte=[], ok=True)
    for a in ANTEILE:
        cut = max(t for t in tage if t <= t0 + (t1 - t0) * (a + v))
        d = {s: g[pd.Index(g.index.date) <= cut.date()] for s, g in daten5m.items()}
        d = {s: g for s, g in d.items() if len(g)}
        teil = T.run(d, Account())
        f = lambda tr: pd.Timestamp(str(tr["exit_time"])[:10]) <= cut
        soll = [_trade_key(t) for t in acc.trades if f(t)] + \
               [(k, _r(x)) for k, x in acc.equity if pd.Timestamp(str(k)[:10]) < cut]
        ist = [_trade_key(t) for t in teil.trades if f(t)] + \
              [(k, _r(x)) for k, x in teil.equity if pd.Timestamp(str(k)[:10]) < cut]
        ab = _erste_abweichung(soll, ist)
        res["schnitte"].append(dict(stichtag=str(cut.date()), tage=sum(1 for t in tage if t <= cut), gleich=ab is None,
                                    abweichung=ab))
        res["ok"] &= ab is None
    res["spaetstart"] = dict(ok=True, hinweis="entfaellt: ORB nutzt nur die letzten 10 Tage, jeder Tag startet neu")
    return res


def run(taktiken: list, start: str = "2017-01-01") -> list[dict]:
    from sim.lab import pruefung
    E = pruefung.echte_daten(start)
    out = []
    for T in taktiken:
        r = pruefe_tag(T, E["tage"], E["idx"], start) if T.kind == "daily" else pruefe_intraday(T, E["sig5"])
        out.append(r)
        sch = ", ".join(f"{s['stichtag']} {'gleich' if s['gleich'] else 'ABWEICHUNG'}" for s in r.get("schnitte", []))
        print(f"  {'OK    ' if r['ok'] else 'FEHLER'} {T.key:15s} {sch}; Spaetstart "
              f"{'ok' if r.get('spaetstart', {}).get('ok') else 'FEHLER'}", flush=True)
        for s in r.get("schnitte", []):
            if not s["gleich"]:
                print(f"         Stichtag {s['stichtag']}: Eintrag {s['abweichung']['nr']}\n"
                      f"           voll:        {s['abweichung']['voll']}\n"
                      f"           geschnitten: {s['abweichung']['geschnitten']}")
    return out
