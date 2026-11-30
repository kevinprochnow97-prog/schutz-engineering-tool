# Tool-Vorgabe: Hauptschutz und Rolle der Schutzfunktionen

Stand: 30.11.2026 | Gilt für `netz_schutzrollen.py` und im Netz-Tab für die Spalte „Rolle“, die
Tabelle „Hauptschutz je Betriebsmittel“ und den Ausklapper „Alle Schutzfunktionen der Tabs“
im Abschnitt „Schutzstufen aus den Betriebsmittel-Tabs“

> **Einordnung:** Das Modul **rechnet nichts Neues**. Es ordnet die Funktionen, die die Rechenkerne
> der Tabs schon kennen, einer Rolle zu und sagt, ob der Netz-Tab sie staffelt. Die Regeln stammen
> aus den Rechenkernen selbst (Fundstellen unten). Einzige eigene Prüfung ist das 50-2-Fenster des
> Motors mit dem Ik″ min 2-pol. des Knotens.

## 1. Anlass (Kevin, 30.11.2026)

- Erkennbar machen, welcher Schutz der Hauptschutz eines Betriebsmittels ist.
- Klären, warum der Netz-Tab bisher nur UMZ und AMZ übernimmt.
- Ein im Tab vorkonfiguriertes Betriebsmittel soll im Netz so ankommen, wie der Tab es vorgibt.

Zum dritten Punkt: Das gilt schon. Beim Anlegen übernimmt das Element den Parametersatz des Tabs
(`tab_netz._p_aus_tab`), der Adapter ruft dieselben Rechenkerne auf (`netz_adapter`). Nur UN, Ik und
Sternpunkt kommen immer vom Knoten („der Knoten ist die Wahrheit“). Weichen sie vom Tab ab, rechnet
der Kern mit den Knotenwerten.

## 2. Grundsatz

Ein Netz ist selektiv, wenn jeder Fehler zuerst vom **Hauptschutz** des betroffenen Betriebsmittels
geklärt wird. Danach gibt es zwei Arten von Schutz:

| Art | Beispiele | Im Netz |
|---|---|---|
| löst nur im eigenen Schutzbereich aus (absolut selektiv) | 87T, 87L, 87N, Buchholz | nicht gestaffelt, keine Zeitreserve nötig |
| sieht auch Fehler weiter hinten (relativ selektiv) | 50/51, 50N/51N, 67N, 21 | muss gestaffelt werden |

Hat ein Betriebsmittel keinen Differentialschutz, ist eine Überstromstufe selbst der Hauptschutz.

## 3. Regeln je Betriebsmittel

| Betriebsmittel | Hauptschutz | Reserve (gestaffelt) | Fundstelle |
|---|---|---|---|
| Trafo, Sn ≥ 5 MVA | 87T | I>, I>> OS und US | `konstanten_trafo.Sn_min_87T`, `calc_trafo.plausibilitaet` (FNN-Leitfaden), `calc_trafo.reserveschutz` (UAMZ-PH 1/2) |
| Trafo, Sn < 5 MVA | Buchholz + UMZ, davon **I>> OS** als Kurzschlussschutz | I> OS, I> US, I>> US | ebd. („unter 5 MVA oft nur Buchholz + UMZ“) |
| Leitung, Gerät 7SA6 | 21 Distanzschutz | Iph>, Iph>> (Not-UMZ, im Netz „Ein: immer aktiv“) | `calc_leitung.geraeteempfehlung`, Entscheidung 17.11.2026 |
| Leitung, Gerät 7SD5 | 87L | 21 im Gerät, Iph>, Iph>> | ebd. |
| Motor (7SJ66) | 50-2 (Kurzschluss) und 49 (Überlast) | 50-1, 51 | `konstanten_motor.HERST["f_50_2"]`, `calc_motor.reserveschutz` |
| Netzeinspeisung | Schutz des Netzbetreibers (I> NB) | – | feste Obergrenze der Staffelung |

Erdstufen (50N/51N, 67N, IE>) sind „Erdfehlerschutz“ und werden im Abschnitt Erdfehler gestaffelt,
wenn der Adapter sie erzeugt. 87N ist nur mit herausgeführtem Sternpunkt auf einer geerdeten Seite
anwendbar. Alle übrigen Funktionen der Rechenkerne (49, 46, 24, 27/59, 81, 79, 68, 48, 66, 51M, 37,
47, 50BF, 59N) sind „Zusatzschutz“ und werden nicht gestaffelt. Ihre Werte bleiben wie im Tab.

Die Funktion des nicht gewählten Leitungsgeräts steht als „optional“ in der Inventur (87L beim
7SA6, 85 beim 7SD5), damit jede Funktion des Rechenkerns genau einmal erscheint.

## 4. Prüfung des Hauptschutzes

**Motor, 50-2-Fenster** (Auslegungsregel des Motor-Tabs, `calc_motor.bemessung_engineering`):

    1,6 · I_Anlauf  ≤  50-2  ≤  Ik″ min 2-pol. am Anschlussknoten

| Ergebnis | Anzeige | Meldung |
|---|---|---|
| im Fenster | 🟢 | – |
| unter 1,6 · I_Anlauf | 🔴 „löst im Anlauf aus“ | keine eigene, meldet schon die Stromstaffelung |
| über Ik″ min 2-pol. | 🔴 „erfasst den kleinsten Kurzschluss nicht“ | Warnung |
| 1,6 · I_Anlauf ≥ Ik″ min 2-pol. (kein Fenster) | 🔴 „87M nötig (nicht im 7SJ66)“ | Warnung |
| Ik min am Knoten fehlt | „nicht prüfbar“ | – |

Toleranz 0,01 %: Der Motor-Tab setzt 50-2 genau auf 1,6 · I_Anlauf, die Rechenkerne runden
Primärwerte auf 0,1 A. **Befund:** Der Adapter gibt den Ik min des Knotens nicht an den
Motor-Rechenkern weiter (`Ik_2pol_min_kA` fehlt in `baue_p_voll`). Die Stufenwerte ändert das nicht,
deshalb prüft dieses Modul das Fenster selbst mit dem Knotenwert.

**Leitung mit 21 als Hauptschutz:** Hinweis, dass die Zonenzeiten (Z2, Z3) nicht gestaffelt werden,
nur die UMZ-Reserve. Der Hinweis „kurze Leitung, 87L robuster“ aus `calc_leitung.geraeteempfehlung`
erscheint nur, wenn die Leitungsart im Parametersatz steht. Ohne Angabe nimmt der Rechenkern
„Freileitung“ an, und die Kabel der Beispielnetze würden falsch als Freileitung bezeichnet.

## 5. Ergebnis im Referenznetz (`industrie_10kV.json`)

| Element | Gerät | Hauptschutz | Prüfung |
|---|---|---|---|
| E1 | Netzbetreiber | I> NB | feste Obergrenze |
| L1, L2 | 7SA6 | 21 Distanzschutz | Zonenzeiten nicht gestaffelt |
| M1 | 7SJ66 | 50-2 + 49 | 🟢 50-2 1204 A zwischen 1203 A und 6800 A |
| T1 | 7UT613 | 87T (20 MVA) | UMZ ist Reserve |
| T2 | 7UT613 | Buchholz + UMZ (1,6 MVA), I>> OS | UMZ ist Hauptschutz |

## 6. Offene Fragen an Kevin

1. Haben die Kabelabgänge im Industrienetz real einen Distanz- oder Differentialschutz, oder reine
   UMZ-Geräte (z. B. 7SJ)? Bei reinen UMZ-Geräten wäre die UMZ-Stufe der Hauptschutz, das Tool
   müsste dafür eine Geräteauswahl „UMZ“ an der Leitung bekommen (kleiner Umbau).
2. Soll der Netz-Tab die Zonenzeiten des Distanzschutzes mitstaffeln? Fachlich sinnvoll, aber
   eigener Baustein (Impedanzen statt Ströme). Vorschlag: Ausbau 2027.

## 7. Tests

`test_netz_schutzrollen.py`: Inventur vollständig gegen die Rechenkerne, Referenznetz, Grenze
5 MVA, Leitungsgeräte und Betriebsarten, alle Fälle des 50-2-Fensters, Erdstufen je Sternpunkt,
jede Adapter-Stufe hat eine Rolle, Robustheit. UI: `test_tab_netz.py::test_beispielnetz`.
