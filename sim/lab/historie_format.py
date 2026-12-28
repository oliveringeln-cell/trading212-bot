"""Wie sieht eine ausgeführte Order in der Order-Historie von Trading 212 aus? Liest nur, sendet nichts.

Aufruf aus dem Ordner des Bots, dort liegt die .env:   python sim/lab/historie_format.py
Fragt genau einmal GET /equity/history/orders?limit=50 ab und beantwortet, was der Bot wissen muss:
  - Hat eine Order, die in mehreren Teilen ausgeführt wurde, eine Zeile oder eine je Teil?
  - Steht unter order.filledQuantity die ganze Menge oder nur der Teil dieser Zeile?
  - Stehen dort auch Orders, die noch laufen (Status NEW, PARTIALLY_FILLED)?
Gezeigt werden nur Feldnamen und Anzahlen. Keine Titel, Stückzahlen, Kurse, Beträge oder Nummern, die Ausgabe darf also ins Repo.
"""
import pathlib
import sys
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path.cwd()))


def felder(d, vor="") -> dict:
    """{Feldname: Art des Wertes}, verschachtelte Felder mit Punkt"""
    aus = {}
    for k, v in d.items():
        if isinstance(v, dict):
            aus.update(felder(v, f"{vor}{k}."))
        else:
            aus[vor + k] = "leer" if v is None else type(v).__name__
    return aus


def zahl(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def auswerten(antwort) -> list[str]:
    """Der Bericht als Textzeilen. antwort = JSON von /equity/history/orders"""
    zeilen = antwort.get("items", antwort.get("data")) if isinstance(antwort, dict) else antwort
    if not isinstance(zeilen, list):
        return [f"Unbekanntes Format: {type(zeilen).__name__}, Felder {sorted(antwort) if isinstance(antwort, dict) else '-'}"]
    arten, je_order = defaultdict(Counter), defaultdict(list)
    for z in zeilen:
        order, fill = (z["order"] if isinstance(z.get("order"), dict) else z), (z["fill"] if isinstance(z.get("fill"), dict) else {})
        for name, art in felder(z).items():
            arten[name][art] += 1
        je_order[str(order.get("id"))].append((order, fill))
    aus = [f"Zeilen: {len(zeilen)}, verschiedene Orders: {len(je_order)}", "", "Felder (wie oft welche Art):"]
    aus += [f"  {name}: {', '.join(f'{art} {n}x' for art, n in c.most_common())}" for name, c in sorted(arten.items())]
    for name in ("status", "type", "side", "initiatedFrom", "strategy"):
        werte = Counter(str(teile[0][0].get(name)) for teile in je_order.values())
        aus.append(f"{name}: " + ", ".join(f"{w} {n}x" for w, n in werte.most_common()))
    aus.append("fill.type: " + ", ".join(f"{w} {n}x" for w, n in Counter(str(f.get("type")) for t in je_order.values() for _, f in t).most_common()))
    mehrere = [t for t in je_order.values() if len(t) > 1]
    aus += ["", f"Orders mit mehr als einer Zeile: {len(mehrere)} (Zeilen je Order: {sorted((len(t) for t in mehrere), reverse=True)[:10]})"]
    urteil = Counter()
    for teile in je_order.values():
        summe, gesamt = sum(abs(zahl(f.get("quantity"))) for _, f in teile), [abs(zahl(o.get("filledQuantity"))) for o, _ in teile]
        art = "mehrere Zeilen" if len(teile) > 1 else "eine Zeile"
        if not any(gesamt):
            urteil[f"{art}: filledQuantity fehlt oder ist 0, fill.quantity {'da' if summe else 'fehlt auch'}"] += 1
        elif not summe:
            urteil[f"{art}: filledQuantity da, fill.quantity fehlt"] += 1
        elif all(abs(g - summe) < 1e-6 for g in gesamt):
            urteil[f"{art}: filledQuantity ist die Summe aller Teile"] += 1
        elif all(abs(g - abs(zahl(f.get("quantity")))) < 1e-6 for (_, f), g in zip(teile, gesamt)):
            urteil[f"{art}: filledQuantity ist nur der Teil dieser Zeile"] += 1
        else:
            urteil[f"{art}: filledQuantity passt nicht zu fill.quantity"] += 1
    aus += [f"  {n}x {text}" for text, n in urteil.most_common()]
    minus = Counter()
    for teile in je_order.values():
        o, f = teile[0]
        if str(o.get("side") or "").upper() == "SELL" or zahl(o.get("quantity")) < 0 or zahl(f.get("quantity")) < 0:
            minus[", ".join(f"{name} {'mit Minus' if zahl(d.get(feld)) < 0 else 'ohne Minus' if zahl(d.get(feld)) else 'fehlt'}"
                            for name, d, feld in (("order.quantity", o, "quantity"), ("order.filledQuantity", o, "filledQuantity"),
                                                  ("fill.quantity", f, "quantity")))] += 1
    aus += ["Verkäufe: " + "; ".join(f"{n}x {text}" for text, n in minus.most_common())] if minus else ["Verkäufe: keine dabei"]
    return aus


def main() -> int:
    from app.config import env_settings
    from app.trading212_client import Trading212Client
    client = Trading212Client(env_settings.t212_api_key, env_settings.t212_api_secret, env_settings.t212_base_url)
    print("\n".join(auswerten(client.get_order_history(limit=50))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
