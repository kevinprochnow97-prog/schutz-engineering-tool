# Plan und Stand: Netzweite Selektivitätsplanung

Stand: 02.12.2026 | Zeitraum 05.11. bis 18.12.2026 | Branch `netz-selektivitaet`

## Worum geht es?

Das Tool konnte bisher jedes Betriebsmittel (Trafo, Leitung, Motor …) einzeln einstellen.
Neu ist der **Netz-Tab**: Dort baut man aus diesen Betriebsmitteln ein ganzes Netz zusammen.
Das Tool prüft dann, ob die Schutzgeräte **zueinander passen**: Bei einem Fehler soll nur das
Gerät auslösen, das am nächsten am Fehler sitzt (Selektivität). Passt es nicht, schlägt das
Tool neue Werte vor und gibt am Ende eine Einstellliste aus.

## Der Plan in Bausteinen

| Nr. | Baustein | Was er macht | Stand |
|---|---|---|---|
| 1 | Netzmodell und Baumeingabe | Knoten und Elemente anlegen, speichern, laden | ✅ fertig |
| 2 | Topologie | Erkennt Einspeisung, Pfade und Fehler im Aufbau | ✅ fertig |
| 3 | Übernahme aus den Tabs | Holt die Schutzstufen aus Trafo-, Leitungs- und Motor-Tab | ✅ fertig |
| 4 | Zeitstaffelung | Prüft je Paar den Zeitabstand, Ampel grün/gelb/rot | ✅ fertig |
| 5 | Stromstaffelung | Ansprechwerte so, dass das richtige Gerät zuerst anregt, auch über Trafos | ✅ fertig |
| 6 | Staffelvorschlag | Schlägt neue Ströme und Zeiten vor, mit Begründung und Übernahme-Knopf | ✅ fertig |
| 7 | Ringnetz | Offener Ring, jede Trennstellenlage wird geprüft, ein Vorschlag für alle Lagen | ✅ fertig |
| 8 | Kurzschlussrechnung | Rechnet Ik max und Ik min aus den Netzdaten (angelehnt an IEC 60909) | ✅ fertig, mit pandapower gegengerechnet |
| 9 | Staffeldiagramm | Kennlinien aller Geräte in einem Bild | ✅ fertig |
| 10 | Einstellliste | Alle Werte mit Geräteadresse, als CSV zum Mitnehmen | ✅ fertig |
| 11 | Bedienung | Bearbeiten statt Löschen, Parameter direkt im Netz-Tab ändern | ✅ fertig |
| 12 | Motoranlauf | Prüft und hebt seit 08.12.2026 jede I>-Stufe im Pfad über 1,2 × (Anlaufstrom + übrige Motoren), Motor-51 per T über den Anlaufpunkt, Schalter „Anlauf im Gerät abgefangen“ (dyn. Parameterumschaltung) | ✅ fertig (08.12.2026) |
| 13 | AMZ-Abstand | Bei abhängigen Kennlinien wächst der nötige Abstand mit der Zeit | ✅ fertig |
| 14 | Robustheit und Feinschliff | Unsinnige Eingaben abfangen, Texte vereinfachen, Browser-Durchlauf | 🔄 laufend |
| 15 | Programmpaket (.exe) | Neue Module in der `.spec` eintragen, Build testen | ⏳ offen (Kevin) |
| 16 | Doku für die Ausarbeitung | Aus den Tool-Vorgaben in `docs/` einen Text für die Arbeit machen | ⏳ offen |
| 17 | Erdfehler (Strahlennetz) | Ik1 aus dem Nullsystem, Erdstufen der Tabs staffeln, Empfindlichkeit, Vorschlag, Einstellliste | ✅ fertig (25.11.2026), mit pandapower gegengerechnet |
| 18 | Fehlerarten im Kurzschluss (Paket C) | Alle Anzeigen nennen die Fehlerart (Ik″ max 3-pol., Ik″ min 2-pol., Ik1″ 1-pol.). Prüfung nach DIN EN 60909-0, welche Fehlerart den größten Strom liefert, Übersicht „Welcher Strom wofür“ | ✅ fertig (30.11.2026), unabhängig im Leitersystem gegengerechnet |
| 19 | Hauptschutz und Rollen (Paket A) | Hauptschutz je Betriebsmittel, Rolle jeder Stufe, Inventur aller Funktionen der Tabs, 50-2-Fenster des Motors mit Netzdaten | ✅ fertig (30.11.2026) |
| 20 | Übersichtliche Ausgabetabelle je Gerät (Paket B) | Wie jedes Gerät im Netz eingestellt werden muss: Tab-Wert, Netz-Wert, Rolle, Grund. Tab-Wert und Grund werden bei der Übernahme gemerkt | ✅ fertig (30.11.2026) |
| 21 | Unabhängige Gegenprüfung (Paket F) | pandapower rechnet für jeden Fehlerort den Strom durch jeden Wandler, Auslösefolge je Fehler, Motorbeitrag abklingend nach DIN EN 60909-0, Ring je Lage | ✅ fertig (30.11.2026), Staffelvorschlag unabhängig bestätigt, Ringvorschlag mit eingegebenen Ik. Mit berechneten Ik passt die Ring-Kette nicht unter E1 1,20 s, Tool und Gegenprüfung melden es übereinstimmend (Befund 01.12.2026) |
| 22 | Freigabe der Ausgabetabelle | Prüft die Werte der Tabelle nach (Zeit, Strom, Anlauf, Erde, jede Ringlage), Ampel je Gerät und Stufe, Urteil „nicht freigegeben, solange rot“ über der Tabelle und in der CSV | ✅ fertig (08.12.2026) |
| – | Drag & Drop, Richtungsstufen, mehrere eingeschaltete Einspeisungen (ausgeschaltete Notstrom- und Reservequellen gehen seit 08.12.2026), Erdfehler im Ring | Bewusst nicht in diesem Zeitraum. Betreuer 25.11.2026: Netzausgestaltung nicht komplexer | ➖ später |

## Wie weit sind wir?

Grob gesagt: **Die Technik ist fertig, jetzt kommen Absicherung und Doku.**

- 18 von 21 Bausteinen sind fertig, das sind alle fachlichen Bausteine (seit 25.11.2026 mit Erdfehler,
  seit 30.11.2026 mit Fehlerarten, Hauptschutz, Übersicht je Gerät und Gegenprüfung).
- Es gibt 272 automatische Tests, alle grün.
- Zeitlich sind wir nach knapp 3 von 6 Wochen weit vorne, auch mit dem Erdfehler. Die restlichen
  gut 3 Wochen reichen für Feinschliff, Programmpaket, Betreuer-Antworten und die Doku.

## Was noch offen ist, einfach gesagt

**Beim Tool**
- Die `.spec` für das Programmpaket ergänzen und den Build einmal testen. Seit 01.12.2026 prüft
  `python werkzeuge\pruefe_spec.py <Pfad zur .spec>` die `.spec` gegen das Repo (alle Module in
  hiddenimports, alle drei Beispielnetze in datas, pandapower in excludes) und gibt die fertige
  hiddenimports-Liste aus. pandapower muss ausgeschlossen werden, sonst packt PyInstaller es mit
  ein, sobald es lokal installiert ist (Probe-Build 01.12.2026).
- Einen ruhigen Durchlauf im Browser mit einem selbst gebauten Netz machen und notieren, was
  unklar oder umständlich ist.

**Bei den Belegen** (überall steht heute eine begründete Annahme)
- ~~Normtext DIN EN 60909-0 am Original prüfen~~ **erledigt 25.11.2026**: alles bestätigt, zwei
  Änderungen eingebaut (Motoren bei Ik max, Leitertemperatur bei Ik min adiabatisch). Das
  Normbeispiel IEC/TR 60909-4, Abschnitt 5, kommt exakt heraus. Beiblatt 4 (IEC/TR 60909-2) gelesen 25.11.2026, Yzn-Nullreaktanz 0,1 eingebaut. K und β an DIN VDE 0100-540, Anhang A geprüft. Offen:
  Quelle für 2/√3.
- Literaturstelle für die Staffelung im offenen Ring.
- Netzdaten am Übergabepunkt (Sk″) und Schalterzeiten: für ein echtes Netz vom Netzbetreiber
  bzw. aus dem Datenblatt.
- Erdfehler: R0′/X0′ der Kabel aus dem Datenblatt, Z0 der Trafos, Ik1″ am Übergabepunkt und
  die Adressen der Erdstufen am Handbuch (Prüfpunkte in `tool_vorgabe_erdfehler.md`).

**Für den Betreuer** (Fragen am 01.12.2026 verschickt, Antwort am selben Tag)
- Zur Info: Motoranlauf wird geprüft und gemeldet, nicht automatisch korrigiert.
- Zur Info: Ringe nur ohne Richtungsstufen, K_T nur bei Ik max.
- ~~Trafo-US-Stufe über „U/AMZ-Phase 2“?~~ **Geklärt 02.12.2026 über das 7UT613-Handbuch**
  (2.1.3, 2.1.4.3, 2.4.1). Dabei gefunden und korrigiert: Trafo-Ansprechwerte in I/InS
  (Adr. 2012/2015, 2112/2115), nicht nach 1 A/5 A umgeschaltet (`tool_vorgabe_einstellliste.md`, Punkt 1).
- ~~Gerätenennstrom = Wandler-Sekundärstrom?~~ **Max: für die Berechnungen in Ordnung.**
- Testnetz: **Max hat mehrere Modelle**, einzelne Pfade herausnehmen und vergleichen. Offen: Format
  und Daten, dazu die Frage, welche Geräte an den Kabelabgängen sitzen (Distanz/Differential oder
  reine UMZ). Bei reinem UMZ bekommt die Leitung eine Geräteoption „UMZ (7SJ)“ (ca. 2 h).

## Wichtige Entscheidungen vom 17.11.2026

| Thema | Entscheidung |
|---|---|
| Ik im Ring | Je Trennstellenlage mit berechneten Werten, Schalter auf „eingegeben“ möglich |
| Motoranlauf | Prüfung mit Ampel, Schalter „Anlauf im Gerät gesperrt“ nur für 50-1 des Motors |
| Ring-Grenzen | Keine Richtungsstufen, keine gegenläufigen Ketten, kein geschlossener Ring |
| Leitung | Neue Leitungen mit Not-UMZ „Ein: immer aktiv“, sonst Warnung |
| Kurzschluss | K_T nur bei Ik max (Gegenrechnung mit pandapower) |
| AMZ-Abstand | Zuschlag aus der Zeittoleranz des 7SJ66 (5 % + 2 % Strom, mindestens 30 ms) |

## Entscheidungen vom 25.11.2026 (Gespräch mit dem Betreuer)

| Thema | Entscheidung |
|---|---|
| Umfang | Netzausgestaltung nicht komplexer, der aktuelle Umfang ist in Ordnung |
| Erdfehler | Einpoliger Erdkurzschluss wird ergänzt, zuerst nur im Strahlennetz |
| Erdungspunkt | Feld „Erdfehlerstrom-Begrenzung“ am Knoten (nur niederohmig), sonst Sternpunkt eines Trafos |
| Kabel-Nullsystem | Felder R0′/X0′, ohne Eingabe aus RE/RL und XE/XL der Leitung |
| Testfall | Neues Beispielnetz `industrie_10kV_noe.json`, Referenznetz unverändert |
| Handwerte Ik max | Auf die Werte mit Motoren angehoben (alle drei Beispielnetze). Die Werte in der Masterarbeit waren ohne Motoren |
| Kabel-Nullimpedanz | Beispielnetze bleiben bei Z0 = 4 · Z1 (Beiblatt-4-Werte ändern Ik1 um höchstens 0,3 %) |
| NS-Toleranz | Bleibt fest bei 10 % (c 1,10 / 0,90), keine Auswahl in der Oberfläche |

Die Herleitungen stehen in den `tool_vorgabe_*.md`-Dateien im selben Ordner.

## Antworten des Betreuers und Befunde vom 01./02.12.2026

| Thema | Ergebnis |
|---|---|
| Trafo-Hauptschutz | Max: Hauptschutz ist Idiff, so bildet es das Tool ab Paket A schon ab (87T ab 5 MVA). Die UMZ-Stufen der Seiten sind Reserveschutz (Hdb. 2.4.1) und werden im Netz gestaffelt |
| US-Stufe im Gerät | Laut 7UT613-Handbuch die zweite Überstromfunktion: Adr. 130 projektieren, Adr. 430 der US-Seite zuordnen |
| Einheit der Trafo-Stufen | Funktion einer Seite zugeordnet, Einstellung in I/InS (Adr. 2012, 2015, 2112, 2115). Korrektur der Umschaltung vom 17.11.2026 |
| Wandler | Max: Gerätenennstrom = Wandler-Sekundärstrom für die Berechnungen in Ordnung. Wandler passen oft nicht genau zum Objektnennstrom, das deckt der I/InS-Bezug ab |
| Testnetz | Max hat mehrere Modelle, Vergleich pfadweise |
| Ring mit berechneten Ik | Beispielnetz mit E1 = 1,20 s nicht selektiv einstellbar, Tool und Gegenprüfung übereinstimmend (`tool_vorgabe_gegenpruefung.md`) |

## Entscheidungen vom 30.11.2026

| Thema | Entscheidung |
|---|---|
| Fehlerart Ik max / Ik min | Staffelung bleibt bei Ik″ max 3-pol. (Phasen), Ik″ min 2-pol. (Empfindlichkeit) und Ik1″ (Erde), so wie DIN EN 60909-0, Tabelle 2. Wo Z0 < Z1 ist (K1, K5), meldet das Tool den größeren ein- bzw. zweipoligen Strom mit Erdberührung als Hinweis (Herleitung `tool_vorgabe_kurzschluss.md`, Abschnitt 12) |
| Bezeichnungen | Alle Tabellen und Eingabefelder nennen die Fehlerart, festgelegt an einer Stelle in `konstanten_netz.py` |
| Faktor 2/√3 | Über symmetrische Komponenten hergeleitet und getestet. Literaturstelle weiter offen |
| Hauptschutz | Rollen aus den Rechenkernen: Trafo ab 5 MVA 87T, darunter Buchholz + UMZ, Leitung nach Gerät (21 oder 87L), Motor 50-2 + 49 (`tool_vorgabe_schutzrollen.md`) |
| Richtung der Staffelung | Von unten nach oben (vom Verbraucher zur Einspeisung), so arbeitet das Tool schon |
| Tab-Vorgabe | Wird beim Übernehmen eines Vorschlags im Element gemerkt (Merkfelder `_tab:` / `_grund:`), Übersicht je Gerät als Standardansicht der Einstellliste |
| Gegenprüfung | pandapower optional, Phasenfehler 3-polig max (Motorbeitrag mit μ·q zur Verzögerung der Stufe, p = 1) und 2-polig min, Ring je Lage (`tool_vorgabe_gegenpruefung.md`) |

## Entscheidungen vom 08.12.2026 (vor dem ersten Testlauf mit Max' Netzen)

| Thema | Entscheidung |
|---|---|
| Ausgeschaltete Quellen | Notstrom und Reserve im Zustand „aus“ erlaubt, Inselbetrieb über Generator gesperrt |
| Freigabe der Einstellliste | Werte der Tabelle werden nachgeprüft, „nicht freigegeben“, solange rot |
| Motoranlauf | Vorschlag setzt die Untergrenze selbst: I>-Stufen ≥ 1,2 × (Anlaufstrom + übrige Motoren), NPAG C1 |
| Motor 50-1 und 51 | 50-1 über den Anlauf (unter 50-2), 51-Kennlinie per T über Anlaufzeit + 1 s (NPAG C9) |
| Schalter am Motor | „Anlauf im Gerät abgefangen“ gilt für 50-1 und 51, Liste nennt Werte der dyn. Parameterumschaltung |
| Nicht lösbar | Über die Zeit wird nicht gelöst (passt nie unter den Netzbetreiber), Wert bleibt, rot mit Abhilfe |
