"""
netz_stromstaffel.py - Stromstaffelung der I>>-Stufen und Gesamtvorschlag (Strom, dann Zeit)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar).

Einstieg:
  stromvorschlag(netz)       -> StromErgebnis    (I>>-Ansprechwerte je Stufe mit Begruendung)
  pruefe_strom(netz)         -> StromPruefErgebnis (Gegenpruefung: Stromstaffel, Empfindlichkeit)
  anlaufvorschlag(netz)      -> AnlaufErgebnis   (I>-Stufen ueber den Motoranlauf, 51 des Motors)
  gesamtvorschlag(netz)      -> GesamtVorschlag  (Anlauf, dann I>>-Strom, dann Zeit, dann Pruefung)

Herleitung, Annahmen und Grenzen: docs/tool_vorgabe_stromstaffelung.md.

Regel (Tool-Vorgabe), je I>>-Stufe eines Schutzortes O mit naechster Station u darunter:

  I>>_O  >=  k_S * I_Bezug(u)          k_S = 1,2 (konstanten_netz.k_S_Strom)

  I_Bezug(u) = Ik max an dem Knoten HINTER u, gelesen am Messort von O
               (ueber alle Transformatoren dazwischen, mit Stufensteller:
               netz_umrechnung.py). Hinter einer Leitung ist das ihr
               Gegenknoten, hinter der OS-Seite eines Trafos die US-Sammelschiene.
  Ohne Ik max dahinter (Motor, fehlende Eingabe):
               I>> der naechsten Station, beim Motor mindestens der Anlaufstrom.

Vorgehen: von der Last zur Quelle, wie die Zeitstaffelung. Der Vorschlag hebt
einen Wert nur AN, er senkt nie unter den Wert aus dem Betriebsmittel-Tab
(Einschaltstrom, Anlauf und Wandlerfehler sind dort beruecksichtigt).
Ist k_S * I_Bezug groesser als Ik max am eigenen Messort, kann die Stufe nie
ansprechen. Dann bleibt der Wert unveraendert, die Stufe wird wie eine
Zeitstufe gestaffelt und es gibt einen Hinweis (typisch bei kurzen Kabeln).

Nach dem Stromvorschlag laeuft die Zeitstaffelung (netz_selektivitaet) mit den
neuen Ansprechwerten, danach die Gegenpruefung beider.

Motoranlauf (seit 08.12.2026, docs/tool_vorgabe_stromstaffelung.md, Abschnitt 8): VOR dem
Stromvorschlag hebt der Anlaufvorschlag jede I>-Stufe im Pfad eines Motors ueber
  k_Anlauf * (Anlaufstrom + Nennstroeme der uebrigen Motoren unter der Station)
(NPAG C1 Abschn. 13). Die 50-1 des Motors selbst ebenso, die AMZ-Stufe 51 des Motors bekommt einen
Zeitfaktor T, mit dem ihre Kennlinie beim Anlauf erst nach Anlaufzeit + 1 s ausloest (NPAG C9).
Ist am Motor "Anlauf im Geraet abgefangen" gesetzt (dynamische Parameterumschaltung), bleiben
50-1 und 51 des Motors unveraendert. Der Netzbetreiber wird nie veraendert, nur gemeldet.

Robustheit: Das Modul wirft nie. Fehlende Daten fuehren zu Meldungen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import konstanten_motor
import konstanten_netz as KN
import netz_adapter
import netz_selektivitaet as S
import netz_umrechnung as UM
from netz_adapter import UMZ
from netz_topologie import FEHLER, HINWEIS, WARNUNG, Meldung
from utils import de

# Status eines Stromvorschlags
ANGEHOBEN = "angehoben"
BLEIBT = "bleibt"
NICHT_WIRKSAM = "nicht wirksam"
NICHT_EINSTELLBAR = "nicht einstellbar"
ENDPUNKT = "Endpunkt"
OHNE_BEZUG = "ohne Bezug"

# Art des Bezugsstroms
ART_IK = "Ik max"
ART_I2 = "I>> unten"
ART_MOTOR = "Motor"


# ── Datenklassen ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Stromvorschlag:
    element: str
    stufe: str
    parameter: str | None          # Schluessel des Faktors im Element-Parametersatz
    I_alt_A: float                 # primaer am Messort
    I_neu_A: float
    faktor_alt: float | None       # x IN
    faktor_neu: float | None
    status: str
    grund: str
    kurz: str = ""                 # Begruendung in einem Halbsatz, fuer die Aenderungsliste

    @property
    def geaendert(self) -> bool:
        return self.status == ANGEHOBEN and abs(self.I_neu_A - self.I_alt_A) > 1e-9


@dataclass(frozen=True)
class Zeitfaktorvorschlag:
    """Neuer Zeitfaktor T einer AMZ-Stufe (Anlaufvorschlag, Motor-51)."""
    element: str
    stufe: str
    parameter: str | None          # Schluessel im Element-Parametersatz (T_51)
    T_alt: float
    T_neu: float
    status: str
    grund: str
    kurz: str = ""

    @property
    def geaendert(self) -> bool:
        return self.status == ANGEHOBEN and abs(self.T_neu - self.T_alt) > 1e-9


@dataclass(frozen=True)
class Anlauffall:
    """Ein Motor, der anlaeuft, und was er auf jeder Station im Pfad bedeutet (Bezugsspannung)."""
    motor: str
    I_anl_bez: float               # Anlaufstrom des Motors
    t_anl: float                   # Anlaufzeit [s]
    abgefangen: bool               # Anlauf im Motorgeraet abgefangen (50-1 und 51 des Motors)
    pfad: tuple                    # Element-IDs vom Motor zur Quelle
    zusatz_bez: dict = field(default_factory=dict)   # Element -> Nennstroeme der uebrigen Motoren

    def strom(self, eid: str) -> float:
        """Strom durch die Station eid waehrend des Anlaufs (ohne Marge)."""
        return self.I_anl_bez + self.zusatz_bez.get(eid, 0.0)

    def grenze(self, eid: str) -> float:
        """Untergrenze fuer den Ansprechwert der Station eid: k_Anlauf * strom."""
        return KN.k_Anlauf_Strom * self.strom(eid)


@dataclass
class AnlaufErgebnis:
    adapter: object = None                              # AdapterErgebnis mit den neuen Werten
    strom: list = field(default_factory=list)           # Stromvorschlag je I>-Stufe (nur geaenderte)
    zeitfaktoren: list = field(default_factory=list)    # Zeitfaktorvorschlag (Motor-51)
    meldungen: list = field(default_factory=list)


@dataclass(frozen=True)
class Stromstufenpruefung:
    """Gegenpruefung je Paar (unten, oben)."""
    art: str                       # "Stromstaffel" oder "Empfindlichkeit"
    unten: str
    oben: str
    stufe_oben: str
    status: str                    # OK / Hinweis / Prüfen!
    I_soll_bez_A: float | None     # Stromstaffel: k_S * Bezug. Empfindlichkeit: gamma * Ansprechwert
    I_ist_bez_A: float | None      # Stromstaffel: Ansprechwert. Empfindlichkeit: Ik min
    text: str = ""


@dataclass
class StromPruefErgebnis:
    pruefungen: list = field(default_factory=list)
    meldungen: list = field(default_factory=list)

    @property
    def status(self) -> str | None:
        if not self.pruefungen:
            return None
        return max((p.status for p in self.pruefungen), key=S._RANG.get)


@dataclass
class StromErgebnis:
    U_bezug_kV: float | None = None
    vorschlaege: list = field(default_factory=list)
    meldungen: list = field(default_factory=list)
    adapter: object = None                       # AdapterErgebnis mit den neuen Ansprechwerten
    pruefung: StromPruefErgebnis | None = None   # Gegenpruefung mit den neuen Werten
    zeitfaktoren: list = field(default_factory=list)   # Anlaufvorschlag: T der Motor-51

    @property
    def ok(self) -> bool:
        return not any(m.stufe == FEHLER for m in self.meldungen)

    @property
    def geaendert(self) -> list:
        return [v for v in self.vorschlaege if v.geaendert]

    @property
    def zeitfaktoren_geaendert(self) -> list:
        return [v for v in self.zeitfaktoren if v.geaendert]

    def parameter_je_element(self) -> dict:
        """Element-ID -> {Schluessel: Wert} fuer jede geaenderte Stufe (Faktor x IN bzw. T)."""
        out = {}
        for v in self.geaendert:
            if v.parameter and v.faktor_neu is not None:
                out.setdefault(v.element, {})[v.parameter] = v.faktor_neu
        for v in self.zeitfaktoren_geaendert:
            if v.parameter:
                out.setdefault(v.element, {})[v.parameter] = v.T_neu
        return out


@dataclass
class GesamtVorschlag:
    strom: StromErgebnis
    zeit: S.VorschlagErgebnis | None = None
    meldungen: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(m.stufe == FEHLER for m in self.meldungen)

    @property
    def geaendert(self) -> list:
        """Alle geaenderten Strom-, Zeitfaktor- und Zeitwerte."""
        out = list(self.strom.geaendert) + list(self.strom.zeitfaktoren_geaendert)
        if self.zeit is not None:
            out += self.zeit.geaendert
        return out

    def parameter_je_element(self) -> dict:
        out = {}
        for teil in (self.strom, self.zeit):
            if teil is None:
                continue
            for eid, p in teil.parameter_je_element().items():
                out.setdefault(eid, {}).update(p)
        return out


# ── Bezugsstrom hinter der naechsten Station ─────────────────────────────────
def _fernknoten(netz, zusp: dict, u: S.Schutzort):
    """
    Knoten HINTER dem Schutzort u (in Richtung Last). None bei Motor/Einspeisung.
    Speiseseitiger Ort: der andere Knoten des Elements. Lastseitiger Ort eines
    Trafos: die Sammelschiene selbst (Abgaenge dahinter gehoeren zu anderen Elementen).
    """
    e = netz.elemente[u.element]
    if e.typ not in ("trafo", "leitung"):
        return None
    if u.messort == zusp.get(u.element):
        return e.nach if e.von == u.messort else e.von
    return u.messort


def _i_hh_unten(u: S.Schutzort, U: float):
    """Kleinster I>>-Ansprechwert des Ortes u auf Bezugsspannung, None ohne I>>-Stufe."""
    werte = [S.anregestrom_bez(s, U) for s in u.stufen if ">>" in s.stufe and s.kennlinie == UMZ]
    return min(werte) if werte else None


def _bezug_unten(netz, topo, ad, zusp, o: S.Schutzort, u: S.Schutzort, U: float) -> tuple:
    """
    Bezugsstrom der naechsten Station u fuer den Schutzort o.
    Rueckgabe (I_bez_A, Text, Art, Hinweise). I_bez_A None, wenn nichts ermittelbar.
    """
    hinweise = []
    e = netz.elemente[u.element]
    fern = _fernknoten(netz, zusp, u)
    grund_fallback = ""
    if fern is not None:
        k = netz.knoten.get(fern)
        if k is not None and k.Ik_max_kA is not None:
            um = UM.umrechnen(netz, topo, k.Ik_max_kA * 1000.0, fern, o.messort, UM.MAX)
            if um.ok:
                I_bez = S.auf_bezug(um.I_A, o.UN_kV, U)
                trafo_text = "" if not um.schritte else f", über {um.text}"
                return (I_bez, f"{u.name}: Ik max {fern} {de(k.Ik_max_kA, 1)} kA{trafo_text} "
                               f"= {de(I_bez, 0)} A bez.", ART_IK, um.hinweise)
            hinweise += um.hinweise
            grund_fallback = f"Umrechnung von {fern} nach {o.messort} nicht möglich"
        else:
            grund_fallback = f"Ik max an {fern} fehlt"
    elif e.typ == "motor":
        grund_fallback = "kein Ik max hinter einem Motor"

    # Rueckfall: I>> der naechsten Station, beim Motor mindestens der Anlaufstrom
    I_hh = _i_hh_unten(u, U)
    if e.typ == "motor":
        I_anl = netz_adapter.anlaufstrom_A(ad.p_voll.get(u.element, {}))
        if I_anl is not None:
            I_anl_bez = S.auf_bezug(I_anl, u.UN_kV, U)
            I_bez = max(I_anl_bez, I_hh or 0.0)
            return (I_bez, f"{u.name}: {grund_fallback}, Bezug = max(I>> "
                           f"{de(I_hh or 0.0, 0)} A, Anlaufstrom {de(I_anl_bez, 0)} A) "
                           f"= {de(I_bez, 0)} A bez.", ART_MOTOR, hinweise)
    if I_hh is not None:
        return (I_hh, f"{u.name}: {grund_fallback}, Bezug = I>> der Station "
                      f"{de(I_hh, 0)} A bez.", ART_I2, hinweise)
    return None, f"{u.name}: {grund_fallback}, keine I>>-Stufe als Ersatz", None, hinweise


def _eigenes_ik_bez(netz, o: S.Schutzort, U: float):
    return S._grenzstrom_bez(netz.knoten, o, U)


# ── Stromvorschlag ───────────────────────────────────────────────────────────
def stromvorschlag(netz, adapter=None, U_bezug_kV: float | None = None,
                   k_S: float = KN.k_S_Strom) -> StromErgebnis:
    """I>>-Ansprechwerte vorschlagen (siehe Modulkopf). Wirft nie."""
    erg = StromErgebnis()
    try:
        return _strom(netz, adapter, U_bezug_kV, k_S, erg)
    except Exception as exc:
        erg.meldungen.append(Meldung(
            FEHLER, f"Stromvorschlag abgebrochen ({type(exc).__name__}: {exc})."))
        return erg


def _strom(netz, adapter, U_bezug_kV, k_S, erg) -> StromErgebnis:
    if not (S._ist_zahl(k_S) and k_S >= 1.0):
        erg.meldungen.append(Meldung(FEHLER, "Sicherheitsfaktor ungültig: es muss k_S >= 1 gelten."))
        return erg
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
    if ad.topologie is None or not ad.topologie.ok or not ad.ok:
        erg.meldungen.append(Meldung(
            FEHLER, "Topologie oder Schutzstufen enthalten Fehler. Kein Stromvorschlag."))
        return erg
    st = S._struktur(netz, ad, U_bezug_kV, erg.meldungen)
    if st is None:
        return erg
    U, paare = st["U"], st["paare"]
    erg.U_bezug_kV = U
    topo = ad.topologie
    zusp = S._zuspeiseknoten(topo, netz.elemente)

    unter = {}
    for u, o in paare:
        unter.setdefault(o.schluessel, []).append(u)
    neu = {o.schluessel: o for o in st["orte"]}
    fertig = {k for k in neu if k not in unter}
    for k in sorted(fertig):                      # Endpunkte: Werte aus dem Tab, Motor pruefen
        _endpunkt(netz, ad, neu[k], U, erg)
    offen = sorted(k for k in neu if k not in fertig)
    while offen:
        naechste = [k for k in offen if all(u.schluessel in fertig for u in unter[k])]
        if not naechste:
            erg.meldungen.append(Meldung(FEHLER, "Zirkuläre Staffelkette, kein Stromvorschlag."))
            return erg
        for k in naechste:
            ort = neu[k]
            if netz.elemente[ort.element].typ == "einspeisung":
                fertig.add(k)
                offen.remove(k)
                continue
            stufen = []
            for s in ort.stufen:
                if ">>" in s.stufe and s.kennlinie == UMZ:
                    s_neu, v = _stufe(netz, topo, ad, zusp, ort, s,
                                      [neu[u.schluessel] for u in unter[k]], U, k_S, erg)
                    erg.vorschlaege.append(v)
                    stufen.append(s_neu)
                else:
                    stufen.append(s)
            neu[k] = replace(ort, stufen=tuple(stufen))
            fertig.add(k)
            offen.remove(k)

    ersetzt = {(s.element, s.stufe): s for o in neu.values() for s in o.stufen}
    erg.adapter = replace(ad, stufen=[ersetzt.get((s.element, s.stufe), s) for s in ad.stufen])
    erg.pruefung = pruefe_strom(netz, erg.adapter, U, k_S)
    return erg


def _faktor(I_A, IN):
    return None if not IN else I_A / IN


def _endpunkt(netz, ad, ort: S.Schutzort, U: float, erg: StromErgebnis) -> None:
    """Endpunkte (Motor, unterste Trafoseite) behalten ihre I>>-Werte aus dem Tab."""
    e = netz.elemente[ort.element]
    p = ad.p_voll.get(ort.element, {})
    for s in ort.stufen:
        if ">>" not in s.stufe or s.kennlinie != UMZ:
            continue
        IN = netz_adapter.nennstrom_A(e.typ, s.stufe, p)
        key = netz_adapter.STROM_PARAMETER.get(e.typ, {}).get(s.stufe)
        f = _faktor(s.I_prim_A, IN)
        erg.vorschlaege.append(Stromvorschlag(
            ort.element, s.stufe, key, s.I_prim_A, s.I_prim_A, f, f, ENDPUNKT,
            "Endpunkt, Wert aus dem Tab bleibt"))
        if e.typ == "motor":
            I_anl = netz_adapter.anlaufstrom_A(p)
            grenze = None if I_anl is None else konstanten_motor.f_50_2_Anlauf_Sicherheit * I_anl
            if grenze is not None and s.I_prim_A < grenze * (1 - KN.EPS_STROM):   # Toleranz wie ueberall
                # gerundet gleich aussehende Werte mit Nachkommastelle (sonst "268 A unter 268 A")
                st = next((k for k in range(3) if de(s.I_prim_A, k) != de(grenze, k)), 2)
                erg.meldungen.append(Meldung(
                    WARNUNG,
                    f"{ort.element} {s.stufe}: {de(s.I_prim_A, st)} A liegt unter dem Motor-Tab-Fenster "
                    f"{de(konstanten_motor.f_50_2_Anlauf_Sicherheit, 1)} × Anlaufstrom "
                    f"({de(grenze, st)} A, Anlauf {de(I_anl, 0)} A). Im Motor-Tab prüfen. "
                    f"Der Vorschlag für die Stationen darüber nutzt mindestens den Anlaufstrom.",
                    (ort.element,)))


def _stufe(netz, topo, ad, zusp, ort, s, darunter, U, k_S, erg) -> tuple:
    """Vorschlag fuer eine I>>-Stufe. Rueckgabe (neue Stufe, Stromvorschlag)."""
    e = netz.elemente[ort.element]
    p = ad.p_voll.get(ort.element, {})
    key = netz_adapter.STROM_PARAMETER.get(e.typ, {}).get(s.stufe)
    IN = netz_adapter.nennstrom_A(e.typ, s.stufe, p)
    f_alt = _faktor(s.I_prim_A, IN)

    def unveraendert(status, grund):
        return s, Stromvorschlag(ort.element, s.stufe, key, s.I_prim_A, s.I_prim_A,
                                 f_alt, f_alt, status, grund)

    kandidaten = []          # (k_S * I_bez, Text, Art, Name der Station)
    for u in darunter:
        I_bez, text, art, hinweise = _bezug_unten(netz, topo, ad, zusp, ort, u, U)
        for h in hinweise:
            erg.meldungen.append(Meldung(HINWEIS, h, (ort.element,)))
        if I_bez is None:
            erg.meldungen.append(Meldung(
                HINWEIS, f"{ort.element} {s.stufe}: {text}. Diese Station fließt nicht in "
                         f"den Stromvorschlag ein.", (ort.element,)))
            continue
        kandidaten.append((k_S * I_bez, text, art, u.name))
    if not kandidaten:
        return unveraendert(OHNE_BEZUG, "Kein Bezugsstrom ermittelbar, Wert aus dem Tab bleibt")
    kandidaten.sort(key=lambda k: k[0], reverse=True)
    ik_eigen = _eigenes_ik_bez(netz, ort, U)
    f_max = KN.Faktor_max.get((e.typ, s.stufe))

    def machbar(soll_bez):
        """(Hindernis oder None, Sollwert in A am Messort, Faktor oder None)."""
        soll_A = soll_bez * U / ort.UN_kV            # zurueck auf die Spannung des Messorts
        if ik_eigen is not None and soll_bez > ik_eigen * (1 + KN.EPS_STROM):
            return NICHT_WIRKSAM, soll_A, None
        if IN is None or key is None:
            return OHNE_BEZUG, soll_A, None
        f = S._aufrunden(soll_A / IN, KN.Raster_Faktor)
        if f_max is not None and f > f_max + 1e-9:
            return NICHT_EINSTELLBAR, soll_A, f
        return None, soll_A, f

    def kopf_kurz(k):
        soll_bez, text, art, name = k
        kopf = f"{de(k_S, 2)} × Bezug ({text}) = {de(soll_bez, 0)} A bez."   # endet mit Punkt der Abkuerzung
        kurz = {ART_IK: f"{de(k_S, 1)} × Ik max hinter {name}",
                ART_MOTOR: f"{de(k_S, 1)} × Anlaufstrom bzw. I>> von {name}",
                ART_I2: f"{de(k_S, 1)} × I>> von {name}"}.get(art, "")
        return kopf, kurz

    def anheben(k, f, vorsatz=""):
        kopf, kurz = kopf_kurz(k)
        I_neu = f * IN
        return replace(s, I_prim_A=I_neu), Stromvorschlag(
            ort.element, s.stufe, key, s.I_prim_A, I_neu, f_alt, f, ANGEHOBEN,
            f"{vorsatz}{kopf} Faktor {de(f, 2)} × IN = {de(I_neu, 0)} A "
            f"(bisher {de(s.I_prim_A, 0)} A)", kurz)

    haupt = kandidaten[0]
    kopf, _kurz = kopf_kurz(haupt)
    hindernis, soll_A, f_neu = machbar(haupt[0])
    if hindernis != NICHT_WIRKSAM and s.I_prim_A >= soll_A * (1 - KN.EPS_STROM):
        # Der Wert im Netz erfuellt die Regel schon, egal wie er zustande kam
        return unveraendert(BLEIBT, f"{kopf} Tab-Wert {de(s.I_prim_A, 0)} A reicht aus und "
                                    f"bleibt (es wird nie abgesenkt)")
    if hindernis is None:
        return anheben(haupt, f_neu)

    # Der groesste noetige Wert ist nicht machbar: melden, Stufe wird zeitgestaffelt
    if hindernis == NICHT_WIRKSAM:
        erg.meldungen.append(Meldung(
            HINWEIS,
            f"{ort.element} {s.stufe}: Stromstaffelung nicht wirksam. Der nötige Wert "
            f"{de(haupt[0], 0)} A bez. liegt über Ik max am Messort {ort.messort} "
            f"({de(ik_eigen, 0)} A bez.), das Ik-Gefälle zur nächsten Station ist zu klein. "
            f"Die Stufe wird wie eine Zeitstufe gestaffelt.", (ort.element,)))
        grund = (f"{kopf} Über Ik max am Messort ({de(ik_eigen, 0)} A bez.), Zeitstaffelung")
    elif hindernis == NICHT_EINSTELLBAR:
        erg.meldungen.append(Meldung(
            HINWEIS,
            f"{ort.element} {s.stufe}: Der nötige Wert {de(f_neu, 2)} × IN liegt über dem "
            f"Einstellbereich bis {de(f_max, 1)} × IN. Die Stufe wird wie eine Zeitstufe "
            f"gestaffelt.", (ort.element,)))
        grund = (f"{kopf} Nötig wären {de(f_neu, 2)} × IN, einstellbar sind höchstens "
                 f"{de(f_max, 1)} × IN, Zeitstaffelung")
    else:
        erg.meldungen.append(Meldung(
            WARNUNG, f"{ort.element} {s.stufe}: Faktor nicht ermittelbar, Vorschlag nicht "
                     f"setzbar.", (ort.element,)))
        return unveraendert(OHNE_BEZUG, f"{kopf} Nicht setzbar (Nennstrom unbekannt)")
    # Die Anlaufgrenze eines Motors darunter gilt trotzdem: sie laesst sich nicht ueber die
    # Zeit loesen (ein Anlauf dauert laenger als jede Staffelzeit).
    for k in kandidaten[1:]:
        if k[2] != ART_MOTOR:
            continue
        h2, soll2_A, f2 = machbar(k[0])
        if h2 is None and s.I_prim_A < soll2_A * (1 - KN.EPS_STROM):
            return anheben(k, f2, vorsatz=f"{grund}. Angehoben wird bis zur Anlaufgrenze: ")
        break
    return unveraendert(hindernis, f"{grund}, Wert aus dem Tab bleibt")


# ── Gegenpruefung ────────────────────────────────────────────────────────────
def pruefe_strom(netz, adapter=None, U_bezug_kV: float | None = None,
                 k_S: float = KN.k_S_Strom, gamma: float = KN.gamma_Reserve) -> StromPruefErgebnis:
    """
    Gegenpruefung der Ansprechwerte (ohne Zeiten):
      Stromstaffel:    I>> oben >= k_S * Bezug der naechsten Station. Gelb, wenn
                       nicht erfuellt (dann nur ueber die Zeit selektiv). Rot, wenn
                       ein Motorabgang unter seinem Anlaufstrom liegt.
      Empfindlichkeit: Ik min hinter der naechsten Station (zweipolig, ueber die
                       Trafos mit Stufensteller und Schaltgruppe) >= gamma * kleinster
                       Ansprechwert des oberen Schutzes. Gelb ab 1, rot darunter.
                       Beim Motor gilt Ik min an seinem Anschlussknoten.
      Anlauf:          Jede I>- und AMZ-Stufe im Pfad zu einem Motor soll ueber
                       k_Anlauf * (Anlaufstrom + Nennstroeme der uebrigen Motoren) liegen
                       oder erst nach Anlaufzeit + dt_Anlauf_Reserve ausloesen (08.12.2026).
    Wirft nie.
    """
    erg = StromPruefErgebnis()
    try:
        return _pruefe_strom(netz, adapter, U_bezug_kV, k_S, gamma, erg)
    except Exception as exc:
        erg.meldungen.append(Meldung(
            FEHLER, f"Strompruefung abgebrochen ({type(exc).__name__}: {exc})."))
        return erg


def _pruefe_strom(netz, adapter, U_bezug_kV, k_S, gamma, erg) -> StromPruefErgebnis:
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
    if ad.topologie is None or not ad.topologie.ok or not ad.ok:
        erg.meldungen.append(Meldung(
            FEHLER, "Topologie oder Schutzstufen enthalten Fehler. Keine Strompruefung."))
        return erg
    st = S._struktur(netz, ad, U_bezug_kV, [])
    if st is None:
        return erg
    U, topo = st["U"], ad.topologie
    zusp = S._zuspeiseknoten(topo, netz.elemente)
    ohne_ikmin = []
    for u, o in st["paare"]:
        # 1. Stromstaffel der I>>-Stufen von o
        hh = [s for s in o.stufen if ">>" in s.stufe and s.kennlinie == UMZ]
        if hh:
            I_bez, text, art, _h = _bezug_unten(netz, topo, ad, zusp, o, u, U)
            if I_bez is not None:
                soll = k_S * I_bez
                ik_eigen = _eigenes_ik_bez(netz, o, U)
                I_anl_bez = None
                if art == ART_MOTOR:
                    I_anl = netz_adapter.anlaufstrom_A(ad.p_voll.get(u.element, {}))
                    I_anl_bez = None if I_anl is None else S.auf_bezug(I_anl, u.UN_kV, U)
                for s in hh:
                    ist = S.anregestrom_bez(s, U)
                    erg.pruefungen.append(_urteil_staffel(u, o, s, ist, soll, I_bez, text, art,
                                                          ik_eigen, I_anl_bez))
        # 2. Empfindlichkeit des empfindlichsten Ansprechwerts von o
        fern = _fernknoten(netz, zusp, u)
        if fern is None and netz.elemente[u.element].typ == "motor":
            fern = u.messort             # Fehler am Motoranschluss: die Station darueber muss ihn sehen
        if fern is None:
            continue
        k = netz.knoten.get(fern)
        if k is None or k.Ik_min_kA is None:
            if fern not in ohne_ikmin:
                ohne_ikmin.append(fern)
            continue
        um = UM.umrechnen(netz, topo, k.Ik_min_kA * 1000.0, fern, o.messort, UM.MIN)
        if not um.ok:
            continue
        I_min = S.auf_bezug(um.I_A, o.UN_kV, U)
        I_an = min(S.anregestrom_bez(s, U) for s in o.stufen)
        erg.pruefungen.append(_urteil_empf(u, o, I_min, I_an, gamma, um, fern, k.Ik_min_kA))
    if ohne_ikmin:
        erg.meldungen.append(Meldung(
            HINWEIS, f"Ik min fehlt an {', '.join(ohne_ikmin)}: Empfindlichkeit der Reserve "
                     f"dahinter nicht prüfbar."))
    _pruefe_anlauf(netz, ad, U, erg)
    return erg


def _stationsname(eid: str, stufe: str, typ: str) -> str:
    """Name des Schutzorts wie in der Zeitstaffelung: beim Trafo mit Seite."""
    if typ == "trafo" and stufe.endswith((" OS", " US")):
        return f"{eid} ({stufe[-2:]})"
    return eid


# ── Motoranlauf: Faelle, Pruefung, Vorschlag ─────────────────────────────────
MOTOR_STUFEN_ABGEFANGEN = ("I> (50-1)", "Ip")     # deckt der Schalter am Motor ab


def ist_anlaufgesperrt(p: dict) -> bool:
    """Schalter am Motor: Anlauf im Geraet abgefangen (Schluessel seit 17.11.2026 unveraendert)."""
    return str(p.get("anlauf_gesperrt", "nein")).lower() == "ja"


def _anlauf_stufe(s) -> bool:
    """I>- und AMZ-Stufen (keine I>>-Stufe), aktiv und mit Ansprechwert."""
    return s.aktiv and S._ist_zahl(s.I_prim_A) and s.I_prim_A > 0 and ">>" not in s.stufe


def anlauffaelle(netz, ad, U: float) -> list:
    """
    Je eingeschaltetem Motor mit Anlaufstrom ein Anlauffall. Auf jeder Station im Pfad zaehlen
    die Nennstroeme der uebrigen eingeschalteten Motoren dazu, die ebenfalls ueber diese Station
    versorgt werden (sie laufen waehrend des Anlaufs weiter). Alles auf Bezugsspannung U.
    """
    topo = ad.topologie
    motoren = {}
    for mid, m in sorted(netz.elemente.items()):
        if m.typ != "motor" or m.zustand != "ein":
            continue
        pfad = tuple(topo.pfad_zur_quelle(mid))
        p = ad.p_voll.get(mid, {})
        if not pfad or m.von not in netz.knoten:
            continue
        UN = netz.knoten[m.von].UN_kV
        IN = netz_adapter.nennstrom_A("motor", "Ip", p)
        IA = netz_adapter.anlaufstrom_A(p)
        t = p.get("t_Anlauf", konstanten_motor.t_Anlauf_def)
        motoren[mid] = dict(
            pfad=pfad, p=p,
            IN=None if not S._ist_zahl(IN) or IN <= 0 else S.auf_bezug(IN, UN, U),
            IA=None if IA is None else S.auf_bezug(IA, UN, U),
            t=float(t) if S._ist_zahl(t) else float(konstanten_motor.t_Anlauf_def))
    faelle = []
    for mid, d in motoren.items():
        if d["IA"] is None or d["IA"] <= 0:
            continue
        zusatz = {}
        for eid in d["pfad"][1:]:                    # die Stationen ueber dem Motor
            summe = sum(o["IN"] or 0.0 for oid, o in motoren.items()
                        if oid != mid and eid in o["pfad"])
            if summe > 0:
                zusatz[eid] = summe
        faelle.append(Anlauffall(mid, d["IA"], d["t"], ist_anlaufgesperrt(d["p"]), d["pfad"],
                                 zusatz))
    return faelle


def _zusatz_text(fall: Anlauffall, eid: str) -> str:
    z = fall.zusatz_bez.get(eid, 0.0)
    return f" + {de(z, 0)} A Nennstrom übrige Motoren" if z > 0 else ""


def _pruefe_anlauf(netz, ad, U: float, erg: StromPruefErgebnis) -> None:
    """
    Anlaufpruefung (docs/tool_vorgabe_stromstaffelung.md, Abschnitt 8, Stand 08.12.2026):
    Jede I>- und AMZ-Stufe auf dem Weg vom Motor zur Quelle darf beim Anlauf nicht ausloesen.
    Grenze je Station: k_Anlauf * (Anlaufstrom + Nennstroeme der uebrigen Motoren darunter).
    OK     Ansprechwert >= Grenze, oder die Stufe loest beim Strom der Grenze erst nach
           Anlaufzeit + dt_Anlauf_Reserve aus, oder (nur 50-1 und 51 des Motors selbst) der
           Anlauf ist im Motorgeraet abgefangen (Schalter am Motor).
    Gelb   Ansprechwert ueber dem Anlaufstrom, aber unter der Marge.
    Rot    Die Stufe regt beim Anlauf an und loest innerhalb von Anlaufzeit + Reserve aus.
    I>>-Stufen prueft die Stromstaffelung (Motor-Tab-Fenster, Abschnitt 3).
    """
    stufen = {}
    for st in ad.stufen:
        if _anlauf_stufe(st):
            stufen.setdefault(st.element, []).append(st)
    reserve = KN.dt_Anlauf_Reserve
    for fall in anlauffaelle(netz, ad, U):
        mid = fall.motor
        for eid in fall.pfad:
            for s in stufen.get(eid, []):
                ist = S.anregestrom_bez(s, U)
                grenze, I_last = fall.grenze(eid), fall.strom(eid)
                station = _stationsname(eid, s.stufe, netz.elemente[eid].typ)
                kopf = (f"{station} {s.stufe} {de(ist, 0)} A bez., Anlaufstrom {mid} "
                        f"{de(fall.I_anl_bez, 0)} A bez.{_zusatz_text(fall, eid)}, Untergrenze "
                        f"{de(grenze, 0)} A bez. ({de(KN.k_Anlauf_Strom, 1)} × Anlauf).")
                t = None
                if fall.abgefangen and eid == mid and s.stufe in MOTOR_STUFEN_ABGEFANGEN:
                    status, text = S.OK, kopf + (" Anlauf im Gerät abgefangen (Angabe am Motor, "
                                                 "dynamische Parameterumschaltung), nicht geprüft.")
                elif ist >= grenze * (1 - KN.EPS_STROM):
                    status, text = S.OK, kopf + " Löst beim Anlauf nicht aus."
                else:
                    t = S.zeit_der_stufe(s, grenze, U)
                    if t is not None and t >= fall.t_anl + reserve - KN.EPS_ZEIT:
                        status, text = S.OK, kopf + (f" Regt an, löst aber erst nach {de(t, 1)} s aus "
                                                     f"(Anlaufzeit {de(fall.t_anl, 1)} s + "
                                                     f"{de(reserve, 1)} s Reserve).")
                    elif ist > I_last * (1 + KN.EPS_STROM):
                        status, text = S.GELB, kopf + (f" Über dem Anlaufstrom, aber unter der Marge "
                                                       f"(Faktor {de(ist / I_last, 2)}).")
                    else:
                        zeit = "" if t is None else f" nach {de(t, 2)} s"
                        abhilfe = ("Ansprechwert anheben oder Anlauf im Gerät abfangen."
                                   if eid == mid else "Ansprechwert anheben.")
                        status, text = S.ROT, kopf + (f" Regt beim Anlauf an und löst{zeit} aus "
                                                      f"(Anlaufzeit {de(fall.t_anl, 1)} s + "
                                                      f"{de(reserve, 1)} s Reserve). {abhilfe}")
                erg.pruefungen.append(Stromstufenpruefung(
                    "Anlauf", mid, station, s.stufe, status, grenze, ist, text))


def anlaufvorschlag(netz, adapter=None, U_bezug_kV: float | None = None) -> AnlaufErgebnis:
    """
    Untergrenzen aus dem Motoranlauf in die Stufen schreiben (Kopie des Adapters, Netz bleibt).
    Reihenfolge von der Last zur Quelle:
      1. Motor selbst (nur ohne "Anlauf im Geraet abgefangen"):
         50-1 auf k_Anlauf * Anlaufstrom, aber unter 50-2. 51 (AMZ): T so, dass die Kennlinie
         beim Strom der Grenze erst nach Anlaufzeit + Reserve ausloest.
      2. Jede I>-Stufe einer Station im Pfad (Leitung Iph>, Trafo I> OS/US) auf die Grenze der
         Station, mindestens auf jeden darunter angehobenen Wert (sonst laege oben ein Fenster,
         in dem nur die langsame 51 des Motors anregt). Trafo: ein Faktor fuer beide Seiten.
      3. Netzbetreiber: nie veraendert, nur gemeldet.
    Angehoben wird nur, nie abgesenkt. Passt ein Wert nicht in den Einstellbereich, bleibt er
    und die Anlaufpruefung meldet rot. Wirft nie.
    """
    erg = AnlaufErgebnis(adapter=adapter)
    try:
        return _anlaufvorschlag(netz, adapter, U_bezug_kV, erg)
    except Exception as exc:
        erg.meldungen.append(Meldung(
            FEHLER, f"Anlaufvorschlag abgebrochen ({type(exc).__name__}: {exc})."))
        return erg


def _anlaufvorschlag(netz, adapter, U_bezug_kV, erg: AnlaufErgebnis) -> AnlaufErgebnis:
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
    erg.adapter = ad
    if ad.topologie is None or not ad.topologie.ok or not ad.ok:
        return erg
    st = S._struktur(netz, ad, U_bezug_kV, [])
    if st is None:
        return erg
    U = st["U"]
    faelle = anlauffaelle(netz, ad, U)
    if not faelle:
        return erg
    neu = {(s.element, s.stufe): s for s in ad.stufen}
    angehoben = {}                  # (Element, Stufe) -> neuer Anregestrom bez. (nur durch den Anlauf)
    k = de(KN.k_Anlauf_Strom, 1)

    # 1. Motor selbst
    for fall in faelle:
        mid = fall.motor
        if fall.abgefangen:
            continue
        p = ad.p_voll.get(mid, {})
        IN = netz_adapter.nennstrom_A("motor", "Ip", p)
        UN = netz.knoten[netz.elemente[mid].von].UN_kV
        grenze = fall.grenze(mid)
        s1 = neu.get((mid, "I> (50-1)"))
        if s1 is not None and _anlauf_stufe(s1) and S.anregestrom_bez(s1, U) < grenze * (1 - KN.EPS_STROM):
            soll_A = grenze * U / UN
            f = S._aufrunden(soll_A / IN, KN.Raster_Faktor) if IN else None
            s2 = neu.get((mid, "I>> (50-2)"))
            I_max = _motor_I_max(p, "I> (50-1)")
            if f is None:
                erg.meldungen.append(Meldung(WARNUNG, f"{mid} I> (50-1): Nennstrom unbekannt, "
                                                      f"Anlaufgrenze nicht setzbar.", (mid,)))
            elif s2 is not None and s2.aktiv and f * IN >= s2.I_prim_A * (1 - KN.EPS_STROM):
                erg.meldungen.append(Meldung(
                    WARNUNG,
                    f"{mid} I> (50-1): Für den Anlauf wären {de(f * IN, 0)} A nötig, das liegt "
                    f"nicht unter 50-2 ({de(s2.I_prim_A, 0)} A). 50-1 bleibt. Abhilfe: 50-2 im "
                    f"Motor-Tab prüfen oder den Anlauf im Gerät abfangen (Schalter am Motor).",
                    (mid,)))
            elif I_max is not None and f * IN > I_max * (1 + KN.EPS_STROM):
                erg.meldungen.append(Meldung(
                    WARNUNG, f"{mid} I> (50-1): {de(f * IN, 0)} A liegen über dem Einstellbereich "
                             f"({de(I_max, 0)} A primär). 50-1 bleibt, Anlauf im Gerät abfangen.",
                    (mid,)))
            else:
                _hebe(erg, neu, angehoben, netz, ad, mid, "I> (50-1)", "f_50_1", f, IN, U,
                      f"Anlauf {mid}: {k} × Anlaufstrom {de(fall.I_anl_bez, 0)} A bez. = "
                      f"{de(grenze, 0)} A bez.",
                      f"{k} × Anlaufstrom {mid}")
        sp = neu.get((mid, "Ip"))
        if sp is not None and _anlauf_stufe(sp) and sp.kennlinie != UMZ:
            _zeitfaktor_51(erg, neu, mid, sp, fall, grenze, U)

    # 2. Stationen von unten nach oben
    stationen = {}
    for fall in faelle:
        for i, eid in enumerate(fall.pfad[1:], start=1):
            stationen[eid] = max(stationen.get(eid, 0), i)
    for eid in sorted(stationen, key=lambda e: (stationen[e], e)):
        e = netz.elemente[eid]
        betroffen = [f for f in faelle if eid in f.pfad]
        need, wegen, kurz = 0.0, "", ""
        for f in betroffen:
            if f.grenze(eid) > need:
                need = f.grenze(eid)
                plus = eid in f.zusatz_bez
                wegen = (f"Anlauf {f.motor}: {k} × ({de(f.I_anl_bez, 0)} A Anlauf"
                         + (f" + {de(f.zusatz_bez[eid], 0)} A übrige Motoren" if plus else "")
                         + f") = {de(need, 0)} A bez.")
                kurz = (f"{k} × (Anlaufstrom {f.motor} + Nennstrom übrige Motoren)" if plus
                        else f"{k} × Anlaufstrom {f.motor}")
            # nicht unter einem darunter angehobenen Wert
            for unten in f.pfad[:f.pfad.index(eid)]:
                for (ue, ust), I_u in angehoben.items():
                    if ue == unten and I_u > need * (1 + KN.EPS_STROM):
                        need = I_u
                        wegen = f"nicht unter {ue} {ust} ({de(I_u, 0)} A bez., Anlauf angehoben)"
                        kurz = f"nicht unter {ue} {ust} (Anlauf)"
        stufen = [s for (ee, _st), s in neu.items() if ee == eid and _anlauf_stufe(s)]
        if e.typ == "einspeisung":
            for s in stufen:
                if S.anregestrom_bez(s, U) < need * (1 - KN.EPS_STROM):
                    erg.meldungen.append(Meldung(
                        WARNUNG,
                        f"{eid} {s.stufe} ({de(S.anregestrom_bez(s, U), 0)} A bez.) liegt unter der "
                        f"Anlaufgrenze {de(need, 0)} A bez. ({wegen}). Der Wert des Netzbetreibers "
                        f"wird nicht verändert: mit dem Netzbetreiber klären.", (eid,)))
            continue
        _station_anheben(erg, neu, angehoben, netz, ad, eid, stufen, need, wegen, kurz, U)

    if erg.strom or erg.zeitfaktoren:
        erg.adapter = replace(ad, stufen=[neu[(s.element, s.stufe)] for s in ad.stufen])
    return erg


def _motor_I_max(p: dict, stufe: str):
    """Groesster einstellbarer Primaerstrom der Motorstufe (7SJ66, A sek. x Wandler), None = unbekannt."""
    prim, sek = p.get("CT_Prim"), p.get("CT_Sek")
    grenze = KN.Anlauf_I_sek_max.get(stufe)
    if not (S._ist_zahl(prim) and S._ist_zahl(sek) and prim > 0 and sek > 0 and grenze):
        return None
    return grenze * sek * prim / sek          # Bereich skaliert mit dem Wandlernennstrom (1 A / 5 A)


# Rundung des Primaerstroms wie im jeweiligen Rechenkern (calc_motor 0,1 A, calc_leitung 0,001 A,
# calc_trafo 0,0001 A), damit Vorschlag und uebernommener Wert exakt gleich sind.
_KERN_RUNDUNG = {"motor": 1, "leitung": 3, "trafo": 4}


def _hebe(erg, neu, angehoben, netz, ad, eid, stufe, key, f, IN, U, grund, kurz) -> None:
    s = neu[(eid, stufe)]
    I_neu = round(f * IN, _KERN_RUNDUNG.get(netz.elemente[eid].typ, 6))
    neu[(eid, stufe)] = replace(s, I_prim_A=I_neu)
    angehoben[(eid, stufe)] = S.anregestrom_bez(neu[(eid, stufe)], U)
    erg.strom.append(Stromvorschlag(eid, stufe, key, s.I_prim_A, I_neu, _faktor(s.I_prim_A, IN), f,
                                    ANGEHOBEN, f"{grund} Faktor {de(f, 2)} × IN = {de(I_neu, 0)} A "
                                               f"(bisher {de(s.I_prim_A, 0)} A)", kurz))


def _station_anheben(erg, neu, angehoben, netz, ad, eid, stufen, need, wegen, kurz, U) -> None:
    """I>-Stufen einer Station (Leitung, Trafo) auf need (bez.) anheben, Trafo mit einem Faktor."""
    e = netz.elemente[eid]
    p = ad.p_voll.get(eid, {})
    zu_heben = [s for s in stufen
                if netz_adapter.ANLAUF_PARAMETER.get(e.typ, {}).get(s.stufe)
                and S.anregestrom_bez(s, U) < need * (1 - KN.EPS_STROM)]
    if not zu_heben:
        return
    faktoren = {}                    # Schluessel -> noetiger Faktor
    for s in zu_heben:
        key = netz_adapter.ANLAUF_PARAMETER[e.typ][s.stufe]
        IN = netz_adapter.nennstrom_A(e.typ, s.stufe, p)
        if not IN:
            erg.meldungen.append(Meldung(WARNUNG, f"{eid} {s.stufe}: Nennstrom unbekannt, "
                                                  f"Anlaufgrenze nicht setzbar.", (eid,)))
            continue
        soll_A = need * U / s.UN_kV
        faktoren[key] = max(faktoren.get(key, 0.0), S._aufrunden(soll_A / IN, KN.Raster_Faktor))
    for key, f in faktoren.items():
        betroffene = netz_adapter.stufen_des_parameters(e.typ, key)
        f_max = min((KN.Faktor_max_Anlauf.get((e.typ, st), math.inf) for st in betroffene),
                    default=math.inf)
        if f > f_max + 1e-9:
            erg.meldungen.append(Meldung(
                WARNUNG,
                f"{eid} {', '.join(betroffene)}: Für den Motoranlauf wären {de(f, 2)} × IN nötig "
                f"({wegen}), einstellbar sind höchstens {de(f_max, 1)} × IN. Der Wert bleibt, die "
                f"Stufe löst beim Anlauf aus. Abhilfe: Anlaufstrom begrenzen (Sanftanlauf, "
                f"Umrichter) oder die Stufe außerhalb des Tools anders lösen.", (eid,)))
            continue
        for st in betroffene:
            s = neu.get((eid, st))
            if s is None or not _anlauf_stufe(s):
                continue
            IN = netz_adapter.nennstrom_A(e.typ, st, p)
            if not IN or f * IN <= s.I_prim_A * (1 + KN.EPS_STROM):
                continue
            mit = "" if s in zu_heben else " (gemeinsamer Faktor beider Trafoseiten)"
            _hebe(erg, neu, angehoben, netz, ad, eid, st, key, f, IN, U, f"{wegen}{mit}.", kurz)


def _zeitfaktor_51(erg, neu, mid, s, fall, grenze, U) -> None:
    """T der Motor-51 so, dass die Kennlinie beim Strom der Grenze nach t_anl + Reserve ausloest."""
    if S.anregestrom_bez(s, U) >= grenze * (1 - KN.EPS_STROM):
        return
    t_ziel = fall.t_anl + KN.dt_Anlauf_Reserve
    t = S.zeit_der_stufe(s, grenze, U)
    if t is None or t >= t_ziel - KN.EPS_ZEIT or not S._ist_zahl(s.T_mult) or s.T_mult <= 0:
        return
    T_neu = S._aufrunden(s.T_mult * t_ziel / t, KN.T_Raster)       # t ist linear in T (IEC)
    if T_neu > KN.T_51_max + 1e-9:
        erg.meldungen.append(Meldung(
            WARNUNG,
            f"{mid} Ip (51): Damit die Kennlinie beim Anlauf ({de(grenze, 0)} A bez.) erst nach "
            f"{de(t_ziel, 1)} s auslöst, wäre T = {de(T_neu, 2)} nötig, einstellbar sind höchstens "
            f"{de(KN.T_51_max, 2)}. Abhilfe: Anlauf im Gerät abfangen (Schalter am Motor, "
            f"dynamische Parameterumschaltung) oder 51 abschalten, wenn 49 die Überlast schützt.",
            (mid,)))
        return
    s_neu = replace(s, T_mult=T_neu)
    t_neu = S.zeit_der_stufe(s_neu, grenze, U)
    neu[(mid, "Ip")] = s_neu
    erg.zeitfaktoren.append(Zeitfaktorvorschlag(
        mid, "Ip", netz_adapter.AMZ_ZEIT_PARAMETER["motor"]["Ip"], s.T_mult, T_neu, ANGEHOBEN,
        f"Kennlinie über dem Anlaufpunkt: bei {de(grenze, 0)} A bez. ({de(KN.k_Anlauf_Strom, 1)} × "
        f"Anlaufstrom) Auslösung nach {de(t_neu, 1)} s statt {de(t, 1)} s, nötig sind Anlaufzeit "
        f"{de(fall.t_anl, 1)} s + {de(KN.dt_Anlauf_Reserve, 1)} s Reserve",
        f"Kennlinie über Anlauf {mid} ({de(fall.t_anl, 1)} s + {de(KN.dt_Anlauf_Reserve, 1)} s)"))


def _urteil_staffel(u, o, s, ist, soll, I_bez, text, art, ik_eigen, I_anl_bez) -> Stromstufenpruefung:
    kopf = f"{o.name} {s.stufe} {de(ist, 0)} A bez., nötig {de(soll, 0)} A bez. ({text})."
    if ist >= soll * (1 - KN.EPS_STROM):
        return Stromstufenpruefung("Stromstaffel", u.name, o.name, s.stufe, S.OK, soll, ist,
                                   kopf + " Stromstaffelung erfüllt.")
    if I_anl_bez is not None and ist < I_anl_bez * (1 - KN.EPS_STROM):
        return Stromstufenpruefung("Stromstaffel", u.name, o.name, s.stufe, S.ROT, soll, ist,
                                   kopf + " Unter dem Anlaufstrom: die Stufe löst beim Motoranlauf aus.")
    if ik_eigen is not None and soll > ik_eigen * (1 + KN.EPS_STROM):
        zusatz = " Stromstaffelung nicht möglich (Ik-Gefälle zu klein), nur über die Zeit selektiv."
    else:
        zusatz = " Stromstaffelung nicht erfüllt, nur über die Zeit selektiv."
    return Stromstufenpruefung("Stromstaffel", u.name, o.name, s.stufe, S.GELB, soll, ist, kopf + zusatz)


def _urteil_empf(u, o, I_min, I_an, gamma, um, fern, ik_min_kA) -> Stromstufenpruefung:
    weg = "" if not um.schritte else f" über {um.text}"
    kopf = (f"Ik min {fern} {de(ik_min_kA, 1)} kA{weg} = {de(I_min, 0)} A bez., "
            f"Ansprechwert {o.name} {de(I_an, 0)} A bez.")
    if I_min >= gamma * I_an:
        status, urteil = S.OK, f"Reserve mit Faktor {de(I_min / I_an, 1)} empfindlich genug"
    elif I_min >= I_an:
        status, urteil = S.GELB, (f"Faktor {de(I_min / I_an, 1)} liegt unter {de(gamma, 1)}, "
                                  f"knapp")
    else:
        status, urteil = S.ROT, "Ik min liegt unter dem Ansprechwert, keine Reserve"
    return Stromstufenpruefung("Empfindlichkeit", u.name, o.name, "kleinster Ansprechwert", status,
                               gamma * I_an, I_min, f"{kopf} {urteil}.")


# ── Gesamtvorschlag: Strom, dann Zeit, dann Gegenpruefung ────────────────────
def gesamtvorschlag(netz, adapter=None, U_bezug_kV: float | None = None,
                    dt_soll: float = KN.dt_Staffel_soll, k_S: float = KN.k_S_Strom,
                    t_min: float = KN.t_Vorschlag_min,
                    untergrenzen: dict | None = None) -> GesamtVorschlag:
    """
    Erst die Anlaufgrenzen der I>-Stufen (anlaufvorschlag), dann die I>>-Ansprechwerte, dann
    die Zeiten mit diesen Werten. Wirft nie.
    """
    try:
        an = anlaufvorschlag(netz, adapter, U_bezug_kV)
        strom = stromvorschlag(netz, an.adapter if an.adapter is not None else adapter,
                               U_bezug_kV, k_S)
        strom.vorschlaege = list(an.strom) + list(strom.vorschlaege)
        strom.zeitfaktoren = list(an.zeitfaktoren)
        erg = GesamtVorschlag(strom)
        erg.meldungen += (an.meldungen + strom.meldungen
                          + (strom.pruefung.meldungen if strom.pruefung else []))
        if not strom.ok or strom.adapter is None:
            return erg
        erg.zeit = S.staffelvorschlag(netz, strom.adapter, strom.U_bezug_kV, dt_soll, t_min,
                                      strom_beruecksichtigt=True, untergrenzen=untergrenzen)
        gesehen = {(m.stufe, m.text) for m in erg.meldungen}
        for m in erg.zeit.meldungen:
            if (m.stufe, m.text) not in gesehen:
                erg.meldungen.append(m)
        return erg
    except Exception as exc:
        erg = GesamtVorschlag(StromErgebnis())
        erg.meldungen.append(Meldung(
            FEHLER, f"Gesamtvorschlag abgebrochen ({type(exc).__name__}: {exc})."))
        return erg
