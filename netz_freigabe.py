"""
netz_freigabe.py - Pruefstatus der Ausgabetabelle (Freigabe der Einstellwerte)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar).

Zweck (08.12.2026): Die Uebersicht je Geraet (netz_einstellliste.uebersicht) sagt, WIE jedes
Geraet eingestellt wird. Sie sagte bisher nicht, ob das Netz mit genau diesen Werten selektiv ist.
Wer nach der Tabelle parametriert, muss das aber sehen. Dieses Modul prueft die Werte, die in der
Tabelle stehen, mit den vorhandenen Pruefungen des Tools und ordnet jeden Befund einem Geraet und,
wo moeglich, einer Stufe zu.

Einstieg:
  netz_mit_werten(netz, *je_element)  -> Kopie des Netzes mit den Werten eines Vorschlags
  pruefe(basis, dt_soll, ...)         -> Freigabe

Was geprueft wird (alles vorhandene Rechenkerne, hier nur zusammengefuehrt):
  Zeit             netz_selektivitaet.pruefe_selektivitaet (Phasen, je Paar)
  Strom            netz_stromstaffel.pruefe_strom: Stromstaffel, Empfindlichkeit, Anlauf
  Erde             netz_erdfehler.pruefe_erdfehler (Strahlennetz, nur geerdete Bereiche)
  Ring             netz_ring.pruefe_ringlagen: Zeit und Strom in JEDER Trennstellenlage
  Daten            eingeschaltetes Betriebsmittel ohne Schutzstufen (fehlt sonst stumm)

Zuordnung eines Befunds (Tool-Vorgabe):
  Paar (unten, oben) -> Geraet OBEN (dort wird die Zeit bzw. der Strom angepasst). Ist oben der
  Netzbetreiber (nicht verstellbar), geht der Befund an das Geraet UNTEN.
  Strompruefungen    -> Geraet, dessen Stufe die Bedingung verletzt (oben).
  Empfindlichkeit Erde -> Schutzort selbst.

Freigabe (Tool-Vorgabe):
  rot  (Prüfen!)  irgendwo        -> NICHT FREIGEGEBEN
  nur gelb (Hinweis)              -> freigegeben mit Hinweisen
  alles gruen                     -> alle Pruefungen bestanden
Die pandapower-Gegenpruefung gehoert nicht dazu (optional, nicht in der exe). Sie bleibt ein
eigener Abschnitt im Netz-Tab.

Herleitung und Grenzen: docs/tool_vorgabe_einstellliste.md, Abschnitt 7.
Robustheit: Das Modul wirft nie. Eine abgebrochene Pruefung wird als Befund gemeldet.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import konstanten_netz as KN
import netz_adapter
import netz_erdfehler
import netz_kurzschluss
import netz_ring
import netz_selektivitaet as S
import netz_stromstaffel as SS
from netz_modell import Netz
from netz_topologie import FEHLER, WARNUNG, analysiere
from utils import de

OK, GELB, ROT = S.OK, S.GELB, S.ROT
_RANG = S._RANG

# Art des Befunds (Spalte "Prüfung")
ZEIT, STROM, ANLAUF, EMPF, ERDE, DATEN = (
    "Zeit", "Stromstaffel", "Anlauf", "Empfindlichkeit", "Erde", "Daten")

FREI = "Alle Prüfungen bestanden"
FREI_HINWEIS = "Freigegeben mit Hinweisen"
NICHT_FREI = "Nicht freigegeben"

_SCHUTZTYPEN = ("trafo", "leitung", "motor")


@dataclass(frozen=True)
class Befund:
    element: str
    stufe: str                 # Stufe in der Uebersicht ("" = ganzes Geraet)
    status: str                # OK / Hinweis / Prüfen!
    art: str                   # ZEIT, STROM, ...
    text: str                  # kurz, fuer die Tabelle
    lage: str = ""             # Ring: Trennstelle der Lage, sonst ""


@dataclass
class Freigabe:
    befunde: list = field(default_factory=list)        # nur Hinweis und Prüfen!
    geprueft: set = field(default_factory=set)          # Elemente, die in mindestens einer Pruefung vorkommen
    pruefungen: list = field(default_factory=list)      # Namen der gelaufenen Pruefungen
    nicht_geprueft: list = field(default_factory=list)  # Texte: was nicht geprueft werden konnte
    ring: bool = False
    lagen: list = field(default_factory=list)            # Ring: Trennstellen aller geprueften Lagen

    @property
    def status(self) -> str | None:
        if not self.geprueft and not self.befunde:
            return None
        if not self.befunde:
            return OK
        return max((b.status for b in self.befunde), key=_RANG.get)

    @property
    def freigegeben(self) -> bool:
        return self.status in (OK, GELB)

    @property
    def urteil(self) -> str:
        return {OK: FREI, GELB: FREI_HINWEIS, ROT: NICHT_FREI}.get(self.status, NICHT_FREI)

    def befunde_von(self, element: str, stufe: str | None = None) -> list:
        """Befunde eines Geraets. stufe=None: alle, stufe='': nur die ohne Stufe."""
        return [b for b in self.befunde
                if b.element == element and (stufe is None or b.stufe == stufe)]

    def status_von(self, element: str, stufe: str | None = None) -> str | None:
        """Schlechtester Status. None = nicht geprueft (kommt in keiner Pruefung vor)."""
        bs = self.befunde_von(element, stufe)
        if bs:
            return max((b.status for b in bs), key=_RANG.get)
        return OK if element in self.geprueft else None

    def text_von(self, element: str, stufe: str | None = None) -> str:
        """
        Befunde als ein Text, schlechteste zuerst. Gleiche Befunde aus mehreren Ringlagen
        stehen einmal, mit den Lagen davor (in allen Lagen: ohne Lagenangabe).
        """
        gruppen: dict = {}
        for b in self.befunde_von(element, stufe):
            g = gruppen.setdefault(b.text, [b.status, []])
            g[0] = max(g[0], b.status, key=_RANG.get)
            if b.lage and b.lage not in g[1]:
                g[1].append(b.lage)
        teile = []
        for text, (status, lagen) in sorted(gruppen.items(), key=lambda kv: -_RANG[kv[1][0]]):
            if lagen and set(lagen) != set(self.lagen):
                text = f"Trennstelle {' oder '.join(sorted(lagen))}: {text}"
            teile.append(text)
        return " · ".join(teile)

    def kopfzeile(self) -> str:
        """Ein Satz fuer den Kopf der Tabelle und der CSV."""
        rot = sorted({b.element for b in self.befunde if b.status == ROT})
        gelb = sorted({b.element for b in self.befunde if b.status == GELB} - set(rot))
        if self.status is None:
            satz = "Nicht geprüft: keine Schutzstufen."
        elif rot:
            satz = (f"{NICHT_FREI}: {len(rot)} {'Gerät' if len(rot) == 1 else 'Geräte'} mit "
                    f"rotem Befund ({', '.join(rot)}). Erst nach Klärung parametrieren.")
        elif gelb:
            satz = (f"{FREI_HINWEIS}: keine roten Befunde, Hinweise bei {', '.join(gelb)}.")
        else:
            satz = f"{FREI}: alle Paare selektiv, Ansprechwerte und Motoranlauf in Ordnung."
        if self.ring:
            satz += " Geprüft in jeder Trennstellenlage."
        if self.nicht_geprueft:
            satz += " Nicht geprüft: " + "; ".join(self.nicht_geprueft) + "."
        return satz


# ── Netz mit den Werten der Tabelle ──────────────────────────────────────────
def netz_mit_werten(netz: Netz, *je_element: dict) -> Netz:
    """
    Kopie des Netzes mit den Werten der gewaehlten Vorschlaege (parameter_je_element). Mehrere
    Saetze werden je Element zusammengefuehrt (Staffel- und Erdvorschlag). Schreibt ueber
    netz_herkunft.uebernehmen, also genau wie der Knopf "Vorschlag übernehmen".
    """
    import netz_herkunft
    kopie = Netz.from_dict(netz.to_dict())
    gesamt: dict = {}
    for satz in je_element:
        for eid, p in (satz or {}).items():
            gesamt.setdefault(eid, {}).update(p)
    if gesamt:
        netz_herkunft.uebernehmen(kopie, gesamt)
    return kopie


# ── Pruefung ─────────────────────────────────────────────────────────────────
def pruefe(basis: Netz, dt_soll: float = KN.dt_Staffel_soll, ik_ergaenzen: bool = False,
           ik_ersetzen: bool = False) -> Freigabe:
    """
    Prueft die Einstellwerte in basis (Netz mit genau den Werten der Tabelle).
    Strahlennetz: basis ist das Rechennetz (Ik wie in der Staffelung).
    Ring: basis ist das Modell, die Lagen entstehen wie im Netz-Tab (ik_ergaenzen, ik_ersetzen).
    """
    erg = Freigabe()
    try:
        _pruefe(basis, dt_soll, ik_ergaenzen, ik_ersetzen, erg)
    except Exception as exc:              # Auswertung darf die Oberflaeche nie abstuerzen lassen
        erg.befunde.append(Befund("", "", ROT, DATEN,
                                  f"Prüfung abgebrochen ({type(exc).__name__}: {exc})"))
    return erg


def _pruefe(basis, dt_soll, ik_ergaenzen, ik_ersetzen, erg) -> None:
    topo = analysiere(basis)
    if not topo.ok:
        erg.befunde.append(Befund("", "", ROT, DATEN, "Topologie fehlerhaft, keine Prüfung"))
        return
    ad = netz_adapter.erzeuge_schutzstufen(basis, topo)
    _daten(basis, topo, ad, erg)
    erg.ring = topo.netzform_erkannt == "ring"
    if erg.ring:
        _ring(basis, dt_soll, ik_ergaenzen, ik_ersetzen, erg)
        erg.nicht_geprueft.append("Erdfehlerstaffelung (im Ring bisher nicht abgebildet)")
        return
    zeit = S.pruefe_selektivitaet(basis, ad, dt_soll=dt_soll)
    U = zeit.U_bezug_kV
    erg.pruefungen.append(ZEIT)
    _zeit(basis, zeit.pruefungen, ZEIT, dt_soll, erg)
    _meldungen_fehler(zeit.meldungen, ZEIT, erg)
    strom = SS.pruefe_strom(basis, ad, U)
    erg.pruefungen.append(STROM)
    _strom(basis, strom.pruefungen, U, erg)
    ks = netz_kurzschluss.berechne(basis)
    erde = netz_erdfehler.pruefe_erdfehler(basis, ad, ks, dt_soll=dt_soll)
    if erde.pruefungen or erde.empfindlichkeit:
        erg.pruefungen.append(ERDE)
        _zeit(basis, erde.pruefungen, ERDE, dt_soll, erg)
        _erd_empfindlichkeit(basis, erde.empfindlichkeit, erg)
    elif ad.erdstufen:
        erg.nicht_geprueft.append("Erdfehlerstaffelung (" + _erster_hinweis(erde.meldungen) + ")")


def _kv(U: float) -> str:
    """10.0 -> '10', 0.4 -> '0,4'."""
    return de(U, 0) if abs(U - round(U)) < 1e-9 else de(U, 1)


def _erster_hinweis(meldungen) -> str:
    for m in reversed(meldungen):
        return m.text.rstrip(".")
    return "keine Daten"


def _element(basis, name: str) -> str | None:
    eid = S._element_von_name(name)
    return eid if eid in basis.elemente else None


def _daten(basis, topo, ad, erg) -> None:
    """Eingeschaltete, versorgte Betriebsmittel ohne Schutzstufen fehlen sonst stumm in der Liste."""
    mit = {s.element for s in ad.stufen} | {s.element for s in ad.erdstufen}
    for eid, e in sorted(basis.elemente.items()):
        if e.zustand != "ein" or e.typ not in _SCHUTZTYPEN or eid in mit:
            continue
        if e.typ == "motor" and e.von in topo.unversorgt:
            continue
        if e.typ != "motor" and eid not in set(topo.zufuehrung.values()):
            continue                     # offene Ringseite, ausserhalb des Versorgungsbaums
        grund = next((m.text for m in ad.meldungen if eid in m.ids and m.stufe == WARNUNG), "")
        grund = grund.split(": ", 1)[1] if grund.startswith(f"{eid}: ") else grund
        grund = grund.replace(" Keine Schutzstufen.", "").rstrip(".")
        erg.befunde.append(Befund(
            eid, "", ROT, DATEN,
            "Keine Schutzstufen, Gerät fehlt in der Tabelle" + (f" ({grund})" if grund else "")))


def _meldungen_fehler(meldungen, art, erg) -> None:
    for m in meldungen:
        if m.stufe == FEHLER:
            erg.befunde.append(Befund("", "", ROT, art, m.text))


def _zeit(basis, paare, art, dt_soll, erg, lage: str = "") -> None:
    for p in paare:
        unten, oben = _element(basis, p.unten), _element(basis, p.oben)
        for eid in (unten, oben):
            if eid:
                erg.geprueft.add(eid)
        if p.status == OK:
            continue
        nb = oben is not None and basis.elemente[oben].typ == "einspeisung"
        if nb:
            ziel, stufe = unten, p.stufe_unten
            gegen = f"{p.oben} {p.stufe_oben}".strip() + " (Netzbetreiber)"
        else:
            ziel, stufe = oben, p.stufe_oben
            gegen = f"{p.unten} {p.stufe_unten}".strip()
        if ziel is None:
            continue
        vor = "Erde: " if art == ERDE else ""
        if p.dt_s is None:
            text = f"{vor}Zeitabstand zu {gegen} nicht bewertbar"
        else:
            dt = p.reserve_s if p.reserve_s is not None else p.dt_s
            text = f"{vor}Δt zu {gegen} {de(dt, 2)} s (Soll {de(dt_soll, 2)} s)"
            if dt <= 0:
                text += ", löst nicht vor ihm aus" if nb else ", löst nicht nach ihm aus"
        erg.befunde.append(Befund(ziel, stufe, p.status, ZEIT if art == ZEIT else ERDE, text, lage))


def _strom(basis, pruefungen, U, erg, lage: str = "") -> None:
    bez = f" ({_kv(U)} kV)" if U else ""
    for p in pruefungen:
        oben, unten = _element(basis, p.oben), _element(basis, p.unten)
        for eid in (unten, oben):
            if eid:
                erg.geprueft.add(eid)
        if p.status == OK or oben is None:
            continue
        ist = "–" if p.I_ist_bez_A is None else de(p.I_ist_bez_A, 0)
        soll = "–" if p.I_soll_bez_A is None else de(p.I_soll_bez_A, 0)
        if p.art == "Anlauf":
            art = ANLAUF
            text = f"Anlauf {p.unten}: {ist} A unter Untergrenze {soll} A{bez}"
        elif p.art == "Empfindlichkeit":
            art = EMPF
            text = f"Empfindlichkeit: Ik min {ist} A, nötig {soll} A{bez}"
        else:
            art = STROM
            text = (f"I>> nicht stromgestaffelt zu {p.unten}: {ist} A, nötig {soll} A{bez}, "
                    f"nur über die Zeit selektiv")
        erg.befunde.append(Befund(oben, p.stufe_oben, p.status, art, text, lage))


def _erd_empfindlichkeit(basis, liste, erg) -> None:
    for e in liste:
        eid = _element(basis, e.ort)
        if eid is None:
            continue
        erg.geprueft.add(eid)
        if e.status == OK:
            continue
        r = e.reserve
        text = (f"Erde, Empfindlichkeit: kleinster Erdstrom {de(e.I_min_A, 0)} A, Ansprechwert "
                f"{de(e.I_an_A, 0)} A" if e.I_min_A else
                f"Erde, Empfindlichkeit: kein Erdstrom berechenbar")
        if r is not None:
            text += f" (Reserve {de(r, 2)})"
        erg.befunde.append(Befund(eid, e.stufe, e.status, EMPF, text))


def _ring(basis, dt_soll, ik_ergaenzen, ik_ersetzen, erg) -> None:
    rg = netz_ring.pruefe_ringlagen(basis, dt_soll=dt_soll, ik_ergaenzen=ik_ergaenzen,
                                    ik_ersetzen=ik_ersetzen)
    erg.pruefungen += [ZEIT, STROM]
    _meldungen_fehler(rg.meldungen, ZEIT, erg)
    if not rg.lagen:
        erg.nicht_geprueft.append("Ringlagen (keine Lage erzeugt)")
        return
    erg.lagen = [l.trennstelle for l in rg.lagen]
    for lage in rg.lagen:
        if lage.zeit is not None:
            _zeit(lage.netz, lage.zeit.pruefungen, ZEIT, dt_soll, erg, lage.trennstelle)
        if lage.strom is not None:
            U = lage.zeit.U_bezug_kV if lage.zeit is not None else None
            _strom(lage.netz, lage.strom.pruefungen, U, erg, lage.trennstelle)
