"""
test_netz_schutzrollen.py - Tests fuer Hauptschutz und Rollen (netz_schutzrollen.py)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_schutzrollen.py   (oder: pytest test_netz_schutzrollen.py)

Prueft:
 1. Inventur vollstaendig: jede Funktion schutz_* der Rechenkerne hat einen Eintrag im Katalog
    (eine neue Funktion in einem Tab faellt hier auf).
 2. Referenznetz: Hauptschutz je Betriebsmittel, Rolle jeder Adapter-Stufe, Inventur je Element
    (jede Funktion des Rechenkerns genau einmal, auch die des nicht gewaehlten Leitungsgeraets).
 3. Trafo: Grenze Sn = 5 MVA (konstanten_trafo.Sn_min_87T), darunter Buchholz + UMZ.
 4. Leitung: 7SA6 -> 21, 7SD5 -> 87L mit 21 als Reserve. Hinweis zur kurzen Leitung nur mit
    gesetzter Leitungsart (sonst nimmt der Rechenkern "Freileitung" an).
 5. Motor: 50-2-Fenster (1,6 x Anlauf < 50-2 < Ik min 2-pol.) in allen Faellen.
 6. Erdstufen: Spalte "Stufen im Netz" nur mit vorhandenen Stufen, Text je Sternpunkt.
 7. Jede Stufe des Adapters hat eine Rolle (alle Beispielnetze).
 8. Robustheit: leeres Netz, Element ohne Parameter, Unsinn, nie eine Ausnahme.
"""

from pathlib import Path

import calc_leitung
import calc_motor
import calc_trafo
import konstanten_motor
import konstanten_trafo
import netz_adapter
import netz_schutzrollen as R
from netz_modell import Netz
from netz_topologie import WARNUNG

HIER = Path(__file__).parent / "beispielnetze"


def _netz(datei="industrie_10kV.json") -> Netz:
    return Netz.laden(HIER / datei)


def _p(n, eid, **neu):
    p = dict(n.elemente[eid].p)
    for k, v in neu.items():
        if v is None:
            p.pop(k, None)
        else:
            p[k] = v
    n.parameter_setzen(eid, p)


def _haupt(erg, eid):
    return next(h for h in erg.hauptschutz if h.element == eid)


def _funktionen(erg, eid):
    return {f.funktion: f for f in erg.funktionen if f.element == eid}


# ── 1. Inventur ──────────────────────────────────────────────────────────────
def test_inventur_vollstaendig():
    for typ, kern in (("trafo", calc_trafo), ("leitung", calc_leitung), ("motor", calc_motor)):
        im_kern = R.funktionen_im_kern(typ)
        assert im_kern, typ
        fehlt = [f for f in im_kern if f not in R._KATALOG[typ]]
        assert not fehlt, f"{typ}: Funktionen ohne Rolle im Katalog: {fehlt}"
        zuviel = [f for f in R._KATALOG[typ] if f not in im_kern]
        assert not zuviel, f"{typ}: Katalog nennt Funktionen, die es im Rechenkern nicht gibt: {zuviel}"
    print("Inventur OK: jede Funktion schutz_* der drei Rechenkerne hat eine Rolle.")


# ── 2. Referenznetz ──────────────────────────────────────────────────────────
def test_referenznetz():
    n = _netz()
    erg = R.ermittle(n)
    assert [h.element for h in erg.hauptschutz] == ["E1", "L1", "L2", "M1", "T1", "T2"]
    assert _haupt(erg, "T1").hauptschutz == "87T Differentialschutz"
    assert _haupt(erg, "T1").im_netz == R.NETZ_ABSOLUT
    assert _haupt(erg, "T2").hauptschutz == "Buchholz + UMZ (I>> OS)"
    assert _haupt(erg, "L1").hauptschutz == "21 Distanzschutz" and _haupt(erg, "L1").geraet == "7SA6"
    assert _haupt(erg, "L1").im_netz == R.NETZ_ZONEN
    m1 = _haupt(erg, "M1")
    assert m1.hauptschutz == "50-2 Hochstromstufe + 49 Überlast" and m1.status == "OK"
    assert "1204 A" in m1.pruefung and "6800 A" in m1.pruefung
    assert _haupt(erg, "E1").im_netz == R.NETZ_GRENZE
    assert erg.meldungen == []
    # Rollen der Stufen
    rolle = lambda e, s: R.rolle_der_stufe(erg, e, s)
    assert rolle("T1", "I>> OS") == R.RESERVE and rolle("T2", "I>> OS") == R.HAUPT
    assert rolle("T2", "I> OS") == R.RESERVE and rolle("T2", "I>> US") == R.RESERVE
    assert rolle("M1", "I>> (50-2)") == R.HAUPT and rolle("M1", "Ip") == R.RESERVE
    assert rolle("L1", "Iph>>") == R.RESERVE and rolle("E1", "I> NB") == R.NB
    assert rolle("X9", "I>") == "–"
    # Inventur je Element: alle Funktionen des Rechenkerns (Leitung 7SA6 ohne 87L)
    f_t1 = _funktionen(erg, "T1")
    assert len(f_t1) == len(R.funktionen_im_kern("trafo"))
    f_t2 = _funktionen(erg, "T2")
    assert "63 Buchholzschutz (Öltrafo)" in f_t2 and f_t2["87T Differentialschutz"].rolle == R.OPTIONAL
    f_l1 = _funktionen(erg, "L1")
    assert f_l1["87L Leitungsdifferentialschutz"].rolle == R.OPTIONAL
    assert len(f_l1) == len(R.funktionen_im_kern("leitung"))
    f_m1 = _funktionen(erg, "M1")
    assert f_m1["49 Überlast (thermisches Abbild)"].rolle == R.HAUPT
    assert f_m1["50-1 / 51 UMZ und AMZ (I>, Ip)"].stufen == ("I> (50-1)", "Ip")
    # 87N: YNd5 an starr geerdeter K1, Dyn5 an starr geerdeter K5
    assert f_t1["87N Erdfehler-Differentialschutz"].rolle == R.ERDE
    assert "K1" in f_t1["87N Erdfehler-Differentialschutz"].begruendung
    assert "K5" in f_t2["87N Erdfehler-Differentialschutz"].begruendung
    print("Referenznetz OK: T1 87T, T2 Buchholz + UMZ, L1/L2 21, M1 50-2 + 49 im Fenster.")


# ── 3. Trafo: Grenze 5 MVA ───────────────────────────────────────────────────
def test_trafo_grenze():
    n = _netz()
    grenze = konstanten_trafo.Sn_min_87T
    _p(n, "T2", Sn_MVA=grenze)
    erg = R.ermittle(n)
    assert _haupt(erg, "T2").hauptschutz == "87T Differentialschutz"
    assert R.rolle_der_stufe(erg, "T2", "I>> OS") == R.RESERVE
    _p(n, "T2", Sn_MVA=grenze * 0.999)
    erg = R.ermittle(n)
    assert _haupt(erg, "T2").hauptschutz == "Buchholz + UMZ (I>> OS)"
    assert R.rolle_der_stufe(erg, "T2", "I>> OS") == R.HAUPT
    print("Trafo-Grenze OK: ab 5 MVA 87T, darunter Buchholz + UMZ.")


# ── 4. Leitung ───────────────────────────────────────────────────────────────
def test_leitung_geraet():
    n = _netz()
    _p(n, "L1", leitgeraet="Leitungsdifferential 7SD5")
    erg = R.ermittle(n)
    h = _haupt(erg, "L1")
    assert h.geraet == "7SD5" and h.hauptschutz == "87L Leitungsdifferentialschutz"
    assert h.im_netz == R.NETZ_ABSOLUT
    f = _funktionen(erg, "L1")
    assert f["21 Distanzschutz"].rolle == R.RESERVE
    assert f["85 Signalvergleich (Teleschutz)"].rolle == R.OPTIONAL
    assert len(f) == len(R.funktionen_im_kern("leitung"))
    # Hinweis "kurze Leitung" nur mit gesetzter Leitungsart (L2 ist 1,2 km, 7SA6)
    assert _haupt(R.ermittle(n), "L2").status == ""
    _p(n, "L2", leitungsart="Kabel")
    h2 = _haupt(R.ermittle(n), "L2")
    assert h2.status == "Hinweis" and "kabel" in h2.pruefung and "7SD5" in h2.pruefung
    # UMZ nur bei U-Ausfall: wird gestaffelt (mit Warnung des Adapters), Einschraenkung sichtbar
    umz = "50/51 UMZ (Iph>, Iph>>)"
    _p(n, "L2", uebs_betriebsart="Ein: bei U-Ausfall")
    assert "nur bei Spannungsausfall" in _funktionen(R.ermittle(n), "L2")[umz].im_netz
    _p(n, "L2", uebs_betriebsart="Aus")
    assert _funktionen(R.ermittle(n), "L2")[umz].im_netz == "nicht gestaffelt: Not-UMZ ausgeschaltet"
    _p(n, "L2", uebs_betriebsart="Ein: immer aktiv")
    assert _funktionen(R.ermittle(n), "L2")[umz].im_netz == R.NETZ_PHASE
    print("Leitung OK: 7SA6 -> 21, 7SD5 -> 87L, Hinweis nur mit Leitungsart.")


# ── 5. Motor: 50-2-Fenster ───────────────────────────────────────────────────
def test_motor_fenster():
    n = _netz()
    I_anl = netz_adapter.anlaufstrom_A(netz_adapter.erzeuge_schutzstufen(n).p_voll["M1"])
    unten = konstanten_motor.f_50_2_Anlauf_Sicherheit * I_anl
    # unter 1,6 x Anlauf: Pruefen, aber keine eigene Meldung (meldet die Stromstaffelung)
    _p(n, "M1", f_50_2=7.0)
    erg = R.ermittle(n)
    h = _haupt(erg, "M1")
    assert h.status == "Prüfen!" and "löst im Anlauf aus" in h.pruefung and erg.meldungen == []
    # ueber Ik min 2-pol. an K3 (6,8 kA): Meldung
    _p(n, "M1", f_50_2=60.0)
    erg = R.ermittle(n)
    assert _haupt(erg, "M1").status == "Prüfen!"
    assert [m.stufe for m in erg.meldungen] == [WARNUNG] and "erfasst den kleinsten" in erg.meldungen[0].text
    # kein Fenster: Ik min an K3 unter 1,6 x Anlauf -> 87M
    _p(n, "M1", f_50_2=None)
    n.knoten_aendern("K3", Ik_min_kA=round(unten * 0.9 / 1000.0, 3))
    erg = R.ermittle(n)
    assert "87M" in _haupt(erg, "M1").pruefung and "87M" in erg.meldungen[0].text
    # Ik min fehlt: nicht pruefbar, keine Meldung
    n.knoten_aendern("K3", Ik_min_kA=None)
    erg = R.ermittle(n)
    h = _haupt(erg, "M1")
    assert h.status == "" and "nicht prüfbar" in h.pruefung and erg.meldungen == []
    # genau auf der Grenze (Tab-Vorgabe 50-2 = 1,6 x Anlauf): OK
    n = _netz()
    _p(n, "M1", f_50_2=konstanten_motor.f_50_2_Anlauf_Sicherheit * n.elemente["M1"].p["I_Anlauf_Verh"])
    assert _haupt(R.ermittle(n), "M1").status == "OK"
    print("Motor OK: Fenster, unter Anlauf, über Ik min, kein Fenster (87M), Ik min fehlt, Grenze.")


# ── 6. Erdstufen ─────────────────────────────────────────────────────────────
def test_erdstufen():
    erg = R.ermittle(_netz())                                   # 10 kV isoliert
    f = _funktionen(erg, "L1")["67N Erdstrom 3I0 (3I0>, 3I0>>, 3I0>>>)"]
    assert f.stufen == () and f.im_netz == R.NETZ_ERDSCHLUSS
    t1 = _funktionen(erg, "T1")["50N/51N Sternpunktstrom (IE>, IE>>)"]
    assert t1.stufen == () and t1.im_netz == R.NETZ_KEINE_ERDE   # geerdet, aber kein Sternpunktwandler
    erg = R.ermittle(_netz("industrie_10kV_noe.json"))          # 10 kV niederohmig
    f = _funktionen(erg, "L1")["67N Erdstrom 3I0 (3I0>, 3I0>>, 3I0>>>)"]
    assert f.stufen == ("3I0>", "3I0>>", "3I0>>>") and f.im_netz == R.NETZ_ERDE
    t2 = _funktionen(erg, "T2")["50N/51N Sternpunktstrom (IE>, IE>>)"]
    assert t2.stufen == ("IE>", "IE>>") and t2.im_netz == R.NETZ_ERDE
    assert R.rolle_der_stufe(erg, "M2", "50N-1") == R.ERDE
    print("Erdstufen OK: Stufen nur, wo vorhanden, Text je Sternpunkt.")


# ── 7. Jede Stufe hat eine Rolle ─────────────────────────────────────────────
def test_jede_stufe_hat_rolle():
    for datei in ("industrie_10kV.json", "industrie_10kV_noe.json", "industrie_10kV_ring.json"):
        n = _netz(datei)
        ad = netz_adapter.erzeuge_schutzstufen(n)
        erg = R.ermittle(n, ad)
        for s in ad.stufen + ad.erdstufen:
            assert R.rolle_der_stufe(erg, s.element, s.stufe) != "–", (datei, s.element, s.stufe)
    print("Rollen OK: jede Stufe aller Beispielnetze hat eine Rolle.")


# ── 8. Robustheit ────────────────────────────────────────────────────────────
def test_robustheit():
    assert R.ermittle(Netz()).hauptschutz == []
    n = _netz()
    n.parameter_setzen("T2", {})                                # ohne Parameter: keine Aussage
    erg = R.ermittle(n)
    assert "T2" not in [h.element for h in erg.hauptschutz]
    n = _netz()
    _p(n, "T1", Sn_MVA="viel", Schaltgruppe=12345)
    _p(n, "M1", I_Anlauf_Verh="hoch")
    R.ermittle(n)                                               # darf nicht werfen

    class Kaputt:
        stufen = None
    assert R.ermittle(_netz(), Kaputt()).hauptschutz == []
    print("Robustheit OK: leeres Netz, fehlende Parameter, Unsinn ohne Ausnahme.")


if __name__ == "__main__":
    test_inventur_vollstaendig()
    test_referenznetz()
    test_trafo_grenze()
    test_leitung_geraet()
    test_motor_fenster()
    test_erdstufen()
    test_jede_stufe_hat_rolle()
    test_robustheit()
    print("\nAlle Prüfungen bestanden.")
