"""
test_netz_herkunft.py - Tests fuer Tab-Wert merken (netz_herkunft) und die Uebersicht je Geraet
(netz_einstellliste.uebersicht), Paket B vom 30.11.2026
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_herkunft.py   (oder: pytest test_netz_herkunft.py)

Prueft:
 1. merke: erste Aenderung merkt den alten Wert, weitere behalten ihn, Rueckkehr loescht die
    Merkfelder, unveraenderte Werte bekommen keine, "nicht gesetzt" wird als None gemerkt.
 2. von_hand (Parameter-Editor): Grund "von Hand im Netz geaendert", Rueckkehr loescht.
 3. Kern: Nach der Uebernahme eines Vorschlags liefert tab_netz exakt die Stufen von vorher,
    fuer Staffel-, Ring- und Erdvorschlag. Jede Abweichung hat einen Grund.
 4. Zweimal uebernehmen aendert nichts mehr (gleiche Merkfelder, gleiche Uebersicht).
 5. Parameter-Editor und "Parameter aus Tab uebernehmen" wirken richtig auf die Uebersicht.
 6. Speichern und Laden (JSON) behalten Tab-Wert und Grund.
 7. Uebersicht: Zahlen stimmen mit dem Vorschlag ueberein (3 Strom + 8 Zeit = 11 Werte).
 8. HTML maskiert Text, CSV hat BOM und Kopf. Robustheit: nie eine Ausnahme.
"""

from pathlib import Path

import netz_adapter as A
import netz_einstellliste as L
import netz_erdfehler as EF
import netz_herkunft as H
import netz_kurzschluss as KS
import netz_parameter as P
import netz_ring as R
import netz_stromstaffel as SS
from netz_modell import Netz

HIER = Path(__file__).parent / "beispielnetze"


def _netz(datei="industrie_10kV.json") -> Netz:
    return Netz.laden(HIER / datei)


def _stufen(netz) -> dict:
    ad = A.erzeuge_schutzstufen(netz)
    return {(s.element, s.stufe): (round(s.I_prim_A, 6), s.t_s, s.T_mult)
            for s in list(ad.stufen) + list(ad.erdstufen)}


def _bloecke(netz, aend=None):
    ad = A.erzeuge_schutzstufen(netz)
    return L.uebersicht(netz, L.erstelle(netz, ad, aend), ad)


# ── 1. merke ─────────────────────────────────────────────────────────────────
def test_merke():
    p = {"t": 0.5, "x": 1.0}
    p1 = H.merke(p, {"t": 1.0, "x": 1.0, "neu": 7.0}, {"t": "Grund A", "neu": "Grund N"})
    assert p1["t"] == 1.0 and p1["_tab:t"] == 0.5 and p1["_grund:t"] == "Grund A"
    assert "_tab:x" not in p1                                    # unveraendert: keine Merkfelder
    assert p1["_tab:neu"] is None and p1["neu"] == 7.0           # war nicht gesetzt
    p2 = H.merke(p1, {"t": 1.2}, {})                             # zweite Aenderung, kein Grund
    assert p2["_tab:t"] == 0.5 and p2["_grund:t"] == "Grund A"   # Tab-Wert bleibt, Grund bleibt
    p3 = H.merke(p2, {"t": 0.5}, {"t": "zurueck"})               # wieder wie Tab
    assert "_tab:t" not in p3 and "_grund:t" not in p3 and p3["t"] == 0.5
    assert H.merke(p, {"_tab:t": 9}, {}) == p                    # Merkfelder werden nie gesetzt
    assert H.zahl_parameter(p1) == 3 and H.ist_merkfeld("_grund:t") and not H.ist_merkfeld("t")
    print("merke OK.")


# ── 2. von_hand ──────────────────────────────────────────────────────────────
def test_von_hand():
    alt = {"t": 0.5, "Sn": 20.0}
    p = H.von_hand(alt, {"t": 0.8, "Sn": 20.0})
    assert p["_tab:t"] == 0.5 and p["_grund:t"] == H.VON_HAND and "_tab:Sn" not in p
    p2 = H.von_hand(p, {k: v for k, v in p.items() if k != "Sn"})    # Feld geleert
    assert p2["_tab:Sn"] == 20.0 and "Sn" not in p2 and p2["_tab:t"] == 0.5
    p3 = H.von_hand(p2, {**p2, "t": 0.5})                            # zurueck auf Tab
    assert "_tab:t" not in p3 and "_grund:t" not in p3
    # Ein Vorschlagsgrund wird durch die Handaenderung ersetzt, der Tab-Wert bleibt
    q = H.merke({"t": 0.5}, {"t": 1.0}, {"t": "0,30 s über X"})
    q2 = H.von_hand(q, {**q, "t": 1.1})
    assert q2["_tab:t"] == 0.5 and q2["_grund:t"] == H.VON_HAND
    print("von_hand OK.")


# ── 3. Kern: tab_netz liefert die Stufen von vor der Uebernahme ──────────────
def _pruefe_uebernahme(netz, je_element, aend, dt=0.30):
    vorher = _stufen(netz)
    H.uebernehmen(netz, je_element, aend, dt)
    assert _stufen(H.tab_netz(netz)) == vorher                   # Tab-Werte exakt zurueck
    assert _stufen(netz) != vorher                               # im Netz wirklich geaendert
    bl = _bloecke(netz)
    ab = [z for b in bl for z in b.zeilen if z.abweichung]
    assert ab and all(z.grund and z.status == "" for z in ab), [z for z in ab if not z.grund]
    return bl


def test_staffelvorschlag():
    n = _netz()
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    aend = L.aus_gesamtvorschlag(vor)
    bl = _pruefe_uebernahme(n, vor.parameter_je_element(), aend)
    # 5 Ansprechwerte + 8 Zeiten + 1 Zeitfaktor (seit 08.12.2026 mit Motoranlauf)
    assert sum(b.abweichungen for b in bl) == 14
    t1 = next(b for b in bl if b.element == "T1")
    z = next(z for z in t1.zeilen if z.stufe == "I> OS")
    assert z.tab_netz == "0,50 s → 1,00 s" and z.grund.startswith("Zeit: 0,30 s über T1 (US)")
    z = next(z for z in t1.zeilen if z.stufe == "I>> OS")
    assert z.tab_netz == "1211 A → 1442 A" and "1,2 × Ik max hinter T1 (US)" in z.grund
    m1 = {z.stufe: z for b in bl if b.element == "M1" for z in b.zeilen}
    assert m1["I> (50-1)"].tab_netz == "342 A → 904 A"
    assert m1["I> (50-1)"].grund == "Ansprechwert: 1,2 × Anlaufstrom M1"
    assert m1["Ip"].tab_netz == "T 0,50 → 2,23" and m1["Ip"].grund.startswith(
        "Zeitfaktor: Kennlinie über Anlauf M1 (8,0 s + 1,0 s)")
    assert m1["I>> (50-2)"].tab_netz == L.WIE_TAB
    l1 = {z.stufe: z for b in bl if b.element == "L1" for z in b.zeilen}
    assert l1["Iph>"].tab_netz == "360 A → 906 A, 0,50 s → 0,80 s"
    assert l1["Iph>"].grund.startswith("Ansprechwert: nicht unter M1 I> (50-1) (Anlauf)")
    print("Staffelvorschlag OK: Tab-Werte zurück, 14 Werte mit Grund.")


def test_ringvorschlag():
    n = _netz("industrie_10kV_ring.json")
    rv = R.ringvorschlag(n, dt_soll=0.30)
    assert rv.geaendert
    bl = _pruefe_uebernahme(n, rv.parameter_je_element(), L.aus_ringvorschlag(rv))
    gruende = [z.grund for b in bl for z in b.zeilen if z.abweichung]
    assert any("Lage " in g for g in gruende)
    print("Ringvorschlag OK.")


def test_erdvorschlag():
    n = _netz("industrie_10kV_noe.json")
    ad = A.erzeuge_schutzstufen(n)
    ev = EF.erdvorschlag(n, ad, KS.berechne(n), dt_soll=0.30)
    assert ev.geaendert
    vorher = _stufen(n)
    geaendert = EF.vorschlag_uebernehmen(n, ev, 0.30)
    assert geaendert and _stufen(H.tab_netz(n)) == vorher
    bl = _bloecke(n)
    erde = [z for b in bl for z in b.zeilen if z.art == "Erde" and z.abweichung]
    assert erde and all(z.grund.startswith("Zeit: ") for z in erde)
    print("Erdvorschlag OK: Zeiten der Erdstufen mit Grund.")


# ── 4. Zweimal uebernehmen ───────────────────────────────────────────────────
def test_zweimal():
    n = _netz()
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, vor.parameter_je_element(), L.aus_gesamtvorschlag(vor), 0.30)
    stand = n.to_dict()
    vor2 = SS.gesamtvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, vor2.parameter_je_element(), L.aus_gesamtvorschlag(vor2), 0.30)
    assert n.to_dict() == stand
    print("Zweimal übernehmen OK: nichts ändert sich.")


# ── 5. Parameter-Editor und neu aus dem Tab ──────────────────────────────────
def test_parameter_editor():
    n = _netz()
    P.parameter_aendern(n, "T2", {"t_I_Ph": 0.8})
    z = next(z for b in _bloecke(n) if b.element == "T2" for z in b.zeilen if z.stufe == "I> OS")
    assert z.abweichung and z.tab_netz == "0,50 s → 0,80 s" and H.VON_HAND in z.grund
    P.parameter_aendern(n, "T2", {"t_I_Ph": None})              # Feld leeren = Werksvorgabe
    assert all(b.abweichungen == 0 for b in _bloecke(n))
    assert not any(H.ist_merkfeld(k) for k in n.elemente["T2"].p)
    # Anderer Wandler: Primaerwert gleich, nur der Sekundaerwert aendert sich -> keine Abweichung
    vorher = next(z for b in _bloecke(n) if b.element == "T2" for z in b.zeilen if z.stufe == "I> OS")
    P.parameter_aendern(n, "T2", {"CT_OS_Prim": 150.0})
    t2 = next(b for b in _bloecke(n) if b.element == "T2")
    z = next(z for z in t2.zeilen if z.stufe == "I> OS")
    assert t2.abweichungen == 0 and z.tab_netz == L.WIE_TAB
    assert z.ansprechwert.split(" · ")[0] == vorher.ansprechwert.split(" · ")[0]   # gleicher Primaerwert
    assert z.ansprechwert.split(" · ")[-1] != vorher.ansprechwert.split(" · ")[-1]  # anderer A sek
    # "Parameter aus Tab uebernehmen": neuer Satz ist die neue Tab-Vorgabe
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, vor.parameter_je_element(), L.aus_gesamtvorschlag(vor), 0.30)
    p_tab = {k: v for k, v in _netz().elemente["T1"].p.items()}
    n.parameter_setzen("T1", p_tab)
    t1 = next(b for b in _bloecke(n) if b.element == "T1")
    assert t1.abweichungen == 0
    print("Parameter-Editor OK: von Hand, zurück, neu aus dem Tab.")


def test_wandler_von_hand_grund():
    n = _netz()
    P.parameter_aendern(n, "T2", {"Sn_MVA": 2.0})                 # aendert die Stufenwerte
    t2 = next(b for b in _bloecke(n) if b.element == "T2")
    ab = [z for z in t2.zeilen if z.abweichung]
    assert ab and all(z.grund == "Daten im Netz geändert (Sn_MVA)" for z in ab)
    print("Datenänderung OK: Grund nennt Sn_MVA.")


# ── 6. Speichern und Laden ───────────────────────────────────────────────────
def test_json():
    n = _netz()
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    H.uebernehmen(n, vor.parameter_je_element(), L.aus_gesamtvorschlag(vor), 0.30)
    n2 = Netz.from_json(n.to_json())
    a, b = _bloecke(n), _bloecke(n2)
    assert [(x.element, x.zeilen) for x in a] == [(x.element, x.zeilen) for x in b]
    print("JSON OK: Tab-Wert und Grund überstehen Speichern und Laden.")


# ── 7. Offener Vorschlag ─────────────────────────────────────────────────────
def test_offener_vorschlag():
    n = _netz()
    vor = SS.gesamtvorschlag(n, dt_soll=0.30)
    bl = _bloecke(n, L.aus_gesamtvorschlag(vor))
    assert sum(b.abweichungen for b in bl) == 14
    offen = [z for b in bl for z in b.zeilen if z.status == L.STATUS_VORSCHLAG]
    assert len(offen) == 11 and all(z.abweichung for z in offen)  # 11 Stufen, 14 Werte
    s = L.zusammenfassung(bl)
    assert s.startswith("5 von 6 Geräten weichen") and "14 Werte stammen" in s
    assert not any(H.ist_merkfeld(k) for e in n.elemente.values() for k in e.p)   # Modell unberuehrt
    print("Offener Vorschlag OK: 14 Werte, Modell unverändert.")


# ── 8. Ausgabe und Robustheit ────────────────────────────────────────────────
def test_ausgabe():
    n = _netz()
    n.element_aendern("T1", name="Trafo <b>&</b>")
    bl = _bloecke(n)
    html = L.als_html(bl)
    assert "Trafo &lt;b&gt;&amp;&lt;/b&gt;" in html and "<b>&</b>" not in html
    assert html.count("class='ue-kopf'") == 6
    csv = L.uebersicht_csv(bl, "Netz", "30.11.2026", "")
    assert csv.startswith("﻿") and "Einstellung je Gerät;Netz" in csv
    assert csv.count("\r\n") > 20 and ";Hauptschutz;" in csv
    print("Ausgabe OK: HTML maskiert, CSV mit BOM.")


def test_robustheit():
    assert L.uebersicht(_netz(), None) == []
    assert L.uebersicht(Netz(), L.Einstellliste()) == []
    assert L.zusammenfassung([]) == ""
    assert L.als_html([]).endswith("</table>")
    n = _netz()
    p = dict(n.elemente["T1"].p)
    p["_tab:t_I_Ph"] = "Unsinn"                                   # kaputtes Merkfeld
    n.parameter_setzen("T1", p)
    _bloecke(n)                                                   # darf nicht werfen
    print("Robustheit OK.")


if __name__ == "__main__":
    test_merke()
    test_von_hand()
    test_staffelvorschlag()
    test_ringvorschlag()
    test_erdvorschlag()
    test_zweimal()
    test_parameter_editor()
    test_wandler_von_hand_grund()
    test_json()
    test_offener_vorschlag()
    test_ausgabe()
    test_robustheit()
    print("\nAlle Prüfungen bestanden.")
