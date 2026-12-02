# Checkliste Browser-Durchlauf (Baustein 14)

Stand 01.12.2026. Start: `python -m streamlit run app.py`, Tab „Netz“.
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
| 1.8 | Staffelvorschlag | Schalter an | 3 Ansprechwerte, 8 Zeiten geändert, Zeit 🟡, **Strom 🔴** (siehe Abschnitt 4) | |
| 1.9 | Staffelvorschlag | gelbe Warnung „Kette passt nicht unter den Schutz des Netzbetreibers: T1 (OS) braucht 1,00 s, E1 löst bei 1,20 s aus“ | Ist der Satz verständlich? (1,00 s < 1,20 s, gemeint ist: Abstand kleiner als Soll) | |
| 1.10 | Motoranlauf (D) | Abschnitt „Anlauf der Motoren gegen die I>-Stufen“ | 🔴 3 Stufen: M1 Ip, M1 I> (50-1), L1 Iph> | |
| 1.11 | Gegenprüfung (F) | Schalter an, „Einstellwerte im Netz (Ist)“ | 🔴 6 OK, 6 Prüfen! | |
| 1.12 | Gegenprüfung (F) | auf „mit Staffelvorschlag“ umschalten | 🟢 12 OK | |
| 1.13 | Gegenprüfung (F) | Ausklapper Details, Ik Tool gegen pandapower | Abweichung praktisch 0 | |
| 1.14 | Erdfehler | Schalter an | Hinweis „keine wirksamen Erdstufen“ (erwartet im Referenznetz) | |
| 1.15 | Einstellliste (B) | Ansicht „je Gerät“ (Standard) | „Alle 6 Geräte sind so eingestellt, wie ihr Tab es vorgibt“ | |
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
| 2.4 | Motoranlauf | wie Referenznetz 🔴 3 Stufen | |

## 3. Erdfehler-Beispiel („⏚ Erdfehler-Beispiel laden“)

| Nr. | Was prüfen | Soll | ✓ / Notiz |
|---|---|---|---|
| 3.1 | Motoranlauf | 🔴 5 Stufen (M1 Ip, M1 50-1, L1 Iph>, M2 Ip, M2 50-1) | |
| 3.2 | Erdstaffelvorschlag an | 🟢 Erdstaffelung OK | |
| 3.3 | Einstellliste | 7 Geräte, Erdstufen in der Übersicht je Gerät | |

---

## 4. Motoranlauf (Paket D): Sitzt die Meldung richtig?

Heute steht die Meldung an zwei Stellen:
- eigener Abschnitt **nach** dem Staffelvorschlag (Ist-Werte),
- als Zeilen „Anlauf“ in den Details des Vorschlags („3. Gegenprüfung Strom“).

Folge: In allen drei Beispielnetzen endet der Staffelvorschlag mit **„Strom: Prüfen!“**, obwohl die
pandapower-Gegenprüfung mit Vorschlag komplett grün ist. Rot ist allein der Anlauf.

Bitte beim Durchklicken entscheiden:

| Frage | Antwort |
|---|---|
| a) Wo soll die Anlaufmeldung stehen: wie heute, direkt unter der Zeitstaffelung (vor dem Vorschlag) oder im Vorschlag selbst? | |
| b) Soll „Strom: Prüfen!“ im Vorschlag auch durch den Anlauf rot werden, oder getrennt angezeigt werden (z. B. „Strom: OK · Anlauf: 3 Stufen prüfen“)? | |
| c) M1 Ip (51, AMZ, 1,2 × IN) wird beim eigenen Anlauf rot. Der Schalter „Anlauf im Gerät gesperrt“ gilt heute nur für 50-1. Soll er auch die 51 des Motors abdecken? | |
| d) L1 Iph> (360 A) liegt unter dem Anlaufstrom von M1 (752 A) und würde nach 0,5 s auslösen. Ist das im Beispielnetz so gewollt (Lehrbeispiel), oder sollen die Beispielnetze angepasst werden? | |
| e) Soll der Vorschlag beim Anlauf künftig selbst eine Untergrenze setzen (bisher bewusst nur Meldung, Entscheidung 17.11.2026)? | |
| f) Ring-Beispiel mit berechneten Ik ist mit E1 = 1,20 s nicht selektiv (siehe 2.3). Beispielnetz so lassen (zeigt die Grenze, gut für die Arbeit) oder E1-Zeit bzw. Netz anpassen? | |

## 5. Allgemein

| Frage | Notiz |
|---|---|
| Was war beim ersten Hinsehen unklar? | |
| Welche Tabelle ist zu breit oder zu lang? | |
| Welcher Text ist zu technisch? | |
| Was hast du gesucht und nicht gefunden? | |
