"""
test_netz_einstellliste.py - Tests fuer die Einstellliste (netz_einstellliste.py)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Ausfuehren mit:  python test_netz_einstellliste.py   (oder: pytest test_netz_einstellliste.py)

Prueft:
 1. Ist-Liste: eine Zeile je Schutzstufe, gleiche Werte wie der Adapter, nichts geaendert.
 2. Sekundaerwert = Primaerwert / Wandleruebersetzung, Faktor x IN.
 3. Staffelvorschlag: geaenderte Zeilen entsprechen den Vorschlagswerten, Begruendung vorhanden.
 4. Ringvorschlag im Ringnetz.
 5. CSV: BOM, Semikolon, Dezimalkomma, gleiche Zeilenzahl, Kopfzeilen.
 6. DIGSI-Adressen nur aus HERST, nie geraten (auch die I>-Stufen).
 7. Fehlerfaelle: leeres Netz, unbekannte Stufe im Vorschlag, nie eine Ausnahme.
 8. Ausgeschaltete Quelle (Notstrom, Reserve) aendert keinen Wert der ganzen Kette.
"""

import csv
import io
from pathlib import Path

import calc_trafo
import konstanten_leitung
import konstanten_trafo
import netz_adapter
import netz_einstellliste as E
import netz_ring
import netz_stromstaffel
from netz_modell import Netz

BEISPIEL = Path(__file__).parent / "beispielnetze" / "industrie_10kV.json"
BEISPIEL_RING = Path(__file__).parent / "beispielnetze" / "industrie_10kV_ring.json"


def _netz() -> Netz:
    return Netz.laden(BEISPIEL)


def test_ist_liste():
    n = _netz()
    vorher = n.to_dict()
    ad = netz_adapter.erzeuge_schutzstufen(n)
    liste = E.erstelle(n, ad)
    assert liste.ok and len(liste.zeilen) == len(ad.stufen) == 16
    assert not liste.geaendert and liste.quelle_vorschlag == ""
    assert {(z.element, z.stufe) for z in liste.zeilen} == {(s.element, s.stufe) for s in ad.stufen}
    for z in liste.zeilen:
        s = [s for s in ad.stufen if (s.element, s.stufe) == (z.element, z.stufe)][0]
        assert z.I_prim_A == s.I_prim_A and z.t_s == s.t_s and z.messort == s.messort
    assert n.to_dict() == vorher                                     # Modell unveraendert
    print("Ist-Liste OK: 16 Stufen, Werte wie im Adapter.")


def test_sekundaer_und_faktor():
    n = _netz()
    liste = E.erstelle(n)
    mit = [z for z in liste.zeilen if z.wandler]
    assert mit, "Beispielnetz hat Wandlerangaben"
    for z in mit:
        prim, sek = (float(x.replace(".", "").replace(",", ".")) for x in z.wandler.replace(" A", "").split("/"))
        assert abs(z.I_sek_A - z.I_prim_A * sek / prim) < 1e-9
    for z in liste.zeilen:
        if z.faktor_IN is not None:
            assert z.faktor_IN > 0
    # Ohne Wandlerangabe bleibt der Sekundaerwert leer
    sauber = E._wandler("leitung", "Iph>", {})
    assert sauber == (None, "")
    print("Sekundärwerte OK.")


def test_staffelvorschlag():
    n = _netz()
    ad = netz_adapter.erzeuge_schutzstufen(n)
    vor = netz_stromstaffel.gesamtvorschlag(n, ad, dt_soll=0.30)
    aend = E.aus_gesamtvorschlag(vor)
    assert aend
    liste = E.erstelle(n, ad, aend, "Staffelvorschlag", dt_soll=0.30)
    assert liste.ok and liste.quelle_vorschlag == "Staffelvorschlag"
    assert {(z.element, z.stufe) for z in liste.geaendert} == set(aend)
    for z in liste.geaendert:
        assert z.begruendung
        if z.t_neu_s is not None:
            assert z.t_neu_s != z.t_s and "Zeit:" in z.begruendung
        if z.I_neu_prim_A is not None:
            assert "Ansprechwert:" in z.begruendung and z.faktor_neu_IN is not None
    # Ungeaenderte Zeilen haben keine neuen Werte
    assert all(z.I_neu_prim_A is None and z.t_neu_s is None for z in liste.zeilen if not z.geaendert)
    # Begruendung der Zeit im gleichen Wortlaut wie im Tab
    assert any("0,30 s über" in z.begruendung for z in liste.geaendert)
    print(f"Staffelvorschlag OK: {len(liste.geaendert)} geänderte Zeilen.")


def test_ringvorschlag():
    n = Netz.laden(BEISPIEL_RING)
    rv = netz_ring.ringvorschlag(n, dt_soll=0.30)
    aend = E.aus_ringvorschlag(rv)
    assert aend and rv.geaendert
    liste = E.erstelle(n, None, aend, "Ringvorschlag")
    assert liste.ok and liste.geaendert
    assert {(z.element, z.stufe) for z in liste.geaendert} == set(aend)
    print(f"Ringvorschlag OK: {len(liste.geaendert)} geänderte Zeilen.")


def test_csv():
    n = _netz()
    ad = netz_adapter.erzeuge_schutzstufen(n)
    aend = E.aus_gesamtvorschlag(netz_stromstaffel.gesamtvorschlag(n, ad))
    liste = E.erstelle(n, ad, aend, "Staffelvorschlag")
    text = E.als_csv(liste, stand="17.11.2026")
    assert text.startswith("﻿") and "\r\n" in text
    zeilen = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    assert zeilen[0][0] == "Einstellliste Schutzstufen" and zeilen[1] == ["Stand", "17.11.2026"]
    kopf = zeilen[5]
    assert "Begründung" in kopf and "Adresse Zeit" in kopf
    daten = zeilen[6:]
    assert len(daten) == len(liste.zeilen) and all(len(z) == len(kopf) for z in daten)
    # Dezimalkomma, kein Dezimalpunkt in Zahlenfeldern
    spalte = kopf.index("I prim. [A]")
    assert all("." not in z[spalte] and "," in z[spalte] for z in daten)
    # Ist-Liste: gleiche Spalten, Vorschlagsspalten leer
    ist = E.als_csv(E.erstelle(n, ad))
    assert "keiner" in ist
    print("CSV OK: BOM, Semikolon, Dezimalkomma.")


def test_adressen_nur_aus_herst():
    n = _netz()
    liste = E.erstelle(n)
    alle = {str(v.get("adr", "")) for v in konstanten_leitung.HERST.values()}
    for z in liste.zeilen:
        if z.typ == "leitung":
            assert z.adresse_strom in alle | {""} and z.adresse_zeit in alle | {""}
    assert E._adresse("leitung", None) == "" and E._adresse("leitung", "gibt_es_nicht") == ""
    assert E._adresse("unbekannt", "x") == ""
    print("Adressen OK: nur aus HERST, sonst leer.")


def test_adressen_der_i_stufen():
    """Prüfpunkt 1: alle I>-Stufen haben eine Adresse, geprüft am 17.11.2026 gegen die Handbücher."""
    liste = E.erstelle(_netz())
    z = {(x.element, x.stufe): x for x in liste.zeilen}
    # 7UT613: U/AMZ-Phase einer Seite zugeordnet -> I/InS-Adressen (Hdb. 2.4.1, Korrektur 02.12.2026)
    assert z[("T1", "I> OS")].adresse_strom == "Adr.2015" and z[("T1", "I> OS")].adresse_zeit == "Adr.2016"
    assert z[("T1", "I>> OS")].adresse_strom == "Adr.2012"
    assert z[("L1", "Iph>")].adresse_strom.startswith("Iph> Adr.2620")
    assert z[("M1", "I> (50-1)")].adresse_strom == "Adr.1204" and z[("M1", "Ip")].adresse_strom == "Adr.1207"
    # Trafo US: zweite Ueberstromfunktion (7UT613, U/AMZ-Phase 2)
    for t in ("T1", "T2"):
        assert z[(t, "I> US")].adresse_strom.startswith("Adr.2115")
        assert z[(t, "I> US")].adresse_zeit.startswith("Adr.2116")
        assert z[(t, "I>> US")].adresse_strom.startswith("Adr.2112")
        assert z[(t, "I>> US")].adresse_zeit.startswith("Adr.2113")
    # Motor: 50-1 Zeit 1205, 51 Zeitfaktor 1208 (IEC) bzw. 1209 (ANSI), 50-2 Zeit 1203
    assert z[("M1", "I> (50-1)")].adresse_zeit == "Adr.1205"
    assert z[("M1", "Ip")].adresse_zeit.startswith("Adr.1208")
    assert z[("M1", "I>> (50-2)")].adresse_zeit == "Adr.1203"
    # bewusst leer: der Netzbetreiber-Schutz ist kein Geraet im Netz
    assert z[("E1", "I> NB")].adresse_strom == "" and z[("E1", "I> NB")].adresse_zeit == ""
    n_strom = sum(1 for x in liste.zeilen if x.adresse_strom)
    n_zeit = sum(1 for x in liste.zeilen if x.adresse_zeit)
    assert n_strom == len(liste.zeilen) - 1 and n_zeit == len(liste.zeilen) - 1
    # die I>-Stufen sind trotzdem keine Stromvorschlag-Stufen
    assert "I> OS" not in netz_adapter.STROM_PARAMETER["trafo"]
    assert "I> US" not in netz_adapter.STROM_PARAMETER["trafo"]
    print(f"I>-Adressen OK: {n_strom} von {len(liste.zeilen)} Stufen, nur der Netzbetreiber bleibt leer.")


def test_trafo_adresse_in_i_ins():
    """
    7UT613 (Hdb. C53000-G1100-C160-3, 2.4.1 Hinweis und Tabelle 2.4.2.2): Ist der Ueberstromzeitschutz
    einer Seite zugeordnet, gilt die I/InS-Adresse (2012, 2015, 2112, 2115), sonst die A-Adresse
    (2011, 2014, 2111, 2114). Die Paare sind A bzw. I/InS, NICHT 1 A bzw. 5 A: die Adresse haengt nicht
    vom Wandler-Sekundaerstrom ab (Korrektur 02.12.2026 der Umschaltung vom 17.11.2026).
    """
    n = _netz()
    vorher = {(x.element, x.stufe): x.adresse_strom for x in E.erstelle(n).zeilen if x.typ == "trafo"}
    assert vorher[("T1", "I>> OS")] == "Adr.2012" and vorher[("T1", "I> OS")] == "Adr.2015"
    for wert in (5, 2):                                  # 5-A- und ungewoehnlicher Wandler: gleiche Adressen
        p = dict(n.elemente["T1"].p)
        p.update(CT_OS_Sek=wert, CT_US_Sek=wert)
        n.parameter_setzen("T1", p)
        z = {(x.element, x.stufe): x for x in E.erstelle(n).zeilen}
        assert {k: v.adresse_strom for k, v in z.items() if v.typ == "trafo"} == vorher
        assert z[("T1", "I> OS")].adresse_zeit == "Adr.2016"
    # Der einzustellende Wert ist der Faktor auf den Seitennennstrom (S_N, U_N der Seite)
    n = _netz()
    z = {(x.element, x.stufe): x for x in E.erstelle(n).zeilen}
    g = calc_trafo.grundgroessen(netz_adapter.erzeuge_schutzstufen(n).p_voll["T1"])
    assert abs(z[("T1", "I> OS")].faktor_IN - z[("T1", "I> OS")].I_prim_A / g["IN_OS_prim"]) < 1e-9
    assert abs(z[("T1", "I> US")].faktor_IN - z[("T1", "I> US")].I_prim_A / g["IN_US_prim"]) < 1e-9
    # kein Eingriff bei anderen Geraeten
    assert z[("L1", "Iph>")].adresse_strom.startswith("Iph> Adr.2620")
    assert z[("M1", "I> (50-1)")].adresse_strom == "Adr.1204"
    # Pins im Trafo-Tab kommen aus derselben Quelle
    assert konstanten_trafo.HERST["f_I_Ph"]["adr"] == "Adr.2015"
    assert konstanten_trafo.HERST["f_I_Ph_HH_OS"]["adr"] == "Adr.2012"
    assert konstanten_trafo.HERST["f_I_Ph_US"]["adr"].startswith("Adr.2115")
    assert konstanten_trafo.HERST["f_I_Ph_HH_US"]["adr"].startswith("Adr.2112")
    print("Trafo-Adressen OK: I/InS, unabhängig vom Wandler-Sekundärstrom.")


def test_trafo_erde_adresse_unabhaengig_vom_wandler():
    """U/AMZ-Erde (7UT613): Einstellung in A sek., Adr. 2411/2413 fuer 1-A- und 5-A-Wandler (Hdb. 2.4.2.2)."""
    n = Netz.laden(Path(__file__).parent / "beispielnetze" / "industrie_10kV_noe.json")
    def erde():
        return {x.stufe: x for x in E.erstelle(n).zeilen if x.typ == "trafo" and x.art == "Erde"}
    z1 = erde()
    assert z1 and {k: v.adresse_strom for k, v in z1.items()} == {"IE>": "Adr.2413", "IE>>": "Adr.2411"}
    eid = next(x.element for x in E.erstelle(n).zeilen if x.typ == "trafo" and x.art == "Erde")
    n.parameter_setzen(eid, {**n.elemente[eid].p, "CT_E_Sek": 5})
    z5 = erde()
    assert {k: v.adresse_strom for k, v in z5.items()} == {"IE>": "Adr.2413", "IE>>": "Adr.2411"}
    assert all("1-A- und 5-A" in v.hinweis for v in z5.values())
    print("Erdstufe Trafo OK: Adresse unabhängig vom Wandler.")


def test_hinweis_phase_2():
    liste = E.erstelle(_netz())
    for z in liste.zeilen:
        if z.typ == "trafo" and z.stufe.endswith("US"):
            assert "U/AMZ-Phase 2" in z.hinweis and "130" in z.hinweis and "430" in z.hinweis
            assert "I/InS" in z.hinweis
        elif z.typ == "trafo":
            assert z.hinweis == E.TRAFO_EINHEIT
        else:
            assert z.hinweis == ""
    tab = E.als_tabelle(liste)
    assert all("Hinweis" in r for r in tab) and any(r["Hinweis"] for r in tab)
    assert "Hinweis" in E.als_csv(liste).split("\r\n")[4]                       # Spaltenkopf
    print("Hinweis Phase 2 OK.")


def test_hinweis_not_umz():
    n = _netz()
    _p = dict(n.elemente["L1"].p)
    assert all(z.hinweis == "" for z in E.erstelle(n).zeilen if z.typ == "leitung")
    n.parameter_setzen("L1", {**_p, "uebs_betriebsart": "Ein: bei U-Ausfall"})
    zl = [z for z in E.erstelle(n).zeilen if z.typ == "leitung" and z.element == "L1"]
    assert zl and all("Not-UMZ nur bei Spannungsausfall" in z.hinweis for z in zl)
    n.parameter_setzen("L1", {**_p, "uebs_betriebsart": "Aus"})
    assert all("ausgeschaltet" in z.hinweis for z in E.erstelle(n).zeilen if z.element == "L1")
    print("Hinweis Not-UMZ OK.")


def test_fehlerfaelle():
    leer = E.erstelle(Netz())
    assert leer.zeilen == [] and E.als_csv(leer).startswith("﻿")
    n = _netz()
    liste = E.erstelle(n, None, {("X9", "I>>"): E.Aenderung(I_neu_A=1.0)}, "Staffelvorschlag")
    assert not liste.ok and "X9" in liste.meldungen[-1].text
    assert E.aus_gesamtvorschlag(None) == {} and E.aus_ringvorschlag("Unsinn") == {}
    assert E.erstelle(None).ok is False
    print("Fehlerfälle OK: nie eine Ausnahme.")


def _kette(n: Netz) -> dict:
    """Ganze Rechenkette wie im Netz-Tab (Ik berechnet, Vorschlag, Erde, Uebersicht)."""
    import netz_erdfehler
    import netz_kurzschluss
    import netz_schutzrollen
    ks = netz_kurzschluss.berechne(n)
    nr, _, _ = netz_kurzschluss.ergaenze_ik(n, ks)
    ad = netz_adapter.erzeuge_schutzstufen(nr)
    vor = netz_stromstaffel.gesamtvorschlag(nr, ad, dt_soll=0.30)
    liste = E.erstelle(nr, ad, E.aus_gesamtvorschlag(vor), "Staffelvorschlag", dt_soll=0.30)
    bl = E.uebersicht(nr, liste, ad, netz_schutzrollen.ermittle(nr, ad))
    ev = netz_erdfehler.erdvorschlag(nr, ad, ks, dt_soll=0.30)
    return {
        "ik": {k: (v.Ik_max_kA, v.Ik_min_kA) for k, v in nr.knoten.items()},
        "stufen": [repr(x) for x in ad.stufen],
        "vorschlag": [m.text for m in vor.meldungen],
        "csv": E.als_csv(liste),
        "uebersicht": E.uebersicht_csv(bl, "x", "", "Staffelvorschlag"),
        "erde": [m.text for m in ev.meldungen],
    }


def test_ausgeschaltete_quelle_aendert_nichts():
    """
    08.12.2026: Notstrom oder Reserveeinspeisung im Zustand "aus" darf die Analyse nicht
    blockieren und keinen einzigen Wert veraendern (alle Module rechnen nur mit "ein").
    """
    for datei in (BEISPIEL, BEISPIEL.with_name("industrie_10kV_noe.json")):
        basis = _kette(Netz.laden(datei))
        for eid, typ, knoten in (("G1", "generator", "K3"), ("E2", "einspeisung", "K1")):
            n = Netz.laden(datei)
            p = dict(n.elemente["E1"].p) if typ == "einspeisung" else {}
            n.element_hinzufuegen(eid, eid, typ, None, knoten, p, zustand="aus")
            assert _kette(n) == basis, (datei.name, eid)
    print("Ausgeschaltete Quelle OK: ganze Kette unverändert.")


if __name__ == "__main__":
    test_ist_liste()
    test_sekundaer_und_faktor()
    test_staffelvorschlag()
    test_ringvorschlag()
    test_csv()
    test_adressen_nur_aus_herst()
    test_adressen_der_i_stufen()
    test_trafo_adresse_in_i_ins()
    test_trafo_erde_adresse_unabhaengig_vom_wandler()
    test_hinweis_phase_2()
    test_hinweis_not_umz()
    test_fehlerfaelle()
    test_ausgeschaltete_quelle_aendert_nichts()
    print("\nAlle Prüfungen bestanden.")
