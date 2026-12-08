# Tool-Vorgabe: Einstellliste

Stand: 30.11.2026 | Gilt für `netz_einstellliste.py`, `netz_herkunft.py` und den Abschnitt „Einstellliste (Export)“ in `tab_netz.py`

> **Einordnung:** Die Einstellliste ist das Ergebnis der Netzplanung in der Form, in der es weitergegeben
> wird (Betreuer, Inbetriebnahme). Das Modul **rechnet fachlich nichts**: Stufen kommen aus
> `netz_adapter` (Rechenkerne der Betriebsmittel-Tabs), neue Werte aus dem gewählten Vorschlag
> (`netz_stromstaffel.gesamtvorschlag` oder `netz_ring.ringvorschlag`). Die Liste kann den
> Vorschlägen deshalb nicht widersprechen (Tests `test_staffelvorschlag`, `test_ringvorschlag`).

## 1. Inhalt je Zeile (eine Zeile je Schutzstufe)

| Spalte | Herkunft |
|---|---|
| Element, Bezeichnung, Messort, UN | Netzmodell |
| Wandler | `CT_*_Prim/Sek` der Elementparameter am Messort (Trafo je Seite OS/US, Leitung und Motor `CT_Prim/Sek`) |
| Stufe, ANSI, Kennlinie, aktiv | Schutzstufe aus dem Adapter |
| I prim. [A] | Ansprechwert am Messort (Adapter) |
| I sek. [A] | I prim. / Wandlerübersetzung. Ohne Wandlerangabe leer |
| x IN | I prim. / Nennstrom des Messorts (`netz_adapter.nennstrom_A`). Beim Trafo ist das der Einstellwert in I/InS (Seitennennstrom) |
| t [s], T-Mult. | UMZ-Verzögerung bzw. AMZ-Zeitmultiplikator |
| geändert, I neu, I sek. neu, x IN neu, t neu, Begründung | nur mit gewähltem Vorschlag. Nur geänderte Werte sind gefüllt |
| Adresse Ansprechwert / Zeit | `HERST[...]['adr']` aus `konstanten_<bm>.py` |

Sortierung: von der Quelle zur Last (Abstand im Pfad), je Element nach Messort und Stufe.

## 2. Entscheidungen

1. **Drei Quellen wählbar:** Einstellwerte im Netz (Ist), Staffelvorschlag, Ringvorschlag (nur im Ring).
   Begründung: Der Betreuer bekommt je nach Stand die Ist-Liste oder die Änderungsliste.
2. **Wert gilt als geändert**, wenn er sich um mehr als Rundungsrauschen unterscheidet
   (Strom relativ 1e-9, Zeit 1 µs). Unveränderte Werte erscheinen nicht als „neu“.
3. **Begründung** wie im Tab: „0,30 s über <Stufe darunter>“ (`warum_zeit`, eine Funktion für Tab und Liste).
4. **Adressen werden nie geraten.** Fehlt in HERST eine Adresse, bleibt das Feld leer.
5. **Kein Schreiben ins Modell:** Die Liste ist nur eine Ausgabe. Übernommen wird weiter über die
   Schaltflächen bei den Vorschlägen.
6. Im Ring gilt der Staffelvorschlag nur für die aktuelle Trennstellenlage (wie im Tab). Für alle
   Lagen den Ringvorschlag wählen.

## 3. CSV-Format (Tool-Vorgabe)

Semikolon als Trennzeichen, Dezimalkomma, UTF-8 mit BOM, Zeilenende CRLF. Damit öffnet ein deutsches
Excel die Datei per Doppelklick ohne Import-Dialog, mit Umlauten und Zahlen als Zahlen.
Kopf: Zeile 1 Titel und Netzname, Zeile 2 Stand (Datum der Erzeugung), Zeile 3 Vorschlag (oder
„keiner“), Zeile 4 Hinweis, Zeile 5 leer, ab Zeile 6 Spaltenüberschriften. Die Vorschlagsspalten sind
immer enthalten (bei Ist-Liste leer), damit das Layout gleich bleibt.

## 4. Robustheit

Das Modul wirft nie: leeres Netz ergibt eine leere Liste, ein Vorschlag mit unbekannter Stufe eine
Fehlermeldung, ein interner Fehler eine Meldung statt einer Ausnahme (`test_fehlerfaelle`).
Die Liste wird nur berechnet, wenn der Schalter eingeschaltet ist, die übrigen Abschnitte des Tabs
bleiben unberührt.

## 5. Prüfpunkte (offen)

| Nr. | Punkt | Stand |
|---|---|---|
| 1 | **Adressen, Stand 02.12.2026, gegen die Handbücher geprüft: erledigt.** Im Beispielnetz haben alle Stufen außer der Netzbetreiber-Stufe eine Strom- und eine Zeit-Adresse. Geprüft in 7UT613 (C53000-G1100-C160-3), 7SJ66 (C53000-B1140-C383-D, 09.2023), 7SA6 (C53000-G1100-C156-9) und 7SD5 (C53000-G1100-C169-6). **Trafo 7UT613:** Die Überstromfunktionen sind einer Seite zugeordnet (U/AMZ-Phase: Adr. 420 = Seite 1/OS; U/AMZ-Phase 2: Adr. 130 = vorhanden, Adr. 430 = US-Seite, i. d. R. Seite 2; Hdb. 2.1.3 und 2.1.4.3). Dann gilt Hdb. 2.4.1, Hinweis: Ströme in **I/InS**, bezogen auf den Seitennennstrom (aus S_N und U_N der Seite), sonst in A. Die Adresspaare der Tabelle 2.4.2.2 sind A bzw. I/InS: OS I>> 2011 (A) / **2012 (I/InS)**, I> 2014 (A) / **2015 (I/InS)**, US I>> 2111 / **2112**, I> 2114 / **2115**, Zeiten 2013, 2016, 2113, 2116. Einzutragen ist der Wert der Spalte „× IN“. Gleiches Muster bei 3I0 (2211/2212, 2214/2215). **Korrektur 02.12.2026:** Am 17.11.2026 wurden die Paare als 1 A / 5 A gelesen und nach `CT_Sek` umgeschaltet (2011 bei 1-A-, 2012 bei 5-A-Wandler). Das war falsch: Bei Zuordnung zur Seite hätte man den A-Sekundärwert unter einer A-Adresse eingetragen, die das Gerät so nicht nutzt, oder den A-Wert als I/InS gelesen (Beispiel T1 OS I>: 1,05 A statt 1,50 I/InS, Anregung schon bei 105 % IN). Umschaltung entfernt, HERST trägt die I/InS-Adressen (auch Pins im Trafo-Tab). **U/AMZ-Erde** (Sternpunktwandler, 1-phasig): Einstellung in A sek., Adr. 2411 IE>>, 2412 T, 2413 IE>, 2414 T, für 1-A- und 5-A-Wandler dieselbe Adresse (nur der Bereich ändert sich). Bisher blieb die Adresse bei 5 A leer, jetzt immer gesetzt. **Motor 7SJ66:** 1202 50-2, 1203 T 50-2, 1204 50-1, 1205 T 50-1, 1207 51, 1208 Zeitfaktor 51 bei IEC-Kennlinie (ANSI: 1209). **Leitung 7SA6 und 7SD5:** 2610 Iph>>, 2611 T Iph>>, 2620 Iph>, 2621 T Iph> in beiden Geräten gleich. Die Netzbetreiber-Stufe bleibt bewusst leer, sie ist kein Gerät im Netz. **Hinweisspalte:** OS-Stufen „Wert in I/InS = Spalte × IN …“, US-Stufen zusätzlich „Setzt U/AMZ-Phase 2 voraus (Adr. 130 = vorhanden, Adr. 430 = US-Seite, i. d. R. Seite 2)“. Das Tool prüft die Projektierung nicht, es kennt sie nicht. **Betreuer 01.12.2026:** Gerätenennstrom = Wandler-Sekundärstrom ist für die Berechnungen in Ordnung; Wandler sind oft nicht auf den Objektnennstrom ausgelegt (Bsp. 50 MVA, 110 kV: 262,43 A an 300/1 A), deshalb bekommt das SIPROTEC die Nennleistung. Genau das bildet der I/InS-Bezug ab. Hinweis: Der Handbuch-Text nennt an einer Stelle für T I> der ersten Funktion „Adresse 2116“, die Tabelle sagt 2016 (Schreibfehler im Handbuch). | Erledigt. Beim ersten echten Gerät mit DIGSI gegenprüfen, dass U/AMZ-Phase 2 projektiert und der US-Seite zugeordnet ist. |
| 1b | **Leitung, 17.11.2026:** Die Spalte „Hinweis“ zeigt bei Betriebsart „Ein: bei U-Ausfall“ den Text „Not-UMZ nur bei Spannungsausfall wirksam …“, bei „Aus“ „Not-UMZ ausgeschaltet.“ (kommt aus dem Adapter). | Erledigt | `netz_adapter._stufen_leitung` |
| 2 | Adresstexte stehen so in HERST, auch mit Hinweisen wie „(beide Geräte)“. Sie werden unverändert ausgegeben. | Mit Betreuer klären, ob Adresse und Hinweis getrennt sein sollen |
| 3 | Sekundärwert rechnet mit dem Wandler der Elementparameter. Bei Leitungen mit Geräten an beiden Enden gilt die Übersetzung des Messorts, nicht die des Gegenendes. | Mit realem Netz prüfen |
| 4 | Die Liste enthält keine Erdfehlerstufen, Differentialschutz oder Richtungsstufen, weil der Adapter sie noch nicht liefert. | Folgt mit dem Adapter |
| 5 | Der Stand in der CSV ist das Erzeugungsdatum, kein Versionsstand der Tool-Vorgaben. | Bei Bedarf Tool-Version ergänzen |

## 6. Übersicht je Gerät (Paket B, 30.11.2026)

**Anlass (Kevin):** Am Ende soll eine sehr übersichtliche Tabelle zeigen, wie jedes Gerät
eingestellt werden muss. Ein Trafo oder Motor kann im Netz bewusst anders stehen als im
Betriebsmittel-Tab, damit das Gesamtnetz selektiv ist. Das soll mit Grund sichtbar sein.

**Ansicht:** In der Einstellliste gibt es zwei Ansichten, Standard ist „Übersicht je Gerät“, die
bisherige Liste heißt „Alle Spalten“ (unverändert, CSV wie bisher). Die Übersicht hat je Gerät eine
Kopfzeile (Element, Bezeichnung, Gerät, Hauptschutz aus `netz_schutzrollen`, Zahl der abweichenden
Werte) und je gestaffelter Stufe eine Zeile:

| Spalte | Inhalt |
|---|---|
| Stufe, Rolle | Stufe des Adapters, Rolle aus `netz_schutzrollen` (Erdstufen mit Vermerk „Erde“) |
| Ansprechwert | Wert, der im Netz gilt: primär, × IN, sekundär |
| Zeit | UMZ-Zeit, bei AMZ T-Multiplikator und Kennlinie |
| Tab → Netz | „wie Tab“ oder z. B. „0,50 s → 1,00 s“, „600 A → 1701 A“. Abweichende Zeilen gelb |
| Grund | aus dem gewählten Vorschlag (Vermerk „Vorschlag, noch nicht übernommen“) oder aus den Merkfeldern |
| Adresse | DIGSI-Adressen wie in der Liste, mit Hinweis (z. B. U/AMZ-Phase 2, Einheit I/InS beim Trafo) |

Ein Satz darüber fasst zusammen, z. B. „4 von 6 Geräten weichen für die Selektivität von der
Tab-Vorgabe ab (11 Werte)“. Gezählt werden Werte, nicht Stufen: neue Zeit und neuer Strom an einer
Stufe sind zwei Werte. So stimmt die Zahl mit dem Staffelvorschlag überein (3 Ansprechwerte + 8 Zeiten).
CSV der Übersicht: `einstellung_je_geraet.csv`, gleiches Format wie die Liste (Semikolon,
Dezimalkomma, BOM), eine Zeile je Stufe mit den Gerätedaten.

**Was „Tab-Vorgabe“ heißt (Entscheidung Kevin 30.11.2026: bei Übernahme merken):**

- Beim Übernehmen eines Vorschlags (Staffel-, Ring-, Erdvorschlag) merkt `netz_herkunft` je
  geändertem Schlüssel den Wert davor in `_tab:<Schlüssel>` (None = war nicht gesetzt, dann gilt
  die Werksvoreinstellung) und den Grund in `_grund:<Schlüssel>`. Die Merkfelder stehen im
  Parametersatz und werden mit dem Netz gespeichert. Rechenkerne, Adapter und Parameter-Editor
  lesen sie nicht. Die Elementtabelle zählt sie nicht mit.
- Die Tab-Vorgabe einer Stufe ist der Stufenwert, den der Adapter mit den gemerkten Werten liefert
  (`netz_herkunft.tab_netz`), mit denselben Knotendaten (Ik, UN, Sternpunkt). Verglichen wird der
  wirksame Stufenwert, nicht der Parameter. Grund: Der Zeitvorschlag schreibt bei einem Element
  alle Zeiten fest, auch unveränderte. Diese erscheinen nicht als Abweichung.
- Wert wieder gleich der Tab-Vorgabe: die Merkfelder fallen weg. Zweimal übernehmen ändert nichts.
- Parameter-Editor: Tab-Wert wird ebenfalls gemerkt, Grund „von Hand im Netz geändert“. Ändern
  andere Daten (z. B. Sn) den Stufenwert, nennt der Grund den Parameter („Daten im Netz geändert
  (Sn_MVA)“). Ein anderer Wandler ändert nur den Sekundärwert und ist keine Abweichung.
- „Parameter aus Tab übernehmen“ ersetzt den Satz: er ist die neue Tab-Vorgabe, Merkfelder weg.
- Netze, die vor dem 30.11.2026 gespeichert wurden, haben keine Merkfelder. Dort zeigt die
  Übersicht „wie Tab“ für alles, was schon übernommen war.

**Tests:** `test_netz_herkunft.py` (Kern: nach jeder Übernahme liefert `tab_netz` exakt die Stufen
von vorher, für Staffel-, Ring- und Erdvorschlag; jede Abweichung hat einen Grund), UI:
`test_tab_netz.py::test_uebersicht_je_geraet`.

## 7. Prüfstatus und Freigabe der Ausgabetabelle (08.12.2026)

**Anlass:** Die Übersicht je Gerät zeigte die Werte auch dann ohne jeden Hinweis, wenn das Netz mit
genau diesen Werten nicht selektiv ist (Kette passt nicht unter den Netzbetreiber, Motoranlauf löst
eine Stufe aus, Erdstufen nicht gestaffelt). Ein Gerät ohne Daten fehlte stumm. Wer nach der
Tabelle parametriert, muss beides sehen.

**Umsetzung (`netz_freigabe.py`, ohne Streamlit):** Die Werte der gewählten Quelle (Ist,
Staffel-, Ring-, Erdvorschlag oder Staffel- und Erdvorschlag) werden in eine Kopie des Netzes
geschrieben (`netz_mit_werten`, derselbe Weg wie der Knopf „Vorschlag übernehmen“) und mit den
vorhandenen Prüfungen des Tools nachgeprüft. Es wird nichts neu gerechnet, nur zusammengeführt:

| Prüfung | Quelle | Befund geht an |
|---|---|---|
| Zeit (Phasen) | `netz_selektivitaet.pruefe_selektivitaet` je Paar | Gerät oben. Ist oben der Netzbetreiber (nicht verstellbar): Gerät unten |
| Stromstaffel, Empfindlichkeit, Anlauf | `netz_stromstaffel.pruefe_strom` | Gerät, dessen Stufe die Bedingung verletzt |
| Erde (Strahlennetz) | `netz_erdfehler.pruefe_erdfehler`, Paare und Empfindlichkeit | wie Zeit bzw. Schutzort |
| Ring | `netz_ring.pruefe_ringlagen`, jede Trennstellenlage | wie oben, mit Trennstelle. Gleicher Befund in allen Lagen steht einmal ohne Lage |
| Daten | eingeschaltetes, versorgtes Betriebsmittel ohne Schutzstufen | rot, eigener Block „keine Schutzstufen“ |

**Urteil (Tool-Vorgabe):** ein roter Befund (Prüfen!) → „Nicht freigegeben“, nur gelbe → „Freigegeben
mit Hinweisen“, keine → „Alle Prüfungen bestanden“. Das Urteil steht über der Tabelle (rot, gelb
oder grün) und als Zeile „Freigabe“ im Kopf beider CSV. Die Übersicht bekommt eine Ampel je
Gerät und die Spalte „Prüfung“ (Ampel und Befund je Stufe), die CSV die Spalten „Prüfung“ und
„Befund“. Befunde ohne passende Stufe stehen in einer Zeile „Gerät gesamt“.

**Konsistenz:** Mit dem Staffelvorschlag ergibt die Nachprüfung für jedes Paar dieselbe Ampel wie
die Gegenprüfung des Vorschlags selbst (Test `test_konsistenz_mit_vorschlag`).

**Grenzen:**
- Die pandapower-Gegenprüfung gehört nicht zum Urteil (optional, nicht in der exe). Sie bleibt ein
  eigener Abschnitt.
- Gelb „I>> nicht stromgestaffelt, nur über die Zeit selektiv“ ist bei kurzen Kabeln normal und
  verhindert die Freigabe nicht.
- Ist-Werte der Beispielnetze sind „nicht freigegeben“ (Tab-Werte nicht gestaffelt, Motoranlauf).
  Seit dem Anlaufvorschlag (08.12.2026, `tool_vorgabe_stromstaffelung.md` Abschnitt 8) sind
  Referenz- und Erdfehler-Beispiel mit Staffel- (und Erd-)vorschlag „freigegeben mit Hinweisen“
  (nur T1 gegen den Netzbetreiber 0,20 s). Der Ring mit berechneten Ik bleibt rot gegen den
  Netzbetreiber (Befund 01.12.2026).

**Zeitfaktor (08.12.2026):** Der Anlaufvorschlag ändert bei der Motor-51 den Zeitfaktor T. Die Liste
hat dafür die Spalte „T-Mult. neu“, die Übersicht zeigt „T 0,50 → 2,23“, der Grund steht als
„Zeitfaktor: …“. Bei „Anlauf im Gerät abgefangen“ nennt die Spalte Hinweis an 50-1 und 51 die Werte
der dynamischen Parameterumschaltung (50c-1, 51c, Active Time).

**Tests:** `test_netz_freigabe.py`, UI: `test_tab_netz.py::test_einstellliste_freigabe`.
