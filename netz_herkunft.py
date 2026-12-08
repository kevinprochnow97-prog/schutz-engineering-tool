"""
netz_herkunft.py - Tab-Vorgabe und Grund jeder Aenderung im Netz merken (Paket B, 30.11.2026)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar).

Problem: "Vorschlag uebernehmen" schreibt die neuen Werte in den Parametersatz des Elements.
Danach ist nicht mehr zu sehen, was der Betriebsmittel-Tab vorgegeben hatte und warum das Netz
davon abweicht. Genau das soll die Uebersicht je Geraet zeigen (Entscheidung Kevin 30.11.2026:
"bei Uebernahme merken").

Loesung: Im Parametersatz stehen zu jedem vom Netz geaenderten Schluessel zwei Merkfelder:
    "_tab:<Schluessel>"    Wert VOR der ersten Aenderung durch das Netz (None = war nicht gesetzt,
                           dann galt die Werksvoreinstellung des Rechenkerns)
    "_grund:<Schluessel>"  Grund der letzten Aenderung als Text
Die Felder sind normale Eintraege des flachen Parametersatzes und werden mit dem Netz gespeichert.
Rechenkerne, Adapter und Parameter-Editor lesen nur ihre eigenen Schluessel und sehen sie nicht.

Einstieg:
  uebernehmen(netz, je_element, aenderungen, dt_soll) -> Liste geaenderter Elemente
        ersetzt die drei Uebernahme-Schleifen (Staffel-, Ring-, Erdvorschlag)
  von_hand(p_alt, p_neu) -> p        Parameter-Editor: Grund "von Hand im Netz geaendert"
  tab_netz(netz) -> Netz             Kopie mit den gemerkten Tab-Werten (fuer den Vergleich)
  grund(p, schluessel) -> str
  ist_merkfeld(schluessel) -> bool
  zahl_parameter(p) -> int           Parameter ohne Merkfelder (Anzeige)

Wird der Parametersatz neu aus dem Tab uebernommen, ist er die neue Tab-Vorgabe: die Merkfelder
fallen mit dem alten Satz weg. Wirft nie bei Lesefunktionen. uebernehmen schreibt je Element
atomar (Netz.parameter_setzen) und gibt Fehler des Modells weiter wie bisher.
"""

from __future__ import annotations

import math

import netz_adapter
from netz_modell import Netz

TAB = "_tab:"
GRUND = "_grund:"
VON_HAND = "von Hand im Netz geändert"


def ist_merkfeld(schluessel) -> bool:
    return isinstance(schluessel, str) and schluessel.startswith((TAB, GRUND))


def zahl_parameter(p: dict) -> int:
    return sum(1 for k in (p or {}) if not ist_merkfeld(k))


def _gleich(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def grund(p: dict, schluessel: str) -> str:
    g = (p or {}).get(GRUND + schluessel)
    return g if isinstance(g, str) else ""


def hat_tabwert(p: dict, schluessel: str) -> bool:
    return TAB + schluessel in (p or {})


def merke(p_alt: dict, neu: dict, gruende: dict | None = None) -> dict:
    """
    Neuen Parametersatz bilden: p_alt mit den Werten aus neu, dazu die Merkfelder.
    - Erste Aenderung eines Schluessels: der alte Wert wird als Tab-Wert gemerkt.
    - Neuer Wert gleich dem gemerkten Tab-Wert: beide Merkfelder fallen weg (wieder wie Tab).
    - Unveraenderter Wert: keine Merkfelder (z. B. festgehaltene Zeiten des Zeitvorschlags).
    gruende: {Schluessel: Text}. Ohne Eintrag bleibt ein frueherer Grund stehen.
    """
    p = dict(p_alt)
    gruende = gruende or {}
    for k, v in neu.items():
        if ist_merkfeld(k):
            continue
        alt = p_alt.get(k)
        p[k] = v
        if _gleich(alt, v):
            continue
        if TAB + k not in p:
            p[TAB + k] = alt                     # None: war nicht gesetzt (Werksvoreinstellung)
        if _gleich(p[TAB + k], v) or (p[TAB + k] is None and v is None):
            p.pop(TAB + k, None)
            p.pop(GRUND + k, None)
            continue
        if gruende.get(k):
            p[GRUND + k] = gruende[k]
    return p


def von_hand(p_alt: dict, p_neu: dict) -> dict:
    """
    Parameter-Editor: Fuer jeden geaenderten oder geleerten Schluessel wird der Tab-Wert gemerkt
    (falls noch nicht geschehen) und der Grund auf 'von Hand im Netz geaendert' gesetzt.
    Merkfelder aus p_alt bleiben erhalten, auch wenn p_neu sie nicht enthaelt.
    """
    p = {k: v for k, v in p_neu.items() if not ist_merkfeld(k)}
    for k, v in p_alt.items():
        if ist_merkfeld(k):
            p[k] = v
    schluessel = {k for k in set(p_alt) | set(p_neu) if not ist_merkfeld(k)}
    for k in sorted(schluessel):
        alt, neu = p_alt.get(k), p_neu.get(k)
        if _gleich(alt, neu):
            continue
        if TAB + k not in p:
            p[TAB + k] = alt
        if _gleich(p[TAB + k], neu):
            p.pop(TAB + k, None)
            p.pop(GRUND + k, None)
        else:
            p[GRUND + k] = VON_HAND
    return p


# Stufe -> Parameterschluessel (Strom und Zeit) je Typ, aus den Tabellen des Adapters
def schluessel_der_stufe(typ: str, stufe: str) -> tuple:
    """(Strom-Schluessel, Zeit-Schluessel) einer Stufe, je None wenn das Netz ihn nicht setzt."""
    strom = (netz_adapter.STROM_PARAMETER.get(typ, {}).get(stufe)
             or netz_adapter.ANLAUF_PARAMETER.get(typ, {}).get(stufe)
             or netz_adapter.ERD_STROM_PARAMETER.get(typ, {}).get(stufe))
    zeit = (netz_adapter.ZEIT_PARAMETER.get(typ, {}).get(stufe)
            or netz_adapter.AMZ_ZEIT_PARAMETER.get(typ, {}).get(stufe)
            or netz_adapter.ERD_ZEIT_PARAMETER.get(typ, {}).get(stufe))
    return strom, zeit


def gruende_aus_aenderungen(netz: Netz, aenderungen: dict, dt_soll: float) -> dict:
    """
    {Element: {Schluessel: Grund}} aus {(Element, Stufe): Aenderung} (netz_einstellliste).
    Zeitgruende im Wortlaut der Einstellliste ("0,30 s ueber ...").
    """
    import netz_einstellliste                   # spaet, vermeidet einen Importkreis
    out = {}
    for (eid, stufe), a in (aenderungen or {}).items():
        e = netz.elemente.get(eid)
        if e is None:
            continue
        k_strom, k_zeit = schluessel_der_stufe(e.typ, stufe)
        if k_strom and a.I_neu_A is not None and a.grund_strom:
            out.setdefault(eid, {})[k_strom] = a.grund_strom
        if k_zeit and a.t_neu_s is not None and a.grund_zeit:
            out.setdefault(eid, {})[k_zeit] = netz_einstellliste.warum_zeit(a.grund_zeit, dt_soll)
        if k_zeit and getattr(a, "T_neu", None) is not None and a.grund_zeit:
            out.setdefault(eid, {})[k_zeit] = a.grund_zeit        # Zeitfaktor der AMZ-Stufe
    return out


def uebernehmen(netz: Netz, je_element: dict, aenderungen: dict | None = None,
                dt_soll: float = 0.30) -> list:
    """
    Vorschlag ins Netz schreiben und dabei Tab-Wert und Grund merken.
    je_element: {Element: {Schluessel: Wert}} (parameter_je_element eines Vorschlags).
    aenderungen: {(Element, Stufe): Aenderung} fuer die Gruende (aus_gesamtvorschlag usw.).
    Rueckgabe: geaenderte Element-IDs (sortiert).
    """
    gruende = gruende_aus_aenderungen(netz, aenderungen or {}, dt_soll)
    geaendert = []
    for eid, neu in sorted(je_element.items()):
        p = merke(dict(netz.elemente[eid].p), neu, gruende.get(eid))
        netz.parameter_setzen(eid, p)
        geaendert.append(eid)
    return geaendert


def tab_netz(netz: Netz) -> Netz:
    """Kopie des Netzes, in der jeder vom Netz geaenderte Schluessel wieder seinen Tab-Wert hat."""
    kopie = Netz.from_dict(netz.to_dict())
    for eid, e in kopie.elemente.items():
        if not any(ist_merkfeld(k) for k in e.p):
            continue
        p = {k: v for k, v in e.p.items() if not ist_merkfeld(k)}
        for k, v in e.p.items():
            if k.startswith(TAB):
                schluessel = k[len(TAB):]
                if v is None:
                    p.pop(schluessel, None)
                else:
                    p[schluessel] = v
        kopie.parameter_setzen(eid, p)
    return kopie
