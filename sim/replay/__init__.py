"""Replay: der ECHTE, unveränderte Bot (app/) läuft über alte Kurse.

Ersetzt werden nur vier Dinge: die Uhr, Trading 212, der Kursabruf und die Meldungen.
Kein echter Broker, kein Netz, keine .env. Anleitung und Ergebnisse: gemeinsam/wissen/replay.md

    python -m sim.replay lauf --von 2017-01-01 --bis 2026-12-24
    python -m sim.replay stoerung --laeufe 200
    python -m sim.replay vergleich
"""
