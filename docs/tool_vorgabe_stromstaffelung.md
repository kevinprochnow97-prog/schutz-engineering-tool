# Tool-Vorgabe: Stromstaffelung der I>>-Stufen und Umrechnung über Transformatoren

Stand: 11.11.2026 (überarbeitet nach Review) | Gilt für `konstanten_netz.py`, `netz_umrechnung.py` und `netz_stromstaffel.py`

> **Einordnung:** Alles in diesem Dokument ist eine **Tool-Vorgabe**. Keine der Regeln ist
> eine Werksvoreinstellung eines Geräts. Die Herleitungen sind eigene Rechnungen, die
> durch Tests abgesichert sind. Ein Literaturbeleg ist vor einer Verwendung in der
> Ausarbeitung zu ergänzen (Abschnitt 7).

## 1. Ansatz im Überblick

Der Staffelvorschlag läuft in drei Schritten, jeweils von der Last zur Quelle:

1. **Strom:** Jede I>>-Stufe bekommt einen Ansprechwert über dem Strom, den die nächste
   Station noch führt (Abschnitt 2).
2. **Zeit:** Mit diesen Ansprechwerten werden die Zeiten gestaffelt
   (`netz_selektivitaet.staffelvorschlag`, siehe `tool_vorgabe_staffelabstand.md`).
3. **Gegenprüfung:** Zeit (Ampel je Paar), Stromstaffel und Empfindlichkeit (Abschnitt 4).

Die Reihenfolge ist fachlich zwingend. Die Zeitstufe einer I>>-Stufe hängt davon ab, bei
welchen Strömen sie anregt, und das legt erst der Ansprechwert fest.

## 2. Regel der Stromstaffelung

Für die I>>-Stufe eines Schutzortes O mit der nächsten Station u darunter:

    I>>(O)  ≥  k_S · I_Bezug(u)          mit k_S = 1,2

Gibt es mehrere Stationen darunter, gilt der größte Wert. Ströme werden vor dem Vergleich
auf die Bezugsspannung umgerechnet (`auf_bezug`).

### 2.1 Bezugsstrom I_Bezug(u)

| Fall | Bezugsstrom | Begründung |
|---|---|---|
| u liegt vor einer Leitung oder einem Trafo, Ik max am Knoten **hinter** u bekannt | Ik max dieses Knotens, gelesen am Messort von O (Abschnitt 3) | Reine Stromstaffelung: O darf bei keinem Fehler hinter u ansprechen. |
| u ist ein Motor | max(I>> des Motors, Anlaufstrom) | Hinter einem Motor gibt es keinen Knoten. Die Leitung darüber darf beim Anlauf nicht auslösen. |
| Ik max hinter u fehlt | I>> von u | Ersatz, damit O im Bereich von I>>(u) die Zeitstaffelung von u abwartet. Dazu gibt es einen Hinweis. |

„Hinter u“ heißt: der Knoten auf der Lastseite des Elements. Beim speiseseitigen Schutzort
einer Leitung ist das ihr Gegenknoten, bei der OS-Seite eines Trafos die US-Sammelschiene.
Beim lastseitigen Schutzort eines Trafos ist es die Sammelschiene selbst, weil die Abgänge
dahinter eigene Elemente sind.

### 2.2 Drei Schutzregeln für den Wert

- **Nie absenken.** Der Vorschlag hebt einen Wert nur an. Liegt der Tab-Wert schon über
  k_S · I_Bezug, bleibt er (Status „bleibt“). Einschaltstrom, Anlauf und Wandlerfehler sind
  in den Betriebsmittel-Tabs berücksichtigt und dürfen nicht unterlaufen werden.
- **Aufrunden.** Der Faktor (x IN) wird auf das Raster 0,01 **aufgerundet**
  (`konstanten_netz.Raster_Faktor`). Ein zu kleiner Wert wäre unselektiv.
- **Wirksamkeit.** Ist k_S · I_Bezug größer als Ik max am eigenen Messort, kann die Stufe nie
  ansprechen. Der Wert bleibt dann unverändert, die Stufe wird wie eine Zeitstufe gestaffelt
  und es gibt einen Hinweis. Typisch ist das bei kurzen Kabeln, wo sich Ik zwischen Anfang und
  Ende kaum ändert.
- **Einstellbereich.** Liegt der nötige Faktor über dem Reglerbereich des Betriebsmittel-Tabs
  (`konstanten_netz.Faktor_max`: Leitung Iph>> bis 10 × IN, Trafo I>> US bis 12 × IN), bleibt
  der Wert ebenfalls unverändert und die Stufe wird zeitgestaffelt (Status „nicht einstellbar“).
  Für I>> OS des Trafos gibt es keine Grenze, weil die Automatik im Trafo-Tab selbst darüber
  hinausgeht (T2 im Referenznetz: 18,19 × IN).
- **Anlaufgrenze gilt immer.** Ist der größte nötige Wert nicht wirksam oder nicht einstellbar,
  wird trotzdem bis zur Anlaufgrenze eines Motors darunter angehoben. Sie lässt sich nicht über
  die Zeit lösen, weil ein Anlauf länger dauert als jede Staffelzeit.
- **Der Wert im Netz zählt.** Erfüllt der vorhandene Wert die Regel bereits, bleibt er, egal wie
  er zustande kam.

### 2.3 Zahlenwerte

| Größe | Konstante | Wert | Herkunft |
|---|---|---|---|
| Sicherheitsfaktor | `k_S_Strom` | 1,20 | Gleicher Wert wie `konstanten_trafo.k_S_IGG` (Trafo-Tab, I>> bezüglich Ik max der nachgelagerten Station). Ein Test prüft die Gleichheit. |
| Raster Faktor | `Raster_Faktor` | 0,01 | Tool-Vorgabe, gleiche Rundung wie die Trafo-Empfehlung. |
| Empfindlichkeit | `gamma_Reserve` | 1,50 | Gleicher Wert wie `konstanten_trafo.gamma_Ikmin` und `calc_leitung`. Ein Test prüft die Gleichheit. |

## 3. Umrechnung über Transformatoren

Ein Strom am Fehlerknoten wird als Strom am Messort des Schutzes gelesen. Je Trafo zwischen
beiden Punkten gilt (Strom fließt vom Fehler Richtung Quelle, also von der US- zur OS-Seite):

    I_OS = I_US · (UN_US / UN_OS) · f_Stufensteller · f_Schaltgruppe

Leitungen und Kupplungen ändern den Strom nicht. Mehrere Trafos in Reihe multiplizieren
ihre Faktoren.

### 3.1 Übersetzung

Verhältnis der **Knoten**-Nennspannungen (nicht der Typenschildwerte), damit das Modell eine
einzige Wahrheit bleibt.

### 3.2 Stufensteller

Tool-Vorgabe: Der Stufensteller sitzt auf der **OS-Wicklung**, Mittelstellung ist die
Nennübersetzung, der Stellbereich ist ±s (Element-Parameter `Stufensteller_pm`).
Hat die OS-Wicklung (1 + x) mal die Windungen, ist der OS-Strom 1/(1 + x) mal so groß.

| Fall | Stufenstellerlage | Faktor | Bei s = 16 % |
|---|---|---|---|
| Ik max (nach oben abgrenzen) | x = −s | 1 / (1 − s) | 1,190 |
| Ik min (Empfindlichkeit) | x = +s | 1 / (1 + s) | 0,862 |

Je Fall gilt die ungünstigste Lage. Fehlt der Parameter oder ist er ungültig, gilt Faktor 1
mit Hinweis.

### 3.3 Schaltgruppe beim zweipoligen Fehler

Per Tool-Vorgabe ist **Ik min an einem Knoten der kleinste zweipolige Kurzschlussstrom**
(so im Referenznetz und in `calc_motor`), **Ik max der dreipolige**.

Bei einem Wechsel zwischen Dreieck und Stern verteilt sich ein zweipoliger Fehler auf der
anderen Seite im Verhältnis 1 : ½ : ½ auf die Leiter. Der **größte** Leiterstrom ist

    I_max,Leiter = (2/√3) · Ik2 / ü  =  1,155 · Ik2 / ü

Das ist genau der Wert des dreipoligen Fehlers, wenn Ik2 = (√3/2) · Ik3 gilt. Der Test
`test_schaltgruppe_zweipolig_gegen_wicklungsrechnung` rechnet das unabhängig aus den
Wicklungsströmen nach, für Dy (Fehler auf der Sternseite) und Yd (Fehler auf der
Dreieckseite).

| Schaltgruppe (Beispiele) | Wechsel D/Y | Faktor zweipolig | Faktor dreipolig |
|---|---|---|---|
| Dyn5, Dyn11, Yd5, YNd5, YNd11, Yd11 | ja | 2/√3 = 1,155 | 1 |
| Yyn0, YNyn0, Dd0 | nein | 1 | 1 |
| Yzn5, Yzn11 | nein (Zickzack wie Stern) | 1 | 1 |

Gemessen wird dreiphasig, maßgebend ist der größte Leiterstrom. Ist die Schaltgruppe nicht
lesbar, gilt Faktor 1 (ohne Zuschlag, das ist für die Empfindlichkeit die vorsichtige Seite)
mit Hinweis.

**Wo der Faktor wirkt:** Der I>>-Vorschlag arbeitet mit Ik max, also dreipolig, und nutzt
deshalb **Übersetzung und Stufensteller**. Der Schaltgruppenfaktor 2/√3 geht in die
**Empfindlichkeit** ein (Abschnitt 4), weil dort mit Ik min zweipolig gerechnet wird.

### 3.4 Stufenstellerlage in der Zeitprüfung

Zwischen zwei Messorten mit einem Stufensteller dazwischen (z. B. T1 (US) und T1 (OS)) ist
das Stromverhältnis nicht fest. Der Strom am oberen Messort ist f-mal der Strom am unteren,
zusätzlich zur Nennübersetzung, mit f zwischen 1/(1 + s) und 1/(1 − s) (bei s = 16 % also
0,862 bis 1,190, Funktion `netz_umrechnung.tap_spanne`).

- **Zeitprüfung** (`pruefe_paar`): Je Paar wird in der Nennlage und in beiden Extremlagen
  geprüft, es gilt das schlechteste Ergebnis. Eine obere Stufe mit Ansprechwert I regt in der
  Lage f schon bei I/f unten an.
- **Zeitvorschlag** (`_zeit_fuer_stufe`): Die Zeit muss in allen drei Lagen passen. Der Text
  „Bestimmt durch“ nennt die Lage, die den Wert bestimmt hat.
- **Lücken** der Ansprechwerte (oben regt an, unten noch nicht) zählen nur in der Nennlage.
  In den Extremlagen sind sie eine Folge der Stufenstellerlage und werden nicht bewertet.
- Ohne Stufensteller oder ohne Trafo zwischen den Messorten ändert sich nichts.

Der I>>-Vorschlag und die Zeitprüfung sind damit konsistent: Der Vorschlag hält I>> OS auch bei
−16 % um k_S über Ik max der US-Sammelschiene, die Zeitprüfung bestätigt das in der Extremlage.

## 4. Gegenprüfung

| Prüfung | Bedingung | Ampel |
|---|---|---|
| Stromstaffel | I>> oben ≥ k_S · I_Bezug der nächsten Station | grün. Gelb, wenn nicht erfüllt (dann nur über die Zeit selektiv, bei zu kleinem Ik-Gefälle mit entsprechendem Text). Rot nur, wenn der Wert unter dem Anlaufstrom des Motors darunter liegt (die Stufe würde beim Anlauf auslösen). |
| Empfindlichkeit | Ik min hinter der nächsten Station (zweipolig, über Trafos) ≥ γ · kleinster Ansprechwert oben | grün ab γ = 1,5, gelb zwischen 1 und γ, rot darunter |

Beim Motor als nächster Station gilt Ik min an seinem Anschlussknoten (die Station darüber muss
einen Fehler am Motoranschluss sehen). Fehlt Ik min an einem Knoten, entfällt die Zeile und es
gibt einen Hinweis.

## 5. Ergebnis im Referenznetz „Industrie 10 kV“

Bezugsspannung 10 kV, Werksvoreinstellungen aus den Tabs. Einzige Abweichung davon: M1 I>> (50-2) steht im
Referenznetz auf 8,81 × IN (1204 A), siehe Prüfpunkt 4. Stand 25.11.2026: Handwerte Ik max mit
Motorbeitrag (K1 15,9, K2 11,1, K3 10,2, K4 8,5, K5 35,4 kA).

| Stufe | Bisher | Bezug | k_S · Bezug | Vorschlag | Status |
|---|---|---|---|---|---|
| L1 Iph>> | 600 A | M1: max(I>> 1204 A, Anlauf 752 A) = 1204 A | 1445 A | 4,82 × IN = 1446 A | angehoben |
| L2 Iph>> | 600 A | Ik max K5 35,4 kA über T2 = 1416 A | 1699 A | 5,67 × IN = 1701 A | angehoben |
| T2 I>> OS | 1699 A | wie L2 | 1699 A | 1699 A | bleibt |
| T1 I>> OS | 1211 A | Ik max K2 11,1 kA über T1 mit −16 % = 1201 A bei 110 kV | 1442 A bei 110 kV | 13,74 × IN = 1442 A | angehoben |
| T1 I>> US | 8083 A | Ik max K3 10,2 kA | 12 240 A über Ik max K2 (11 100 A) | 8083 A | nicht wirksam |

Wirkung auf die Zeiten: T1 (OS) braucht 1,0 s statt 1,7 s. Der Abstand zum Netzbetreiber
(1,2 s) beträgt 0,2 s (gelb, über dem Mindestwert) statt −0,5 s (rot). Der volle Soll-
abstand von 0,3 s wird damit noch nicht erreicht.

## 6. Grenzen dieses Stands

- Nur Phasenstufen 50/51. Erdfehlerstufen werden nicht gestaffelt.
- Die Stufenstellerlage wirkt in der Zeitprüfung als Spanne (Abschnitt 3.4). Eine Lage zwischen
  den Extremen wird nicht einzeln geprüft, Nennlage und beide Extremlagen genügen für UMZ.
- Ik am Knoten ist ein Eingabewert. Rückspeisung durch Motoren und Generatoren ist darin
  nicht getrennt ausgewiesen. Generatoren werden in der Staffelung noch nicht berücksichtigt.
- Messung dreiphasig angenommen. Bei Wandlern in nur zwei Phasen kann der größte Leiterstrom
  unbeobachtet bleiben.
- Der Einschaltstrom des Trafos wird nicht für die Stationen darüber nachgerechnet. Er
  steckt nur im Tab-Wert der I>>-Stufe des Trafos selbst.
- Der Vorschlag hebt nur an. Ein Tab-Wert, der höher ist als nötig, wird nicht auf Empfindlichkeit
  optimiert.

## 7. Offene Prüfpunkte („Code ist die Wahrheit“)

| Nr. | Was prüfen | Wo |
|---|---|---|
| 1 | Sitz des Stufenstellers auf der OS-Wicklung (Tool-Vorgabe). Bei Stufensteller auf der US-Seite kehrt sich der Faktor um. | Typenschild und Datenblatt der eingesetzten Trafos |
| 2 | Faktor 2/√3 für den zweipoligen Fehler hinter D/Y: eigene Herleitung, durch Test belegt. Literaturbeleg ergänzen. | Fachliteratur Kurzschlussstromberechnung (Quelle noch zu benennen) |
| 3 | k_S = 1,2 für die Stromstaffelung stammt aus `konstanten_trafo.k_S_IGG`. Die Herkunft dort (7UT613-Handbuch Kap. 2.4) ist in diesem Schritt nicht neu am Handbuch geprüft. | Handbuch 7UT613, Abschnitt Überstromzeitschutz |
| 4 | **Erledigt 11.11.2026 (Referenznetz).** M1 I>> (50-2) stand im Referenznetz ohne eigenen Wert und fiel auf den Rückfallwert des Rechenkerns `konstanten_motor.f_50_2_def` = 4,0 × IN (547 A), unter dem Anlaufstrom 752 A. Jetzt 8,81 × IN = 1204 A (kleinster Faktor mit ≥ 1,6 × Anlaufstrom, Tool-Vorgabe). **Korrektur einer früheren Aussage:** Der Motor-Tab selbst setzt 50-2 in der Oberfläche auf 2 × Anlaufstrom. Ein aus dem Motor-Tab übernommener Parametersatz ist also nicht betroffen, nur ein Netz, dessen Motor ohne `f_50_2` angelegt wurde. | `beispielnetze/industrie_10kV.json`, `tab_motor.py` |
| 5 | **Erledigt 11.11.2026.** Das Feld heißt jetzt „Ik min 2-pol. [kA]“ mit Hilfetext. | `tab_netz.py`, Knoten-Formular |
| 6 | **Erledigt 11.11.2026.** Stufenstellerlage in Zeitprüfung und Zeitvorschlag (Abschnitt 3.4). | `netz_selektivitaet.py` |
| 7 | **Geprüft 16.11.2026**, Ergebnis in `tool_vorgabe_staffelabstand.md`, Abschnitt 5, Punkte 1 und 3. Die Rückfallzeit ist auf 35 ms gesetzt (7UT613). Offen bleibt die Ausschaltzeit der Leistungsschalter. | Handbücher 7SJ66, 7UT613, 7SA6 |
| 8 | Einstellbereich der I>>-Stufen: Das Tool nutzt den Reglerbereich der Tabs. **Nachgelesen 16.11.2026** (Sekundärwerte bei IN = 1 A): 7SJ66 50-Stufen 0,10 bis 35,00 A, 7UT613 I>> 0,10 bis 35,00 A, 7SA6 Überstromzeitschutz 0,10 bis 25,00 A. Die Vorschläge in beiden Beispielnetzen liegen darunter (größter Wert T2 I>> OS mit rund 16,8 A sekundär). Eine Prüfung im Code gibt es weiter nicht, 7SD5 ist nicht geprüft. | 7SJ66 Kap. 4.2, 7UT613 Kap. 4.4, 7SA6 Kap. 4.11 |
| 9 | **Offene Fachfrage Anlauf:** Im Referenznetz liegt Iph> von L1 (360 A, nach Vorschlag 0,8 s) unter dem Anlaufstrom von M1 (752 A, 8 s). Dasselbe gilt für die Motorstufe 50-1 selbst (342 A, 0,5 s, Voreinstellung im Motor-Tab). Ohne Anlaufblockierung würden beide beim Anlauf auslösen. Das Tool prüft bisher nur die I>>-Stufen gegen den Anlaufstrom. Klären, ob 50-1 im Gerät während des Anlaufs gesperrt ist und wie die I>-Stufe der Leitung darüber bemessen werden soll. **Nachgelesen 16.11.2026:** Die Einstellhinweise des 7SJ66 zu 50-1 nennen keine Sperre beim Anlauf. 50-1 soll über dem größten Laststrom liegen, die Verzögerung ergibt sich aus dem Staffelplan. Für 50-2 bestätigt das Handbuch die Regel 1,6 × Anlaufstrom < 50-2 < kleinster zweipoliger Fehlerstrom. Das Gerät hat eine dynamische Ansprechwertumschaltung (Dynamic Cold Load Pickup), ob sie hier die Lösung ist, bleibt eine Frage an den Betreuer. | 7SJ66 Handbuch C53000-B1140-C383-D (09.2023), Abschnitt 2.2 (Einstellhinweise 50-2 und 50-1), Betreuer |

## 8. Motoranlauf: Prüfung und Vorschlag (Tool-Vorgabe 17.11.2026, erweitert 08.12.2026)

**Was gilt.** Keine I>- oder AMZ-Stufe auf dem Weg vom Motor zur Quelle (Motor, Leitung, Trafo OS
und US, Netzbetreiber) darf beim Motoranlauf auslösen. I>>-Stufen prüft die Stromstaffelung
(Abschnitt 3, Motor-Tab-Fenster 1,6 × Anlaufstrom).

**Untergrenze je Station** (Stufe auf Bezugsspannung, AMZ mit Anregestrom 1,1 · Ip):

  I_an  ≥  k_Anlauf · (I_A,Motor + Σ I_N,übrige Motoren unter der Station),   k_Anlauf = 1,20

- Grundlage: Schneider Electric, *Network Protection & Automation Guide* (NPAG), Kap. C1, Abschn. 10
  und 13: Der Ansprechwert muss über der größten wahrscheinlichen Last liegen, „with a suitable
  margin being allowed for large motor starting currents“.
- Die übrigen Motoren laufen während des Anlaufs mit Nennstrom weiter. Gleichzeitiger Anlauf
  mehrerer Motoren und die Last der Trafoabgänge sind nicht abgebildet (keine Lastdaten im Netz).
- Am Motorgerät selbst zählt nur sein eigener Anlaufstrom.

**Zeitkriterium.** Eine Stufe, die beim Anlauf anregt, ist nur in Ordnung, wenn sie beim Strom der
Untergrenze (kürzeste AMZ-Zeit) erst nach **Anlaufzeit + 1 s** auslöst (`dt_Anlauf_Reserve`).
NPAG Kap. C9, Abschn. 4.1.1: „the time setting should be set 1 or 2 seconds above the start time“.
Tool-Vorgabe ist das untere Ende. Für die AMZ-Stufe 51 des Motors heißt das: Die Kennlinie liegt
über dem Anlaufpunkt (NPAG C9, Abschn. 15.2.3).

**Bewertung:**

| Ampel | Bedingung |
|---|---|
| OK | Ansprechwert ≥ Untergrenze, oder Auslösung erst nach Anlaufzeit + 1 s, oder (nur 50-1 und 51 des Motors) „Anlauf im Gerät abgefangen“ |
| Hinweis | Ansprechwert über dem Anlaufstrom, aber unter der Marge |
| Prüfen! | Die Stufe regt beim Anlauf an und löst innerhalb von Anlaufzeit + 1 s aus |

**Vorschlag (neu 08.12.2026, vorher nur Meldung).** Der Staffelvorschlag hebt die Werte selbst an,
bevor die I>>-Stromstaffelung und die Zeitstaffelung laufen (`netz_stromstaffel.anlaufvorschlag`):

| Stufe | Vorschlag | Grenze, sonst Meldung und Wert bleibt |
|---|---|---|
| Motor 50-1 | auf k_Anlauf · I_A (aufgerundet auf 0,01 × IN) | muss unter 50-2 bleiben; Einstellbereich 7SJ66 0,10 … 35 A sek. (1 A) |
| Motor 51 (AMZ) | Zeitfaktor T so, dass t(k_Anlauf · I_A) ≥ t_Anlauf + 1 s (t ist linear in T, aufgerundet auf 0,01) | T ≤ 3,20 (IEC, Adr. 1208). Darüber: Anlauf im Gerät abfangen oder 51 abschalten, wenn 49 die Überlast schützt |
| Leitung Iph> | auf die Untergrenze der Station | ≤ 5,0 × IN (Reglerbereich Leitungs-Tab) |
| Trafo I> OS und US | ein Faktor `f_I_Ph` für beide Seiten (Rechenkern), der größere Bedarf zählt | ≤ 3,0 I/InS (Reglerbereich Trafo-Tab) |
| Netzbetreiber | nie verändert | Meldung „mit dem Netzbetreiber klären“ |

- Von unten nach oben. Eine Station wird mindestens auf jeden darunter angehobenen Wert gesetzt.
  Sonst bliebe oben ein Stromfenster, in dem unten nur die langsame Motor-51 anregt und die
  Zeitstaffelung sehr lange Zeiten bräuchte (Beispiel: L1 Iph> 906 A statt 903 A, weil M1 50-1
  durch das Raster bei 903,5 A liegt).
- Angehoben wird nur, nie abgesenkt. Die Empfindlichkeit der Reserve kann dadurch knapp werden.
  Das ist gewollt sichtbar (Prüfung „Empfindlichkeit“): Nicht beim Anlauf auszulösen hat Vorrang,
  eine knappe Reserve ist eine Abwägung für den Planer.
- Eine UMZ-Stufe über die Zeit statt über den Strom zu lösen (t ≥ Anlaufzeit + 1 s) schlägt das
  Tool nicht vor: Bei typischen 5 bis 10 s Anlaufzeit passt das nie unter den Netzbetreiber und
  verlängert die Kurzschlussdauer. Die Prüfung erkennt eine solche Einstellung aber als OK.
- Der Rechenkern rundet den Primärstrom (Motor 0,1 A, Leitung 0,001 A, Trafo 0,0001 A). Der Vorschlag
  rundet genauso, Vorschlag und übernommener Wert sind gleich.

**Handrechnung Referenznetz** (`test_netz_anlauf.py`): M1 I_N = 136,683 A, I_A = 751,8 A,
Untergrenze 902,16 A. 50-1: 902,16 / 136,683 = 6,600 → 6,61 → 903,5 A. L1 Iph>: nicht unter 903,5 A
→ 3,02 × 300 A = 906 A. 51: Bei 902,16 A und T = 0,5 löst die Kennlinie nach
0,14 · 0,5 / ((902,16/164)^0,02 − 1) = 2,018 s aus. Nötig sind 9,0 s → T = 0,5 · 9,0 / 2,018 = 2,23
(2,22 reicht nicht). Ergebnis: In allen drei Beispielnetzen ist die Anlaufprüfung mit dem Vorschlag
ohne Rot. Die pandapower-Gegenprüfung ist vor und nach der Änderung identisch (Referenznetz 12/12,
Erdfehler-Beispiel 14/14 OK).

**Schalter „Anlauf im Gerät abgefangen (50-1 und 51)“** (Schlüssel `anlauf_gesperrt`, bisher
„Anlauf im Gerät gesperrt (50-1)“). Er gilt seit 08.12.2026 für 50-1 **und** 51 des Motors. Dann
bleiben beide Werte, und die Einstellliste nennt die Werte für die **dynamische
Parameterumschaltung** (Dynamic Cold Load Pickup): 50c-1 (Adr. 1803) und 51c (Adr. 1805) mindestens
k_Anlauf · I_A, Active Time (Adr. 1704) mindestens Anlaufzeit + 1 s, Funktion Adr. 117/1701,
Startbedingung Adr. 1702 „No Current“ oder „Breaker Contact“. Die Leitung ist ein anderes Gerät, für
sie gilt der Schalter nicht.

**Korrektur der Abgrenzung vom 17.11.2026.** Dort stand, die dynamische Parameterumschaltung gelte
nur für die Wiederzuschaltung nach langer Spannungslosigkeit, nicht für den Anlauf. Das SIPROTEC-4-
Handbuch (7SJ61/62/64, Abschn. „Dynamic Cold Load Pickup“) nennt Motoren aber ausdrücklich als
Anwendungsfall („after a long period of zero voltage (e.g. air-conditioning systems, heating
installations, motors)“). Mit der Startbedingung „No Current“ greift sie bei jedem Anlauf aus dem
Stillstand, wenn der Motor länger als CB Open Time (Adr. 1703) stand. Die Anlaufüberwachung (48)
sperrt 50-1 und 51 dagegen nicht. **Offen:** Adressen und Funktionsumfang am 7SJ66-Handbuch
bestätigen (das Tool nutzt für den 7SJ66 dieselben 12xx-Adressen wie 7SJ62/64).

**Grenzen.** Kein gleichzeitiger Anlauf mehrerer Motoren, keine Last der Trafoabgänge, Anlaufstrom
konstant über die Anlaufzeit (übliche Annahme, NPAG C9). Spannungseinbruch beim Anlauf und
verlängerte Anlaufzeit bei Unterspannung sind nur über die 1 s Reserve abgedeckt.

## Quellen

Abschnitt 8: Schneider Electric, *Network Protection & Automation Guide*, Kap. C1 „Overcurrent
Protection for Phase and Earth Faults“ (Abschn. 10, 12, 13) und Kap. C9 „A.C. Motor Protection“
(Abschn. 4.1.1, 5, 15.2.3); Siemens, *SIPROTEC 4 7SJ62/64 Handbuch* C53000-G1140-C207-8, Abschn. 2.4
„Dynamic Cold Load Pickup“, Adressen 1701 bis 1705 und 18xx (Wortlaut auch in 7SJ61 und 7SK80).

Dieses Dokument stützt sich auf eigene Herleitungen und auf Werte aus dem bestehenden Tool
(`konstanten_trafo.py`, `calc_trafo.py`, `calc_leitung.py`, `calc_motor.py`). Für die
Ausarbeitung sind Quellen zu Abschnitt 3.3 und zur üblichen Stromstaffelung noch zu
benennen (Prüfpunkte 2 und 3).
