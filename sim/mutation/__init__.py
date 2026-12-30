"""Mutationstests: baut in KOPIEN des Codes kleine Fehler ein und prueft, ob unsere Tests sie bemerken.

Schlaegt ein Test an, ist der Fehler "erwischt". Bleiben alle Tests gruen, hat er "ueberlebt": dort fehlt ein Test.
Start:  python -m sim.mutation            Erklaerung: gemeinsam/wissen/mutationstests.md

  ziele.py      welche Funktionen geprueft werden und wie viel Geld daran haengt
  mutanten.py   baut die Fehler (Modul ast, eine Aenderung je Mutant)
  testlauf.py   startet ein einzelnes Testskript: ohne Netz, mit Not-Stopp, misst ausgefuehrte Zeilen
  lauf.py       Kopien anlegen, Tests zuordnen, parallel ausfuehren
  bericht.py    Tabellen und Liste der Ueberlebenden
  gleichwertig.json   Fehler, die am Verhalten nichts aendern, mit Begruendung
"""
