# KEW Gaskosten – Home Assistant (0.1.0)

Inoffizielle Custom Integration für die KEW-Erdgas-Grundversorgung.
Deutschsprachige Einrichtung über die Benutzeroberfläche, kein YAML für die Integration nötig.

## Installation jetzt (manuell)

1. Vorher ein Home-Assistant-Backup anlegen.
2. ZIP entpacken. Den vollständigen Ordner `custom_components/kew_gaskosten` nach
   `/config/custom_components/kew_gaskosten` kopieren. Der Ordner muss direkt die Datei
   `manifest.json` enthalten, nicht nochmals einen Unterordner.
3. Home Assistant **neu starten**.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → **KEW Gaskosten**.
5. Kumulativen Gaszähler wählen (Gesamtzählerstand, nicht Tagesverbrauch oder Momentanleistung).
   Die Einheit wird automatisch erkannt: m³, kWh, Wh, MWh.
6. Erwarteten Jahresverbrauch gemäß letzter Rechnung eintragen. Er bestimmt die Tarifstufe.
   Bei m³ zusätzlich Brennwert × Zustandszahl aus der KEW-Rechnung eintragen.
   Der vorgeschlagene Wert 10,5 kWh/m³ ist nur ein Beispiel.
7. Die Entitäten erscheinen unter Geräte & Dienste → KEW Gaskosten.
   Über „Konfigurieren“ kann der Zähler bzw. Jahresverbrauch geändert werden.

## HACS (benutzerdefiniertes Repository)

1. In Home Assistant **HACS → ⋮ → Benutzerdefinierte Repositories** öffnen.
2. Repository: `https://github.com/mksp1996/kew-gaskosten`
3. Kategorie: **Integration** wählen und hinzufügen.
4. **KEW Gaskosten** öffnen und herunterladen.
5. Home Assistant neu starten.
6. Einstellungen → Geräte & Dienste → Integration hinzufügen → KEW Gaskosten.

Dieses Repository ist eine inoffizielle Testversion und nicht im HACS-Standardkatalog veröffentlicht.
Die HACS-Installation ist noch nicht praktisch getestet. Alternativ ist die manuelle Installation möglich.

## Tarifstufen

Referenzwerte laut KEW, Stand 01.12.2026 (brutto):

| Erwarteter Jahresverbrauch | Arbeitspreis €/kWh | Monatlicher Grundpreis |
|---|---:|---:|
| 0–2.000 | 0,14939 | 5,95 € |
| über 2.000–10.000 | 0,14463 | 7,93 € |
| über 10.000–25.000 | 0,14189 | 10,41 € |
| über 25.000–50.000 | 0,14046 | 13,49 € |
| über 50.000–100.000 | 0,13915 | 19,04 € |

Quelle: https://kew.de/gas/tarifuebersicht/grundversorgungstarif-und-ersatzversorgungstarif

Die Integration liest beim Start und alle sechs Stunden alle fünf Stufen aus der öffentlichen
KEW-Webseite aus. Bei einem Fehler bleiben zuletzt erfolgreich geladene Preise bzw. die
Referenzpreise erhalten. Der Sensor Preisstatus zeigt das an. Bei einer Layoutänderung
der Webseite muss ggf. der Parser angepasst werden. Die Tarifstufe wird über den
eingetragenen erwarteten Jahresverbrauch gewählt; keine automatische rückwirkende Umstufung.

## Energie-Dashboard

Einstellungen → Dashboards → Energie → Gasquelle hinzufügen:

* Gasverbrauch: Entität **Gasverbrauch seit Einrichtung** (kWh).
* Kostenverfolgung: „Entität, die die Gesamtkosten verfolgt“ wählen.
* Entität **Gaskosten gesamt** auswählen (Verbrauch + Grundpreis).
* Alternativ **Verbrauchskosten gesamt** verwenden, wenn das Energie-Dashboard keine
  Grundkosten anzeigen soll. Nicht zusätzlich einen statischen Preis angeben.

Bei einem Home Assistant mit Währung EUR sind die Kostensensoren entsprechend kompatibel
angelegt. Statistiken können erst nach einiger Zeit erscheinen. Bei fehlender Entität
in der Auswahl bitte die Entitäts-ID prüfen und die HA-Protokolle auf Fehler untersuchen.
Nicht zusätzlich denselben Gasverbrauch über einen zweiten Gaszähler hinzufügen.

## Lovelace

Die beiliegende Datei `dashboard.yaml` enthält eine Standardkarte ohne weitere HACS-Karten.
Im gewünschten Dashboard eine manuelle Karte hinzufügen und deren YAML durch den Inhalt
ersetzen. Falls Home Assistant abweichende Entitäts-IDs vergeben hat, die IDs anpassen
(Einstellungen → Geräte & Dienste → Entitäten). Alternativ die Entitäten direkt in einer
Entitätenkarte auswählen.

## Berechnung und Grenzen

* Der erste Zählerstand ist die Basis; bestehende historische Verbräuche werden nicht
  berechnet. Kosten heute/Monat/Jahr laufen seit Installation, nicht rückwirkend.
* Positive Differenzen werden in kWh umgerechnet und zum jeweils letzten verfügbaren
  Arbeitspreis verbucht. Preisänderungen werden ab erfolgreichem Abruf angewendet,
  nicht zum rückwirkenden Tarif-Stichtag.
* Monatlicher Grundpreis wird zeitanteilig über die tatsächlichen Kalendertage
  verteilt; er läuft auch bei null Verbrauch. Kosten und Basisstand werden in
  Home Assistants lokalem Storage gesichert.
* Nach Ausfall oder Neustart wird der verfügbare neue Zählerstand mit dem letzten
  bekannten Stand verglichen. Die Differenz wird dem Tag der Erfassung zugerechnet,
  nicht über die Ausfalltage verteilt. Während des Ausfalls gelten die letzten
  bekannten Preise. Bei Zählerwechsel oder kleinerem Stand wird ein neuer Basiswert
  gesetzt; möglicher Verbrauch bis zum Reset bleibt unberücksichtigt.
* Bei einem unerwarteten Wechsel der Zählereinheit wird die Verbrauchsberechnung
  angehalten. Die Integration dann neu konfigurieren. Der Grundpreis läuft weiter.
* Dies ist eine Kostenschätzung, keine abrechnungsgenaue KEW-Rechnung. Die KEW kann
  nach tatsächlichem Verbrauch anders einstufen; Preise und Faktor bitte regelmäßig prüfen.
* Die Rechenlogik und ein simuliertes Webseitenformat sind mit Unit-Tests geprüft.
  Die Integration ist eine Testversion: noch nicht in einer laufenden Home-Assistant-
  Installation oder gegen den live ausgelieferten HTML-Quelltext getestet.

## Entwicklertests

`python -m unittest discover -s tests -v`

Kein offizielles Produkt der KEW AG. Keine Kundenportal-Anmeldung erforderlich.
