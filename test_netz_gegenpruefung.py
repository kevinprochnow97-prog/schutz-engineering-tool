"""
test_netz_gegenpruefung.py - Tests fuer die Gegenpruefung mit pandapower (netz_gegenpruefung.py)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_gegenpruefung.py   (oder: pytest test_netz_gegenpruefung.py)
Ohne pandapower werden die Tests uebersprungen (pandapower ist optional).

Prueft:
 1. Nachbau: Ik an jedem Knoten gleich der Toolrechnung (alle Beispielnetze, jede Ringlage).
 2. Normfaktoren μ (Gl. 67) und q (Gl. 69), Interpolation und Grenzen.
 3. 2-poliger Leiterstrom ueber Trafos: Faktor nach der Phasendrehung, gegen pandapower 2ph auf
    derselben Spannungsebene.
 4. Ausloesezeiten: IEC-Tabelle und AMZ-Zeit gleich der Toolrechnung.
 5. Referenznetz: Befunde im Ist-Zustand, nach dem Staffelvorschlag alles gruen. Ring: jede Lage
    gruen nach dem Ringvorschlag. Netz mit niederohmiger Erdung: gruen nach dem Vorschlag.
 6. Die Pruefung findet echte Fehler: Motor-Rueckspeisung, fehlende Empfindlichkeit. Ohne das
    Abklingen des Motorbeitrags gaebe es an K1 eine Fehlmeldung.
 7. Robustheit: leeres Netz, fehlende Daten, Generator, ohne pandapower.
"""

import math
import time
from pathlib import Path

import pytest

import konstanten_netz as KN
import netz_adapter as A
import netz_einstellliste as L
import netz_gegenpruefung as G
import netz_herkunft as H
import netz_kurzschluss as KS
import netz_ring as R
import netz_selektivitaet as S
import netz_stromstaffel as SS
from netz_modell import Netz

pytestmark = pytest.mark.skipif(not G.verfuegbar(), reason="pandapower nicht installiert")
HIER = Path(__file__).parent / "beispielnetze"
W3 = math.sqrt(3.0)


def _netz(datei="industrie_10kV.json") -> Netz:
    return Netz.laden(HIER / datei)


def _fall(g, ort, art):
    return next(f for f in g.faelle if f.ort == ort and f.art == art)


def _mit_vorschlag(n):
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, vor.parameter_je_element(), L.aus_gesamtvorschlag(vor), 0.30)
    return n


# ── 1. Nachbau ───────────────────────────────────────────────────────────────
def test_ik_gleich_toolrechnung():
    for datei in ("industrie_10kV.json", "industrie_10kV_noe.json", "industrie_10kV_ring.json"):
        g = G.pruefe(_netz(datei))
        assert len(g.vergleich_ik) == 10, datei
        for k, fall, tool, pp in g.vergleich_ik:
            assert abs(pp / tool - 1) < 1e-5, (datei, k, fall, tool, pp)
    for lage in R.erzeuge_lagen(_netz("industrie_10kV_ring.json"))[0]:
        for k, fall, tool, pp in G.pruefe(lage.netz).vergleich_ik:
            assert abs(pp / tool - 1) < 1e-5, (lage.trennstelle, k, fall)
    print("Nachbau OK: Ik an allen Knoten und in allen Ringlagen gleich der Toolrechnung.")


# ── 2. μ und q ───────────────────────────────────────────────────────────────
def test_mu_q():
    x = 6.0
    assert G.mu(x, 0.02) == pytest.approx(0.84 + 0.26 * math.exp(-0.26 * x))
    assert G.mu(x, 0.05) == pytest.approx(0.71 + 0.51 * math.exp(-0.30 * x))
    assert G.mu(x, 0.10) == pytest.approx(0.62 + 0.72 * math.exp(-0.32 * x))
    assert G.mu(x, 0.25) == pytest.approx(0.56 + 0.94 * math.exp(-0.38 * x))
    assert G.mu(x, 1.0) == G.mu(x, 0.25) and G.mu(x, 0.0) == G.mu(x, 0.02)
    assert G.mu(x, 0.075) == pytest.approx((G.mu(x, 0.05) + G.mu(x, 0.10)) / 2)
    assert G.mu(1.9, 0.1) == 1.0                                 # I″/Ir <= 2: μ = 1
    m = 2.0
    assert G.q(m, 0.10) == pytest.approx(0.57 + 0.12 * math.log(m))
    assert G.q(m, 0.25) == pytest.approx(0.26 + 0.10 * math.log(m))
    assert G.q(50.0, 0.02) == 1.0 and G.q(0.01, 0.25) == 0.0     # Grenzen 0 <= q <= 1
    # Motor M1 (2 MW, p = 1) an K1 nach 0,1 s: etwa die Haelfte des Anfangswerts
    assert 0.45 < G.mu(5.5, 0.1) * G.q(2.0, 0.1) < 0.52
    print("μ und q OK: Gl. (67) und (69), Interpolation und Grenzen.")


# ── 3. 2-poliger Leiterstrom ─────────────────────────────────────────────────
def test_faktor_2pol():
    assert G.faktor_2pol(0.0) == pytest.approx(W3 / 2)
    assert G.faktor_2pol(-150.0) == pytest.approx(1.0)            # ueber Dyn5
    assert G.faktor_2pol(-300.0) == pytest.approx(W3 / 2)         # ueber YNd5 und Dyn5
    assert G.faktor_2pol(30.0) == pytest.approx(1.0)
    assert G.kennzahl("Dyn5") == 5 and G.kennzahl("YNd11") == 11 and G.kennzahl("Yy") is None
    # Gegen pandapower 2ph auf derselben Spannungsebene (dort ist pandapower verlaesslich)
    import pandapower.shortcircuit as sc
    n = _netz()
    pn = G._baue(n, dict(KS.berechne(n).theta_e))
    pn.net.motor["in_service"] = False
    sc.calc_sc(pn.net, bus=pn.bus["K3"], fault="2ph", case="min", branch_results=True, ip=False,
               lv_tol_percent=10.0)
    i2 = float(pn.net.res_line_sc.at[pn.leitung["L1"], "ikss_ka"])
    r = G._rechne(pn, pn.bus["K3"], "min", False)
    assert r[("line", "L1")] * G.faktor_2pol(0.0) == pytest.approx(i2, rel=1e-6)
    print("2-polig OK: √3/2 ohne Trafo, 1 über Dy, √3/2 über zwei Dy, gleich pandapower 2ph.")


# ── 4. Ausloesezeiten ────────────────────────────────────────────────────────
def test_zeiten_gleich_tool():
    for name, (k, a) in KN.AMZ_KENNLINIEN.items():
        assert G._kennlinie(name) == (k, a), name
    ad = A.erzeuge_schutzstufen(_netz())
    s = next(x for x in ad.stufen if x.element == "M1" and x.stufe == "Ip")
    for f in (1.2, 2.0, 5.0, 10.0):
        I = f * s.I_prim_A
        t_tool = S.zeit_der_stufe(s, I, s.UN_kV)
        assert (G.zeit(s, I) is None) == (t_tool is None)
        if t_tool is not None:
            assert G.zeit(s, I) == pytest.approx(t_tool, rel=1e-9)
    u = next(x for x in ad.stufen if x.element == "L1" and x.stufe == "Iph>>")
    assert G.zeit(u, u.I_prim_A) == u.t_s and G.zeit(u, u.I_prim_A * 0.99) is None
    print("Zeiten OK: IEC-Tabelle und AMZ-Zeit wie im Tool, UMZ fest.")


# ── 5. Beispielnetze ─────────────────────────────────────────────────────────
def test_referenznetz():
    t0 = time.time()
    g = G.pruefe(_netz())
    assert time.time() - t0 < 15
    assert len(g.faelle) == 12 and g.status == G.ROT
    f = _fall(g, "K5", G.MAX3)                                   # L2 Iph>> 600 A sieht 1407 A
    assert f.status == G.ROT and (f.erster.ort, f.zweiter.ort) == ("T2 (US)", "L2")
    assert f.abstand_s == pytest.approx(0.0) and f.zweiter.stufe == "Iph>>"   # gleichzeitig
    f = _fall(g, "K3", G.MAX3)                                   # L1 und T1 (US) beide 0,10 s
    assert f.status == G.ROT and f.abstand_s == pytest.approx(0.0)
    assert _fall(g, "K1", G.MAX3).status == G.OK                 # Motorbeitrag abgeklungen
    g = G.pruefe(_mit_vorschlag(_netz()))
    assert g.status == G.OK and all(f.status == G.OK for f in g.faelle)
    f = _fall(g, "K2", G.MAX3)
    assert (f.erster.ort, f.zweiter.ort) == ("T1 (US)", "T1 (OS)") and f.abstand_s == pytest.approx(0.3)
    f = _fall(g, "M1 Klemmen", G.MIN2)
    assert f.kette == ("M1", "L1", "T1 (US)", "T1 (OS)", "E1") and f.erster.stufe == "I>> (50-2)"
    print("Referenznetz OK: Befunde im Ist, nach dem Staffelvorschlag alle 12 Fälle grün.")


def test_noe_und_ring():
    g = G.pruefe(_mit_vorschlag(_netz("industrie_10kV_noe.json")))
    assert len(g.faelle) == 14 and g.status == G.OK
    n = _netz("industrie_10kV_ring.json")
    ist = G.pruefe_lagen(n)
    assert [name for name, _ in ist][0] == "K34 offen" and len(ist) == 3
    assert all(gg.status == G.ROT for _, gg in ist)
    rv = R.ringvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, rv.parameter_je_element(), L.aus_ringvorschlag(rv), 0.30)
    for name, gg in G.pruefe_lagen(n):
        assert gg.status == G.OK and len(gg.faelle) == 12, name
    assert G.pruefe_lagen(_netz())[0][0] == "Aktueller Schaltzustand"
    print("Erdungsnetz und Ring OK: nach den Vorschlägen alle Lagen grün.")


def test_ring_mit_berechneten_ik():
    """
    Befund 01.12.2026: Mit berechneten Ik je Lage (Standard im Tab) passt die Kette nicht unter
    den Netzbetreiber (E1 1,20 s). Tool und Gegenprüfung müssen das übereinstimmend melden.
    """
    n = _netz("industrie_10kV_ring.json")
    rv = R.ringvorschlag(n, dt_soll=0.30, ik_ersetzen=True)
    texte = " ".join(m.text for m in rv.meldungen)
    assert "passt nicht unter den Schutz des Netzbetreibers" in texte and "1,70 s" in texte
    H.uebernehmen(n, rv.parameter_je_element(), L.aus_ringvorschlag(rv), 0.30)
    ergebnis = dict(G.pruefe_lagen(n))
    rot = {name: sum(f.status != G.OK for f in gg.faelle) for name, gg in ergebnis.items()}
    assert rot == {"K34 offen": 4, "L1 offen": 6, "L2 offen": 2}, rot
    for gg in ergebnis.values():         # an K2 löst in jeder Lage der Netzbetreiber zuerst aus
        assert _fall(gg, "K2", G.MAX3).status != G.OK
    print("Ring mit berechneten Ik OK: Tool und Gegenprüfung melden übereinstimmend den Netzbetreiber.")


# ── 6. Die Pruefung findet echte Fehler ──────────────────────────────────────
def _p(n, eid, **neu):
    p = dict(n.elemente[eid].p)
    p.update(neu)
    n.parameter_setzen(eid, p)


def test_motor_rueckspeisung():
    n = _mit_vorschlag(_netz())
    _p(n, "M1", f_50_2=4.0)                                      # 547 A, unter dem Rueckspeisestrom
    f = _fall(G.pruefe(n), "K2", G.MAX3)
    assert f.status == G.ROT and f.erster.ort == "M1" and "nicht im Versorgungspfad" in f.text
    print("Rückspeisung OK: zu niedrige 50-2 des Motors wird als Fehlauslösung erkannt.")


def test_empfindlichkeit():
    n = _mit_vorschlag(_netz())
    _p(n, "L2", iph_h=30.0, iph_hh=30.0)                         # 9000 A, über Ik min an K4
    f = _fall(G.pruefe(n), "K4", G.MIN2)
    assert f.status == G.ROT and f.text.startswith("L2 regt nicht an")
    print("Empfindlichkeit OK: Stufe über Ik min wird erkannt.")


def test_abklingen_wirkt(monkeypatch):
    n = _netz()
    assert _fall(G.pruefe(n), "K1", G.MAX3).status == G.OK
    monkeypatch.setattr(G, "mu", lambda x, t: 1.0)
    monkeypatch.setattr(G, "q", lambda m, t: 1.0)
    f = _fall(G.pruefe(n), "K1", G.MAX3)                         # ohne Abklingen: L1 (600 A)
    assert f.status == G.ROT and f.erster.ort == "L1"            # sieht 763 A Rueckspeisung
    print("Abklingen OK: ohne μ·q wäre K1 eine Fehlmeldung (Rückspeisung über L1).")


# ── 7. Robustheit ────────────────────────────────────────────────────────────
def test_robustheit(monkeypatch):
    assert G.pruefe(Netz()).faelle == []
    n = _netz()
    p = dict(n.elemente["E1"].p)
    p.pop("Sk_max_MVA")
    n.parameter_setzen("E1", p)
    g = G.pruefe(n)
    assert g.faelle == [] and any("Sk_max_MVA" in m.text for m in g.meldungen)
    n = _netz()
    n.parameter_setzen("T2", {"Sn_MVA": "viel"})                 # Trafo ohne Daten
    G.pruefe(n)
    n = _netz()
    n.element_hinzufuegen("G1", "Generator", "generator", None, "K3", {})
    g = G.pruefe(n)                                              # zweite Quelle: Topologie
    assert g.faelle == [] and any("Topologie" in m.text for m in g.meldungen)
    n = _netz()                                                  # ausgeschaltete Quelle: wie ohne
    n.element_hinzufuegen("G1", "Generator", "generator", None, "K3", {}, zustand="aus")
    n.element_hinzufuegen("E2", "Reserve", "einspeisung", None, "K1", dict(n.elemente["E1"].p),
                          zustand="aus")
    a, b = G.pruefe(_netz()), G.pruefe(n)
    assert [(f.ort, f.art, f.status) for f in a.faelle] == [(f.ort, f.art, f.status) for f in b.faelle]
    assert a.faelle and not any("Generator" in m.text for m in b.meldungen)
    monkeypatch.setattr(G, "_pp", None)
    g = G.pruefe(_netz())
    assert not g.verfuegbar and "pip install pandapower" in g.meldungen[0].text
    print("Robustheit OK.")


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
