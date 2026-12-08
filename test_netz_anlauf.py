"""
test_netz_anlauf.py - Tests fuer den Motoranlauf im Staffelvorschlag (netz_stromstaffel, 08.12.2026)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_anlauf.py   (oder: pytest test_netz_anlauf.py)

Regel (docs/tool_vorgabe_stromstaffelung.md, Abschnitt 8):
  Grenze je Station = k_Anlauf * (Anlaufstrom + Nennstroeme der uebrigen Motoren darunter)
  Zeitkriterium     = Anlaufzeit + dt_Anlauf_Reserve (1 s), beim Strom der Grenze

Prueft:
 1. Handrechnung Referenznetz: M1 50-1, L1 Iph> (nicht unter M1 50-1), T der M1-51.
 2. T ist der kleinste passende Wert (0,01 kleiner reicht nicht).
 3. Uebrige Motoren: ein zweiter Motor an derselben Leitung zaehlt mit seinem Nennstrom.
 4. Trafo: ein Faktor f_I_Ph hebt I> OS und I> US gemeinsam an.
 5. Schalter "Anlauf im Geraet abgefangen": 50-1 und 51 bleiben, Einstellliste nennt die Werte
    der dynamischen Parameterumschaltung.
 6. Grenzfaelle ohne Aenderung, mit Meldung: T ueber 3,2, 50-1 nicht unter 50-2,
    Leitung ueber dem Einstellbereich, Netzbetreiber unter der Grenze.
 7. Uebernahme: Rechenkerne liefern exakt die Vorschlagswerte, zweiter Lauf aendert nichts,
    keine rote Anlaufpruefung mehr. Motor aus: kein Anlaufvorschlag.
 8. Robustheit: Unsinn in den Motordaten wirft nie.
"""

from pathlib import Path

import calc_motor
import konstanten_netz as KN
import netz_adapter as A
import netz_einstellliste as E
import netz_selektivitaet as S
import netz_stromstaffel as SS
from netz_modell import Netz
from netz_topologie import WARNUNG

HIER = Path(__file__).parent / "beispielnetze"


def _ref(datei="industrie_10kV.json") -> Netz:
    return Netz.laden(HIER / datei)


def _p(n, eid, **neu):
    p = dict(n.elemente[eid].p)
    p.update(neu)
    n.parameter_setzen(eid, p)


def _anlauf(n):
    return {(x.oben, x.stufe_oben): x for x in SS.pruefe_strom(n).pruefungen if x.art == "Anlauf"}


def _strom(vor):
    return {(v.element, v.stufe): v for v in vor.strom.geaendert}


def _warnungen(vor) -> str:
    return " ".join(m.text for m in vor.meldungen if m.stufe == WARNUNG)


def _uebernehmen(n, vor):
    for eid, p_neu in vor.parameter_je_element().items():
        _p(n, eid, **p_neu)


# ── 1./2. Handrechnung Referenznetz ───────────────────────────────────────────
def test_handrechnung_referenznetz():
    n = _ref()
    g = calc_motor.grundgroessen(A.erzeuge_schutzstufen(n).p_voll["M1"])
    IN, IA = g["IN_prim"], g["I_Anlauf_prim"]
    assert abs(IN - 136.683) < 1e-3 and abs(IA - 751.8) < 1e-9
    grenze = KN.k_Anlauf_Strom * IA                                    # 902,16 A
    vor = SS.gesamtvorschlag(n)
    st = _strom(vor)
    # 50-1: 902,16 / 136,683 = 6,600 -> 6,61 -> 903,5 A (Rechenkern rundet auf 0,1 A)
    v = st[("M1", "I> (50-1)")]
    assert v.faktor_neu == 6.61 and v.I_neu_A == 903.5 and v.parameter == "f_50_1"
    assert v.kurz == "1,2 × Anlaufstrom M1"
    # L1 Iph>: Grenze 902,16 A, aber nicht unter M1 50-1 (903,5 A): 3,02 x 300 A = 906 A
    v = st[("L1", "Iph>")]
    assert v.faktor_neu == 3.02 and abs(v.I_neu_A - 906.0) < 1e-9 and v.parameter == "iph_h"
    assert v.kurz == "nicht unter M1 I> (50-1) (Anlauf)"
    # T der M1-51: bei 902,16 A loest T = 0,5 nach 2,018 s aus, noetig 8 s + 1 s -> T = 2,23
    tf = vor.strom.zeitfaktoren
    assert len(tf) == 1 and (tf[0].element, tf[0].stufe, tf[0].parameter) == ("M1", "Ip", "T_51")
    assert tf[0].T_alt == 0.5 and tf[0].T_neu == 2.23
    sp = next(s for s in A.erzeuge_schutzstufen(n).stufen if (s.element, s.stufe) == ("M1", "Ip"))
    t_alt = S.zeit_der_stufe(sp, grenze, 10.0)
    assert abs(t_alt - 0.14 * 0.5 / ((grenze / 164.0) ** 0.02 - 1)) < 1e-9 and abs(t_alt - 2.018) < 1e-3
    from dataclasses import replace
    t_neu = S.zeit_der_stufe(replace(sp, T_mult=2.23), grenze, 10.0)
    t_knapp = S.zeit_der_stufe(replace(sp, T_mult=2.22), grenze, 10.0)
    assert t_neu >= 9.0 > t_knapp                                       # kleinster Wert im Raster
    # Netzbetreiber und Trafo liegen schon ueber der Grenze: unveraendert
    assert ("T1", "I> OS") not in st and ("T1", "I> US") not in st and ("E1", "I> NB") not in st
    # Mit dem Vorschlag keine rote Anlaufpruefung
    assert S.ROT not in {x.status for x in vor.strom.pruefung.pruefungen if x.art == "Anlauf"}
    print("Handrechnung OK: 50-1 903,5 A, L1 Iph> 906 A, T = 2,23.")


# ── 3. Uebrige Motoren ───────────────────────────────────────────────────────
def test_uebrige_motoren():
    n = _ref()
    n.element_hinzufuegen("M2", "Pumpe", "motor", "K3", None,
                          {"Pn_kW": 400, "cos_phi": 0.88, "eta": 0.95, "I_Anlauf_Verh": 6.0,
                           "t_Anlauf": 4, "CT_Prim": 50, "CT_Sek": 1,
                           "f_50_2": 10.0})                  # 50-2 ueber 1,6 x Anlauf (Motor-Tab-Fenster)
    ad = A.erzeuge_schutzstufen(n)
    g1 = calc_motor.grundgroessen(ad.p_voll["M1"])
    g2 = calc_motor.grundgroessen(ad.p_voll["M2"])
    # L1 versorgt beide: Anlauf M1 + Nennstrom M2, bzw. Anlauf M2 + Nennstrom M1
    fall1 = KN.k_Anlauf_Strom * (g1["I_Anlauf_prim"] + g2["IN_prim"])
    fall2 = KN.k_Anlauf_Strom * (g2["I_Anlauf_prim"] + g1["IN_prim"])
    assert fall1 > fall2
    faelle = {f.motor: f for f in SS.anlauffaelle(n, ad, 10.0)}
    assert abs(faelle["M1"].grenze("L1") - fall1) < 1e-6 and abs(faelle["M2"].grenze("L1") - fall2) < 1e-6
    assert faelle["M1"].grenze("M1") == KN.k_Anlauf_Strom * g1["I_Anlauf_prim"]   # eigenes Geraet ohne Zusatz
    vor = SS.gesamtvorschlag(n)
    v = _strom(vor)[("L1", "Iph>")]
    f_soll = S._aufrunden(fall1 / 300.0, KN.Raster_Faktor)
    assert v.faktor_neu == f_soll and "übrige Motoren" in v.kurz
    pr = _anlauf(n)                                                   # Ist: Text nennt den Zusatz
    assert "Nennstrom übrige Motoren" in pr[("L1", "Iph>")].text
    assert S.ROT not in {x.status for x in vor.strom.pruefung.pruefungen if x.art == "Anlauf"}
    print(f"Übrige Motoren OK: L1 Iph> {f_soll} × IN aus 1,2 × (Anlauf M1 + IN M2).")


# ── 4. Trafo: ein Faktor fuer beide Seiten ───────────────────────────────────
def test_trafo_gemeinsamer_faktor():
    n = _ref()
    _p(n, "M1", Pn_kW=4000, CT_Prim=300)                     # Anlaufstrom ~1500 A, Grenze ~1800 A
    _p(n, "L1", IN_Ltg=400, CT_Prim=400)
    vor = SS.gesamtvorschlag(n)
    st = _strom(vor)
    os_, us = st[("T1", "I> OS")], st[("T1", "I> US")]
    assert os_.parameter == us.parameter == "f_I_Ph" and os_.faktor_neu == us.faktor_neu
    assert os_.faktor_neu > 1.5                                           # Tab-Wert 1,5 angehoben
    pe = vor.parameter_je_element()
    assert pe["T1"]["f_I_Ph"] == us.faktor_neu
    # US-Stufe mindestens auf der angehobenen L1-Stufe (keine Luecke fuer die langsame Motor-51)
    assert us.I_neu_A >= st[("L1", "Iph>")].I_neu_A
    _uebernehmen(n, vor)
    stufen = {(s.element, s.stufe): s for s in A.erzeuge_schutzstufen(n).stufen}
    for v in (os_, us):
        assert abs(stufen[("T1", v.stufe)].I_prim_A - v.I_neu_A) < 1e-3
    assert not SS.gesamtvorschlag(n).geaendert
    print(f"Trafo OK: f_I_Ph {os_.faktor_neu} für I> OS und I> US.")


# ── 5. Anlauf im Geraet abgefangen ───────────────────────────────────────────
def test_anlauf_abgefangen():
    n = _ref()
    _p(n, "M1", anlauf_gesperrt="ja")
    vor = SS.gesamtvorschlag(n)
    st = _strom(vor)
    assert ("M1", "I> (50-1)") not in st and not vor.strom.zeitfaktoren
    # Leitung (anderes Geraet) wird trotzdem angehoben, auf die Grenze selbst (keine Klemmung)
    v = st[("L1", "Iph>")]
    assert v.faktor_neu == 3.01 and v.kurz == "1,2 × Anlaufstrom M1"
    pr = vor.strom.pruefung
    anl = {(x.oben, x.stufe_oben): x for x in pr.pruefungen if x.art == "Anlauf"}
    assert anl[("M1", "Ip")].status == S.OK and "abgefangen" in anl[("M1", "Ip")].text
    # Einstellliste nennt die Werte der dynamischen Parameterumschaltung
    liste = E.erstelle(n, None, E.aus_gesamtvorschlag(vor), "Staffelvorschlag")
    z = {x.stufe: x for x in liste.zeilen if x.element == "M1"}
    assert "50c-1 (Adr. 1803) mindestens 902 A = 6,01 A sek." in z["I> (50-1)"].hinweis
    assert "51c (Adr. 1805) mindestens 902 A" in z["Ip"].hinweis
    assert "Active Time (Adr. 1704) mindestens 9,0 s" in z["Ip"].hinweis
    assert "am 7SJ66-Hdb. zu bestätigen" in z["Ip"].hinweis
    assert z["I>> (50-2)"].hinweis == ""
    _p(n, "M1", anlauf_gesperrt="nein")
    assert "Anlauf im Gerät" not in " ".join(x.hinweis for x in E.erstelle(n).zeilen)
    print("Abgefangen OK: 50-1 und 51 bleiben, Liste nennt 50c-1, 51c und Active Time.")


# ── 6. Grenzfaelle ───────────────────────────────────────────────────────────
def test_grenzfaelle():
    # a) Schweranlauf 25 s: T waere > 3,2 -> bleibt, Meldung, Pruefung rot
    n = _ref()
    _p(n, "M1", t_Anlauf=25)
    vor = SS.gesamtvorschlag(n)
    assert not vor.strom.zeitfaktoren and "einstellbar sind höchstens 3,20" in _warnungen(vor)
    anl = {(x.oben, x.stufe_oben): x for x in vor.strom.pruefung.pruefungen if x.art == "Anlauf"}
    assert anl[("M1", "Ip")].status == S.ROT
    # b) 50-2 unter der Anlaufgrenze: 50-1 bleibt (sonst laege 50-1 ueber 50-2)
    n = _ref()
    _p(n, "M1", f_50_2=6.0)                                              # 820 A < 903 A
    vor = SS.gesamtvorschlag(n)
    assert ("M1", "I> (50-1)") not in _strom(vor)
    assert "nicht unter 50-2" in _warnungen(vor)
    assert _strom(vor)[("L1", "Iph>")].faktor_neu == 3.01               # ohne Klemmung auf 50-1
    # c) Leitung ueber dem Einstellbereich (5 x IN): bleibt, Meldung
    n = _ref()
    _p(n, "L1", IN_Ltg=150, CT_Prim=150)
    vor = SS.gesamtvorschlag(n)
    assert ("L1", "Iph>") not in _strom(vor)
    assert "einstellbar sind höchstens 5,0 × IN" in _warnungen(vor)
    # d) Netzbetreiber unter der Grenze: nie veraendert, Meldung
    n = _ref()
    _p(n, "E1", I_gt_NB_A=50.0)                                          # 550 A bez. < 902 A
    vor = SS.gesamtvorschlag(n)
    assert "E1" not in vor.parameter_je_element()
    assert "mit dem Netzbetreiber klären" in _warnungen(vor)
    print("Grenzfälle OK: T > 3,2, 50-2, Einstellbereich, Netzbetreiber.")


# ── 7. Uebernahme, zweiter Lauf, Motor aus ───────────────────────────────────
def test_uebernahme():
    for datei in ("industrie_10kV.json", "industrie_10kV_noe.json"):
        n = _ref(datei)
        vor = SS.gesamtvorschlag(n)
        _uebernehmen(n, vor)
        stufen = {(s.element, s.stufe): s for s in A.erzeuge_schutzstufen(n).stufen}
        for v in vor.strom.geaendert:
            # Anlaufwerte exakt (Rundung wie im Rechenkern), I>>-Werte wie in test_netz_stromstaffel
            tol = 1e-2 if ">>" in v.stufe else 1e-6
            assert abs(stufen[(v.element, v.stufe)].I_prim_A - v.I_neu_A) < tol, (datei, v.stufe)
        for v in vor.strom.zeitfaktoren:
            assert stufen[(v.element, v.stufe)].T_mult == v.T_neu
        zweit = SS.gesamtvorschlag(n)
        assert not zweit.geaendert, datei
        assert S.ROT not in {x.status for x in _anlauf(n).values()}, datei
    n = _ref()
    n.element_aendern("M1", zustand="aus")
    an = SS.anlaufvorschlag(n)
    assert not an.strom and not an.zeitfaktoren and not an.meldungen
    print("Übernahme OK: Rechenkerne = Vorschlag, zweiter Lauf ohne Änderung.")


# ── 8. Robustheit ────────────────────────────────────────────────────────────
def test_robustheit():
    for unsinn in ({"t_Anlauf": "x"}, {"I_Anlauf_Verh": -3}, {"anlauf_gesperrt": None},
                   {"t_Anlauf": float("nan")}, {"CT_Prim": 0}):
        n = _ref()
        _p(n, "M1", **unsinn)
        vor = SS.gesamtvorschlag(n)                  # darf nicht werfen
        assert vor.zeit is not None or vor.meldungen
        SS.anlaufvorschlag(n)
        SS.pruefe_strom(n)
    assert SS.anlaufvorschlag(Netz()).strom == []
    print("Robustheit OK.")


if __name__ == "__main__":
    test_handrechnung_referenznetz()
    test_uebrige_motoren()
    test_trafo_gemeinsamer_faktor()
    test_anlauf_abgefangen()
    test_grenzfaelle()
    test_uebernahme()
    test_robustheit()
    print("\nAlle Prüfungen bestanden.")
