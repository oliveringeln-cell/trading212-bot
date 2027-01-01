"""Zufallstests: ein paar hundert zufaellige Ablaeufe mit festen Startwerten, Swing-Modus und ETF-Modus.
Start:  python tests/test_zufall.py          (aus dem Projektordner, dauert 2 bis 4 Minuten)

Regeln und Ereignisse stehen in tests/nachbau_swing.py, tests/nachbau_etf.py und tests/nachbau_zurueck.py. Dort lassen sich auch viel mehr Ablaeufe starten
(vor einem Einsatz mit echtem Geld mindestens 2.000) und einzelne genau ansehen. Ein Verstoss gegen eine Regel macht diesen Test rot.

Die Swing-Startwerte sind keine beliebigen: In jedem davon hat eine fruehere Fassung des Bots eine Regel verletzt."""
import os, pathlib, subprocess, sys

HIER = pathlib.Path(__file__).resolve().parent
SWING = [1027, 1051, 1071, 1090, 1097, 1119, 1141, 1553, 1556, 1584, 1596, 1601, 1617, 1634, 2012, 2075, 2150, 2516, 2528, 2572, 2636,
         3009, 3149, 3151, 3531, 3541, 3562, 3609, 5032, 5036, 5056, 5106, 5136, 5146, 5176, 5182, 5201, 5212, 5238, 5248, 5424, 5546,
         5550, 5595, 5622, 5640, 5642, 5681, 5716, 5737, 6007, 6033, 6041, 6043, 6055, 6095, 6102, 6147, 6156, 6166, 6174, 6226, 6231,
         6247, 6399, 6504, 6551, 6587, 6595, 6607, 6633, 6639, 6688, 6696, 6697, 6702, 6710, 6717, 6741, 6835, 7000, 7018, 7046, 7062,
         7084, 7141, 7147, 7172, 7211, 8884, 2000408, 3000737]
GEDRAENGE = 60          # so viele Ablaeufe, in denen fast alles im selben Titel passiert, dazu bekannte Startwerte
GEDRAENGE_BEKANNT = [1000661, 1000670, 1001182, 1001252, 1001554, 1001902, 1001956, 1002109, 1010207, 1010537, 1011036, 1011060, 1011227,
                     1011269, 1011626, 1012133, 1013179, 1013349, 1013417, 1021638, 1022159, 1022266, 1023465, 1030889,
                     1032182, 1033075, 1040279, 1040380, 1040620, 1041071, 1042641,
                     1043507, 1051070, 1051304, 1051324, 1051542]
IN_TEILEN = 24          # dazu Ablaeufe, in denen Orders in Teilen durchgehen und die Order-Historie andere Formen hat
# Ablaeufe mit ein oder zwei Aktiensplits. Auch in diesen Startwerten hat eine fruehere Fassung eine Regel verletzt
SPLITS = [1000000135, 1000000738, 1001000255, 1002000313, 1002000387]
ETF_JE_PROFIL = 4


def lauf(name: str, *argumente) -> None:
    prozesse = os.environ.get("TEST_PROZESSE") or str(max(2, min(6, (os.cpu_count() or 2) - 1)))      # die Grenze aus tests/alle.py gilt auch hier
    r = subprocess.run([sys.executable, "-W", "ignore", str(HIER / name), *argumente, "--prozesse", prozesse], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(r.stdout.strip()[-6000:])
    assert r.returncode == 0, f"{name} {' '.join(argumente)}: Regel verletzt (oben steht der Startwert, ansehen mit --saat)"


def test_swing_bekannte_startwerte():
    lauf("nachbau_swing.py", "--saaten", ",".join(map(str, SWING)))


def test_swing_gedraenge():
    lauf("nachbau_swing.py", "--ab", "1000000", "--laeufe", str(GEDRAENGE))
    lauf("nachbau_swing.py", "--saaten", ",".join(map(str, GEDRAENGE_BEKANNT)))


def test_swing_in_teilen():
    lauf("nachbau_swing.py", "--ab", "3000000", "--laeufe", str(IN_TEILEN))


def test_swing_aktiensplits():
    lauf("nachbau_swing.py", "--saaten", ",".join(map(str, SPLITS)))
    lauf("nachbau_swing.py", "--ab", "1000020000", "--laeufe", "24")


def test_etf():
    lauf("nachbau_etf.py", "--laeufe", str(ETF_JE_PROFIL))


def test_etf_aktiensplits():
    for profil in ("sauber", "alles"):          # alle 22 Profile dauern zu lange, die laufen in den grossen Runden
        lauf("nachbau_etf.py", "--profil", profil, "--ab", "1000020000", "--laeufe", "2")


def test_etf_fahrplan():
    """Wie im Uebungslauf auf dem Server: jeden Abend ein anderer Einsatz, zwei Wochen "Halten", dazu die zweite Kursquelle."""
    lauf("nachbau_etf.py", "--profil", "sauber,orders,kill,alles", "--fahrplan", "--laeufe", "3")
    lauf("nachbau_etf.py", "--profil", "yahoo", "--fahrplan", "--ab", "121", "--laeufe", "3")      # hier sind beide Kursquellen am selben Tag gestoert


def test_etf_aeltere_sicherung():
    """Der Server faellt aus, und der Bot laeuft mit einer aelteren Sicherung von data/ weiter oder ganz ohne."""
    lauf("nachbau_zurueck.py", "--profil", "sauber,orders", "--laeufe", "4")
    lauf("nachbau_zurueck.py", "--profil", "kill,absturz", "--ab", "32", "--laeufe", "7")      # 34: Kill-Switch nannte vergessene Stuecke nicht, 38: doppelt gekauft


if __name__ == "__main__":
    test_swing_bekannte_startwerte()
    test_swing_gedraenge()
    test_swing_in_teilen()
    test_swing_aktiensplits()
    test_etf()
    test_etf_aktiensplits()
    test_etf_fahrplan()
    test_etf_aeltere_sicherung()
    print("ALLE ZUFALLSTESTS BESTANDEN")
