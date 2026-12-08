"""
test_netz_freigabe.py - Tests fuer den Pruefstatus der Ausgabetabelle (netz_freigabe.py)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_freigabe.py   (oder: pytest test_netz_freigabe.py)

Prueft:
 1. Ist-Werte Referenznetz: nicht freigegeben, Befunde bei den richtigen Geraeten und Stufen.
 2. Konsistenz: Mit dem Staffelvorschlag kommt fuer jedes Paar dieselbe Ampel heraus wie in der
    Gegenpruefung des Vorschlags selbst (Zeit und Strom).
 3. Netzbetreiber oben: Befund beim Geraet unten (T1 I> OS), Text "löst nicht vor ihm aus".
 4. Ohne Motor: keine roten Befunde mehr, freigegeben mit Hinweisen.
 5. Geraet ohne Schutzstufen: roter Befund, eigener Block in der Uebersicht, Zeile in der CSV.
 6. Erde: Staffelvorschlag allein laesst die Erdstufen rot, mit Erdvorschlag nicht mehr.
 7. Ring: jede Trennstellenlage, gleiche Befunde mehrerer Lagen nur einmal.
 8. Uebersicht und CSV: Spalten Prüfung/Befund und Kopfzeile Freigabe nur mit Pruefung.
 9. netz_mit_werten aendert das Original nicht. Robustheit: leeres Netz, Topologiefehler.
"""

import csv
import io
from pathlib import Path

import netz_adapter
import netz_einstellliste as E
import netz_erdfehler
import netz_freigabe as F
import netz_kurzschluss
import netz_ring
import netz_schutzrollen
import netz_stromstaffel
from netz_modell import Netz

HIER = Path(__file__).parent / "beispielnetze"


def _netz(datei="industrie_10kV.json") -> Netz:
    return Netz.laden(HIER / datei)


def _vorschlag(n):
    ad = netz_adapter.erzeuge_schutzstufen(n)
    return ad, netz_stromstaffel.gesamtvorschlag(n, ad, dt_soll=0.30)


def _arten(fg, element):
    return {b.art for b in fg.befunde_von(element)}


# ── 1. Ist-Werte ─────────────────────────────────────────────────────────────
def test_ist_referenznetz():
    fg = F.pruefe(_netz(), 0.30)
    assert fg.status == F.ROT and not fg.freigegeben
    assert fg.kopfzeile().startswith(F.NICHT_FREI)
    # T2: OS- und US-Seite gleich schnell (Tab-Werte sind nicht gestaffelt)
    assert fg.status_von("T2", "I> OS") == F.ROT
    assert "Δt zu T2 (US) I> US 0,00 s" in fg.text_von("T2", "I> OS")
    # Anlauf: L1 Iph> unter dem Anlaufstrom von M1
    assert F.ANLAUF in _arten(fg, "L1") and "Anlauf M1" in fg.text_von("L1", "Iph>")
    assert fg.status_von("E1") == F.OK                  # Netzbetreiber selbst nie angepasst
    assert {"E1", "T1", "L1", "L2", "M1", "T2"} <= fg.geprueft
    print("Ist-Werte OK.")


# ── 2. Konsistenz mit der Gegenpruefung des Vorschlags ───────────────────────
def test_konsistenz_mit_vorschlag():
    for datei in ("industrie_10kV.json", "industrie_10kV_noe.json"):
        n = _netz(datei)
        ad, vor = _vorschlag(n)
        fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
        for p in vor.zeit.pruefung.pruefungen:
            if p.status == F.OK:
                continue
            treffer = [b for b in fg.befunde if b.art == F.ZEIT and b.status == p.status
                       and (p.unten in b.text or p.oben in b.text)]
            assert treffer, (datei, p.unten, p.oben, p.status)
        zeit = [b for b in fg.befunde if b.art == F.ZEIT]
        assert len(zeit) == sum(p.status != F.OK for p in vor.zeit.pruefung.pruefungen)
        sp = vor.strom.pruefung
        strom = [b for b in fg.befunde if b.art in (F.STROM, F.ANLAUF, F.EMPF)]
        assert len(strom) == sum(p.status != F.OK for p in sp.pruefungen), datei
    print("Konsistenz mit dem Vorschlag OK.")


# ── 3. Netzbetreiber oben ────────────────────────────────────────────────────
def test_netzbetreiber_befund_unten():
    n = _netz()
    ad, vor = _vorschlag(n)
    fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    b = [x for x in fg.befunde_von("T1", "I> OS") if "Netzbetreiber" in x.text]
    assert b and b[0].status == F.GELB and "0,20 s (Soll 0,30 s)" in b[0].text
    assert not fg.befunde_von("E1")
    # Netzbetreiber auf 1,0 s: T1 OS (1,00 s) loest nicht mehr vor ihm aus
    p = dict(n.elemente["E1"].p)
    p["t_gt_NB_s"] = 1.0
    n.parameter_setzen("E1", p)
    fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    assert any("löst nicht vor ihm aus" in x.text and x.status == F.ROT
               for x in fg.befunde_von("T1"))
    print("Netzbetreiber OK.")


# ── 4. Ohne Motor: freigegeben mit Hinweisen ─────────────────────────────────
def test_ohne_motor_freigegeben():
    n = _netz()
    n.element_entfernen("M1")
    ad, vor = _vorschlag(n)
    fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    assert fg.status == F.GELB and fg.freigegeben
    assert fg.kopfzeile().startswith(F.FREI_HINWEIS)
    assert all(b.element == "T1" for b in fg.befunde)
    # Ohne jeden Befund: gruen
    leer = F.Freigabe(geprueft={"A"})
    assert leer.status == F.OK and leer.urteil == F.FREI and leer.kopfzeile().startswith(F.FREI)
    assert F.Freigabe().status is None and not F.Freigabe().freigegeben
    print("Freigabe mit Hinweisen OK.")


# ── 5. Geraet ohne Schutzstufen ──────────────────────────────────────────────
def test_geraet_ohne_stufen():
    n = _netz()
    p = dict(n.elemente["T2"].p)
    p.pop("Sn_MVA")
    n.parameter_setzen("T2", p)
    ad, vor = _vorschlag(n)
    fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    b = fg.befunde_von("T2")
    assert len(b) == 1 and b[0].art == F.DATEN and b[0].status == F.ROT
    assert b[0].text == "Keine Schutzstufen, Gerät fehlt in der Tabelle (Es fehlen Sn_MVA)"
    liste = E.erstelle(n, ad, E.aus_gesamtvorschlag(vor), "Staffelvorschlag", dt_soll=0.30)
    bl = E.uebersicht(n, liste, ad, netz_schutzrollen.ermittle(n, ad), fg)
    t2 = [x for x in bl if x.element == "T2"]
    assert t2 and t2[0].zeilen == () and t2[0].pruefung == F.ROT
    text = E.uebersicht_csv(bl, "x", "", "Staffelvorschlag", fg.kopfzeile())
    assert any(z.startswith("T2;") and ";Gerät gesamt;" in z and "Sn_MVA" in z
               for z in text.splitlines())
    assert "T2" in E.als_html(bl) and "keine Schutzstufen" in E.als_html(bl)
    # ausgeschaltetes Element ohne Daten ist kein Befund
    n.element_aendern("T2", zustand="aus")
    assert not F.pruefe(n, 0.30).befunde_von("T2")
    print("Gerät ohne Schutzstufen OK.")


# ── 6. Erde ──────────────────────────────────────────────────────────────────
def test_erde():
    n = _netz("industrie_10kV_noe.json")
    ad, vor = _vorschlag(n)
    ev = netz_erdfehler.erdvorschlag(n, ad, netz_kurzschluss.berechne(n), dt_soll=0.30)
    nur = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    assert F.ERDE in nur.pruefungen
    rot = [b for b in nur.befunde if b.art == F.ERDE and b.status == F.ROT]
    assert {b.element for b in rot} == {"L1", "L2"}
    assert all(b.stufe == "3I0>>>" and b.text.startswith("Erde: ") for b in rot)
    beide = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element(), ev.parameter_je_element()), 0.30)
    assert not [b for b in beide.befunde if b.art == F.ERDE]
    # Referenznetz hat keine wirksamen Erdstufen: keine Erdpruefung, kein Hinweis noetig
    assert F.ERDE not in F.pruefe(_netz(), 0.30).pruefungen
    print("Erde OK.")


# ── 7. Ring ──────────────────────────────────────────────────────────────────
def test_ring():
    n = _netz("industrie_10kV_ring.json")
    rv = netz_ring.ringvorschlag(n, dt_soll=0.30, ik_ersetzen=True)
    fg = F.pruefe(F.netz_mit_werten(n, rv.parameter_je_element()), 0.30, ik_ersetzen=True)
    assert fg.ring and len(fg.lagen) == 3
    assert "Geprüft in jeder Trennstellenlage" in fg.kopfzeile()
    assert "Erdfehlerstaffelung" in fg.kopfzeile()
    # Befund 01.12.2026: mit berechneten Ik passt die Kette nicht unter den Netzbetreiber
    t1 = fg.text_von("T1", "I> OS")
    assert fg.status_von("T1") == F.ROT and "Netzbetreiber" in t1 and "löst nicht vor ihm aus" in t1
    # gleicher Befund in allen Lagen steht einmal und ohne Lagenangabe
    assert t1.count("Netzbetreiber") == 1 and "Trennstelle" not in t1.split(" · ")[0]
    # Befund nur in einzelnen Lagen: mit Trennstelle. Seit 08.12.2026 hebt der Ringvorschlag L2 Iph>
    # ueber den Anlauf von M1 (Lage L1), dadurch wird die Reserve fuer den Fehler an K5 knapp
    assert fg.text_von("L2").startswith("Trennstelle K34 oder L1: Empfindlichkeit:")
    assert fg.status_von("L2") == F.GELB and fg.status_von("M1") == F.OK
    # mit eingegebenen Ik ist der Ring unter E1 selektiv (Checkliste 2.4a), mit Anlaufvorschlag
    # ohne roten Befund: freigegeben mit Hinweisen (T1 gegen den Netzbetreiber 0,20 s)
    rv2 = netz_ring.ringvorschlag(n, dt_soll=0.30)
    fg2 = F.pruefe(F.netz_mit_werten(n, rv2.parameter_je_element()), 0.30)
    assert fg2.status == F.GELB and {b.element for b in fg2.befunde} == {"T1"}
    print("Ring OK.")


# ── 8. Uebersicht und CSV ────────────────────────────────────────────────────
def test_uebersicht_und_csv():
    n = _netz()
    ad, vor = _vorschlag(n)
    rollen = netz_schutzrollen.ermittle(n, ad)
    # a) Ist-Werte: rot (Motoranlauf, Zeitabstaende der Tab-Werte)
    ist = E.erstelle(n, ad, None, "", dt_soll=0.30)
    fg_ist = F.pruefe(n, 0.30)
    bl_ist = E.uebersicht(n, ist, ad, rollen, fg_ist)
    l1 = {z.stufe: z for z in next(b for b in bl_ist if b.element == "L1").zeilen}
    m1 = {z.stufe: z for z in next(b for b in bl_ist if b.element == "M1").zeilen}
    assert l1["Iph>"].pruefung == F.ROT and "Anlauf M1" in l1["Iph>"].befund
    assert m1["Ip"].pruefung == F.ROT and m1["I> (50-1)"].pruefung == F.ROT
    text = E.uebersicht_csv(bl_ist, "x", "08.12.2026", "", fg_ist.kopfzeile())
    zeilen = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    assert zeilen[1][0] == "Freigabe" and zeilen[1][1].startswith(F.NICHT_FREI)
    kopf = next(z for z in zeilen if z and z[0] == "Element")
    assert kopf[-2:] == ["Prüfung", "Befund"]
    daten = [z for z in zeilen[zeilen.index(kopf) + 1:] if z]
    assert all(len(z) == len(kopf) for z in daten)
    rot = {(z[0], z[5]) for z in daten if z[-2] == F.ROT}
    assert {("L1", "Iph>"), ("M1", "Ip"), ("M1", "I> (50-1)")} <= rot
    assert "🔴" in E.als_html(bl_ist)
    assert E.als_csv(ist, freigabe=fg_ist.kopfzeile()).splitlines()[1].startswith(
        "Freigabe;Nicht freigegeben")
    # b) Staffelvorschlag (seit 08.12.2026 mit Motoranlauf): keine roten Befunde mehr
    liste = E.erstelle(n, ad, E.aus_gesamtvorschlag(vor), "Staffelvorschlag", dt_soll=0.30)
    fg = F.pruefe(F.netz_mit_werten(n, vor.parameter_je_element()), 0.30)
    ohne = E.uebersicht(n, liste, ad, rollen)
    mit = E.uebersicht(n, liste, ad, rollen, fg)
    assert [b.element for b in ohne] == [b.element for b in mit]
    assert all(b.pruefung == "" for b in ohne)
    assert {b.element: b.pruefung for b in mit} == {
        "E1": F.OK, "T1": F.GELB, "L1": F.OK, "L2": F.OK, "M1": F.OK, "T2": F.OK}
    l1 = {z.stufe: z for z in next(b for b in mit if b.element == "L1").zeilen}
    assert l1["Iph>"].pruefung == F.OK and l1["Iph>"].befund == ""
    # ohne Pruefung bleibt die CSV wie bisher
    alt = E.uebersicht_csv(ohne, "x", "", "Staffelvorschlag")
    assert "Freigabe" not in alt and "Prüfung" not in alt
    text = E.uebersicht_csv(mit, "x", "08.12.2026", "Staffelvorschlag", fg.kopfzeile())
    zeilen = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    assert zeilen[1][1].startswith(F.FREI_HINWEIS)
    kopf = next(z for z in zeilen if z and z[0] == "Element")
    daten = [z for z in zeilen[zeilen.index(kopf) + 1:] if z]
    assert not any(z[-2] == F.ROT for z in daten)
    assert [(z[0], z[5]) for z in daten if z[-2] == F.GELB] == [("T1", "I> OS"), ("T1", "I>> US")]
    html = E.als_html(mit)
    assert "<th>Prüfung</th>" in html and "🔴" not in html and "<th>Prüfung</th>" not in E.als_html(ohne)
    print("Übersicht und CSV OK.")


# ── 9. Original unveraendert, Robustheit ─────────────────────────────────────
def test_robustheit():
    n = _netz()
    vorher = n.to_dict()
    ad, vor = _vorschlag(n)
    F.netz_mit_werten(n, vor.parameter_je_element())
    assert n.to_dict() == vorher
    assert F.pruefe(Netz(), 0.30).status == F.ROT                     # leer: Topologiefehler
    m = _netz()
    m.element_hinzufuegen("G1", "G", "generator", None, "K2")       # zwei Quellen ein
    fg = F.pruefe(m, 0.30)
    assert fg.status == F.ROT and "Topologie" in fg.befunde[0].text
    m = _netz()
    m.element_hinzufuegen("G1", "G", "generator", None, "K2", zustand="aus")
    assert [b.text for b in F.pruefe(m, 0.30).befunde] == [b.text for b in F.pruefe(_netz(), 0.30).befunde]
    print("Robustheit OK.")


if __name__ == "__main__":
    test_ist_referenznetz()
    test_konsistenz_mit_vorschlag()
    test_netzbetreiber_befund_unten()
    test_ohne_motor_freigegeben()
    test_geraet_ohne_stufen()
    test_erde()
    test_ring()
    test_uebersicht_und_csv()
    test_robustheit()
    print("\nAlle Prüfungen bestanden.")
