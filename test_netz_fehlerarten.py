"""
test_netz_fehlerarten.py - Tests fuer die Normpruefung der Fehlerart (netz_kurzschluss.fehlerarten)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_fehlerarten.py   (oder: pytest test_netz_fehlerarten.py)

Grundlage: DIN EN 60909-0:2016-12, 7.1.1 mit Bild 7, 7.3 Gl. (45), 7.4 Gl. (48) bis (50),
7.5 Gl. (54). Geprueft am 30.11.2026 in der VDE NormenBibliothek.

Prueft:
 1. Gegenrechnung im Leitersystem (abc, ohne Normformeln): Ik3, Ik2, Ik1, Ik2EL2, Ik2EL3 und
    IkE2E aus Z_abc = A * diag(Z0, Z1, Z2) * A^-1 und den Fehlerbedingungen.
 2. Werte des Ergebnisses werden uebernommen (Ik3, Ik1), Ik2 = sqrt(3)/2 * Ik3.
 3. Normaussagen: Z0 > Z1 -> dreipolig groesster Leiterstrom, einpolig groesster Erdstrom.
    Z0 < Z1 -> Ik3 < Ik1 < IkE2E (7.5). Z0 = Z1 -> Gleichstand, dreipolig bleibt.
 4. Zufaellige Impedanzen: Formeln = Leitersystem, Aussagen aus 3. gelten.
 5. Ueber einen Dy-Trafo (Nullsystem gesperrt, Mit-/Gegensystem gedreht): einpolig kommt mit
    Ik1/sqrt(3) an, zwei- und zweipolig mit Erdberuehrung genau mit Ik3 (Erklaerungstext).
 6. Beispielnetze: K1 und K5 (starr geerdet) melden, die 10-kV-Knoten nicht.
 7. Bezeichnungen: eine Stelle (konstanten_netz), Uebersichtstabelle vollstaendig.
 8. Robustheit: leeres Ergebnis, fehlende Werte, nie eine Ausnahme.
"""

import cmath
import math
import random
from pathlib import Path

import numpy as np

import konstanten_netz as KN
import netz_kurzschluss as KS
from netz_modell import Netz
from netz_topologie import HINWEIS

HIER = Path(__file__).parent / "beispielnetze"
A = cmath.exp(2j * math.pi / 3.0)
W3 = math.sqrt(3.0)
T = np.array([[1, 1, 1], [1, A * A, A], [1, A, A * A]], dtype=complex)   # abc = T * (0, 1, 2)


def _nah(a, b, rel=1e-9):
    return a is not None and b is not None and abs(a - b) <= rel * max(abs(b), 1e-12)


def _ergebnis(z1: complex, z0: complex | None, UN=0.4, kid="K") -> KS.KurzschlussErgebnis:
    """Ergebnis mit einem Knoten, Ik3 und Ik1 wie in netz_kurzschluss aus Z1 und Z0 gerechnet."""
    E = KS.c_faktor(UN, KS.MAX) * UN / W3
    ik3 = abs(E / z1)
    ik1 = None if z0 is None else abs(3 * E / (2 * z1 + z0))
    erg = KS.KurzschlussErgebnis()
    erg.knoten[kid] = KS.KnotenIk(kid, UN, ik3, ik3, None, z1, None, ik1, None, z0)
    return erg


def _leitersystem(z1: complex, z0: complex, E: float) -> dict:
    """Unabhaengige Rechnung im abc-System (Thevenin am Fehlerort, Z2 = Z1)."""
    Zabc = T @ np.diag([z0, z1, z1]) @ np.linalg.inv(T)
    Eabc = E * np.array([1, A * A, A])
    I3 = np.linalg.solve(Zabc, Eabc)                                 # alle drei Leiter an Erde
    ia1 = Eabc[0] / Zabc[0, 0]                                       # L1 gegen Erde
    # L2 und L3 gegen Erde (Ia = 0, Vb = Vc = 0)
    Ibc = np.linalg.solve(Zabc[1:, 1:], Eabc[1:])
    # L2 gegen L3 ohne Erde: Ib = -Ic = I, Vb = Vc
    d = (Zabc[1, 1] - Zabc[2, 1]) - (Zabc[1, 2] - Zabc[2, 2])
    i2 = (Eabc[1] - Eabc[2]) / d
    return {"Ik3": abs(I3[0]), "Ik2": abs(i2), "Ik1": abs(ia1),
            "Ik2EL2": abs(Ibc[0]), "Ik2EL3": abs(Ibc[1]), "IkE2E": abs(Ibc[0] + Ibc[1])}


# ── 1. Gegenrechnung im Leitersystem ─────────────────────────────────────────
def test_gegenrechnung_leitersystem():
    for z1, z0 in ((0.0045 + 0.0060j, 0.0040 + 0.0050j),        # Z0 < Z1 (Niederspannung, Dyn)
                   (0.10 + 1.0j, 3.0 + 4.0j),                    # Z0 > Z1
                   (0.02 + 0.2j, 0.02 + 0.2j)):                  # Z0 = Z1
        fa = KS.fehlerarten(_ergebnis(z1, z0))["K"]
        E = KS.c_faktor(0.4, KS.MAX) * 0.4 / W3
        ref = _leitersystem(z1, z0, E)
        for key, wert in (("Ik3", fa.Ik3_kA), ("Ik2", fa.Ik2_kA), ("Ik1", fa.Ik1_kA),
                          ("Ik2EL2", fa.Ik2EL2_kA), ("Ik2EL3", fa.Ik2EL3_kA),
                          ("IkE2E", fa.IkE2E_kA)):
            assert _nah(wert, ref[key], 1e-9), (key, wert, ref[key])
    print("Leitersystem OK: Gl. (45), (48) bis (50) und (54) stimmen mit der abc-Rechnung überein.")


# ── 2. Uebernahme aus dem Ergebnis ───────────────────────────────────────────
def test_werte_aus_dem_ergebnis():
    erg = KS.berechne(Netz.laden(HIER / "industrie_10kV.json"))
    fa = KS.fehlerarten(erg)
    assert set(fa) == {"K1", "K2", "K3", "K4", "K5"}
    for kid, f in fa.items():
        r = erg.knoten[kid]
        assert f.Ik3_kA == r.Ik_max_kA and f.Ik1_kA == r.Ik1_max_kA
        assert _nah(f.Ik2_kA, KN.f_2pol * f.Ik3_kA, 1e-12)
    # Werte im Referenznetz (30.11.2026, mit Motoren)
    k5 = fa["K5"]
    assert round(k5.Ik3_kA, 2) == 35.30 and round(k5.Ik1_kA, 2) == 37.29
    assert round(k5.Ik2E_kA, 2) == 36.99 and round(k5.IkE2E_kA, 2) == 39.50
    assert round(abs(k5.Z0_Z1), 2) == 0.84
    print("Übernahme OK: Ik3 und Ik1 aus dem Ergebnis, Ik2 = √3/2 · Ik3, K5 wie gerechnet.")


# ── 3. Normaussagen ──────────────────────────────────────────────────────────
def test_normaussagen():
    # Z0 > Z1: dreipolig groesster Leiterstrom, einpolig groesster Erdstrom (7.1.1)
    f = KS.fehlerarten(_ergebnis(0.1 + 1j, 0.3 + 3j))["K"]
    assert f.leiter_max[0] == KS.DREIPOLIG and f.erde_max[0] == KS.EINPOLIG
    # Z0 < Z1: Ik3 < Ik1 < IkE2E (7.5), groesster Leiterstrom nicht dreipolig (7.4)
    f = KS.fehlerarten(_ergebnis(0.1 + 1j, 0.05 + 0.5j))["K"]
    assert f.Ik3_kA < f.Ik1_kA < f.IkE2E_kA
    assert f.leiter_max[0] != KS.DREIPOLIG and f.erde_max[0] == KS.ZWEIPOLIG_ERDE
    # Z0 = Z1: alle gleich, die Regel behaelt dreipolig bzw. einpolig (kein Rundungshinweis)
    f = KS.fehlerarten(_ergebnis(0.1 + 1j, 0.1 + 1j))["K"]
    assert _nah(f.Ik1_kA, f.Ik3_kA, 1e-12) and _nah(f.IkE2E_kA, f.Ik1_kA, 1e-12)
    assert f.leiter_max[0] == KS.DREIPOLIG and f.erde_max[0] == KS.EINPOLIG
    assert KS.fehlerart_meldungen({"K": f}) == []
    # ohne Nullsystem (nicht geerdet): nur drei- und zweipolig
    f = KS.fehlerarten(_ergebnis(0.1 + 1j, None))["K"]
    assert f.Ik1_kA is None and f.IkE2E_kA is None and f.erde_max is None
    assert f.leiter_max == (KS.DREIPOLIG, f.Ik3_kA)
    print("Normaussagen OK: Z0 > Z1 dreipolig, Z0 < Z1 Ik3 < Ik1 < IkE2E, Gleichstand dreipolig.")


# ── 4. Zufaellige Impedanzen ─────────────────────────────────────────────────
def test_zufall():
    rnd = random.Random(30112026)
    for _ in range(400):
        x1 = rnd.uniform(0.01, 2.0)
        z1 = complex(x1 * rnd.uniform(0.05, 0.6), x1)
        k = rnd.uniform(0.1, 6.0)
        phi = rnd.uniform(-0.3, 0.3)                      # Z0 auch mit anderem Winkel
        z0 = z1 * k * cmath.exp(1j * phi)
        UN = rnd.choice((0.4, 10.0, 110.0))
        f = KS.fehlerarten(_ergebnis(z1, z0, UN))["K"]
        ref = _leitersystem(z1, z0, KS.c_faktor(UN, KS.MAX) * UN / W3)
        assert _nah(f.Ik2EL2_kA, ref["Ik2EL2"], 1e-8) and _nah(f.IkE2E_kA, ref["IkE2E"], 1e-8)
        assert _nah(f.Ik1_kA, ref["Ik1"], 1e-8)
        # Der gemeldete groesste Leiterstrom ist wirklich der groesste
        assert f.leiter_max[1] >= max(ref["Ik3"], ref["Ik2"], ref["Ik1"], ref["Ik2EL2"],
                                      ref["Ik2EL3"]) * (1 - 1e-6)
        assert f.erde_max[1] >= max(ref["Ik1"], ref["IkE2E"]) * (1 - 1e-6)
        # Gleiche Winkel (Bild 7): Z0 > Z1 -> dreipolig, Z0 < Z1 -> Ik3 < Ik1 < IkE2E
        g = KS.fehlerarten(_ergebnis(z1, z1 * k, UN))["K"]
        if k > 1.0 + 1e-9:
            assert g.leiter_max[0] == KS.DREIPOLIG and g.erde_max[0] == KS.EINPOLIG
        elif k < 1.0 - 1e-9:
            assert g.Ik3_kA < g.Ik1_kA < g.IkE2E_kA
    print("Zufall OK: 400 Impedanzpaare, Formeln = Leitersystem, Aussagen aus Bild 7 gelten.")


# ── 5. Uebertragung ueber einen Dy-Trafo ─────────────────────────────────────
def _os_max(I1, I2, phi):
    """Groesster Leiterstrom auf der D-Seite: Nullsystem gesperrt, Mit/Gegen um +/-phi gedreht."""
    s = cmath.exp(1j * phi)
    I = T @ np.array([0.0, I1 * s, I2 / s])
    return max(abs(x) for x in I)


def test_dy_uebertragung():
    rnd = random.Random(5)
    for _ in range(200):
        x1 = rnd.uniform(0.01, 1.0)
        z1 = complex(x1 * rnd.uniform(0.05, 0.6), x1)
        z0 = z1 * rnd.uniform(0.1, 5.0)
        E = 1.0
        ik3 = abs(E / z1)
        n = z1 * z1 + 2 * z1 * z0
        einpol = E / (2 * z1 + z0)                                  # I1 = I2 = I0
        zweipol = (E / (2 * z1), -E / (2 * z1))                     # I1 = -I2
        zweipol_e = (E * (z1 + z0) / n, -E * z0 / n)                # Gl. (48)/(49) in Komponenten
        for phi in (math.radians(150), math.radians(-30), math.radians(30)):   # Dyn5, Dyn11, Dyn1
            assert _nah(_os_max(einpol, einpol, phi), abs(3 * einpol) / W3, 1e-9)
            assert _nah(_os_max(*zweipol, phi), ik3, 1e-9)          # 2/sqrt(3) * Ik2 = Ik3
            assert _nah(_os_max(*zweipol_e, phi), ik3, 1e-9)
            assert abs(3 * einpol) / W3 < ik3                       # Ik1 <= 1,5 Ik3 < sqrt(3) Ik3
    print("Dy-Trafo OK: einpolig Ik1/√3, zweipolig mit und ohne Erde genau Ik3 (Dyn5, Dyn11, Dyn1).")


# ── 6. Beispielnetze ─────────────────────────────────────────────────────────
def test_beispielnetze():
    for datei, erde_mittelspannung in (("industrie_10kV.json", False),
                                       ("industrie_10kV_noe.json", True),
                                       ("industrie_10kV_ring.json", False)):
        erg = KS.berechne(Netz.laden(HIER / datei))
        fa = KS.fehlerarten(erg)
        meld = KS.fehlerart_meldungen(fa)
        assert [m.ids for m in meld] == [("K1",), ("K5",)], datei
        assert all(m.stufe == HINWEIS for m in meld)
        for kid in ("K2", "K3", "K4"):                               # 10 kV: dreipolig
            assert fa[kid].leiter_max[0] == KS.DREIPOLIG
            assert (fa[kid].erde_max is not None) == erde_mittelspannung
            if erde_mittelspannung:                                  # niederohmig: Z0 >> Z1
                assert fa[kid].erde_max[0] == KS.EINPOLIG and abs(fa[kid].Z0_Z1) > 1.0
        k5 = [m.text for m in meld if m.ids == ("K5",)][0]
        assert k5.startswith("K5: größter Leiterstrom einpolig ") and "zweipolig mit Erdberührung" in k5
    print("Beispielnetze OK: Hinweis nur an K1 (110 kV) und K5 (0,4 kV), 10 kV dreipolig.")


# ── 7. Bezeichnungen und Uebersicht ──────────────────────────────────────────
def test_bezeichnungen():
    assert KS.IK_MAX == KN.IK_MAX == "Ik″ max 3-pol." and KS.IK_MIN == KN.IK_MIN == "Ik″ min 2-pol."
    assert KS.IK1_MAX == "Ik1″ max 1-pol." and KS.IK1_MIN == "Ik1″ min 1-pol."
    assert KS.bezeichnung(KS.MAX) == KS.IK_MAX and KS.bezeichnung(KS.MIN) == KS.IK_MIN
    zeilen = KS.stromuebersicht()
    groessen = [z["Größe"] for z in zeilen]
    for g in (KS.IK_MAX, KS.IK_MAX_NETZ, KS.IK_MIN, KS.IK1_MAX, KS.IK1_MIN):
        assert g in groessen
    assert all(set(z) == {"Größe", "Fehlerart", "Rechnung", "Wofür im Tool", "Norm"} for z in zeilen)
    assert "Tabelle 2" in [z for z in zeilen if z["Größe"] == KS.IK_MIN][0]["Norm"]
    print("Bezeichnungen OK: eine Stelle, Übersicht vollständig.")


# ── 8. Robustheit ────────────────────────────────────────────────────────────
def test_robustheit():
    assert KS.fehlerarten(KS.KurzschlussErgebnis()) == {}
    erg = KS.KurzschlussErgebnis()
    erg.knoten["A"] = KS.KnotenIk("A", 10.0)                          # nichts berechnet
    erg.knoten["B"] = KS.KnotenIk("B", 10.0, 5.0, 5.0, None, 0j)      # Z = 0
    erg.knoten["C"] = KS.KnotenIk("C", 10.0, 5.0, 5.0, None, "Unsinn")
    assert KS.fehlerarten(erg) == {}
    assert KS.fehlerart_meldungen({}) == []
    assert KS.fehlerarten(KS.berechne(Netz())) == {}
    print("Robustheit OK: leere und unsinnige Ergebnisse ohne Ausnahme.")


if __name__ == "__main__":
    test_gegenrechnung_leitersystem()
    test_werte_aus_dem_ergebnis()
    test_normaussagen()
    test_zufall()
    test_dy_uebertragung()
    test_beispielnetze()
    test_bezeichnungen()
    test_robustheit()
    print("\nAlle Prüfungen bestanden.")
