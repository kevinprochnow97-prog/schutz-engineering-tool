"""
netz_gegenpruefung.py - Unabhaengige Selektivitaetspruefung mit pandapower (Paket F, 30.11.2026)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar). pandapower ist optional: ohne pandapower
liefert pruefe() ein Ergebnis mit verfuegbar = False und einer Meldung.

Einstieg:
  verfuegbar() -> bool
  pruefe(netz, adapter=None, dt_soll, dt_min) -> Gegenpruefung

Idee: Die Staffelpruefung des Tools (netz_selektivitaet, netz_stromstaffel) rechnet mit den Ik an
den Knoten und rechnet Stroeme ueber Trafos selbst um. Diese Gegenpruefung geht einen anderen Weg:
  1. Das Netz wird in pandapower nachgebaut (gleiche Rohdaten: Sk, uk, Leitungsbelaege, Motoren).
  2. Fuer jeden Fehlerort (jeder Knoten, dazu die Klemmen jedes Motors hinter seinem Wandler)
     rechnet pandapower die Strom durch jeden Zweig (Ik″ nach IEC 60909).
  3. Jede Schutzstufe bekommt den Strom ihres Wandlers. Daraus folgt ihre Ausloesezeit
     (UMZ fest, AMZ nach IEC 60255-151). Je Schutzort zaehlt die schnellste Stufe.
  4. Bewertet wird die Ausloesefolge: Loest zuerst der Schutzort aus, der dem Fehler im
     Versorgungspfad am naechsten ist? Kommt der naechste mit genug Abstand?
Dabei sieht die Gegenpruefung auch Stroeme, die die Toolpruefung nicht betrachtet, z. B. die
Rueckspeisung eines Motors durch eine Leitung bei einem Fehler an der Sammelschiene davor.

Faelle (Tool-Vorgabe, Herleitung docs/tool_vorgabe_gegenpruefung.md):
  3-pol. max  c max, Sk max, mit Motoren. Der Motorbeitrag klingt ab: DIN EN 60909-0, 13,
              Tabelle 4, Gl. (102) und 9.1.2, Gl. (68): Ib = μ · q · I″kM mit μ nach Gl. (67) und
              q nach Gl. (69), zwischen den Mindestschaltverzuegen 0,02/0,05/0,10/0,25 s linear
              interpoliert (Norm 9.1.1). Jede Stufe sieht den Strom zu ihrer Verzoegerung
              (mindestens 0,02 s). Gerechnet wird je Zeitpunkt mit abgeklungenen Motoren
              (Anlaufstromverhaeltnis mal μ·q). Polpaarzahl unbekannt: p = 1 (Tool-Vorgabe,
              groesstes q, also der langsamste Abfall).
  2-pol. min  c min, Sk min, ohne Motoren, Leiter bei der Endtemperatur der Toolrechnung.
              pandapower kennzeichnet 2-polige Zweigergebnisse an Trafos als Beta und rechnet sie
              nur mit der Uebersetzung um. Deshalb: dreipolige Zweigstroeme (c min) und der
              groesste Leiterstrom aus der Phasendrehung zwischen Wandler und Fehlerort:
              I = I3 · max_k |sin(φ + k·120°)|  (φ = Summe der Schaltgruppen-Drehungen auf dem Weg,
              ohne Trafo √3/2 · I3, ueber einen Dy-Trafo I3). Herleitung und Test: Paket C.

Robustheit: Das Modul wirft nie. Fehlen Daten, gibt es Meldungen und keine Bewertung.
"""

from __future__ import annotations

import math
import re
import warnings
from dataclasses import dataclass, field

import calc_motor
import konstanten_netz as KN
import netz_adapter
import netz_kurzschluss
from netz_modell import Netz
from netz_topologie import FEHLER, HINWEIS, WARNUNG, Meldung, analysiere
from utils import de

try:                                    # optional
    import logging as _logging

    import pandapower as _pp
    import pandapower.shortcircuit as _sc
    _logging.getLogger("pandapower").setLevel(_logging.ERROR)   # "branch results are in beta"
except Exception:                       # pragma: no cover - ohne pandapower
    _pp = _sc = None

OK, GELB, ROT = "OK", "Hinweis", "Prüfen!"          # Schluessel von utils.AMPEL_EMOJI
MAX3, MIN2 = "3-pol. max", "2-pol. min"
T_NORM = (0.02, 0.05, 0.10, 0.25)    # Mindestschaltverzuege der Norm fuer μ und q [s]
_EPS = 1e-6
_R_KLEIN = 1e-3             # Ohm/km der Hilfsleitung zur Motorklemme (1 m, also 1 µΩ)

# IEC 60255-151, Tabelle 1 (k, alpha) fuer t = T · k / ((I/Ip)^alpha - 1). Eigene Tabelle, nicht
# aus konstanten_netz (ein Test vergleicht beide).
IEC_KENNLINIEN = {
    "normal inverse": (0.14, 0.02),
    "stark invers": (13.5, 1.0),
    "very inverse": (13.5, 1.0),
    "extrem invers": (80.0, 2.0),
    "extremely inverse": (80.0, 2.0),
    "normal invers": (0.14, 0.02),
    "long time inverse": (120.0, 1.0),
}


def verfuegbar() -> bool:
    return _pp is not None


# ── Ergebnis ─────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Ausloesung:
    ort: str                    # Schutzort, z. B. "T1 (US)"
    element: str
    messort: str
    I_kA: float                 # Strom durch den Wandler, mit dem die Zeit gerechnet ist
    t_s: float
    stufe: str


@dataclass(frozen=True)
class Fehlerfall:
    ort: str                    # "K3" oder "M1 Klemmen"
    knoten: str
    art: str                    # MAX3 oder MIN2
    Ik_kA: float | None         # Strom am Fehlerort
    kette: tuple                # Schutzorte im Versorgungspfad, der naechste zuerst
    ausloesungen: tuple         # alle Schutzorte, die ausloesen, nach Zeit
    status: str
    text: str
    abstand_s: float | None = None

    @property
    def erster(self):
        return self.ausloesungen[0] if self.ausloesungen else None

    @property
    def zweiter(self):
        return self.ausloesungen[1] if len(self.ausloesungen) > 1 else None


@dataclass
class Gegenpruefung:
    verfuegbar: bool = True
    faelle: list = field(default_factory=list)
    meldungen: list = field(default_factory=list)
    vergleich_ik: list = field(default_factory=list)   # (Knoten, Fall, Tool kA, pandapower kA)

    @property
    def status(self) -> str | None:
        if not self.faelle:
            return None
        s = {f.status for f in self.faelle}
        return ROT if ROT in s else (GELB if GELB in s else OK)


# ── Netz in pandapower ───────────────────────────────────────────────────────
def _zahl(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _pos(p, k):
    v = p.get(k)
    return float(v) if _zahl(v) and v > 0 else None


_SG = re.compile(r"^\s*[A-Za-z]+\s*(\d{1,2})\s*$")


def kennzahl(schaltgruppe) -> int | None:
    """'Dyn5' -> 5, 'YNd11' -> 11, None wenn nicht lesbar."""
    if not isinstance(schaltgruppe, str):
        return None
    m = _SG.match(schaltgruppe)
    if not m:
        return None
    n = int(m.group(1))
    return n if 0 <= n <= 11 else None


@dataclass
class _PPNetz:
    net: object
    bus: dict                    # Knoten-ID -> pp-Bus
    trafo: dict                  # Element-ID -> pp-Trafo-Index
    leitung: dict                # Element-ID -> pp-Leitung
    motor_ltg: dict              # Motor-ID -> pp-Hilfsleitung (Knoten -> Klemme)
    motor_bus: dict              # Motor-ID -> pp-Bus der Klemme
    motor: dict                  # Motor-ID -> pp-Motor
    einspeisung: dict            # Element-ID -> pp-Hilfsleitung der Einspeisung
    meldungen: list
    motor_daten: dict = field(default_factory=dict)   # Motor-ID -> (P_rM MW, IN A, I_A/IN, Knoten)


def _baue(netz: Netz, theta: dict) -> _PPNetz:
    """pandapower-Netz aus dem Modell. Nur eingeschaltete Elemente. Wirft bei fehlenden Daten nicht."""
    net = _pp.create_empty_network(sn_mva=100.0)
    kn = netz.knoten
    meld = []
    bus = {kid: _pp.create_bus(net, vn_kv=k.UN_kV, name=kid) for kid, k in sorted(kn.items())}
    pn = _PPNetz(net, bus, {}, {}, {}, {}, {}, {}, meld)
    for eid, e in sorted(netz.elemente.items()):
        if e.zustand != "ein":
            continue
        p = e.p
        if e.typ == "einspeisung":
            Smax, Smin = _pos(p, "Sk_max_MVA"), _pos(p, "Sk_min_MVA")
            if Smax is None or Smin is None:
                meld.append(Meldung(WARNUNG, f"{eid}: Sk_max_MVA und Sk_min_MVA fehlen, keine "
                                             f"Gegenprüfung möglich.", (eid,)))
                continue
            rx = p.get("RX_Q")
            rx = float(rx) if _zahl(rx) and rx >= 0 else KN.RX_Q_def
            # pandapower liefert keinen Zweigstrom der Einspeisung: Hilfsleitung 1 µΩ zum Knoten,
            # ihr Strom ist der Strom durch den Wandler am Uebergabepunkt.
            quelle = _pp.create_bus(net, vn_kv=kn[e.nach].UN_kV, name=f"{eid}:Quelle")
            _pp.create_ext_grid(net, quelle, s_sc_max_mva=Smax, s_sc_min_mva=Smin, rx_max=rx,
                                rx_min=rx, name=eid)
            pn.einspeisung[eid] = _pp.create_line_from_parameters(
                net, quelle, bus[e.nach], length_km=0.001, r_ohm_per_km=_R_KLEIN,
                x_ohm_per_km=_R_KLEIN, c_nf_per_km=0.0, max_i_ka=1.0, endtemp_degree=20.0,
                name=f"{eid}:Zuleitung")
        elif e.typ == "kupplung":
            # Hilfsleitung 1 µΩ statt Schalter: pandapower 3.5 bricht bei Schalterergebnissen im
            # Kurzschluss ab (res_switch_sc). Die Kupplung hat keinen eigenen Schutz.
            _pp.create_line_from_parameters(
                net, bus[e.von], bus[e.nach], length_km=0.001, r_ohm_per_km=_R_KLEIN,
                x_ohm_per_km=_R_KLEIN, c_nf_per_km=0.0, max_i_ka=1.0, endtemp_degree=20.0, name=eid)
        elif e.typ == "trafo":
            Sn, uk = _pos(p, "Sn_MVA"), _pos(p, "uk_pct")
            if Sn is None or uk is None:
                meld.append(Meldung(WARNUNG, f"{eid}: Sn_MVA oder uk_pct fehlt, Trafo fehlt in "
                                             f"der Gegenprüfung.", (eid,)))
                continue
            ukr = p.get("ukr_pct")
            ukr = float(ukr) if _zahl(ukr) and 0 <= ukr < uk else 0.0
            UrOS, UrUS = _pos(p, "UrT_OS_kV"), _pos(p, "UrT_US_kV")
            n = kennzahl(p.get("Schaltgruppe"))
            pn.trafo[eid] = _pp.create_transformer_from_parameters(
                net, bus[e.von], bus[e.nach], sn_mva=Sn,
                vn_hv_kv=UrOS or kn[e.von].UN_kV, vn_lv_kv=UrUS or kn[e.nach].UN_kV,
                vk_percent=uk, vkr_percent=ukr, pfe_kw=0.0, i0_percent=0.0,
                shift_degree=30.0 * (n or 0), name=eid)
        elif e.typ == "leitung":
            L, Xb = _pos(p, "L_km"), _pos(p, "X_Belag")
            if L is None or Xb is None:
                meld.append(Meldung(WARNUNG, f"{eid}: L_km oder X_Belag fehlt, Leitung fehlt in "
                                             f"der Gegenprüfung.", (eid,)))
                continue
            Rb, phi = p.get("R_Belag"), p.get("phi_Ltg")
            if _zahl(Rb) and Rb >= 0:
                Rb = float(Rb)
            elif _zahl(phi) and 0 < phi < 90:
                Rb = Xb / math.tan(math.radians(phi))
            else:
                Rb = 0.0
            pn.leitung[eid] = _pp.create_line_from_parameters(
                net, bus[e.von], bus[e.nach], length_km=L, r_ohm_per_km=Rb, x_ohm_per_km=Xb,
                c_nf_per_km=0.0, max_i_ka=1.0, endtemp_degree=theta.get(eid, 20.0), name=eid)
        elif e.typ == "motor":
            UN = kn[e.von].UN_kV
            try:
                q = dict(p)
                q["UN_kV"] = UN
                g = calc_motor.grundgroessen(q)
                IN, IA = g["IN_prim"], g["I_Anlauf_prim"]
            except Exception:
                IN = IA = None
            if not (_zahl(IN) and IN > 0 and _zahl(IA) and IA > 0):
                meld.append(Meldung(HINWEIS, f"{eid}: Nennstrom oder Anlaufstrom nicht ermittelbar, "
                                             f"Motor ohne Kurzschlussbeitrag.", (eid,)))
                continue
            rx = p.get("RX_M")
            rx = float(rx) if _zahl(rx) and rx >= 0 else (
                KN.RX_M_NS if UN <= KN.U_Grenze_NS_kV else KN.RX_M_HS)
            sn = math.sqrt(3.0) * UN * IN / 1000.0
            klemme = _pp.create_bus(net, vn_kv=UN, name=f"{eid}:Klemme")
            pn.motor_bus[eid] = klemme
            pn.motor_ltg[eid] = _pp.create_line_from_parameters(
                net, bus[e.von], klemme, length_km=0.001, r_ohm_per_km=_R_KLEIN,
                x_ohm_per_km=_R_KLEIN, c_nf_per_km=0.0, max_i_ka=1.0, endtemp_degree=20.0,
                name=f"{eid}:Zuleitung")
            P = _pos(p, "Pn_kW")
            pn.motor_daten[eid] = ((P / 1000.0) if P else sn, IN, IA / IN, e.von)
            pn.motor[eid] = _pp.create_motor(
                net, klemme, pn_mech_mw=sn, cos_phi=1.0, efficiency_percent=100.0,
                efficiency_n_percent=100.0, cos_phi_n=1.0, lrc_pu=IA / IN, rx=rx, vn_kv=UN,
                in_service=netz_kurzschluss.motor_im_kurzschluss(e), name=eid)
        elif e.typ == "generator":
            meld.append(Meldung(HINWEIS, f"{eid}: Generatoren rechnet die Gegenprüfung nicht.",
                                (eid,)))
    return pn


def _rechne(pn: _PPNetz, bus_id: int, case: str, motoren: bool, skal: dict | None = None):
    """Ein Kurzschluss: {'bus': kA, ('trafo', id): (hv, lv), ('line', id): kA, ('grid', id): kA}.
    skal: Motor-ID -> Faktor auf das Anlaufstromverhaeltnis (abgeklungener Beitrag μ·q)."""
    net = pn.net
    alt = net.motor.in_service.copy()
    lrc = net.motor.lrc_pu.copy()
    if not motoren:
        net.motor["in_service"] = False
    for mid, f in (skal or {}).items():
        i = pn.motor[mid]
        if f <= 1e-6:
            net.motor.at[i, "in_service"] = False
        else:
            net.motor.at[i, "lrc_pu"] = lrc[i] * f
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            _sc.calc_sc(net, bus=bus_id, fault="3ph", case=case, branch_results=True, ip=False,
                        lv_tol_percent=10.0)
        out = {"bus": float(net.res_bus_sc.at[bus_id, "ikss_ka"])}
        for eid, i in pn.trafo.items():
            out[("trafo", eid)] = (float(net.res_trafo_sc.at[i, "ikss_hv_ka"]),
                                   float(net.res_trafo_sc.at[i, "ikss_lv_ka"]))
        for eid, i in list(pn.leitung.items()) + list(pn.motor_ltg.items()):
            out[("line", eid)] = float(net.res_line_sc.at[i, "ikss_ka"])
        for eid, i in pn.einspeisung.items():
            out[("grid", eid)] = float(net.res_line_sc.at[i, "ikss_ka"])
        return out
    except Exception:
        return None
    finally:
        net.motor["in_service"] = alt
        net.motor["lrc_pu"] = lrc


# ── Abklingen des Motorbeitrags (DIN EN 60909-0, 9.1.1 Gl. 67, 9.1.2 Gl. 68/69) ─
def mu(x: float, t: float) -> float:
    """Faktor μ fuer I″kM/IrM = x beim Mindestschaltverzug t (linear zwischen 0,02/0,05/0,1/0,25 s)."""
    if x <= 2.0:
        return 1.0
    werte = (0.84 + 0.26 * math.exp(-0.26 * x), 0.71 + 0.51 * math.exp(-0.30 * x),
             0.62 + 0.72 * math.exp(-0.32 * x), 0.56 + 0.94 * math.exp(-0.38 * x))
    return min(1.0, _interpoliere(t, werte))


def q(m_MW: float, t: float) -> float:
    """Faktor q fuer m = P_rM / p in MW beim Mindestschaltverzug t (Gl. 69), 0 <= q <= 1."""
    m = max(m_MW, 1e-9)
    werte = (1.03 + 0.12 * math.log(m), 0.79 + 0.12 * math.log(m),
             0.57 + 0.12 * math.log(m), 0.26 + 0.10 * math.log(m))
    return max(0.0, min(1.0, _interpoliere(t, werte)))


def _interpoliere(t: float, werte: tuple) -> float:
    if t <= T_NORM[0]:
        return werte[0]
    for (t0, w0), (t1, w1) in zip(zip(T_NORM, werte), zip(T_NORM[1:], werte[1:])):
        if t <= t1:
            return w0 + (w1 - w0) * (t - t0) / (t1 - t0)
    return werte[-1]


# ── Schutzorte, Pfade, Phasendrehung ─────────────────────────────────────────
@dataclass(frozen=True)
class _Ort:
    name: str
    element: str
    typ: str
    messort: str
    seite: str                  # "OS", "US" oder ""
    stufen: tuple


def _orte(netz: Netz, ad) -> dict:
    """(Element, Messort) -> _Ort mit allen aktiven Phasenstufen."""
    je = {}
    for s in ad.stufen:
        if not s.aktiv:
            continue
        je.setdefault((s.element, s.messort), []).append(s)
    out = {}
    for (eid, ort), st in je.items():
        e = netz.elemente[eid]
        seite = ("OS" if ort == e.von else "US") if e.typ == "trafo" else ""
        out[(eid, ort)] = _Ort(f"{eid} ({seite})" if seite else eid, eid, e.typ, ort, seite,
                               tuple(st))
    return out


def _strom(ort: _Ort, r: dict) -> float:
    """Strom durch den Wandler des Schutzortes [kA] aus einem pandapower-Ergebnis."""
    if ort.typ == "trafo":
        hv, lv = r.get(("trafo", ort.element), (0.0, 0.0))
        return hv if ort.seite == "OS" else lv
    if ort.typ in ("leitung", "motor"):
        return r.get(("line", ort.element), 0.0)
    if ort.typ == "einspeisung":
        return r.get(("grid", ort.element), 0.0)
    return 0.0


def _kanten(netz: Netz) -> dict:
    """Knoten -> [(Nachbar, Element, Drehung in Grad)] ueber eingeschaltete Trafos/Leitungen/Kupplungen.
    Drehung: Mitsystem auf der US-Seite eilt um Kennzahl·30° nach (Richtung OS -> US negativ)."""
    adj = {k: [] for k in netz.knoten}
    for eid, e in netz.elemente.items():
        if e.zustand != "ein" or e.typ not in ("trafo", "leitung", "kupplung"):
            continue
        phi = 0.0
        if e.typ == "trafo":
            phi = 30.0 * (kennzahl(e.p.get("Schaltgruppe")) or 0)
        adj[e.von].append((e.nach, eid, -phi))
        adj[e.nach].append((e.von, eid, phi))
    return adj


def _drehung(adj: dict, start: str, ziel: str, erstes_element: str | None) -> float | None:
    """Summe der Phasendrehungen vom Wandler (Knoten start) zum Fehlerort. erstes_element: beim
    Trafo-OS-Wandler muss der Weg durch den eigenen Trafo gehen, wenn der Fehler dahinter liegt."""
    from collections import deque
    besucht = {start: 0.0}
    q = deque([start])
    while q:
        k = q.popleft()
        if k == ziel:
            return besucht[k]
        for nb, eid, phi in adj.get(k, []):
            if nb not in besucht:
                besucht[nb] = besucht[k] + phi
                q.append(nb)
    return None


def faktor_2pol(phi_grad: float) -> float:
    """Groesster Leiterstrom beim 2-poligen Fehler bezogen auf den 3-poligen Zweigstrom."""
    return max(abs(math.sin(math.radians(phi_grad + 120.0 * k))) for k in range(3))


# ── Ausloesezeiten ───────────────────────────────────────────────────────────
def _kennlinie(name: str):
    n = (name or "").lower()
    for k, v in IEC_KENNLINIEN.items():
        if k in n:
            return v
    return None


def zeit(stufe, I_A: float) -> float | None:
    """Ausloesezeit einer Stufe beim Primaerstrom I am Messort. None = regt nicht an."""
    Ian = stufe.I_prim_A
    if not (_zahl(I_A) and _zahl(Ian) and Ian > 0):
        return None
    if stufe.kennlinie == netz_adapter.UMZ:
        return float(stufe.t_s) if I_A >= Ian * (1 - _EPS) and _zahl(stufe.t_s) else None
    kl = _kennlinie(stufe.kennlinie)
    if kl is None or not _zahl(stufe.T_mult):
        return None
    if I_A < KN.AMZ_Anregefaktor * Ian * (1 - _EPS):
        return None
    k, a = kl
    nenner = (I_A / Ian) ** a - 1.0
    return None if nenner <= 0 else stufe.T_mult * k / nenner


def _i_zur_zeit(verlauf: tuple, t: float) -> float:
    """Strom zur Zeit t aus den Werten bei T_NORM (linear, ausserhalb konstant)."""
    return _interpoliere(t, verlauf)


def _ortzeit(ort: _Ort, verlauf: tuple):
    """
    (t, Stufe, I) des Schutzortes: schnellste Stufe. verlauf: Strom [A] bei T_NORM.
    UMZ: loest aus, wenn der Strom am Ende der Verzoegerung (mindestens 0,02 s) noch ueber dem
    Ansprechwert liegt (der Motorbeitrag faellt nur). AMZ: Zeit aus dem Strom zu dieser Zeit,
    einige Schritte Fixpunkt (Tool-Vorgabe statt Integration der Kennlinie).
    """
    best = None
    for s in ort.stufen:
        if s.kennlinie == netz_adapter.UMZ:
            if not _zahl(s.t_s):
                continue
            I = _i_zur_zeit(verlauf, max(s.t_s, T_NORM[0]))
            t = zeit(s, I)
        else:
            I = _i_zur_zeit(verlauf, T_NORM[0])
            t = zeit(s, I)
            for _ in range(8):
                if t is None:
                    break
                I = _i_zur_zeit(verlauf, max(t, T_NORM[0]))
                t_neu = zeit(s, I)
                if t_neu is None or abs(t_neu - t) < 1e-4:
                    t = t_neu
                    break
                t = t_neu
        if t is not None and (best is None or t < best[0]):
            best = (t, s, I)
    return best


# ── Versorgungspfad ──────────────────────────────────────────────────────────
def _kette(netz: Netz, topo, orte: dict, knoten: str, motor: str | None) -> list:
    """Schutzorte vom Fehlerort zur Quelle, der naechste zuerst."""
    kette = []
    if motor is not None and (motor, netz.elemente[motor].von) in orte:
        kette.append(orte[(motor, netz.elemente[motor].von)].name)
    k, gesehen = knoten, set()
    while k is not None and k not in gesehen:
        gesehen.add(k)
        eid = topo.zufuehrung.get(k)
        if eid is None:                                   # Quellknoten: Einspeisung
            for (e2, m), o in orte.items():
                if o.typ == "einspeisung" and m == k:
                    kette.append(o.name)
            break
        e = netz.elemente[eid]
        andere = e.von if e.nach == k else e.nach
        for m in (k, andere):                             # lastseitiger Wandler zuerst
            if (eid, m) in orte:
                kette.append(orte[(eid, m)].name)
        k = andere
    return kette


# ── Bewertung ────────────────────────────────────────────────────────────────
def _reihenfolge(a: Ausloesung, kette) -> tuple:
    """Nach Zeit, bei Gleichstand der Schutzort naeher am Fehler zuerst (dann zaehlt Abstand 0 s)."""
    pos = kette.index(a.ort) if a.ort in kette else len(kette)
    return (round(a.t_s, 9), pos, a.ort)

def _bewerte(kette, ausl, dt_soll, dt_min) -> tuple:
    """(Status, Text, Abstand) eines Fehlerfalls."""
    if not ausl:
        return ROT, "Kein Schutz löst aus, der Fehler wird nicht abgeschaltet.", None
    erster = ausl[0]
    if kette and erster.ort not in kette:
        return ROT, (f"{erster.ort} liegt nicht im Versorgungspfad und löst zuerst aus "
                     f"({de(erster.t_s, 2)} s bei {de(erster.I_kA * 1000, 0)} A)."), None
    if kette and kette[0] != erster.ort:
        if not any(a.ort == kette[0] for a in ausl):
            return ROT, (f"{kette[0]} regt nicht an. Abgeschaltet wird erst durch {erster.ort} "
                         f"nach {de(erster.t_s, 2)} s."), None
        t0 = next(a.t_s for a in ausl if a.ort == kette[0])
        return ROT, (f"{erster.ort} ({de(erster.t_s, 2)} s) löst vor {kette[0]} "
                     f"({de(t0, 2)} s) aus."), None
    if len(ausl) == 1:
        return OK, f"Nur {erster.ort} löst aus ({de(erster.t_s, 2)} s).", None
    zweiter = ausl[1]
    dt = zweiter.t_s - erster.t_s
    txt = (f"{erster.ort} nach {de(erster.t_s, 2)} s, danach {zweiter.ort} nach "
           f"{de(zweiter.t_s, 2)} s (Abstand {de(dt, 2)} s)")
    if dt >= dt_soll - _EPS:
        return OK, txt + ".", dt
    if dt >= dt_min - _EPS:
        return GELB, txt + f", unter dem Soll {de(dt_soll, 2)} s.", dt
    return ROT, txt + f", unter dem Mindestwert {de(dt_min, 2)} s.", dt


# ── Einstieg ─────────────────────────────────────────────────────────────────
def pruefe(netz: Netz, adapter=None, dt_soll: float = KN.dt_Staffel_soll,
           dt_min: float = KN.dt_Staffel_min) -> Gegenpruefung:
    """Gegenpruefung fuer den Schaltzustand, wie er im Netz steht. Wirft nie."""
    if not verfuegbar():
        return Gegenpruefung(False, meldungen=[Meldung(
            HINWEIS, "pandapower ist nicht installiert (pip install pandapower). Die "
                     "Gegenprüfung ist optional.")])
    try:
        return _pruefe(netz, adapter, dt_soll, dt_min)
    except Exception as exc:
        return Gegenpruefung(True, meldungen=[Meldung(
            FEHLER, f"Gegenprüfung abgebrochen ({type(exc).__name__}: {exc}).")])


def _pruefe(netz, adapter, dt_soll, dt_min) -> Gegenpruefung:
    erg = Gegenpruefung()
    topo = analysiere(netz)
    if not topo.ok:
        erg.meldungen.append(Meldung(FEHLER, "Die Topologie enthält Fehler, keine Gegenprüfung."))
        return erg
    ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz, topo)
    orte = _orte(netz, ad)
    if not orte:
        erg.meldungen.append(Meldung(HINWEIS, "Keine Schutzstufen, keine Gegenprüfung."))
        return erg
    ks = netz_kurzschluss.berechne(netz)                 # nur fuer die Leitertemperatur bei Ik min
    pn = _baue(netz, dict(ks.theta_e))
    erg.meldungen += pn.meldungen
    if not pn.einspeisung:
        erg.meldungen.append(Meldung(WARNUNG, "Keine Einspeisung mit Sk″, keine Gegenprüfung."))
        return erg
    if any(e.typ == "generator" and e.zustand == "ein" for e in netz.elemente.values()):
        erg.meldungen.append(Meldung(WARNUNG, "Mit Generator ist die Gegenprüfung unvollständig."))
    adj = _kanten(netz)
    fehlerorte = [(kid, kid, None) for kid in sorted(netz.knoten)]
    fehlerorte += [(f"{m} Klemmen", netz.elemente[m].von, m) for m in sorted(pn.motor_bus)]
    for name, knoten, motor in fehlerorte:
        bus_id = pn.motor_bus[motor] if motor else pn.bus[knoten]
        kette = _kette(netz, topo, orte, knoten, motor)
        r_mit = _rechne(pn, bus_id, "max", True)
        r_min = _rechne(pn, bus_id, "min", False)
        verlauf_r = _verlauf(pn, bus_id, motor, r_mit)
        if r_mit is None or r_min is None or verlauf_r is None or r_min["bus"] <= 0:
            if knoten in topo.unversorgt or (r_mit and r_mit["bus"] <= 0):
                continue
            erg.meldungen.append(Meldung(WARNUNG, f"Fehler an {name}: pandapower liefert kein "
                                                  f"Ergebnis.", (knoten,)))
            continue
        if motor is None:
            k = ks.knoten.get(knoten)
            if k is not None:
                erg.vergleich_ik.append((knoten, MAX3, k.Ik_max_kA, r_mit["bus"]))
                erg.vergleich_ik.append((knoten, MIN2, k.Ik_min_kA,
                                         r_min["bus"] * KN.f_2pol))
        # 3-pol. max
        ausl = []
        for o in orte.values():
            z = _ortzeit(o, tuple(_strom(o, r) * 1000.0 for r in verlauf_r))
            if z is not None:
                ausl.append(Ausloesung(o.name, o.element, o.messort, z[2] / 1000.0, z[0],
                                       z[1].stufe))
        ausl.sort(key=lambda a: _reihenfolge(a, kette))
        st, txt, dt = _bewerte(kette, ausl, dt_soll, dt_min)
        erg.faelle.append(Fehlerfall(name, knoten, MAX3, r_mit["bus"], tuple(kette), tuple(ausl),
                                     st, txt, dt))
        # 2-pol. min: dreipolige Zweigstroeme (c min) mal Faktor der Phasendrehung
        ausl = []
        for o in orte.values():
            I3 = _strom(o, r_min) * 1000.0
            if I3 <= 0:
                continue
            start = o.messort
            if o.typ == "trafo" and o.seite == "OS":
                start_phi = _drehung_ueber_trafo(adj, netz, o, knoten)
            else:
                start_phi = _drehung(adj, start, knoten, None)
            if start_phi is None:
                continue
            I = I3 * faktor_2pol(start_phi)
            z = _ortzeit(o, (I,) * len(T_NORM))
            if z is not None:
                ausl.append(Ausloesung(o.name, o.element, o.messort, I / 1000.0, z[0], z[1].stufe))
        ausl.sort(key=lambda a: _reihenfolge(a, kette))
        st, txt, dt = _bewerte(kette, ausl, dt_soll, dt_min)
        erg.faelle.append(Fehlerfall(name, knoten, MIN2, r_min["bus"] * KN.f_2pol, tuple(kette),
                                     tuple(ausl), st, txt, dt))
    return erg


def _verlauf(pn: _PPNetz, bus_id: int, motor_am_fehler: str | None, r0: dict | None):
    """
    Ergebnisse bei T_NORM mit abgeklungenen Motoren. μ aus dem Teilstrom des Motors beim Fehler
    (I″kM / IrM, aus r0), beim Fehler an den eigenen Klemmen aus c max · I_Anlauf / IN.
    Ohne Motoren im Kurzschluss: viermal dasselbe Ergebnis.
    """
    if r0 is None:
        return None
    aktiv = [m for m, i in pn.motor.items() if bool(pn.net.motor.at[i, "in_service"])]
    if not aktiv:
        return (r0,) * len(T_NORM)
    out = []
    for t in T_NORM:
        skal = {}
        for m in aktiv:
            P, IN, lrc, _ = pn.motor_daten[m]
            if m == motor_am_fehler:
                x = KN.c_max_HS * lrc
            else:
                x = r0.get(("line", m), 0.0) * 1000.0 / IN
            skal[m] = mu(x, t) * q(P, t)
        r = _rechne(pn, bus_id, "max", True, skal)
        if r is None:
            return None
        out.append(r)
    return tuple(out)


def _drehung_ueber_trafo(adj, netz, o: _Ort, ziel: str) -> float | None:
    """OS-Wandler eines Trafos: Liegt der Fehler hinter dem Trafo, zaehlt die Drehung des Trafos.
    Weg = OS-Knoten -> ueber diesen Trafo -> US-Knoten -> ... -> Fehlerort, sonst normaler Weg."""
    e = netz.elemente[o.element]
    phi_t = -30.0 * (kennzahl(e.p.get("Schaltgruppe")) or 0)
    # Weg vom US-Knoten zum Fehlerort, ohne zurueck ueber den Trafo
    adj2 = {k: [x for x in v if x[1] != o.element] for k, v in adj.items()}
    rest = _drehung(adj2, e.nach, ziel, None)
    if rest is not None:
        return phi_t + rest
    return _drehung(adj, o.messort, ziel, None)


def pruefe_lagen(netz: Netz, dt_soll: float = KN.dt_Staffel_soll,
                 dt_min: float = KN.dt_Staffel_min, ik_ergaenzen: bool = False,
                 ik_ersetzen: bool = False) -> list:
    """
    Ringnetz: Gegenpruefung je Trennstellenlage (netz_ring.erzeuge_lagen, Ik aus pandapower, nicht
    aus den Knoten). Rueckgabe [(Bezeichnung, Gegenpruefung)], die aktuelle Lage zuerst. Strahlennetz
    oder kein gueltiger Ring: eine Lage "Aktueller Schaltzustand". Wirft nie.
    """
    import netz_ring
    try:
        lagen, _ = netz_ring.erzeuge_lagen(netz, ik_ergaenzen=ik_ergaenzen,
                                           ik_ersetzen=ik_ersetzen)
    except Exception:
        lagen = []
    if not lagen:
        return [("Aktueller Schaltzustand", pruefe(netz, None, dt_soll, dt_min))]
    aus = {eid for eid, e in netz.elemente.items() if e.zustand != "ein"}
    lagen = sorted(lagen, key=lambda l: (l.trennstelle not in aus, l.trennstelle))
    return [(f"{l.trennstelle} offen", pruefe(l.netz, None, dt_soll, dt_min)) for l in lagen]
