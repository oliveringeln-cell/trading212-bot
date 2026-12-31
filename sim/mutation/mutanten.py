"""Baut die kleinen Fehler ("Mutanten"). Jeder Mutant aendert genau eine Stelle im Quelltext.

Gelesen wird der Code mit dem Modul `ast`, geaendert wird der Text an der gefundenen Stelle. So bleibt jede andere
Zeile unveraendert und der Bericht kann die Zeile vorher/nachher zeigen.

Arten von Fehlern:
  Vergleich      <  wird zu <= und >=,  == zu !=,  in zu not in ...
  Rechnen        + zu -,  * zu /,  Minuszeichen weg
  Logik          and zu or, eine Teilbedingung weg, not weg, Bedingung umgedreht
  Zahl           n+1, n-1, 2n, 0
  Wahrheitswert  True zu False
  Grenze         min zu max, ein Argument von min/max weg (= eine Grenze gilt nicht mehr)
  Rueckgabe      return x wird zu return None
  Anweisung      eine Anweisung oder ein Aufruf fehlt
  Schleife       continue zu break und umgekehrt
  Fehlerfall     except faengt den Fehler nicht mehr, eine Fehlerart fehlt in der Liste

Nicht angefasst werden Log-Zeilen (logger.*), Texte, Docstrings und die Texte von notify(). Dass notify() ganz
wegfaellt, zaehlt als Fehler: Dann erfaehrt der Mensch nichts.

Zwei Regeln nehmen Stellen heraus, die im Bot nie wirken:
  Ersatzwerte    In settings.get("x", 3.0) greift die 3.0 nie, wenn "x" in DEFAULT_SETTINGS steht. load_settings()
                 liefert dann immer einen Wert.
  Toleranzen     Winzige Zahlen gegen Rundungsfehler (unter 0,00001) werden nicht verdoppelt.

Feste Wartezeiten (time.sleep(3.0)) fallen nur ganz weg. Ob 3 oder 4 Sekunden, ist Ermessen und kein Fehler.
Ein "return None" ganz am Ende einer Funktion bleibt stehen: Ohne es passiert dasselbe.
"""
from __future__ import annotations

import ast
import fnmatch
import io
import re
import tokenize
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from sim.mutation import ziele as Z

VERGLEICH = {ast.Lt: ("<=", ">="), ast.LtE: ("<", ">"), ast.Gt: (">=", "<="), ast.GtE: (">", "<"),
             ast.Eq: ("!=",), ast.NotEq: ("==",), ast.Is: ("is not",), ast.IsNot: ("is",),
             ast.In: ("not in",), ast.NotIn: ("in",)}
VERGLEICH_TEXT = {ast.Lt: r"<", ast.LtE: r"<=", ast.Gt: r">", ast.GtE: r">=", ast.Eq: r"==", ast.NotEq: r"!=",
                  ast.Is: r"\bis\b", ast.IsNot: r"\bis\s+not\b", ast.In: r"\bin\b", ast.NotIn: r"\bnot\s+in\b"}
RECHNEN = {ast.Add: "-", ast.Sub: "+", ast.Mult: "/", ast.Div: "*", ast.FloorDiv: "*", ast.Mod: "*", ast.Pow: "*"}
RECHNEN_TEXT = {ast.Add: r"\+", ast.Sub: r"-", ast.Mult: r"\*", ast.Div: r"/", ast.FloorDiv: r"//", ast.Mod: r"%",
                ast.Pow: r"\*\*"}
# Reine Darstellung: Zahlen und Wahrheitswerte in diesen Argumenten aendern nichts am Handel
NUR_DARSTELLUNG = {"indent", "encoding", "exc_info", "ensure_ascii", "timespec", "enabled", "sound", "daemon"}
TOLERANZ = 1e-5


@dataclass
class Mutant:
    datei: str
    funktion: str
    bereich: str
    art: str
    zeile: int                  # erste Zeile der geaenderten Stelle
    spanne: tuple[int, int]     # Zeilen der Anweisung: welcher Test fuehrt sie aus?
    start: int                  # Byte-Position im Quelltext
    ende: int
    neu: str
    vorher: str
    nachher: str
    nr: int = 0                 # bei gleichem Text: das wievielte Vorkommen in der Funktion, gezaehlt ab 0
    gleiche: int = 1            # so oft gibt es diesen Fehler mit gleichem Text in der Funktion

    @property
    def kennung(self) -> str:
        return f"{self.datei}|{self.funktion}|{self.vorher}|{self.nachher}|{self.nr}"

    def anwenden(self, roh: bytes) -> bytes:
        return roh[:self.start] + self.neu.encode("utf-8") + roh[self.ende:]


class Quelltext:
    """Quelltext einer Datei mit Umrechnung von Zeile/Spalte (ast) in Byte-Positionen."""

    def __init__(self, roh: bytes):
        self.roh = roh
        self.baum = ast.parse(roh)
        self.anfang = [0]
        for z in roh.splitlines(keepends=True):
            self.anfang.append(self.anfang[-1] + len(z))
        self.kommentare: dict[int, str] = {}
        for t in tokenize.tokenize(io.BytesIO(roh).readline):
            if t.type == tokenize.COMMENT:
                self.kommentare[t.start[0]] = t.string

    def von(self, n) -> int:
        return self.anfang[n.lineno - 1] + n.col_offset

    def bis(self, n) -> int:
        return self.anfang[n.end_lineno - 1] + n.end_col_offset

    def text(self, n) -> str:
        return self.roh[self.von(n):self.bis(n)].decode("utf-8")

    def zeile_von(self, pos: int) -> int:
        lo, hi = 0, len(self.anfang) - 1
        while lo < hi:
            m = (lo + hi + 1) // 2
            lo, hi = (m, hi) if self.anfang[m] <= pos else (lo, m - 1)
        return lo + 1

    def zeilen_ansicht(self, start: int, ende: int, neu: Optional[str] = None) -> str:
        """Die Zeile(n) um start..ende ohne Einrueckung und Kommentar, auf Wunsch mit ersetztem Text."""
        a, b = self.zeile_von(start), self.zeile_von(max(start, ende - 1))
        links = self.roh[self.anfang[a - 1]:start].decode("utf-8")
        mitte = self.roh[start:ende].decode("utf-8") if neu is None else neu
        rest = self.roh[ende:self.anfang[b]].decode("utf-8")
        zeilen = (links + mitte + rest).splitlines()
        nummern = range(a, a + len(zeilen)) if neu is None else [None] * len(zeilen)
        aus = []
        for i, z in enumerate(zeilen):
            z = z.rstrip()
            kom = self.kommentare.get(nummern[i]) if neu is None else None
            if neu is not None:      # Kommentar am Zeilenende stammt aus dem Original
                kom = next((k for n, k in self.kommentare.items() if a <= n <= b and z.endswith(k)), None)
            if kom and z.endswith(kom):
                z = z[:-len(kom)]
            aus.append(z.strip())
        return " ".join(x for x in aus if x)


def _name(n) -> str:
    """'self.client.cancel_order' fuer den passenden Ausdruck, sonst ''."""
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        links = _name(n.value)
        return f"{links}.{n.attr}" if links else f".{n.attr}"
    return ""


def _ist_log(s) -> bool:
    return isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and _name(s.value.func).startswith("logger.")


def _ist_text(n) -> bool:
    if isinstance(n, ast.JoinedStr) or (isinstance(n, ast.Constant) and isinstance(n.value, str)):
        return True
    if isinstance(n, ast.BinOp):
        return _ist_text(n.left) or _ist_text(n.right)
    if isinstance(n, ast.IfExp):
        return _ist_text(n.body) and _ist_text(n.orelse)
    return False


def _ist_logik(n) -> bool:
    """Ergibt der Ausdruck sicher wahr/falsch (und nicht 'Wert oder Ersatzwert')?"""
    if isinstance(n, ast.Compare) or (isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not)):
        return True
    if isinstance(n, ast.BoolOp):
        return all(_ist_logik(v) for v in n.values)
    return isinstance(n, ast.Call) and _name(n.func) in ("isinstance", "bool", "any", "all", "callable", "hasattr")


def _zahl(v) -> str:
    return repr(v)


class Sammler:
    """Sammelt alle Mutanten einer Funktion (oder einer Konstanten)."""

    def __init__(self, q: Quelltext, datei: str, funktion: str, bereich: str, einstellungen: set[str], ersatz: Counter):
        self.q, self.datei, self.funktion, self.bereich = q, datei, funktion, bereich
        self.einstellungen, self.ersatz = einstellungen, ersatz
        self.mutanten: list[Mutant] = []
        self.spanne = (0, 0)
        self.bekannt: set[str] = set()       # Namen, die schon einen Wert haben

    # -- Ablage --------------------------------------------------------------
    def neu(self, art: str, start: int, ende: int, text: str, ansicht: Optional[tuple[str, str]] = None) -> None:
        vorher, nachher = ansicht or (self.q.zeilen_ansicht(start, ende), self.q.zeilen_ansicht(start, ende, text))
        if any(m.start == start and m.ende == ende and m.neu == text for m in self.mutanten):
            return
        self.mutanten.append(Mutant(self.datei, self.funktion, self.bereich, art, self.q.zeile_von(start), self.spanne,
                                    start, ende, text, vorher, nachher))

    def ersetze(self, art: str, knoten, text: str) -> None:
        self.neu(art, self.q.von(knoten), self.q.bis(knoten), text)

    def _zeichen(self, links, rechts, muster: str) -> Optional[tuple[int, int]]:
        """Position des Rechen- oder Vergleichszeichens zwischen zwei Operanden."""
        a, b = self.q.bis(links), self.q.von(rechts)
        zwischen = self.q.roh[a:b].decode("utf-8")
        zwischen = re.sub(r"#[^\r\n]*", lambda m: " " * len(m.group()), zwischen)
        m = re.search(muster, zwischen)
        if m is None:
            return None
        vor = len(zwischen[:m.start()].encode("utf-8"))
        return a + vor, a + vor + len(m.group().encode("utf-8"))

    # -- Ausdruecke ------------------------------------------------------------
    def bedingung(self, n) -> None:
        """Bedingung von if/while: umdrehen (soweit nicht schon durch < zu >= abgedeckt) und Teile pruefen."""
        einfach = isinstance(n, ast.Compare) and len(n.ops) == 1
        nicht = isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not)
        if not einfach and not nicht and not isinstance(n, ast.Constant):
            self.ersetze("Logik", n, f"not ({self.q.text(n)})")
        self.ausdruck(n, logisch=True)

    def ausdruck(self, n, logisch: bool = False) -> None:
        if n is None or isinstance(n, ast.JoinedStr):
            return
        if isinstance(n, ast.Constant):
            self._konstante(n)
        elif isinstance(n, ast.Call):
            self._aufruf(n)
        elif isinstance(n, ast.Compare):
            self._vergleich(n)
        elif isinstance(n, ast.BoolOp):
            self._logik(n, logisch or _ist_logik(n))
        elif isinstance(n, ast.UnaryOp):
            self._vorzeichen(n)
        elif isinstance(n, ast.BinOp):
            self._rechnen(n)
        elif isinstance(n, ast.IfExp):
            if not (_ist_text(n.body) and isinstance(n.orelse, ast.Constant) and n.orelse.value == ""):
                self.bedingung(n.test)
            self.ausdruck(n.body)
            self.ausdruck(n.orelse)
        elif isinstance(n, ast.Subscript):
            if isinstance(n.value, ast.Call) and _name(n.value.func) == "str":
                return                        # str(fehler)[:500]: nur Textlaenge
            self.ausdruck(n.value)
            self.ausdruck(n.slice)
        elif isinstance(n, ast.Lambda):
            self.ausdruck(n.body)
        elif isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for g in n.generators:
                self.ausdruck(g.iter)
                for c in g.ifs:
                    self.bedingung(c)
            for teil in ([n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt]):
                self.ausdruck(teil)
        elif isinstance(n, ast.NamedExpr):
            self.ausdruck(n.value)
        else:
            for k in ast.iter_child_nodes(n):
                if isinstance(k, ast.expr):
                    self.ausdruck(k)

    def _konstante(self, n: ast.Constant) -> None:
        v = n.value
        if isinstance(v, bool):
            self.ersetze("Wahrheitswert", n, "False" if v else "True")
        elif isinstance(v, (int, float)):
            kandidaten = [v + 1, v - 1, v * 2, type(v)(0)]
            if 0 < abs(v) < TOLERANZ:
                kandidaten.remove(v * 2)
            gesehen = {v}
            for k in kandidaten:
                if k not in gesehen:
                    gesehen.add(k)
                    self.ersetze("Zahl", n, _zahl(k))

    def _aufruf(self, n: ast.Call) -> None:
        name = _name(n.func)
        if name.startswith("logger.") or name == "notify" or name in ("str", "repr"):
            return
        if name.endswith(".sleep") and isinstance(n.args[0], ast.Constant):
            return                            # Wartezeit: nur ganz weglassen (siehe anweisung)
        if name in ("min", "max"):
            self.ersetze("Grenze", n.func, "max" if name == "min" else "min")
            if len(n.args) > 1 and not n.keywords:
                for i in range(len(n.args)):
                    rest = [self.q.text(a) for j, a in enumerate(n.args) if j != i]
                    text = f"({rest[0]})" if len(rest) == 1 else f"{name}({', '.join(rest)})"
                    self.ersetze("Grenze", n, text)
        ersatzwert = (name.endswith(".get") and len(n.args) == 2 and isinstance(n.args[0], ast.Constant)
                      and n.args[0].value in self.einstellungen)
        if isinstance(n.func, ast.Attribute):
            self.ausdruck(n.func.value)
        for i, a in enumerate(n.args):
            if ersatzwert and i == 1:
                if isinstance(a, ast.Constant) and not isinstance(a.value, str):
                    self.ersatz[self.datei] += 1
                continue
            self.ausdruck(a)
        for k in n.keywords:
            if k.arg not in NUR_DARSTELLUNG:
                self.ausdruck(k.value)

    def _vergleich(self, n: ast.Compare) -> None:
        teile = [n.left, *n.comparators]
        for i, op in enumerate(n.ops):
            pos = self._zeichen(teile[i], teile[i + 1], VERGLEICH_TEXT[type(op)])
            if pos:
                for neu in VERGLEICH[type(op)]:
                    self.neu("Vergleich", *pos, neu)
        for t in teile:
            self.ausdruck(t)

    def _logik(self, n: ast.BoolOp, logisch: bool) -> None:
        und = isinstance(n.op, ast.And)
        a, b = self.q.von(n), self.q.bis(n)
        stuecke, pos = [], a
        for l, r in zip(n.values, n.values[1:]):
            z = self._zeichen(l, r, r"\band\b" if und else r"\bor\b")
            if z is None:
                break
            stuecke += [self.q.roh[pos:z[0]].decode("utf-8"), "or" if und else "and"]
            pos = z[1]
        else:
            self.neu("Logik", a, b, "".join(stuecke) + self.q.roh[pos:b].decode("utf-8"))
        if logisch:                          # jede Teilbedingung einzeln weglassen
            texte = [f"({self.q.text(v)})" if isinstance(v, (ast.BoolOp, ast.IfExp, ast.Lambda, ast.NamedExpr))
                     else self.q.text(v) for v in n.values]
            for i in range(len(texte)):
                rest = texte[:i] + texte[i + 1:]
                self.neu("Logik", a, b, (" and " if und else " or ").join(rest))
        for v in n.values:
            self.ausdruck(v, logisch)

    def _vorzeichen(self, n: ast.UnaryOp) -> None:
        a, b = self.q.von(n), self.q.von(n.operand)
        if isinstance(n.op, ast.Not):
            ende = a + len("not")
            while self.q.roh[ende:ende + 1] == b" ":
                ende += 1
            self.neu("Logik", a, ende, "")
            self.ausdruck(n.operand, logisch=True)
            return
        if isinstance(n.op, ast.USub) and not isinstance(n.operand, ast.Constant):
            self.neu("Rechnen", a, a + 1, "")
        self.ausdruck(n.operand)

    def _rechnen(self, n: ast.BinOp) -> None:
        if type(n.op) in RECHNEN and not _ist_text(n):
            pos = self._zeichen(n.left, n.right, RECHNEN_TEXT[type(n.op)])
            if pos:
                self.neu("Rechnen", *pos, RECHNEN[type(n.op)])
        self.ausdruck(n.left)
        self.ausdruck(n.right)

    # -- Anweisungen -----------------------------------------------------------
    def koerper(self, liste: list, funktionsende: bool = False) -> None:
        """Alle Anweisungen eines Blocks. funktionsende: Nach diesem Block kommt in der Funktion nichts mehr."""
        for i, s in enumerate(liste):
            self.anweisung(s, funktionsende and i == len(liste) - 1)

    def weglassen(self, s) -> None:
        self.ersetze("Anweisung", s, "pass")

    def anweisung(self, s, letzte: bool = False) -> None:
        self.spanne = (s.lineno, s.end_lineno)
        if _ist_log(s) or isinstance(s, (ast.Pass, ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Assert)):
            return
        if isinstance(s, ast.Expr):
            if isinstance(s.value, ast.Constant):
                return                          # Docstring
            self.weglassen(s)
            self.ausdruck(s.value)
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            self._zuweisung(s)
        elif isinstance(s, ast.AugAssign):
            self.weglassen(s)
            if type(s.op) in RECHNEN and not _ist_text(s.value):
                pos = self._zeichen(s.target, s.value, RECHNEN_TEXT[type(s.op)])
                if pos:
                    self.neu("Rechnen", *pos, RECHNEN[type(s.op)])
            self.ausdruck(s.value)
        elif isinstance(s, ast.Return):
            self._rueckgabe(s, letzte)
        elif isinstance(s, ast.Raise):
            self.weglassen(s)
            self.ausdruck(s.exc)
        elif isinstance(s, (ast.Continue, ast.Break)):
            self.ersetze("Schleife", s, "break" if isinstance(s, ast.Continue) else "continue")
            self.weglassen(s)
        elif isinstance(s, ast.Delete):
            self.weglassen(s)
        elif isinstance(s, (ast.If, ast.While)):
            self.spanne = (s.lineno, max(s.lineno, s.body[0].lineno - 1))
            if not all(_ist_log(x) for x in s.body + s.orelse):       # haengt nur ein Log-Text daran: egal
                self.bedingung(s.test)
            ende = letzte and isinstance(s, ast.If)
            self.koerper(s.body, ende)
            self.koerper(s.orelse, ende)
        elif isinstance(s, ast.For):
            self.spanne = (s.lineno, max(s.lineno, s.body[0].lineno - 1))
            self.ausdruck(s.iter)
            self._merke(s.target)
            self.koerper(s.body)
            self.koerper(s.orelse)
        elif isinstance(s, ast.With):
            self.spanne = (s.lineno, max(s.lineno, s.body[0].lineno - 1))
            for item in s.items:
                self.ausdruck(item.context_expr)
                self._merke(item.optional_vars)
            self.koerper(s.body, letzte)
        elif isinstance(s, ast.Try):
            self.koerper(s.body, letzte and not s.orelse)
            for h in s.handlers:
                self._fehlerfall(h, letzte)
            self.koerper(s.orelse, letzte)
            self.koerper(s.finalbody)
        elif isinstance(s, ast.FunctionDef):
            self.funktion_rein(s)

    def _merke(self, ziel) -> None:
        for n in ast.walk(ziel) if ziel is not None else ():
            if isinstance(n, ast.Name):
                self.bekannt.add(n.id)

    def _zuweisung(self, s) -> None:
        if s.value is None:
            return
        ziele = s.targets if isinstance(s, ast.Assign) else [s.target]
        namen = [n.id for z in ziele for n in ast.walk(z) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
        # Die ERSTE Zuweisung an einen Namen wegzulassen stuerzt nur ab (Name unbekannt), das prueft nichts.
        if not namen or all(n in self.bekannt for n in namen):
            self.weglassen(s)
        self.bekannt.update(namen)
        self.ausdruck(s.value)

    def _rueckgabe(self, s: ast.Return, letzte: bool) -> None:
        v = s.value
        if not letzte:
            self.weglassen(s)
        if v is None or (isinstance(v, ast.Constant) and v.value is None):
            return
        if not (isinstance(v, ast.Constant) and not isinstance(v.value, str)):      # Zahl/Wahrheitswert: siehe unten
            if _ist_logik(v):
                if isinstance(v, ast.BoolOp):
                    self.ersetze("Rueckgabe", v, f"not ({self.q.text(v)})")
            else:
                self.ersetze("Rueckgabe", v, "None")
        self.ausdruck(v)

    def _fehlerfall(self, h: ast.ExceptHandler, letzte: bool) -> None:
        self.spanne = (h.lineno, max(h.lineno, h.body[0].lineno - 1))
        if isinstance(h.type, ast.Tuple):
            for i in range(len(h.type.elts)):
                rest = [self.q.text(e) for j, e in enumerate(h.type.elts) if j != i]
                self.ersetze("Fehlerfall", h.type, f"({', '.join(rest)},)")
        if h.name:
            self.bekannt.add(h.name)
        erste = h.body[0]
        self.spanne = (erste.lineno, erste.end_lineno)
        if not (isinstance(erste, ast.Raise) and erste.exc is None):
            kopf = self.q.zeilen_ansicht(self.q.von(h), self.q.von(h) + 1)
            self.neu("Fehlerfall", self.q.von(erste), self.q.bis(erste), "raise", (kopf + " ...", kopf + " raise"))
        self.koerper(h.body, letzte)

    # -- Einstieg --------------------------------------------------------------
    def funktion_rein(self, f: ast.FunctionDef, bis: Optional[str] = None) -> None:
        aussen = set(self.bekannt)
        a = f.args
        self.bekannt |= {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs}
        self.spanne = (f.body[0].lineno, f.end_lineno)
        for d in a.defaults + [x for x in a.kw_defaults if x is not None]:
            self.ausdruck(d)
        rumpf = f.body
        if bis is not None:
            for i, s in enumerate(rumpf):
                if self.q.text(s).startswith(bis):
                    rumpf = rumpf[:i]
                    break
        self.koerper(rumpf, funktionsende=bis is None)
        self.bekannt = aussen


# ---------------------------------------------------------------------------
def einstellungen_lesen(wurzel: Path) -> set[str]:
    """Schluessel aus DEFAULT_SETTINGS, ohne app.config zu laden (das wuerde Ordner anlegen und .env lesen)."""
    datei, name = Z.EINSTELLUNGEN
    pfad = wurzel / datei
    if not pfad.exists():
        return set()
    for n in ast.parse(pfad.read_bytes()).body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            return {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
    return set()


def _gueltige(q: Quelltext, knoten, mutanten: list[Mutant]) -> Iterator[Mutant]:
    """Nur Mutanten, mit denen sich die Funktion uebersetzen laesst und wirklich anders ist."""
    a, b = q.anfang[knoten.lineno - 1], q.bis(knoten)
    kopf = b"if 1:\n" if knoten.col_offset else b""     # macht eine eingerueckte Methode allein uebersetzbar

    def nackt(text: bytes) -> bytes:
        return re.sub(rb"[\s(),]", b"", text)

    for m in mutanten:
        neu = m.neu.encode("utf-8")
        text = kopf + q.roh[a:m.start] + neu + q.roh[m.ende:b]
        try:
            compile(text, "<mutant>", "exec")
        except SyntaxError:
            continue
        # Nur anders geklammert? Der genaue Vergleich ist langsam und lohnt nur, wenn sonst alles gleich ist.
        if nackt(neu) != nackt(q.roh[m.start:m.ende]) or ast.dump(ast.parse(text)) != ast.dump(ast.parse(kopf + q.roh[a:b])):
            yield m


def _bereich(ziele: list[tuple[str, str]], name: str) -> str:
    for bereich, muster in ziele:
        if fnmatch.fnmatchcase(name, muster):
            return bereich
    return Z.AUS


def baue(datei: str, roh: bytes, ziele: list[tuple[str, str]], einstellungen: set[str] = frozenset(),
         nur_bis: Optional[dict] = None, ersatz: Optional[Counter] = None) -> list[Mutant]:
    """Alle Mutanten einer Datei fuer die Funktionen, die in `ziele` stehen."""
    q = Quelltext(roh)
    nur_bis = Z.NUR_BIS if nur_bis is None else nur_bis
    ersatz = Counter() if ersatz is None else ersatz
    alle: list[Mutant] = []

    def nimm(knoten, name: str) -> None:
        bereich = _bereich(ziele, name)
        if bereich == Z.AUS:
            return
        s = Sammler(q, datei, name, bereich, einstellungen, ersatz)
        if isinstance(knoten, ast.FunctionDef):
            s.funktion_rein(knoten, nur_bis.get((datei, name)))
        else:                                   # Konstante auf Modul- oder Klassenebene
            s.spanne = (knoten.lineno, knoten.end_lineno)
            s.ausdruck(knoten.value)
        gezaehlt: Counter = Counter()
        neue = list(_gueltige(q, knoten, s.mutanten))
        for m in neue:
            m.nr = gezaehlt[(m.vorher, m.nachher)]
            gezaehlt[(m.vorher, m.nachher)] += 1
        for m in neue:
            m.gleiche = gezaehlt[(m.vorher, m.nachher)]
        alle.extend(neue)

    def gehe(koerper: list, vorne: str) -> None:
        for n in koerper:
            if isinstance(n, ast.FunctionDef):
                nimm(n, vorne + n.name)
            elif isinstance(n, ast.ClassDef):
                gehe(n.body, f"{vorne}{n.name}.")
            elif isinstance(n, ast.Assign) and len(n.targets) == 1:
                t = n.targets[0]
                if isinstance(t, ast.Name):
                    nimm(n, vorne + t.id)
                elif isinstance(t, ast.Tuple) and all(isinstance(x, ast.Name) for x in t.elts):
                    nimm(n, vorne + "/".join(x.id for x in t.elts))

    gehe(q.baum.body, "")
    return alle
