"""
netz_schutzrollen.py - Hauptschutz und Rolle jeder Schutzfunktion im Netz (Paket A, 30.11.2026)
Herstellerneutrales Schutz-Engineering-Tool | HSU Hamburg

Reines Python-Modul OHNE Streamlit (isoliert testbar).

Einstieg:
  ermittle(netz, adapter) -> RollenErgebnis
    .hauptschutz  je Betriebsmittel eine Zeile: Geraet, Hauptschutz, wie er im Netz wirkt,
                  Pruefung (z. B. 50-2-Fenster beim Motor)
    .funktionen   Inventur: jede Schutzfunktion der Rechenkerne mit Rolle und der Angabe, ob
                  und wie der Netz-Tab sie staffelt
    .meldungen    nur echte Probleme (Hauptschutz nicht wirksam)
  rolle_der_stufe(ergebnis, element, stufe) -> Rolle einer Adapter-Stufe (Spalte im Tab)

Warum das wichtig ist: Selektiv ist ein Netz nur, wenn jeder Fehler zuerst vom Hauptschutz des
betroffenen Betriebsmittels geklaert wird. Ein Differentialschutz (87T, 87L) loest nur bei Fehlern
zwischen seinen Wandlern aus und muss deshalb nicht gestaffelt werden. Ueberstromstufen (50/51)
sehen auch Fehler weiter hinten und muessen gegeneinander gestaffelt werden. Genau diese staffelt
der Netz-Tab. Hat ein Betriebsmittel keinen Differentialschutz, ist eine Ueberstromstufe selbst der
Hauptschutz (kleiner Trafo, Motor).

Woher die Rollen kommen ("Code ist die Wahrheit", keine eigene Fachrechnung):
  Trafo    87T ab Sn >= konstanten_trafo.Sn_min_87T (5 MVA, FNN-Leitfaden, calc_trafo.plausibilitaet).
           Darunter Buchholz + UMZ als Hauptschutz (ebd.). Die UMZ-Stufen fuehrt
           calc_trafo.reserveschutz sonst als Reserveschutz (UAMZ-PH 1/2).
  Leitung  Hauptschutz nach dem Geraet im Parametersatz: 87L beim 7SD5, 21 beim 7SA6
           (calc_leitung.geraeteempfehlung). Die UMZ-Stufe ist Reserve, im Netz "Ein: immer aktiv"
           (Entscheidung 17.11.2026, docs/tool_vorgabe_bedienung.md 3a).
  Motor    50-2 als Kurzschlussschutz (konstanten_motor.HERST["f_50_2"]), 49 als Ueberlastschutz,
           50-1 und 51 als Reserve (calc_motor.reserveschutz). Kein gueltiges 50-2-Fenster
           (1,6 x Anlaufstrom < 50-2 < Ik min 2-pol.) -> 87M noetig (calc_motor.bemessung_engineering).
  Die Inventur liest die Funktionen schutz_* der Rechenkerne aus. Eine neue Funktion in einem
  Rechenkern ohne Eintrag in _KATALOG faellt im Test auf.

Robustheit: Das Modul wirft nie. Fehlende Daten ergeben "–" und keine Meldung.
Herleitung und Entscheidungen: docs/tool_vorgabe_schutzrollen.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import calc_leitung
import calc_motor
import calc_trafo
import konstanten_leitung
import konstanten_motor
import konstanten_trafo
import netz_adapter
import netz_kurzschluss
from netz_modell import Netz
from netz_topologie import WARNUNG, Meldung
from utils import de

# ── Rollen ───────────────────────────────────────────────────────────────────
HAUPT = "Hauptschutz"
RESERVE = "Reserveschutz"
ERDE = "Erdfehlerschutz"
ZUSATZ = "Zusatzschutz"
OPTIONAL = "optional"
NB = "Vorgabe Netzbetreiber"

# ── Wie die Funktion im Netz-Tab behandelt wird ──────────────────────────────
NETZ_PHASE = "gestaffelt (Phasen)"
NETZ_ERDE = "gestaffelt (Erde)"
NETZ_ABSOLUT = "nicht gestaffelt: löst nur im eigenen Schutzbereich aus"
NETZ_ZONEN = "nicht gestaffelt: Zonenzeiten prüft der Netz-Tab nicht"
NETZ_NEIN = "nicht gestaffelt: kein Kurzschlussschutz"
NETZ_GRENZE = "feste Obergrenze der Staffelung"
NETZ_ERDSCHLUSS = "nicht gestaffelt: Erdschlusserfassung (isoliert/kompensiert)"
NETZ_KEINE_ERDE = "nicht gestaffelt: im Netz keine Erdstufe (siehe Erdfehler-Hinweise)"
# Relative Toleranz beim 50-2-Fenster: Der Motor-Tab setzt 50-2 = 1,6 x Anlauf, die Rechenkerne
# runden Primaerwerte auf 0,1 A (1202,8 A gegen 1,6 x 751,8 A = 1202,88 A). 0,01 % ist dieselbe Grenze.
_TOL = 1e-4

GERAET = {"trafo": "7UT613", "motor": "7SJ66"}

# Funktion (Name ohne "schutz_") -> (Anzeige, Standardrolle, Behandlung im Netz).
# Rollen, die vom Betriebsmittel abhaengen (87T, 21, 87L, 50/51), setzt _klassifiziere.
_KATALOG = {
    "trafo": {
        "87T": ("87T Differentialschutz", HAUPT, NETZ_ABSOLUT),
        "87N": ("87N Erdfehler-Differentialschutz", ERDE, NETZ_ABSOLUT),
        "5051_phase": ("50/51 UMZ Phase (I>, I>> OS und US)", RESERVE, NETZ_PHASE),
        "5051_erde": ("50N/51N Sternpunktstrom (IE>, IE>>)", ERDE, NETZ_ERDE),
        "U0": ("59N Verlagerungsspannung", ERDE, NETZ_ERDSCHLUSS),
        "49": ("49 Überlast (thermisch)", ZUSATZ, NETZ_NEIN),
        "46": ("46 Schieflast", ZUSATZ, NETZ_NEIN),
        "27_59": ("27/59 Unter-/Überspannung", ZUSATZ, NETZ_NEIN),
        "81": ("81 Frequenz", ZUSATZ, NETZ_NEIN),
        "24": ("24 Übererregung", ZUSATZ, NETZ_NEIN),
        "50BF": ("50BF Schalterversagerschutz", ZUSATZ,
                 "nicht gestaffelt: löst den vorgelagerten Schalter aus"),
    },
    "leitung": {
        "21": ("21 Distanzschutz", HAUPT, NETZ_ZONEN),
        "87L": ("87L Leitungsdifferentialschutz", HAUPT, NETZ_ABSOLUT),
        "67N": ("67N Erdstrom 3I0 (3I0>, 3I0>>, 3I0>>>)", ERDE, NETZ_ERDE),
        "85": ("85 Signalvergleich (Teleschutz)", ZUSATZ, "nicht gestaffelt: beschleunigt 21"),
        "5051": ("50/51 UMZ (Iph>, Iph>>)", RESERVE, NETZ_PHASE),
        "79": ("79 Automatische Wiedereinschaltung", ZUSATZ, NETZ_NEIN),
        "50BF": ("50BF Schalterversagerschutz", ZUSATZ,
                 "nicht gestaffelt: löst den vorgelagerten Schalter aus"),
        "68": ("68 Pendelsperre", ZUSATZ, NETZ_NEIN),
        "2759": ("27/59 Unter-/Überspannung", ZUSATZ, NETZ_NEIN),
        "81": ("81 Frequenz", ZUSATZ, NETZ_NEIN),
        "49": ("49 Überlast (thermisch)", ZUSATZ, NETZ_NEIN),
    },
    "motor": {
        "5051": ("50-2 Hochstromstufe (I>>)", HAUPT, NETZ_PHASE),
        "49": ("49 Überlast (thermisches Abbild)", HAUPT, NETZ_NEIN),
        "48": ("48 Anlaufzeitüberwachung", ZUSATZ, NETZ_NEIN),
        "66": ("66 Wiedereinschaltsperre", ZUSATZ, NETZ_NEIN),
        "51M": ("51M Blockierschutz (Load Jam)", ZUSATZ, NETZ_NEIN),
        "46": ("46 Schieflast", ZUSATZ, NETZ_NEIN),
        "37": ("37 Unterstrom", ZUSATZ, NETZ_NEIN),
        "50N51N": ("50N/51N Erdstrom (50N-1, 50N-2, 51N)", ERDE, NETZ_ERDE),
        "2759": ("27/59 Unter-/Überspannung", ZUSATZ, NETZ_NEIN),
        "47": ("47 Phasenfolge", ZUSATZ, NETZ_NEIN),
    },
}
_KERN = {"trafo": calc_trafo, "leitung": calc_leitung, "motor": calc_motor}

# Adapter-Stufen je Funktion (fuer die Spalte "Stufen im Netz")
_STUFEN = {
    ("trafo", "5051_phase"): ("I> OS", "I>> OS", "I> US", "I>> US"),
    ("trafo", "5051_erde"): ("IE>", "IE>>"),
    ("leitung", "5051"): ("Iph>", "Iph>>"),
    ("leitung", "67N"): ("3I0>", "3I0>>", "3I0>>>"),
    ("motor", "5051"): ("I>> (50-2)",),
    ("motor", "50N51N"): ("50N-1", "50N-2", "51N"),
}
_MOTOR_RESERVE = ("I> (50-1)", "Ip")


def funktionen_im_kern(typ: str) -> list:
    """Alle Funktionen schutz_* des Rechenkerns (Name ohne 'schutz_'), in Code-Reihenfolge."""
    kern = _KERN.get(typ)
    if kern is None:
        return []
    return [n[len("schutz_"):] for n in vars(kern) if n.startswith("schutz_")
            and callable(getattr(kern, n))]


# ── Datenklassen ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Funktion:
    element: str
    typ: str
    geraet: str
    funktion: str            # Anzeige, z. B. "87T Differentialschutz"
    rolle: str
    im_netz: str
    stufen: tuple = ()       # Adapter-Stufen dieser Funktion im Netz
    begruendung: str = ""


@dataclass(frozen=True)
class Hauptschutz:
    element: str
    name: str
    typ: str
    geraet: str
    hauptschutz: str         # z. B. "87T Differentialschutz"
    im_netz: str             # wie der Hauptschutz im Netz-Tab behandelt wird
    pruefung: str = "–"      # Ergebnis einer Pruefung oder Hinweis
    status: str = ""         # "", "OK", "Prüfen!"


@dataclass
class RollenErgebnis:
    hauptschutz: list = field(default_factory=list)
    funktionen: list = field(default_factory=list)
    meldungen: list = field(default_factory=list)
    stufenrolle: dict = field(default_factory=dict)   # (Element, Stufe) -> Rolle


# ── je Betriebsmittel ────────────────────────────────────────────────────────
def _zeile(eid, typ, geraet, schluessel, rolle=None, im_netz=None, begruendung="", stufen=None):
    name, r, n = _KATALOG[typ][schluessel]
    return Funktion(eid, typ, geraet, name, rolle or r, im_netz or n,
                    tuple(_STUFEN.get((typ, schluessel), ())) if stufen is None else tuple(stufen),
                    begruendung)


def _trafo(eid, e, p, netz, erg, erdstufen) -> None:
    geraet = GERAET["trafo"]
    Sn = p.get("Sn_MVA")
    gross = isinstance(Sn, (int, float)) and Sn >= konstanten_trafo.Sn_min_87T
    grenze = f"{de(konstanten_trafo.Sn_min_87T, 0)} MVA"
    zeilen = []
    if gross:
        zeilen.append(_zeile(eid, "trafo", geraet, "87T",
                             begruendung=f"Sn {de(Sn, 1)} MVA ≥ {grenze} (FNN-Leitfaden)"))
        zeilen.append(_zeile(eid, "trafo", geraet, "5051_phase",
                             begruendung="Reserve für 87T und für die Abgänge (UAMZ-PH 1/2)"))
        erg.hauptschutz.append(Hauptschutz(
            eid, e.name, "trafo", geraet, "87T Differentialschutz", NETZ_ABSOLUT,
            f"Sn {de(Sn, 1)} MVA ≥ {grenze}. Die UMZ-Stufen sind Reserve und werden gestaffelt."))
        for s in ("I> OS", "I>> OS", "I> US", "I>> US"):
            erg.stufenrolle[(eid, s)] = RESERVE
    else:
        sn_text = "Sn unbekannt" if Sn is None else f"Sn {de(Sn, 1)} MVA < {grenze}"
        zeilen.append(Funktion(eid, "trafo", geraet, "63 Buchholzschutz (Öltrafo)", HAUPT,
                               NETZ_ABSOLUT, (), f"{sn_text}: Buchholz + UMZ (FNN-Leitfaden). "
                                                "Im Tool nicht gerechnet"))
        zeilen.append(_zeile(eid, "trafo", geraet, "87T", rolle=OPTIONAL,
                             begruendung=f"{sn_text}: wirtschaftlich oft nicht vorgesehen"))
        zeilen.append(_zeile(eid, "trafo", geraet, "5051_phase", rolle=HAUPT,
                             begruendung="I>> OS ist der Kurzschlussschutz des Trafos, I> OS und "
                                         "die US-Stufen sind Reserve"))
        erg.hauptschutz.append(Hauptschutz(
            eid, e.name, "trafo", geraet, "Buchholz + UMZ (I>> OS)", NETZ_PHASE,
            f"{sn_text}: kein 87T. I>> OS muss Fehler im Trafo schnell klären und darf "
            f"Fehler hinter dem Trafo nicht sehen (Stromstaffelung)."))
        erg.stufenrolle[(eid, "I>> OS")] = HAUPT
        for s in ("I> OS", "I> US", "I>> US"):
            erg.stufenrolle[(eid, s)] = RESERVE
    # 87N: nur mit herausgefuehrtem Sternpunkt auf einer geerdeten Seite
    w = netz_kurzschluss.wicklungen(p.get("Schaltgruppe"))
    seiten = []
    if w is not None:
        for wicklung, kid in ((w[0], e.von), (w[1], e.nach)):
            if "n" in wicklung.lower() and netz_kurzschluss.geerdet(netz.knoten[kid]):
                seiten.append(kid)
    zeilen.append(_zeile(eid, "trafo", geraet, "87N",
                         rolle=ERDE if seiten else OPTIONAL,
                         begruendung=(f"Sternpunkt geerdet an {', '.join(seiten)}, "
                                      f"Sternpunktwandler nötig" if seiten else
                                      "kein geerdeter Sternpunkt, nicht anwendbar")))
    hat_erde = any(s.element == eid for s in erdstufen)
    zeilen.append(_zeile(eid, "trafo", geraet, "5051_erde",
                         im_netz=None if hat_erde else (NETZ_KEINE_ERDE if seiten else NETZ_ERDSCHLUSS)))
    for s in _STUFEN[("trafo", "5051_erde")]:
        erg.stufenrolle[(eid, s)] = ERDE
    erg.funktionen += zeilen


def _leitung(eid, e, p, netz, erg, erdstufen, stufen) -> None:
    geraet_lang = p.get("leitgeraet", konstanten_leitung.LEITGERAET_OPTIONEN[0])
    geraet = konstanten_leitung.LEITGERAET_KEY.get(geraet_lang, str(geraet_lang))
    diff = geraet == "7SD5"
    hinweis = ""
    if p.get("leitungsart"):              # ohne Angabe nimmt der Rechenkern "Freileitung" an
        try:
            hinweis = calc_leitung.geraeteempfehlung(p).get("hinweis", "")
        except Exception:
            hinweis = ""
    zeilen = []
    if diff:
        zeilen.append(_zeile(eid, "leitung", geraet, "87L", begruendung="Gerät 7SD5"))
        zeilen.append(_zeile(eid, "leitung", geraet, "21", rolle=RESERVE,
                             begruendung="im 7SD5 integrierte Reserve"))
        zeilen.append(_zeile(eid, "leitung", geraet, "85", rolle=OPTIONAL,
                             begruendung="nur für die Distanzreserve, beim 87L nicht nötig"))
        haupt, im_netz = "87L Leitungsdifferentialschutz", NETZ_ABSOLUT
        text = "Wirkt nur zwischen den beiden Leitungsenden. Die UMZ-Stufe ist Reserve."
    else:
        zeilen.append(_zeile(eid, "leitung", geraet, "21", begruendung="Gerät 7SA6"))
        zeilen.append(_zeile(eid, "leitung", geraet, "85",
                             begruendung="beschleunigt 21 über einen Signalweg"))
        zeilen.append(_zeile(eid, "leitung", geraet, "87L", rolle=OPTIONAL,
                             begruendung="nicht im 7SA6, dafür Gerät 7SD5 wählen"))
        haupt, im_netz = "21 Distanzschutz", NETZ_ZONEN
        text = ("Zone 1 löst unverzögert aus, die Zeiten der Zonen 2 und 3 staffelt der Netz-Tab "
                "nicht (nur die UMZ-Reserve).")
    umz = [s for s in stufen if s.element == eid and s.stufe in ("Iph>", "Iph>>")]
    betriebsart = p.get("uebs_betriebsart", "")
    if not umz or not all(s.aktiv for s in umz):
        im_netz_umz = "nicht gestaffelt: Not-UMZ ausgeschaltet"
    elif any(s.hinweis for s in umz):         # aktiv, aber nicht "Ein: immer aktiv" (Adapter)
        im_netz_umz = "gestaffelt (Phasen), wirkt aber nur bei Spannungsausfall"
    else:
        im_netz_umz = NETZ_PHASE
    zeilen.append(_zeile(eid, "leitung", geraet, "5051", im_netz=im_netz_umz,
                         begruendung=f"Betriebsart {betriebsart or 'Werksvorgabe'}"))
    hat_erde = any(s.element == eid for s in erdstufen)
    geerdet = any(netz_kurzschluss.geerdet(netz.knoten[k]) for k in (e.von, e.nach)
                  if k in netz.knoten)
    zeilen.append(_zeile(eid, "leitung", geraet, "67N",
                         im_netz=None if hat_erde else (NETZ_KEINE_ERDE if geerdet
                                                        else NETZ_ERDSCHLUSS)))
    erg.hauptschutz.append(Hauptschutz(eid, e.name, "leitung", geraet, haupt, im_netz,
                                       (text + (" " + hinweis if hinweis else "")).strip(),
                                       "Hinweis" if hinweis else ""))
    for s in ("Iph>", "Iph>>"):
        erg.stufenrolle[(eid, s)] = RESERVE
    for s in _STUFEN[("leitung", "67N")]:
        erg.stufenrolle[(eid, s)] = ERDE
    erg.funktionen += zeilen


def _motor(eid, e, p, netz, erg, erdstufen, stufen) -> None:
    geraet = GERAET["motor"]
    s502 = next((s for s in stufen if s.element == eid and s.stufe == "I>> (50-2)"), None)
    I_anl = netz_adapter.anlaufstrom_A(p)
    k = netz.knoten.get(e.von)
    ik_min = None if k is None or k.Ik_min_kA is None else k.Ik_min_kA * 1000.0
    unten = None if I_anl is None else konstanten_motor.f_50_2_Anlauf_Sicherheit * I_anl
    fak = de(konstanten_motor.f_50_2_Anlauf_Sicherheit, 1)
    status, pruefung = "", "–"
    if s502 is not None and unten is not None and ik_min is not None:
        I = s502.I_prim_A
        if unten >= ik_min * (1.0 - _TOL):
            status = "Prüfen!"
            pruefung = (f"Kein 50-2-Fenster: {fak} × Anlauf {de(unten, 0)} A ≥ {netz_kurzschluss.IK_MIN} "
                        f"{de(ik_min, 0)} A an {e.von}. 50-2 kann Anlauf und Kurzschluss nicht "
                        f"trennen, Motordifferentialschutz 87M nötig (nicht im 7SJ66).")
        elif I < unten * (1.0 - _TOL):
            status = "Prüfen!"
            pruefung = (f"50-2 {de(I, 0)} A liegt unter {fak} × Anlauf ({de(unten, 0)} A): "
                        f"löst im Anlauf aus.")
        elif I > ik_min * (1.0 + _TOL):
            status = "Prüfen!"
            pruefung = (f"50-2 {de(I, 0)} A liegt über {netz_kurzschluss.IK_MIN} an {e.von} "
                        f"({de(ik_min, 0)} A): erfasst den kleinsten Kurzschluss nicht.")
        else:
            status = "OK"
            pruefung = (f"50-2 {de(I, 0)} A liegt zwischen {fak} × Anlauf ({de(unten, 0)} A) "
                        f"und {netz_kurzschluss.IK_MIN} an {e.von} ({de(ik_min, 0)} A).")
    elif s502 is not None:
        fehlt = "Anlaufstrom" if unten is None else f"{netz_kurzschluss.IK_MIN} an {e.von}"
        pruefung = f"50-2-Fenster nicht prüfbar, es fehlt {fehlt}."
    erg.hauptschutz.append(Hauptschutz(eid, e.name, "motor", geraet,
                                       "50-2 Hochstromstufe + 49 Überlast", NETZ_PHASE,
                                       pruefung, status))
    if status == "Prüfen!" and (unten >= ik_min * (1.0 - _TOL)
                                or s502.I_prim_A > ik_min * (1.0 + _TOL)):
        # 50-2 unter dem Anlaufstrom meldet schon die Stromstaffelung, hier nur der Rest
        erg.meldungen.append(Meldung(WARNUNG, f"{eid}: Hauptschutz nicht wirksam. {pruefung}",
                                     (eid,)))
    zeilen = [_zeile(eid, "motor", geraet, "5051",
                     begruendung="Kurzschlussschutz, unverzögert"),
              Funktion(eid, "motor", geraet, "50-1 / 51 UMZ und AMZ (I>, Ip)", RESERVE, NETZ_PHASE,
                       _MOTOR_RESERVE, "Reserve für 50-2 (calc_motor.reserveschutz)"),
              _zeile(eid, "motor", geraet, "49", begruendung="Überlastschutz des Motors")]
    hat_erde = any(s.element == eid for s in erdstufen)
    geerdet = k is not None and netz_kurzschluss.geerdet(k)
    zeilen.append(_zeile(eid, "motor", geraet, "50N51N",
                         im_netz=None if hat_erde else (NETZ_KEINE_ERDE if geerdet
                                                        else NETZ_ERDSCHLUSS)))
    erg.stufenrolle[(eid, "I>> (50-2)")] = HAUPT
    for s in _MOTOR_RESERVE:
        erg.stufenrolle[(eid, s)] = RESERVE
    for s in _STUFEN[("motor", "50N51N")]:
        erg.stufenrolle[(eid, s)] = ERDE
    erg.funktionen += zeilen


def _weitere(eid, typ, geraet, erg) -> None:
    """Alle uebrigen Funktionen des Rechenkerns (Zusatzschutz), damit die Inventur vollstaendig ist."""
    da = {f.funktion for f in erg.funktionen if f.element == eid}
    for name in funktionen_im_kern(typ):
        eintrag = _KATALOG[typ].get(name)
        if eintrag is None or eintrag[0] in da:
            continue
        if typ == "leitung" and name in ("87L", "85", "21"):
            continue                       # gehoeren zum anderen Geraet (oben entschieden)
        erg.funktionen.append(_zeile(eid, typ, geraet, name))


# ── Einstieg ─────────────────────────────────────────────────────────────────
def ermittle(netz: Netz, adapter=None) -> RollenErgebnis:
    """Rollen fuer alle eingeschalteten Elemente mit Parametersatz. Wirft nie."""
    erg = RollenErgebnis()
    try:
        ad = adapter if adapter is not None else netz_adapter.erzeuge_schutzstufen(netz)
        stufen, erdstufen = list(ad.stufen), list(ad.erdstufen)
        ad.p_voll.get                       # Form pruefen, bevor gerechnet wird
    except Exception:
        return erg
    for eid, e in sorted(netz.elemente.items()):
        try:
            if e.zustand != "ein":
                continue
            if e.typ == "einspeisung":
                if any(s.element == eid for s in stufen):
                    erg.hauptschutz.append(Hauptschutz(eid, e.name, "einspeisung", "Netzbetreiber",
                                                       "Schutz am Übergabepunkt (I> NB)", NETZ_GRENZE,
                                                       "Vom Netzbetreiber vorgegeben, nicht verstellbar."))
                    erg.funktionen.append(Funktion(eid, "einspeisung", "Netzbetreiber",
                                                   "I> NB am Übergabepunkt", NB, NETZ_GRENZE, ("I> NB",)))
                    erg.stufenrolle[(eid, "I> NB")] = NB
                continue
            p = ad.p_voll.get(eid)
            if p is None or e.typ not in _KATALOG:
                continue
            if not any(s.element == eid for s in stufen):
                continue                   # ohne Stufen (fehlende Pflichtfelder) keine Aussage
            if e.typ == "trafo":
                _trafo(eid, e, p, netz, erg, erdstufen)
                geraet = GERAET["trafo"]
            elif e.typ == "leitung":
                _leitung(eid, e, p, netz, erg, erdstufen, stufen)
                geraet = erg.hauptschutz[-1].geraet
            else:
                _motor(eid, e, p, netz, erg, erdstufen, stufen)
                geraet = GERAET["motor"]
            _weitere(eid, e.typ, geraet, erg)
        except Exception:
            continue
    vorhanden = {(s.element, s.stufe) for s in stufen + erdstufen}
    erg.funktionen = [Funktion(f.element, f.typ, f.geraet, f.funktion, f.rolle, f.im_netz,
                               tuple(x for x in f.stufen if (f.element, x) in vorhanden),
                               f.begruendung) for f in erg.funktionen]
    return erg


def rolle_der_stufe(ergebnis: RollenErgebnis, element: str, stufe: str) -> str:
    """Rolle einer Adapter-Stufe, '–' wenn unbekannt."""
    return ergebnis.stufenrolle.get((element, stufe), "–")
