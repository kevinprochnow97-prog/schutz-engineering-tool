# Checkliste Browser-Durchlauf (Baustein 14)

Stand 08.12.2026 (Motoranlauf im Vorschlag, Freigabe der Einstellliste). Start: `python -m streamlit run app.py`, Tab „Netz“.
Die Sollwerte unten stammen aus einem automatischen Durchlauf (AppTest, alle Schalter an).
Weicht im Browser etwas davon ab, bitte notieren. Dauer: ca. 30 bis 45 Minuten.

Beim Durchklicken nur notieren, **was unklar, umständlich oder an der falschen Stelle ist**.
Nichts davon muss sofort gelöst werden.

Reihenfolge der Abschnitte im Tab (zur Orientierung):
Netz bearbeiten → Kurzschluss → Schutzstufen und Hauptschutz (A) → Zeitstaffelung und
Diagramm → Staffelvorschlag → **Motoranlauf (D)** → Gegenprüfung pandapower (F) → Erdfehler →
Einstellliste und Übersicht je Gerät (B)

---

## 1. Referenznetz („📂 Beispielnetz laden“)

| Nr. | Wo | Was prüfen | Soll | ✓ / Notiz |
|---|---|---|---|---|
| 1.1 | Kopf | Struktur erkannt | Strahlennetz · 5 Knoten · 6 Elemente · 🟢 | |
| 1.2 | Kurzschluss | Schalter an, Tabelle Eingabe gegen Rechnung | 5 Zeilen, Hinweise ℹ️ zu K1 und K5 (Z0 < Z1) | |
| 1.3 | Kurzschluss | Ausklapper „Welcher Strom wofür“ | verständlich ohne Vorwissen? | |
| 1.4 | Schutzstufen (A) | Tabelle hat Spalte „Rolle“ | 16 Stufen | |
| 1.5 | Hauptschutz (A) | Tabelle „Hauptschutz je Betriebsmittel“ | 6 Zeilen, M1: 50-2 + 49, Fenster OK | |
| 1.6 | Hauptschutz (A) | Ausklapper „Alle Schutzfunktionen der Tabs“ | 57 Zeilen. Zu lang? Filter nötig? | |
| 1.7 | Zeitstaffelung | Ampel Ist-Werte | 🔴 Gesamt: 1 OK, 6 Prüfen! (erwartet, Tab-Werte sind nicht gestaffelt) | |
| 1.8 | Staffelvorschlag | Schalter an | 5 Ansprechwerte, 1 Zeitfaktor (M1 Ip T 0,50 → 2,23), 8 Zeiten, Zeit 🟡, Strom 🟡 (siehe Abschnitt 4) | |
| 1.9 | Staffelvorschlag | gelbe Warnung „Kette passt nicht unter den Schutz des Netzbetreibers: T1 (OS) braucht 1,00 s, E1 löst bei 1,20 s aus“ | Ist der Satz verständlich? (1,00 s < 1,20 s, gemeint ist: Abstand kleiner als Soll) | |
| 1.10 | Motoranlauf (D) | Abschnitt „Anlauf der Motoren gegen die I>-Stufen“ (Ist-Werte) | 🔴 3 Stufen: M1 Ip, M1 I> (50-1), L1 Iph>. Im Vorschlag keine 🔴 mehr | |
| 1.11 | Gegenprüfung (F) | Schalter an, „Einstellwerte im Netz (Ist)“ | 🔴 6 OK, 6 Prüfen! | |
| 1.12 | Gegenprüfung (F) | auf „mit Staffelvorschlag“ umschalten | 🟢 12 OK | |
| 1.13 | Gegenprüfung (F) | Ausklapper Details, Ik Tool gegen pandapower | Abweichung praktisch 0 | |
| 1.14 | Erdfehler | Schalter an | Hinweis „keine wirksamen Erdstufen“ (erwartet im Referenznetz) | |
| 1.15 | Einstellliste (B) | Ansicht „je Gerät“ (Standard) | „Alle 6 Geräte sind so eingestellt, wie ihr Tab es vorgibt“, darüber 🔴 „Nicht freigegeben: 5 Geräte …“ (Ist) | |
| 1.15a | Einstellliste (B) | Inhalt „Staffelvorschlag“ wählen | 🟡 „Freigegeben mit Hinweisen: keine roten Befunde, Hinweise bei T1“, „5 von 6 Geräten weichen … ab (14 Werte)“, M1 Ip „T 0,50 → 2,23“ | |
| 1.15b | Einstellliste, Trafo-Zeilen | T1 I> OS: Adr.2015 mit 1,50 × IN, Hinweis „Wert in I/InS …“; US-Stufen 2115/2112 mit Hinweis Adr. 130/430 (Korrektur 02.12.) | |
| 1.16 | Vorschlag übernehmen | „✅ Vorschlag ins Netz übernehmen“, dann Einstellliste | gelbe Zeilen mit Tab → Netz und Grund | |
| 1.17 | nach Übernahme | Zeitstaffelung und Gegenprüfung (Ist) | grün bzw. nur Netzbetreiber gelb | |
| 1.18 | Export | beide CSV herunterladen, in Excel öffnen | Umlaute, Dezimalkomma, Spalten lesbar | |

## 2. Ring-Beispiel („🔁 Ring-Beispiel laden“)

| Nr. | Was prüfen | Soll | ✓ / Notiz |
|---|---|---|---|
| 2.1 | Warnung „eingegebene Werte passen nicht zu jeder Trennstellenlage“ (K3 in Lage „L1 offen“ −13,7 %) | erscheint, verständlich? | |
| 2.2 | Ringvorschlag an | Warnung für Lage K34, L1, L2: T1 (OS) braucht 1,70 s | |
| 2.3 | Ik-Quelle „berechnet“ (Standard): Ringvorschlag übernehmen, Gegenprüfung Lage für Lage | 🔴 in allen Lagen (K34 offen 4, L1 offen 6, L2 offen 2 rot). Grund: Kette passt nicht unter E1 1,20 s (Befund 01.12., siehe Abschnitt 4 f) | |
| 2.4a | Netz neu laden, Ik-Quelle „eingegeben“, Ringvorschlag übernehmen, Gegenprüfung | alle drei Lagen 🟢 | |
| 2.4 | Motoranlauf (Ist) | wie Referenznetz 🔴 3 Stufen | |
| 2.5 | Ringvorschlag (Ik eingegeben) | 16 Werte, darunter L1 Iph> und L2 Iph> über den Anlauf von M1 (je nach Lage über L1 oder L2), M1 50-1 und M1 Ip T 2,23. Einstellliste mit Ringvorschlag: 🟡 nur T1 | |

## 3. Erdfehler-Beispiel („⏚ Erdfehler-Beispiel laden“)

| Nr. | Was prüfen | Soll | ✓ / Notiz |
|---|---|---|---|
| 3.1 | Motoranlauf (Ist) | 🔴 5 Stufen (M1 Ip, M1 50-1, L1 Iph>, M2 Ip, M2 50-1), 🟡 L2 Iph> | |
| 3.1a | Staffelvorschlag | 7 Ansprechwerte, 2 Zeitfaktoren (M1 2,23, M2 1,57), 8 Zeiten, Strom 🟡 | |
| 3.2 | Erdstaffelvorschlag an | 🟢 Erdstaffelung OK | |
| 3.3 | Einstellliste | 7 Geräte, Erdstufen in der Übersicht je Gerät | |
| 3.4 | Einstellliste, Inhalt „Staffelvorschlag“ | 🔴 L1, L2 (Erdstufen nicht gestaffelt, Erdvorschlag fehlt). Mit „Staffel- und Erdvorschlag“ 🟡 nur T1 | |

---

## 4. Motoranlauf (Punkt 3, 08.12.2026)

Seit 08.12.2026 hebt der Staffelvorschlag die Stufen selbst über den Anlauf (vorher nur Meldung).
Regel: jede I>-Stufe im Pfad ≥ 1,2 × (Anlaufstrom + Nennstrom der übrigen Motoren), Motor-51-Kennlinie
erst nach Anlaufzeit + 1 s (Herleitung `tool_vorgabe_stromstaffelung.md`, Abschnitt 8).

| Nr. | Was prüfen | Soll | ✓ / Notiz |
|---|---|---|---|
| 4.1 | Referenznetz, Staffelvorschlag, „Was ist zu ändern“ | M1 I> (50-1) 342 → 904 A „1,2 × Anlaufstrom M1“, L1 Iph> 360 → 906 A „nicht unter M1 I> (50-1) (Anlauf)“, Zeile „Zeitfaktor T“ M1 Ip 0,50 → 2,23 | |
| 4.2 | Details „3. Gegenprüfung Strom“ | Anlauf-Zeilen alle 🟢 | |
| 4.3 | Parameter-Editor M1: „Anlauf im Gerät abgefangen (50-1 und 51)“ = ja | Vorschlag ändert M1 50-1 und Ip nicht mehr, L1 Iph> 903 A „1,2 × Anlaufstrom M1“ | |
| 4.4 | dazu Einstellliste „Alle Spalten“, Spalte Hinweis bei M1 50-1 und Ip | „im Anlauf 50c-1 (Adr. 1803) mindestens 902 A = 6,01 A sek. … Active Time (Adr. 1704) mindestens 9,0 s“ | |
| 4.5 | Verständlich? Die Adressen 1701 ff. stammen aus den SIPROTEC-4-Handbüchern 7SJ61/62/64, für den 7SJ66 noch zu bestätigen | | |

Offene Fragen aus dem Durchlauf vom 01.12. (c, d, e sind am 08.12.2026 entschieden):

| Frage | Antwort |
|---|---|
| a) Wo soll die Anlaufmeldung der Ist-Werte stehen: wie heute nach dem Staffelvorschlag oder direkt unter der Zeitstaffelung? | |
| b) Reicht im Vorschlag „Strom: Hinweis“ mit den Anlaufzeilen in den Details, oder soll der Anlauf getrennt angezeigt werden? | |
| f) Ring-Beispiel mit berechneten Ik ist mit E1 = 1,20 s nicht selektiv (siehe 2.3). Beispielnetz so lassen (zeigt die Grenze, gut für die Arbeit) oder E1-Zeit bzw. Netz anpassen? | |

## 5. Allgemein

| Frage | Notiz |
|---|---|
| Was war beim ersten Hinsehen unklar? | |
| Welche Tabelle ist zu breit oder zu lang? | |
| Welcher Text ist zu technisch? | |
| Was hast du gesucht und nicht gefunden? | |
