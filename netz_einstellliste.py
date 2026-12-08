"""
netz_einstellliste.py - Einstellliste aller Schutzstufen des Netzes mit Export
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar).

Einstieg:
  erstelle(netz, adapter=None, aenderungen=None) -> Einstellliste
  aus_gesamtvorschlag(vorschlag) -> aenderungen   (netz_stromstaffel.gesamtvorschlag)
  aus_ringvorschlag(vorschlag)   -> aenderungen   (netz_ring.ringvorschlag)
  aus_erdvorschlag(vorschlag)    -> aenderungen   (netz_erdfehler.erdvorschlag)
  als_tabelle(liste) -> Liste von Dicts (Anzeige)
  als_csv(liste)     -> Text (Export fuer Excel)
  uebersicht(netz, liste, ..., freigabe) -> GeraetBlock je Geraet (mit Pruefstatus)
  uebersicht_csv / als_html                -> Export bzw. Anzeige der Uebersicht

Pruefstatus (08.12.2026): Mit freigabe (netz_freigabe.pruefe) bekommt jede Zeile und jeder
Geraeteblock die Ampel der Pruefungen mit genau diesen Werten, der Kopf der CSV das Urteil
(nicht freigegeben, solange rot). Geraete ohne Schutzstufen erscheinen als eigener Block.

Die Liste ist das Ergebnis der Selektivitaetsplanung in der Form, in der es weitergegeben
wird: je Schutzstufe eine Zeile mit Messort, Wandler, Ansprechwert primaer und sekundaer,
Zeit und, wenn ein Vorschlag gerechnet ist, dem neuen Wert mit Begruendung.

Das Modul rechnet nichts Fachliches:
  - Die Stufen kommen aus netz_adapter (Rechenkerne der Betriebsmittel-Tabs).
  - Neue Werte kommen aus dem Vorschlag, der uebergeben wird.
  - Sekundaerwert = Primaerwert / Wandleruebersetzung des Messorts (Wandler aus den
    Elementparametern). Ohne Wandlerangabe bleibt das Feld leer.
  - Die DIGSI-Adresse stammt aus dem HERST-Verzeichnis des jeweiligen Betriebsmittel-Tabs
    (konstanten_<bm>.HERST). Steht dort keine, bleibt das Feld leer. Es wird keine Adresse
    geraten ("Code ist die Wahrheit").

CSV (Tool-Vorgabe): Semikolon als Trennzeichen, Dezimalkomma, UTF-8 mit BOM. So oeffnet
ein deutsches Excel die Datei ohne Import-Dialog mit richtigen Umlauten und Zahlen.

Erdstufen (Entscheidung 25.11.2026): stehen nach den Phasenstufen, Spalte "Art" = "Erde".
Wandler: Trafo der Sternpunktwandler CT_E, Leitung und Motor der Phasenwandler (Holmgreen).
Adressen aus HERST, sonst aus _ERD_ADRESSE_FEST (dort steht, woher sie kommen).

Robustheit: Das Modul wirft nie. Fehlende Daten ergeben leere Felder und Meldungen.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field

import konstanten_leitung
import konstanten_motor
import konstanten_trafo
import netz_adapter
from netz_topologie import FEHLER, Meldung
from utils import AMPEL_EMOJI, de

_HERST = {"trafo": konstanten_trafo, "leitung": konstanten_leitung, "motor": konstanten_motor}
_EPS = 1e-9

# Stufen, die nur fuer die ADRESSE des Ansprechwerts nachgeschlagen werden: Stufenname -> HERST-Schluessel.
# netz_adapter.STROM_PARAMETER kennt nur die I>>-Stufen, weil der Stromvorschlag nur diese schreibt.
# Die I>-Stufen gehoeren bewusst nicht dorthin (sie wuerden sonst vom Stromvorschlag mitgestaffelt).
# Die Zuordnung stimmt mit den Adresspaaren in HERST ueberein (Ansprechwert, Zeit): Trafo OS 2015/2016,
# US 2115/2116 (zweite Ueberstromfunktion, I/InS, 7UT613 Hdb.), Leitung 2620/2621, Motor 1204/1205, 51: 1207/1208.
# Alle Adressen am 17.11.2026 gegen die Handbuecher geprueft (docs/tool_vorgabe_einstellliste.md, Punkt 1).
_STROM_ADRESSE_ZUSATZ = {
    "trafo":   {"I> OS": "f_I_Ph", "I> US": "f_I_Ph_US"},
    "leitung": {"Iph>": "iph_h"},
    "motor":   {"I> (50-1)": "f_50_1", "Ip": "f_51"},
}

# Stufen, deren Zeit-Adresse nicht in netz_adapter.ZEIT_PARAMETER steht, weil die Zeit dort kein
# Staffelwert ist: der Zeitfaktor der AMZ-Stufe 51 (Motor).
_ZEIT_ADRESSE_ZUSATZ = {
    "motor":   {"Ip": "T_51"},
}


# Adressen der Erdstufen, die nicht im HERST-Verzeichnis stehen. Uebernommen aus dem Code, nicht
# neu gegen das Handbuch geprueft (Pruefpunkt in docs/tool_vorgabe_erdfehler.md):
#   Trafo 7UT613: konstanten_trafo.I_E_def / t_I_E_def / I_E_HH_def / t_I_E_HH_def (Kommentare,
#   "1A-Wandler"). Bei einem 5-A-Sternpunktwandler steht deshalb ein Hinweis statt einer Adresse.
#   Motor 7SJ66: Zeiten aus der Sollwerttabelle in tab_motor.py (Adr.1303, 1305, 1308).
_ERD_ADRESSE_FEST = {
    "trafo": {"IE>": ("Adr.2413", "Adr.2414"), "IE>>": ("Adr.2411", "Adr.2412")},
    "motor": {"50N-2": ("", "Adr.1303"), "50N-1": ("", "Adr.1305"), "51N": ("", "Adr.1308")},
}


def warum_zeit(grund: str, dt_soll: float) -> str:
    """Kurzbegruendung einer Zeit: 'Staffelabstand ueber <Stufe darunter>'."""
    if grund.startswith("Lage ") and ": " in grund:
        lage, rest = grund.split(": ", 1)
        return f"{lage}: {warum_zeit(rest, dt_soll)}"
    if not grund or grund.startswith(("Mindestzeit", "Untergrenze", "Endpunkt", "Netzbetreiber", "AMZ", "Reihenfolge")):
        return grund
    return f"{de(dt_soll, 2)} s über {grund}"


def _zahl(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


@dataclass(frozen=True)
class Aenderung:
    """Neuer Wert einer Stufe aus einem Vorschlag. None = dieser Wert aendert sich nicht."""
    I_neu_A: float | None = None       # primaer am Messort
    t_neu_s: float | None = None
    grund_strom: str = ""
    grund_zeit: str = ""
    T_neu: float | None = None          # neuer Zeitfaktor einer AMZ-Stufe (Anlaufvorschlag, 08.12.2026)


@dataclass(frozen=True)
class Zeile:
    element: str
    bezeichnung: str
    typ: str
    stufe: str
    ansi: str
    messort: str
    UN_kV: float
    wandler: str                       # "200/1 A" oder ""
    kennlinie: str
    aktiv: bool
    I_prim_A: float
    I_sek_A: float | None
    faktor_IN: float | None            # Ansprechwert als Vielfaches des Nennstroms
    t_s: float | None                  # UMZ-Verzoegerung
    T_mult: float | None               # AMZ-Zeitmultiplikator
    adresse_strom: str = ""
    adresse_zeit: str = ""
    I_neu_prim_A: float | None = None  # nur gesetzt, wenn sich der Wert aendert
    I_neu_sek_A: float | None = None
    faktor_neu_IN: float | None = None
    t_neu_s: float | None = None
    begruendung: str = ""
    hinweis: str = ""                  # Bedingung fuer die Adresse, z. B. Projektierung am Geraet
    art: str = "Phase"                 # "Phase" oder "Erde"
    T_neu: float | None = None         # neuer AMZ-Zeitfaktor (Anlaufvorschlag), nur bei Aenderung

    @property
    def geaendert(self) -> bool:
        return self.I_neu_prim_A is not None or self.t_neu_s is not None or self.T_neu is not None


@dataclass
class Einstellliste:
    netzname: str = ""
    quelle_vorschlag: str = ""         # "", "Staffelvorschlag" oder "Ringvorschlag"
    zeilen: list = field(default_factory=list)
    meldungen: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(m.stufe == FEHLER for m in self.meldungen)

    @property
    def geaendert(self) -> list:
        return [z for z in self.zeilen if z.geaendert]


# ── Aenderungen aus den Vorschlaegen ─────────────────────────────────────────
def aus_gesamtvorschlag(vorschlag) -> dict:
    """{(Element, Stufe): Aenderung} aus netz_stromstaffel.gesamtvorschlag. Wirft nie."""
    out = {}
    try:
        for v in vorschlag.strom.geaendert:
            out[(v.element, v.stufe)] = Aenderung(I_neu_A=v.I_neu_A, grund_strom=v.kurz or v.status)
        for v in getattr(vorschlag.strom, "zeitfaktoren_geaendert", []):
            alt = out.get((v.element, v.stufe), Aenderung())
            out[(v.element, v.stufe)] = Aenderung(alt.I_neu_A, alt.t_neu_s, alt.grund_strom,
                                                  v.kurz or v.grund, v.T_neu)
        if vorschlag.zeit is not None:
            for v in vorschlag.zeit.geaendert:
                alt = out.get((v.element, v.stufe), Aenderung())
                out[(v.element, v.stufe)] = Aenderung(alt.I_neu_A, v.t_neu_s, alt.grund_strom, v.grund,
                                                      alt.T_neu)
    except Exception:
        return {}
    return out


def aus_ringvorschlag(vorschlag, netz=None) -> dict:
    """
    {(Element, Stufe): Aenderung} aus netz_ring.ringvorschlag. Wirft nie.
    netz (optional): fuer Faktoren, die mehrere Stufen setzen (Trafo f_I_Ph fuer I> OS und I> US),
    bekommt auch die zweite Stufe ihren neuen Wert (Nennstrom aus dem Adapter).
    """
    out = {}
    try:
        p_voll = {}
        if netz is not None:
            p_voll = netz_adapter.erzeuge_schutzstufen(netz).p_voll
        for w in vorschlag.geaendert:
            alt = out.get((w.element, w.stufe), Aenderung())
            if w.art == "Strom":
                if not w.IN_A:
                    continue
                out[(w.element, w.stufe)] = Aenderung(w.neu * w.IN_A, alt.t_neu_s, w.kurz,
                                                      alt.grund_zeit, alt.T_neu)
                e = netz.elemente.get(w.element) if netz is not None else None
                for st in (netz_adapter.stufen_des_parameters(e.typ, w.parameter) if e else []):
                    if st == w.stufe:
                        continue
                    IN = netz_adapter.nennstrom_A(e.typ, st, p_voll.get(w.element, e.p))
                    if IN:
                        a2 = out.get((w.element, st), Aenderung())
                        out[(w.element, st)] = Aenderung(w.neu * IN, a2.t_neu_s, w.kurz,
                                                         a2.grund_zeit, a2.T_neu)
            elif w.art == "Zeitfaktor":
                out[(w.element, w.stufe)] = Aenderung(alt.I_neu_A, alt.t_neu_s, alt.grund_strom,
                                                      w.kurz, w.neu)
            else:
                out[(w.element, w.stufe)] = Aenderung(alt.I_neu_A, w.neu, alt.grund_strom, w.kurz,
                                                      alt.T_neu)
    except Exception:
        return {}
    return out


def aus_erdvorschlag(vorschlag) -> dict:
    """{(Element, Stufe): Aenderung} aus netz_erdfehler.erdvorschlag (nur Zeiten). Wirft nie."""
    out = {}
    try:
        for v in vorschlag.geaendert:
            out[(v.element, v.stufe)] = Aenderung(t_neu_s=v.t_neu_s, grund_zeit=v.grund)
    except Exception:
        return {}
    return out


# ── Hilfen je Stufe ──────────────────────────────────────────────────────────
def _wandler(typ: str, stufe: str, p: dict, erde: bool = False) -> tuple:
    """(Uebersetzung, Text) des Stromwandlers am Messort der Stufe. (None, "") ohne Angabe."""
    if typ == "trafo" and erde:
        prim, sek = p.get("CT_E_Prim"), p.get("CT_E_Sek")
    elif typ == "trafo":
        seite = "OS" if stufe.endswith("OS") else "US"
        prim, sek = p.get(f"CT_{seite}_Prim"), p.get(f"CT_{seite}_Sek")
    elif typ in ("leitung", "motor"):
        prim, sek = p.get("CT_Prim"), p.get("CT_Sek")
    else:
        return None, ""
    if not (_zahl(prim) and _zahl(sek) and prim > 0 and sek > 0):
        return None, ""
    return prim / sek, f"{de(prim, 0)}/{de(sek, 0)} A"


def _adresse(typ: str, schluessel) -> str:
    if not schluessel or typ not in _HERST:
        return ""
    eintrag = getattr(_HERST[typ], "HERST", {}).get(schluessel)
    return str(eintrag.get("adr", "")) if isinstance(eintrag, dict) else ""


# 7UT613: Die Ueberstromfunktionen der Phasen sind im Tool einer SEITE des Trafos zugeordnet
# (U/AMZ-Phase: Adr. 420 = Seite 1 / OS, U/AMZ-Phase 2: Adr. 430 = Seite 2 / US). Dann werden die
# Ansprechwerte in I/InS eingestellt, bezogen auf den Seitennennstrom (Hdb. C53000-G1100-C160-3,
# 2.4.1, Hinweis). Die Adresspaare 2011/2012, 2014/2015, 2111/2112, 2114/2115 sind "A" bzw. "I/InS",
# nicht 1 A bzw. 5 A (Parametertabelle 2.4.2.2). HERST traegt seit 02.12.2026 die I/InS-Adressen,
# der Wert dazu steht in der Spalte "x IN" (Faktor auf den Seitennennstrom aus S_N und U_N).
# Korrektur 02.12.2026: Die Umschaltung nach CT_Sek (17.11.2026) war falsch und ist entfernt.
TRAFO_EINHEIT = "Wert in I/InS = Spalte × IN (Funktion der Seite zugeordnet, 7UT613 Hdb. 2.4.1)"
TRAFO_US = "Setzt U/AMZ-Phase 2 voraus (Adr. 130 = vorhanden, Adr. 430 = US-Seite, i. d. R. Seite 2)"


def _hinweis(typ: str, stufe: str, adapter_hinweis: str = "") -> str:
    """Bedingung fuer die Adresse. Fuer die Leitung kommt der Hinweis aus dem Adapter
    (Not-UMZ nur bei Spannungsausfall, Entscheidung 17.11.2026)."""
    if typ == "trafo" and stufe.endswith("US"):
        return f"{TRAFO_US}. {TRAFO_EINHEIT}"
    if typ == "trafo":
        return TRAFO_EINHEIT
    if typ == "leitung" and adapter_hinweis:
        return adapter_hinweis
    return ""


# Anlauf im Motorgeraet abgefangen (Schalter am Motor, 08.12.2026): Die dynamische Parameterumschaltung
# (Dynamic Cold Load Pickup) hebt 50-1 und 51 nach einer stromlosen Pause fuer eine einstellbare Zeit an.
# SIPROTEC-4-Handbuch 7SJ61/62/64, Abschn. "Dynamic Cold Load Pickup": Adr. 1701 Ein, 1702 Start
# Condition (No Current oder Breaker Contact), 1703 CB Open Time, 1704 Active Time, 1803/1804 50c-1,
# 1805/1806 51c. Funktionsumfang Adr. 117. Fuer den 7SJ66 am Handbuch zu bestaetigen (offener Pruefpunkt).
ANLAUF_DYN_ADRESSEN = "Adr. 117/1701 ff. (Dynamische Parameterumschaltung, am 7SJ66-Hdb. zu bestätigen)"


def _anlauf_hinweis(typ: str, stufe: str, p: dict, ue) -> str:
    """Hinweis fuer 50-1 und 51 eines Motors mit 'Anlauf im Geraet abgefangen'."""
    if typ != "motor" or stufe not in ("I> (50-1)", "Ip"):
        return ""
    if str(p.get("anlauf_gesperrt", "nein")).lower() != "ja":
        return ""
    import konstanten_motor
    import konstanten_netz as KN
    I_anl = netz_adapter.anlaufstrom_A(p)
    t_anl = p.get("t_Anlauf", konstanten_motor.t_Anlauf_def)
    if I_anl is None or not _zahl(t_anl):
        return f"Anlauf im Gerät abgefangen: {ANLAUF_DYN_ADRESSEN}."
    I = KN.k_Anlauf_Strom * I_anl
    sek = "" if ue is None else f" = {de(I / ue, 2)} A sek."
    name = "50c-1 (Adr. 1803)" if stufe == "I> (50-1)" else "51c (Adr. 1805)"
    return (f"Anlauf im Gerät abgefangen: im Anlauf {name} mindestens {de(I, 0)} A{sek} "
            f"({de(KN.k_Anlauf_Strom, 1)} × Anlaufstrom), Active Time (Adr. 1704) mindestens "
            f"{de(float(t_anl) + KN.dt_Anlauf_Reserve, 1)} s. {ANLAUF_DYN_ADRESSEN}.")


def _erd_adressen(typ: str, s, p: dict) -> tuple:
    """(Adresse Ansprechwert, Adresse Zeit, Hinweis) einer Erdstufe. Nichts geraten."""
    fest = _ERD_ADRESSE_FEST.get(typ, {}).get(s.stufe, ("", ""))
    strom = _adresse(typ, netz_adapter.ERD_STROM_PARAMETER.get(typ, {}).get(s.stufe)) or fest[0]
    zeit = _adresse(typ, netz_adapter.ERD_ZEIT_PARAMETER.get(typ, {}).get(s.stufe)) or fest[1]
    hinweis = ""
    if typ == "trafo":
        # U/AMZ-Erde misst am 1-phasigen Sternpunktwandler: Einstellung in A sek. Dieselbe Adresse gilt
        # fuer 1-A- und 5-A-Wandler, nur der Bereich ist anders (Hdb. 2.4.2.2, Adr. 2411/2413).
        hinweis = "Wert in A sek. (gilt für 1-A- und 5-A-Sternpunktwandler)"
    if typ == "leitung" and s.richtung:
        hinweis = f"Richtung {s.richtung}"
    return strom, zeit, hinweis


def _tiefe(topo, element_id: str) -> int:
    """Abstand zur Quelle in Elementen. Die Liste laeuft von der Quelle zur Last."""
    try:
        return len(topo.pfad_zur_quelle(element_id)) or 99
    except Exception:
        return 99


# ── Einstieg ─────────────────────────────────────────────────────────────────
def erstelle(netz, adapter=None, aenderungen: dict | None = None,
             quelle_vorschlag: str = "", dt_soll: float = 0.30) -> Einstellliste:
    """
    Einstellliste aller Schutzstufen. aenderungen: Ergebnis von aus_gesamtvorschlag oder
    aus_ringvorschlag. Ohne sie zeigt die Liste nur den Ist-Zustand. Wirft nie.
    """
    liste = Einstellliste(quelle_vorschlag=quelle_vorschlag if aenderungen else "")
    try:
        return _erstelle(netz, adapter, aenderungen or {}, liste, dt_soll)
    except Exception as exc:
        liste.zeilen = []
        liste.meldungen.append(Meldung(
            FEHLER, f"Einstellliste abgebrochen ({type(exc).__name__}: {exc})."))
        return liste


def _erstelle(netz, adapter, aenderungen, liste, dt_soll) -> Einstellliste:
    liste.netzname = netz.name
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
    liste.meldungen += [m for m in ad.meldungen if m.stufe == FEHLER]
    elemente = netz.elemente
    benutzt = set()
    alle = [(s, False) for s in ad.stufen] + [(s, True) for s in getattr(ad, "erdstufen", [])]
    for s, erde in alle:
        e = elemente[s.element]
        p = ad.p_voll.get(s.element, e.p)
        ue, wandler = _wandler(e.typ, s.stufe, p, erde)
        IN = netz_adapter.nennstrom_A(e.typ, s.stufe, p) if e.typ in _HERST else None
        IN = IN if _zahl(IN) and IN > 0 else None
        if erde and e.typ == "trafo":
            IN = None                         # IE> bezieht sich nicht auf den Trafonennstrom
        a = aenderungen.get((s.element, s.stufe))
        I_neu = t_neu = T_neu = None
        gruende = []
        if a is not None:
            benutzt.add((s.element, s.stufe))
            if _zahl(a.I_neu_A) and abs(a.I_neu_A - s.I_prim_A) > _EPS * max(s.I_prim_A, 1.0):
                I_neu = float(a.I_neu_A)
                if a.grund_strom:
                    gruende.append(f"Ansprechwert: {a.grund_strom}")
            if _zahl(a.t_neu_s) and _zahl(s.t_s) and abs(a.t_neu_s - s.t_s) > 1e-6:
                t_neu = float(a.t_neu_s)
                if a.grund_zeit:
                    gruende.append(f"Zeit: {warum_zeit(a.grund_zeit, dt_soll)}")
            T_a = getattr(a, "T_neu", None)
            if _zahl(T_a) and _zahl(s.T_mult) and abs(T_a - s.T_mult) > 1e-6:
                T_neu = float(T_a)
                if a.grund_zeit:
                    gruende.append(f"Zeitfaktor: {a.grund_zeit}")
        if erde:
            a_strom, a_zeit, hinweis = _erd_adressen(e.typ, s, p)
            liste.zeilen.append(Zeile(
                element=s.element, bezeichnung=e.name, typ=e.typ, stufe=s.stufe, ansi=s.ansi,
                messort=s.messort, UN_kV=s.UN_kV, wandler=wandler, kennlinie=s.kennlinie,
                aktiv=s.aktiv, I_prim_A=s.I_prim_A,
                I_sek_A=None if ue is None else s.I_prim_A / ue,
                faktor_IN=None if IN is None else s.I_prim_A / IN,
                t_s=s.t_s, T_mult=s.T_mult, adresse_strom=a_strom, adresse_zeit=a_zeit,
                t_neu_s=t_neu, begruendung=". ".join(gruende), hinweis=hinweis, art="Erde"))
            continue
        liste.zeilen.append(Zeile(
            element=s.element, bezeichnung=e.name, typ=e.typ, stufe=s.stufe, ansi=s.ansi,
            messort=s.messort, UN_kV=s.UN_kV, wandler=wandler, kennlinie=s.kennlinie,
            aktiv=s.aktiv, I_prim_A=s.I_prim_A,
            I_sek_A=None if ue is None else s.I_prim_A / ue,
            faktor_IN=None if IN is None else s.I_prim_A / IN,
            t_s=s.t_s, T_mult=s.T_mult,
            adresse_strom=_adresse(e.typ, {**netz_adapter.STROM_PARAMETER.get(e.typ, {}),
                                           **_STROM_ADRESSE_ZUSATZ.get(e.typ, {})}.get(s.stufe)),
            adresse_zeit=_adresse(e.typ, {**netz_adapter.ZEIT_PARAMETER.get(e.typ, {}),
                                          **_ZEIT_ADRESSE_ZUSATZ.get(e.typ, {})}.get(s.stufe)),
            I_neu_prim_A=I_neu,
            I_neu_sek_A=None if I_neu is None or ue is None else I_neu / ue,
            faktor_neu_IN=None if I_neu is None or IN is None else I_neu / IN,
            t_neu_s=t_neu, begruendung=". ".join(gruende),
            hinweis=" ".join(h for h in (_hinweis(e.typ, s.stufe, s.hinweis),
                                         _anlauf_hinweis(e.typ, s.stufe, p, ue)) if h),
            T_neu=T_neu))
    topo = ad.topologie
    reihenfolge = {z.element: i for i, z in enumerate(liste.zeilen)}
    liste.zeilen.sort(key=lambda z: (z.art != "Phase", _tiefe(topo, z.element), z.element,
                                     z.messort != elemente[z.element].von, reihenfolge[z.element]))
    fehlend = sorted(set(aenderungen) - benutzt)
    if fehlend:
        liste.meldungen.append(Meldung(
            FEHLER, "Der Vorschlag enthält Stufen, die es im Netz nicht gibt: "
                    + ", ".join(f"{e} {s}" for e, s in fehlend) + "."))
    return liste


# ── Ausgabe ──────────────────────────────────────────────────────────────────
def _z(wert, stellen) -> str:
    return "" if wert is None else de(wert, stellen)


def als_tabelle(liste: Einstellliste, mit_vorschlag: bool | None = None) -> list:
    """
    Zeilen als Dicts mit deutschen Spaltennamen und Zahlen als Text mit Dezimalkomma.
    mit_vorschlag: Spalten "neu" und "Begründung" zeigen. None = nur wenn es Aenderungen gibt.
    """
    if mit_vorschlag is None:
        mit_vorschlag = bool(liste.geaendert)
    mit_art = any(z.art != "Phase" for z in liste.zeilen)    # Spalte nur, wenn es Erdstufen gibt
    out = []
    for z in liste.zeilen:
        zeile = {"Art": z.art} if mit_art else {}
        zeile |= {
            "Element": z.element, "Bezeichnung": z.bezeichnung, "Messort": z.messort,
            "UN [kV]": de(z.UN_kV, 1), "Wandler": z.wandler, "Stufe": z.stufe, "ANSI": z.ansi,
            "Kennlinie": z.kennlinie, "aktiv": "ja" if z.aktiv else "nein",
            "I prim. [A]": de(z.I_prim_A, 1), "I sek. [A]": _z(z.I_sek_A, 2),
            "x IN": _z(z.faktor_IN, 2), "t [s]": _z(z.t_s, 2), "T-Mult.": _z(z.T_mult, 2),
        }
        if mit_vorschlag:
            zeile.update({
                "geändert": "ja" if z.geaendert else "",
                "I prim. neu [A]": _z(z.I_neu_prim_A, 1), "I sek. neu [A]": _z(z.I_neu_sek_A, 2),
                "x IN neu": _z(z.faktor_neu_IN, 2), "t neu [s]": _z(z.t_neu_s, 2),
                "T-Mult. neu": _z(z.T_neu, 2),
                "Begründung": z.begruendung,
            })
        zeile.update({"Adresse Ansprechwert": z.adresse_strom, "Adresse Zeit": z.adresse_zeit,
                      "Hinweis": z.hinweis})
        out.append(zeile)
    return out


def als_csv(liste: Einstellliste, stand: str = "", freigabe: str = "") -> str:
    """
    CSV fuer Excel: Semikolon, Dezimalkomma, BOM. Kopfzeilen mit Netzname und Hinweis,
    dann die Tabelle immer mit den Spalten des Vorschlags (leer, wenn keiner gerechnet ist).
    freigabe: Urteil fuer den Kopf (netz_freigabe.Freigabe.kopfzeile), optional.
    """
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(["Einstellliste Schutzstufen", liste.netzname])
    if freigabe:
        w.writerow(["Freigabe", freigabe])
    if stand:
        w.writerow(["Stand", stand])
    w.writerow(["Vorschlag", liste.quelle_vorschlag or "keiner, nur Einstellwerte im Netz"])
    w.writerow(["Hinweis", "Werte aus dem Schutz-Engineering-Tool. Tool-Vorgaben, vor der "
                           "Parametrierung am Gerät gegen Handbuch und Netzdaten prüfen."])
    w.writerow([])
    zeilen = als_tabelle(liste, mit_vorschlag=True)
    if zeilen:
        w.writerow(list(zeilen[0]))
        for z in zeilen:
            w.writerow(list(z.values()))
    return "﻿" + puffer.getvalue()


# ── Uebersicht je Geraet (Paket B, 30.11.2026) ───────────────────────────────
# "So wird jedes Geraet eingestellt": je Geraet ein Block mit Hauptschutz und den gestaffelten
# Stufen. Je Stufe der Wert, der im Netz gilt (mit Vorschlag: der neue Wert), und der Vergleich
# mit der Vorgabe des Betriebsmittel-Tabs. Die Tab-Vorgabe ist der Stufenwert, der mit den
# gemerkten Tab-Werten herauskommt (netz_herkunft.tab_netz), gerechnet mit denselben Knotendaten.
# Grund einer Abweichung: aus dem gewaehlten Vorschlag oder, wenn schon uebernommen, aus den
# Merkfeldern "_grund:" des Elements. Herleitung: docs/tool_vorgabe_einstellliste.md, Abschnitt 6.
WIE_TAB = "wie Tab"
STATUS_VORSCHLAG = "Vorschlag"          # Wert kommt aus dem gewaehlten, noch nicht uebernommenen Vorschlag


@dataclass(frozen=True)
class UebersichtZeile:
    stufe: str
    art: str                    # "Phase" oder "Erde"
    rolle: str
    ansprechwert: str           # "1211 A · 13,74 × IN · 6,06 A sek"
    zeit: str                   # "0,10 s" oder "T = 0,50 (Invers ...)"
    tab_netz: str               # "wie Tab", "0,50 s → 1,00 s", "600 A → 1701 A"
    abweichung: bool
    grund: str = ""
    status: str = ""            # "" oder STATUS_VORSCHLAG
    adresse: str = ""
    hinweis: str = ""
    werte: int = 0              # Anzahl abweichender Werte (Ansprechwert und/oder Zeit: 0, 1 oder 2)
    pruefung: str = ""          # Ampel der Pruefung dieser Stufe (OK / Hinweis / Prüfen!), "" = ohne
    befund: str = ""            # Befund dieser Stufe als Text


@dataclass(frozen=True)
class GeraetBlock:
    element: str
    bezeichnung: str
    typ: str
    geraet: str
    hauptschutz: str
    zeilen: tuple = ()
    pruefung: str = ""          # schlechteste Ampel des Geraets, "" = ohne Pruefung, "–" = nicht geprueft
    befund: str = ""            # Befunde, die keiner Stufe der Tabelle zugeordnet sind

    @property
    def abweichungen(self) -> int:
        """Abweichende Werte (eine Stufe mit neuem Strom und neuer Zeit zaehlt zweimal)."""
        return sum(z.werte for z in self.zeilen)


def _strom_text(I, faktor, sek) -> str:
    teile = [f"{de(I, 0)} A"]
    if faktor is not None:
        teile.append(f"{de(faktor, 2)} × IN")
    if sek is not None:
        teile.append(f"{de(sek, 2)} A sek")
    return " · ".join(teile)


def _anders(a, b, rel=1e-6, abs_=1e-6) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) > max(abs_, rel * max(abs(a), abs(b)))


def _grund_aus_merkfeldern(e, stufe: str, strom_anders: bool, zeit_anders: bool) -> str:
    """Grund einer schon uebernommenen Abweichung aus den Merkfeldern des Elements."""
    import netz_herkunft
    k_strom, k_zeit = netz_herkunft.schluessel_der_stufe(e.typ, stufe)
    teile = []
    if strom_anders and k_strom and netz_herkunft.grund(e.p, k_strom):
        teile.append(f"Ansprechwert: {netz_herkunft.grund(e.p, k_strom)}")
    if zeit_anders and k_zeit and netz_herkunft.grund(e.p, k_zeit):
        amz = k_zeit in netz_adapter.AMZ_ZEIT_PARAMETER.get(e.typ, {}).values()
        teile.append(f"{'Zeitfaktor' if amz else 'Zeit'}: {netz_herkunft.grund(e.p, k_zeit)}")
    if teile:
        return ". ".join(teile)
    # Abweichung aus anderen Daten (z. B. Wandler oder Sn im Parameter-Editor geaendert)
    andere = sorted(k[len(netz_herkunft.GRUND):] for k in e.p
                    if k.startswith(netz_herkunft.GRUND)
                    and k[len(netz_herkunft.GRUND):] not in (k_strom, k_zeit))
    if andere:
        return f"Daten im Netz geändert ({', '.join(andere)})"
    return "im Netz geändert"


def uebersicht(netz, liste: Einstellliste, adapter=None, rollen=None, freigabe=None) -> list:
    """
    GeraetBlock je Element in der Reihenfolge der Einstellliste (von der Quelle zur Last).
    liste: Ergebnis von erstelle (mit oder ohne Vorschlag). Wirft nie, im Fehlerfall [].
    freigabe: netz_freigabe.Freigabe zu GENAU den Werten der Liste (optional).
    """
    try:
        bloecke = _uebersicht(netz, liste, adapter, rollen)
    except Exception:
        return []
    if freigabe is None:
        return bloecke
    try:
        return _mit_pruefung(netz, bloecke, freigabe)
    except Exception:
        return bloecke


def _mit_pruefung(netz, bloecke: list, fg) -> list:
    """Ampel je Zeile und Block. Befunde ohne passende Zeile gehen in den Block."""
    from dataclasses import replace
    out, vorhanden = [], set()
    for b in bloecke:
        vorhanden.add(b.element)
        stufen = {z.stufe for z in b.zeilen}
        zeilen = []
        for z in b.zeilen:
            st = fg.status_von(b.element, z.stufe)
            zeilen.append(replace(z, pruefung=st or "", befund=fg.text_von(b.element, z.stufe)))
        rest = [x for x in fg.befunde_von(b.element) if x.stufe not in stufen]
        befund = " · ".join(dict.fromkeys(
            fg.text_von(b.element, st) for st in dict.fromkeys(x.stufe for x in rest)))
        st = fg.status_von(b.element)
        out.append(replace(b, zeilen=tuple(zeilen), pruefung=st or "–", befund=befund))
    # Geraete ohne Zeilen (keine Schutzstufen) als eigener Block, sonst fehlen sie stumm
    for eid in dict.fromkeys(x.element for x in fg.befunde):
        if not eid or eid in vorhanden or eid not in netz.elemente:
            continue
        e = netz.elemente[eid]
        out.append(GeraetBlock(eid, e.name, e.typ, "", "–", (), fg.status_von(eid) or "–",
                               fg.text_von(eid)))
    return out


def _uebersicht(netz, liste, adapter, rollen) -> list:
    import netz_herkunft
    import netz_schutzrollen
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
    rollen = rollen if rollen is not None else netz_schutzrollen.ermittle(netz, ad)
    ad_tab = netz_adapter.erzeuge_schutzstufen(netz_herkunft.tab_netz(netz))
    tab = {(s.element, s.stufe): s for s in list(ad_tab.stufen) + list(ad_tab.erdstufen)}
    haupt = {h.element: h for h in rollen.hauptschutz}
    gruppen, reihenfolge = {}, []
    for z in liste.zeilen:
        if z.element not in gruppen:
            gruppen[z.element] = []
            reihenfolge.append(z.element)
        gruppen[z.element].append(z)
    bloecke = []
    for eid in reihenfolge:
        e = netz.elemente[eid]
        zeilen = []
        for z in sorted(gruppen[eid], key=lambda z: z.art != "Phase"):
            I = z.I_neu_prim_A if z.I_neu_prim_A is not None else z.I_prim_A
            faktor = z.faktor_neu_IN if z.I_neu_prim_A is not None else z.faktor_IN
            sek = z.I_neu_sek_A if z.I_neu_prim_A is not None else z.I_sek_A
            t = z.t_neu_s if z.t_neu_s is not None else z.t_s
            T = z.T_neu if z.T_neu is not None else z.T_mult
            amz = z.T_mult is not None and z.kennlinie != UMZ_TEXT
            if amz:
                zeit = f"T = {de(T, 2)} · {z.kennlinie}"
            else:
                zeit = "–" if t is None else f"{de(t, 2)} s"
            s_tab = tab.get((eid, z.stufe))
            strom_anders = s_tab is not None and _anders(I, s_tab.I_prim_A)
            if amz:
                zeit_anders = s_tab is not None and _anders(T, s_tab.T_mult)
            else:
                zeit_anders = s_tab is not None and _anders(t, s_tab.t_s)
            if e.typ == "einspeisung":
                vergleich, strom_anders, zeit_anders = "Vorgabe Netzbetreiber", False, False
            elif s_tab is None:
                vergleich = "–"
            elif not (strom_anders or zeit_anders):
                vergleich = WIE_TAB
            else:
                teile = []
                if strom_anders:
                    teile.append(f"{de(s_tab.I_prim_A, 0)} A → {de(I, 0)} A")
                if zeit_anders and amz:
                    teile.append(f"T {de(s_tab.T_mult, 2)} → {de(T, 2)}")
                elif zeit_anders:
                    teile.append(f"{de(s_tab.t_s, 2)} s → {de(t, 2)} s")
                vergleich = ", ".join(teile)
            abweichung = strom_anders or zeit_anders
            if z.geaendert:
                grund, status = z.begruendung, STATUS_VORSCHLAG
            elif abweichung:
                grund, status = _grund_aus_merkfeldern(e, z.stufe, strom_anders, zeit_anders), ""
            else:
                grund, status = "", ""
            adresse = " / ".join(a for a in (z.adresse_strom, z.adresse_zeit) if a)
            zeilen.append(UebersichtZeile(
                z.stufe, z.art, netz_schutzrollen.rolle_der_stufe(rollen, eid, z.stufe),
                _strom_text(I, faktor, sek), zeit, vergleich, abweichung, grund, status,
                adresse, z.hinweis, int(strom_anders) + int(zeit_anders)))
        h = haupt.get(eid)
        bloecke.append(GeraetBlock(eid, e.name, e.typ, h.geraet if h else "",
                                   h.hauptschutz if h else "–", tuple(zeilen)))
    return bloecke


UMZ_TEXT = netz_adapter.UMZ


def zusammenfassung(bloecke: list) -> str:
    """Ein Satz fuer den Kopf der Uebersicht."""
    if not bloecke:
        return ""
    n_ab = [b for b in bloecke if b.abweichungen]
    werte = sum(b.abweichungen for b in bloecke)
    offen = sum(z.werte for b in bloecke for z in b.zeilen if z.status == STATUS_VORSCHLAG)
    if not n_ab:
        satz = f"Alle {len(bloecke)} Geräte sind so eingestellt, wie ihr Tab es vorgibt."
    else:
        satz = (f"{len(n_ab)} von {len(bloecke)} Geräten weichen für die Selektivität von der "
                f"Tab-Vorgabe ab ({werte} {'Wert' if werte == 1 else 'Werte'}).")
    if offen:
        satz += (f" {offen} {'Wert stammt' if offen == 1 else 'Werte stammen'} aus dem gewählten "
                 f"Vorschlag und {'ist' if offen == 1 else 'sind'} noch nicht übernommen.")
    return satz + " Alle übrigen Funktionen der Geräte bleiben wie im Tab."


_SPALTEN = ("Stufe", "Rolle", "Ansprechwert", "Zeit", "Tab → Netz", "Grund", "Adresse")
_SPALTE_PRUEFUNG = "Prüfung"


def _ampel(status: str) -> str:
    return AMPEL_EMOJI.get(status, "▫️") if status else ""


def als_html(bloecke: list) -> str:
    """
    HTML-Tabelle mit einer Kopfzeile je Geraet (fuer st.markdown). Nur Text, kein Streamlit.
    Mit Pruefstatus (Bloecke aus uebersicht mit freigabe) kommt die Spalte "Prüfung" dazu.
    """
    from html import escape as x
    css = ("<style>"
           ".ue-tab{width:100%;border-collapse:collapse;font-size:0.86rem;margin:0.3rem 0 0.6rem}"
           ".ue-tab th{text-align:left;padding:4px 8px;border-bottom:2px solid #9aa5b1;"
           "font-weight:600;white-space:nowrap}"
           ".ue-tab td{padding:4px 8px;border-bottom:1px solid #e3e7eb;vertical-align:top}"
           ".ue-tab tr.ue-kopf td{background:#1f3b5c;color:#fff;font-weight:600;padding:6px 8px}"
           ".ue-tab tr.ue-kopf span{font-weight:400;opacity:.85}"
           ".ue-tab tr.ue-ab td{background:#fff6d6}"
           ".ue-tab tr.ue-befund td{background:#fdecec;font-size:0.82rem}"
           ".ue-tab .ue-klein{display:block;font-size:0.78rem;opacity:.75}"
           ".ue-tab tr:not(.ue-kopf) td:nth-child(1),.ue-tab tr:not(.ue-kopf) td:nth-child(3),"
           ".ue-tab tr:not(.ue-kopf) td:nth-child(4){white-space:nowrap}"
           "</style>")
    mit = any(b.pruefung for b in bloecke)
    spalten = _SPALTEN + ((_SPALTE_PRUEFUNG,) if mit else ())
    zeilen = ["<table class='ue-tab'><thead><tr>"
              + "".join(f"<th>{x(s)}</th>" for s in spalten) + "</tr></thead><tbody>"]
    for b in bloecke:
        ab = (f" · ✏️ {b.abweichungen} {'Wert weicht' if b.abweichungen == 1 else 'Werte weichen'}"
              f" vom Tab ab") if b.abweichungen else " · wie Tab"
        geraet = f" · {x(b.geraet)}" if b.geraet else ""
        if not b.zeilen:
            ab = " · keine Schutzstufen"
        ampel = f"{_ampel(b.pruefung)} " if mit else ""
        zeilen.append(f"<tr class='ue-kopf'><td colspan='{len(spalten)}'>{ampel}{x(b.element)} "
                      f"<span>{x(b.bezeichnung)}{geraet} · Hauptschutz: {x(b.hauptschutz)}"
                      f"{x(ab)}</span></td></tr>")
        if b.befund:
            zeilen.append(f"<tr class='ue-befund'><td colspan='{len(spalten)}'>"
                          f"{_ampel(b.pruefung)} {x(b.befund)}</td></tr>")
        for z in b.zeilen:
            klasse = " class='ue-ab'" if z.abweichung else ""
            stufe = x(z.stufe) + (" <span class='ue-klein'>Erde</span>" if z.art == "Erde" else "")
            grund = x(z.grund) + (" <span class='ue-klein'>Vorschlag, noch nicht übernommen</span>"
                                  if z.status == STATUS_VORSCHLAG else "")
            adresse = x(z.adresse) + (f" <span class='ue-klein'>{x(z.hinweis)}</span>"
                                      if z.hinweis else "")
            vergleich = ("✏️ " if z.abweichung else "") + x(z.tab_netz)
            pruef = ""
            if mit:
                pruef = (f"<td>{_ampel(z.pruefung)}"
                         + (f" <span class='ue-klein'>{x(z.befund)}</span>" if z.befund else "")
                         + "</td>")
            zeilen.append(f"<tr{klasse}><td>{stufe}</td><td>{x(z.rolle)}</td>"
                          f"<td>{x(z.ansprechwert)}</td><td>{x(z.zeit)}</td><td>{vergleich}</td>"
                          f"<td>{grund}</td><td>{adresse}</td>{pruef}</tr>")
    zeilen.append("</tbody></table>")
    return css + "".join(zeilen)


def uebersicht_csv(bloecke: list, netzname: str = "", stand: str = "", quelle: str = "",
                   freigabe: str = "") -> str:
    """
    CSV der Uebersicht (Semikolon, Dezimalkomma, BOM), eine Zeile je Stufe mit Geraetedaten.
    freigabe: Urteil fuer den Kopf (netz_freigabe.Freigabe.kopfzeile). Mit Pruefstatus kommen
    die Spalten "Prüfung" und "Befund" dazu, Befunde ohne Stufe als Zeile "Gerät gesamt".
    """
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(["Einstellung je Gerät", netzname])
    if freigabe:
        w.writerow(["Freigabe", freigabe])
    if stand:
        w.writerow(["Stand", stand])
    w.writerow(["Vorschlag", quelle or "keiner, nur Einstellwerte im Netz"])
    w.writerow(["Zusammenfassung", zusammenfassung(bloecke)])
    w.writerow(["Hinweis", "Werte aus dem Schutz-Engineering-Tool. Tool-Vorgaben, vor der "
                           "Parametrierung am Gerät gegen Handbuch und Netzdaten prüfen."])
    w.writerow([])
    mit = any(b.pruefung for b in bloecke)
    kopf = ["Element", "Bezeichnung", "Gerät", "Hauptschutz", "Art", *_SPALTEN, "Status", "Hinweis"]
    w.writerow(kopf + (["Prüfung", "Befund"] if mit else []))
    for b in bloecke:
        if mit and (b.befund or not b.zeilen):
            w.writerow([b.element, b.bezeichnung, b.geraet, b.hauptschutz, "", "Gerät gesamt", "",
                        "", "", "", "", "", "", ""] + [b.pruefung, b.befund])
        for z in b.zeilen:
            zeile = [b.element, b.bezeichnung, b.geraet, b.hauptschutz, z.art, z.stufe, z.rolle,
                     z.ansprechwert, z.zeit, z.tab_netz, z.grund, z.adresse,
                     "Vorschlag, noch nicht übernommen" if z.status else "", z.hinweis]
            w.writerow(zeile + ([z.pruefung, z.befund] if mit else []))
    return "﻿" + puffer.getvalue()
