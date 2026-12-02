# Tool-Vorgabe: Unabhängige Gegenprüfung der Selektivität mit pandapower

Stand: 30.11.2026 | Gilt für `netz_gegenpruefung.py` und den Abschnitt „Unabhängige Gegenprüfung
(pandapower)“ in `tab_netz.py`

> **Einordnung:** Die Staffelprüfung des Tools (`netz_selektivitaet`, `netz_stromstaffel`) rechnet
> mit dem Ik an den Knoten und rechnet Ströme über Trafos selbst um. Die Gegenprüfung geht einen
> zweiten, unabhängigen Weg: pandapower rechnet für jeden Fehlerort den Strom durch **jeden**
> Wandler. Daraus folgt für jede Stufe die Auslösezeit und für jeden Fehler die Auslösefolge. So
> sieht die Gegenprüfung auch Ströme, die die Toolprüfung nicht betrachtet, z. B. die Rückspeisung
> eines Motors durch eine Leitung. pandapower ist optional (`python -m pip install pandapower`),
> ohne pandapower zeigt der Abschnitt nur einen Hinweis. Die exe braucht pandapower nicht.

## 1. Ablauf

1. **Nachbau des Netzes** in pandapower aus denselben Rohdaten: Einspeisung (Sk″ max/min, R/X),
   Trafo (Sn, uk, ukr, Bemessungsspannungen, Schaltgruppe), Leitung (L, R′ bzw. X′/tan φ, X′),
   Motor (Nennstrom und Anlaufstrom aus `calc_motor`, R/X wie in der Toolrechnung), Kupplung.
   Hilfsleitungen mit 1 µΩ zwischen Einspeisung und Knoten, Motorklemme und Knoten und als
   Kupplung, weil pandapower für Einspeisungen und Schalter keine Zweigströme liefert bzw. bei
   Schalterergebnissen abbricht (pandapower 3.5).
2. **Fehlerorte:** jeder Knoten und die Klemmen jedes Motors (hinter seinem Wandler).
3. **Ströme je Wandler:** Trafo OS/US-Seite, Leitung, Motorzuleitung, Einspeisung.
4. **Auslösezeit je Stufe:** UMZ fest (löst aus, wenn der Strom am Ende der Verzögerung über dem
   Ansprechwert liegt), AMZ nach IEC 60255-151 (eigene Tabelle, ein Test vergleicht mit dem Tool),
   Anregung bei 1,1 · Ip. Je Schutzort zählt die schnellste Stufe. Nur aktive Phasenstufen.
5. **Bewertung je Fehler:** Kette = Schutzorte im Versorgungspfad vom Fehler zur Quelle, der
   nächste zuerst (beim Trafo der lastseitige Wandler vor dem speiseseitigen).

| Ergebnis | Ampel |
|---|---|
| Der nächste Schutzort löst zuerst aus, der nächste Auslöser folgt mit ≥ Soll (0,30 s) | 🟢 |
| wie oben, Abstand zwischen Mindestwert (0,20 s) und Soll | 🟡 |
| Abstand unter dem Mindestwert, auch Gleichstand | 🔴 |
| ein Schutzort außerhalb des Pfades löst zuerst aus (Fehlauslösung, z. B. Rückspeisung) | 🔴 |
| der nächste Schutzort regt nicht an (Empfindlichkeit), ein anderer schaltet ab | 🔴 |
| niemand löst aus | 🔴 |

## 2. Fälle

**3-polig max:** c max, Sk″ max, K_T, mit Motoren. Der Motorbeitrag klingt ab. DIN EN 60909-0,
Abschnitt 13, Tabelle 4: Ausschaltwechselstrom I_b3M = μ · q · I″k3M (Gl. 102), Dauerstrom
I_k3M = 0 (Gl. 105). μ nach 9.1.1, Gl. (67), mit x = I″kM / IrM (Teilstrom des Motors beim
Fehler), q nach 9.1.2, Gl. (69), mit m = P_rM / p. Zwischen den Mindestschaltverzügen 0,02 / 0,05 /
0,10 / 0,25 s wird linear interpoliert (Norm 9.1.1). pandapower rechnet je Zeitpunkt mit
abgeklungenen Motoren (Anlaufstromverhältnis mal μ·q). Jede Stufe sieht den Strom zu ihrer
Verzögerung, mindestens 0,02 s.
- **Tool-Vorgabe:** Polpaarzahl p = 1, weil das Tool sie nicht kennt. Das gibt das größte q, also
  den langsamsten Abfall (vorsichtig). Fehlt Pn, gilt die Bemessungsscheinleistung als P_rM.
- **Wirkung im Referenznetz:** Ohne Abklingen würde L1 (Iph>> 600 A, 0,1 s) bei einem Fehler an K1
  durch die Rückspeisung von M1 (763 A) auslösen. Nach 0,1 s sind es nur noch rund 49 % davon. Test
  `test_abklingen_wirkt`.

**2-polig min:** c min, Sk″ min, ohne Motoren, Leiter bei der Endtemperatur der Toolrechnung
(`theta_e`, nur als Eingabe). pandapower kennzeichnet 2-polige Zweigergebnisse an Trafos als Beta
und rechnet sie nur mit der Übersetzung um. Deshalb: dreipolige Zweigströme (c min) und der größte
Leiterstrom aus der Phasendrehung φ zwischen Wandler und Fehlerort:

    I = I3 · max_k |sin(φ + k · 120°)|

ohne Trafo √3/2 · I3, über einen Dy-Trafo I3, über zwei Dy-Trafos wieder √3/2 · I3 (Herleitung
`tool_vorgabe_kurzschluss.md`, Abschnitt 12). Auf derselben Spannungsebene stimmt das mit
pandapower 2ph überein (Test).

## 3. Prüfung des Nachbaus

Ik an jedem Knoten gegen die Toolrechnung (`netz_kurzschluss`), 3-polig max mit Motoren und
2-polig min: in allen Beispielnetzen und allen Ringlagen höchstens 0,0002 % Abweichung (die
1-µΩ-Kupplung). Der Ausklapper im Tab zeigt den Vergleich für das aktuelle Netz.

## 4. Ergebnis in den Beispielnetzen (30.11.2026)

| Netz | Ist | nach dem Vorschlag |
|---|---|---|
| Referenznetz | 6 von 12 Fällen rot (z. B. K5: L2 Iph>> 600 A löst bei 1407 A gleichzeitig mit T2 aus) | alle 12 grün (Staffelvorschlag) |
| Netz mit niederohmiger Erdung | rot | alle 14 grün (Staffelvorschlag) |
| Ringnetz, jede Trennstellenlage, Ik „eingegeben“ | rot | alle drei Lagen mit je 12 Fällen grün (Ringvorschlag) |
| Ringnetz, jede Trennstellenlage, Ik „berechnet“ (Standard im Tab) | rot | rot in allen drei Lagen (K34 offen 4, L1 offen 6, L2 offen 2 von 12 Fällen), siehe unten |

Damit ist der Staffelvorschlag unabhängig bestätigt, der Ringvorschlag für eingegebene Ik.

**Ring mit berechneten Ik (Befund 01.12.2026).** Mit den je Lage berechneten Strömen ist die
I>>-Stromstaffelung in einzelnen Lagen nicht mehr wirksam (kleineres Ik-Gefälle). Die
Zeitkette wird länger: T1 (US) 1,40 s, T1 (OS) 1,70 s, aber der Netzbetreiber löst bei
1,20 s aus. Das Tool meldet das schon im Ringvorschlag („Kette passt nicht unter den Schutz des
Netzbetreibers“). Die Gegenprüfung bestätigt es unabhängig: an K2 löst E1 vor T1 (US) aus, an K3
bzw. K4 liegt L2 Iph> mit 1,10 s nur 0,10 s unter E1. Toolrechnung und Gegenprüfung stimmen also
überein. Das Beispielnetz ist mit E1 = 1,20 s für den Ring mit berechneten Ik nicht selektiv
einstellbar. Abhilfe ist eine Netzfrage (Absprache mit dem Netzbetreiber über die Zeit am
Übergabepunkt, weniger Staffelstufen), keine Rechenfrage. Ein Test hält beide Fälle fest.

## 5. Grenzen

- Nur Phasenfehler (3-polig max, 2-polig min). Erdfehler prüft der Abschnitt Erdfehler.
- 2-poliger Fehler mit laufenden Motoren: der Motorbeitrag klingt dort nicht ab (Gl. 106). Er zählt
  nicht zum Ik min und wird hier nicht betrachtet.
- Schalteigenzeit und Rückfallzeit stecken im Mindestabstand (0,20 s), nicht in der Zeit je Stufe.
- AMZ bei abklingendem Strom: Fixpunkt der Zeit statt Integration der Kennlinie.
- Ring: jede Trennstellenlage einzeln, kein geschlossener Ring. Generatoren: keine Prüfung.
- pandapower ist ein unabhängiges Programm, aber mit denselben Netzdaten und Einstellwerten. Falsche
  Eingangsdaten fallen hier nicht auf. Eine Gegenrechnung mit PowerFactory bräuchte Exportdateien
  oder eine Lizenz (Ausbau 2027).

## 6. Tests

`test_netz_gegenpruefung.py` (übersprungen ohne pandapower): Nachbau gegen die Toolrechnung, μ und
q, 2-poliger Faktor gegen pandapower 2ph, Zeiten gegen das Tool, Beispielnetze vor und nach den
Vorschlägen, gefundene Fehler (Motor-Rückspeisung, Empfindlichkeit), Wirkung des Abklingens,
Robustheit. UI: `test_tab_netz.py::test_gegenpruefung`.
