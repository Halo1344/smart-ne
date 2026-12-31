# Smart NE – Multi Battery Control v0.1.1 (Alpha)

Eigenständige Home-Assistant Custom Integration für eine gemeinsame, SOC-abhängige
Netzleistungsregelung von einem oder mehreren Batteriespeichern. DE/EN, keine YAML-
Automationen oder Node-RED erforderlich. **Entwicklungsfassung.** Die Version
0.1.0 wurde an einem realen SF3000 Hybrid Pro erprobt, mit zeitweisen
Messwertausfällen; 0.1.1 erweitert zunächst die Diagnose und ist noch nicht
an der realen Anlage getestet.

## Update von 0.1.0 auf 0.1.1

1. Steuerfreigabe ausschalten und den tatsächlichen Stopp (0 W AC-Ausgang)
   am Speicher prüfen. HA-Konfiguration sichern.
2. Neues ZIP in den HA-Konfigurationsordner hochladen. Im Terminal:

   ```sh
   cd /config
   unzip -o smart-ne-v0.1.1-alpha.zip 'custom_components/*'
   ha core check
   ha core restart
   ```

   Die letzte Zeile erst ausführen, wenn die Konfigurationsprüfung erfolgreich
   war. `-o` ersetzt die bisherigen Integrationsdateien; die HA-Konfiguration
   und bestehenden Entitätskennungen bleiben unverändert. Kein Entfernen oder
   erneutes Hinzufügen der Integration nötig. Version 0.1.0 ZIP für Rückkehr
   aufbewahren. Nach Neustart bleibt die Steuerfreigabe aus.
3. Unter Smart NE → Sensoren erscheinen Alter und Status von Netzmesswert
   und optionalem Ersatzmesswert sowie „Letzte Messwertstörung“ und
   „Messwertstörungen seit Integrationsstart“. Am virtuellen Speichergerät
   stehen „Alter SOC-Messwert“ und „Status SOC-Messwert“.
4. Im Trockenlauf beobachten. Sobald eine Störung erscheint,
   „Diagnosedaten herunterladen“ antippen und die JSON-Datei zur Auswertung
   bereitstellen. Sie enthält bis zu 50 Fehler-/Erholungsereignisse der
   laufenden Instanz mit Zeitstempel, Messwertalter und Grenzwert.

Das Alter misst die Zeit seit dem letzten **HA-Zustandsbericht**
(`last_reported`, ersatzweise `last_updated`), nicht den physikalischen
Messzeitpunkt im Gerät. Auch gleichbleibende Werte können frisch sein.
Bei „Nicht verfügbar“ kann das Alter klein sein, da HA den Ausfall gerade
gemeldet hat. „Letzte Messwertstörung“ bleibt nach einer Erholung sichtbar.
Zähler und Diagnose-Ereignispuffer beginnen nach einem Integrations-Neuladen
neu; der HA-Verlauf bzw. die Systemlogs können darüber hinaus Auskunft geben.
Die Sicherheitsabschaltung bleibt unverändert. Eine erholte Datenquelle
schaltet echte Befehle nicht automatisch wieder frei.

## Installation lokal (dein erster Test)

1. HA Core möglichst aktuell, mindestens 2026.7.0 (Indevolt-Aktionen mit 0 W).
   Die vorhandene offizielle Indevolt-Integration bleibt installiert.
2. HA-Konfiguration sichern. Im ZIP befindet sich `custom_components/smart_ne`.
   Den Ordner `smart_ne` vollständig in `/config/custom_components/` kopieren,
   z. B. über Samba oder File Editor. Ergebnis:
   `/config/custom_components/smart_ne/manifest.json`.
3. Home Assistant **neu starten**. Einstellungen → Geräte & Dienste →
   Integration hinzufügen → nach **Smart NE** suchen.
4. Eine zentrale Instanz anlegen. Den Gesamtleistungssensor des Shelly Pro 3EM
   am Netzanschlusspunkt wählen (nicht Energie in kWh, nicht Leistungswerte einer
   einzelnen Phase). Alternativ EcoTracker. Optional zweiter Zähler als Ersatz.
   Vorzeichen anhand einer bekannten Verbrauchsänderung prüfen: intern + = Bezug,
   − = Einspeisung. Bei gegensätzlichem Vorzeichen den Schalter aktivieren.
5. Als Schnittstelle `indevolt` wählen. Dein SF3000 Hybrid Pro im Geräteauswahldialog
   auswählen (interner Modellname ggf. CMS-SF2000); den Gesamt-SOC desselben Geräts
   auswählen. Kapazität in Wh angeben (bei 5,60 kWh = 5600 Wh).
6. Min. SOC, Wiederfreigabe, max. Lade-SOC und passende, **an deiner Anlage
   zulässige** Lade-/Entladeleistungsgrenzen setzen. 0 W bedeutet Stopp;
   aktive Mindestleistung wird bei einer Leistungsanforderung unterhalb davon
   nicht erzwungen. Ladefreigabe pro Speicher ist erlaubt, aber global anfangs aus.
7. Es erscheinen ein Smart-NE-Hauptgerät sowie ein virtuelles Gerät pro Speicher.
   Die Entitäten können grafisch einem Dashboard hinzugefügt werden.

## Erstinbetriebnahme – auf keinen Fall sofort aktivieren

- Standardmäßig **Trockenlauf**, nach Neustart immer erneut ohne Freigabe. Die
  berechneten Leistungen sind Empfehlungen, keine tatsächlichen Gerätebefehle.
  Trockenlauf berücksichtigt die aktuell gemessene Netzlast als Einzel-Schätzung,
  simuliert aber keinen realen geschlossenen Regelkreis.
- Entwicklerwerkzeuge → Aktionen: Prüfen, ob `indevolt.charge` und
  `indevolt.discharge` mit Geräteauswahl, `power` und `target_soc` vorhanden sind.
  **0 W muss unterstützt werden.** Die Aktion begrenzt Leistung, sie garantiert
  nicht die tatsächliche Abgabe. Technische Leistungsgrenzen des konkreten Geräts
  und der Installation sind zu beachten.
- Andere NE-Automationen/EMS/Regler, die dieselben Speicher steuern, für den
  geplanten Test deaktivieren. Die Echtzeitsteuerung wird beim Senden einer
  Indevolt-Aktion automatisch gewählt; Verhalten bei direkt angeschlossener PV,
  Standby, Netzladen und Echtzeitmodus ist geräte-/firmwareabhängig.
- Zunächst Netzsollwert +5 W oder +10 W, Hysterese ±10 W, Regelintervall 5 s,
  Verstärkung 0,6. Gesamtentladegrenze und Geräte-Maximalleistung für den ersten
  kontrollierten Versuch deutlich reduzieren (z.B. 100 W, falls zulässig), nur
  Entladung, unter Aufsicht. Das ist ein Testvorschlag, kein Gerätegrenzwert.
- Nur wenn die angezeigte Netzleistung und Vorzeichen stimmen, **Steuerfreigabe
  (echte Befehle)** einschalten. Das sendet zuerst 0 W an alle aktivierten Speicher;
  vorausgesetzt die Aktionen akzeptieren 0 W. Danach wird auf eine neue Messung
  gewartet. Prüfe Netz- und tatsächliche Geräte-AC-Leistung in HA.
- Freigabe ausschalten: Integration versucht 0 W an alle ihr zugeordneten,
  aktivierten Geräte. Prüfe die tatsächliche Reaktion; danach gewünschten normalen
  Energie-Modus des Geräts selbst wiederherstellen. Automatische Wiederherstellung
  des vorherigen Gerätemodus ist nicht enthalten.
- Ladung erst separat testen; bei vorher deaktivierter Netzladung kann die
  Hardware eine zusätzliche Freigabe erfordern. Die Integration verändert
  `allow_grid_charging` nicht selbst. Prüfe die direkte PV-Ladung und AC-Ladung
  separat. Ein positiver Netzsollwert kann trotz Überschussregelung kleinen Bezug
  zulassen; Lastsprünge und Verzögerungen können temporär Netzbezug/Einspeisung
  verursachen. Keine garantierte Nulleinspeisung oder zertifizierte Schutzfunktion.

## Einstellungen und mehrere Geräte

Einstellungen → Geräte & Dienste → Smart NE → Konfigurieren (Zahnrad).
Vor Änderungen an diesen Optionen Steuerfreigabe ausschalten und erfolgreichen
Stopp prüfen. Optionen laden die Integration ggf. neu.

- **Netzmessung:** Auswahl Haupt-/Ersatzsensor mit unabhängiger Vorzeichenumkehr.
  Bei Wechsel des aktiven Zählers während Steuerung wird vorsorglich gestoppt
  und Freigabe deaktiviert. Danach Ersatzsensor prüfen und bewusst neu freigeben.
- **Regelparameter:** zentraler Sollwert −30 bis +30 W, Hysterese,
  Regelintervall, Netz-/SOC-Timeout, Verstärkung, max. Änderung der
  Gesamtanforderung pro Schritt, separate Gesamtleistungsgrenzen,
  SOC-Rotation, SOC-Gewichtung, Lade-/Entladefreigabe.
- **Speicher hinzufügen / bearbeiten / entfernen:** individuelle Kapazität,
  SOC-Grenzen, min./max. aktive Leistungen und Richtungsfreigaben.
- **Geräte-Schaltschwellen:** je Richtung und Stufe (2, 3, …) Zuschaltung ab
  W und Abschaltung bis W einstellen. Stufen müssen aufsteigend sein.
  Standardeinstellung: zweiter Speicher ab 700 W, zurück bei ≤500 W.
  Dritter ab 1400 W, zurück bis 1000 W usw. Die zentrale Gesamtgrenze und
  Gerätewerte müssen zu den gewünschten Schaltschwellen passen.
  Wenn die Leistung kleiner als die Summe der Minima ist, werden weniger
  Speicher verwendet. Stufen werden nicht bei jeder neuen Messung neu gestartet.
- Die zentralen Einstellungen stehen zusätzlich als persistente HA-Zahl- bzw.
  Schalterentitäten bereit. Eine aktive Begrenzung herabzusetzen, sodass aktuelle
  Sollwerte sie überschreiten, oder die momentan benutzte Richtung zu sperren,
  beendet die Freigabe und sendet 0 W. Danach ggf. neu freigeben.
- `max. Änderung der Gesamtanforderung` (Rampenwert) muss mindestens der
  aktiven Mindestleistung jedes eingeschalteten Speichers entsprechen.
  Die Last kann trotzdem bei einem Gerätewechsel anders zwischen Geräten
  verteilt werden. Ein sehr kleiner Verstärkungsfaktor und eine hohe
  Mindestleistung können bewirken, dass ein Speicher nicht anläuft.

## Regelalgorithmus

Messwert + = Netzbezug. Sollwertfehler = Netzleistung minus Netzsollwert. Innerhalb
der Hysterese bleibt der bisherige Sollwert erhalten, sonst wird er um den
begrenzten, verstärkten Fehler korrigiert. Aus der letzten wirklich gesendeten
Sollwertsumme wird eine neue Gesamtanforderung gebildet; eine neue Messung
nach dem letzten Schreibvorgang ist Voraussetzung für weitere Korrekturen.
0 W zwischen Lade- und Entladerichtung. Begrenzung pro Anlage und Gerät.
Dieser einfache inkrementelle Regler ist **noch nicht für dynamische Hardware
abgestimmt**; betreibe ihn zuerst mit moderaten Limits und überwache die Reaktion.
Die Sollwerte sind keine bestätigten Ist-Werte.

Bei einem Speicher wird nur dieser ausgewählt. Bei mehreren startet der höhere
SOC mit Entladung (bei Gleichstand stabil nach interner Kennung). Erst nach
Erreichen der einstellbaren Differenz (Standard 5 Prozentpunkte) wird ein aktives
Gerät durch einen besser geeigneten Speicher ersetzt. Zum Laden gilt die
umgekehrte Priorität. Verteilung auf gleichzeitig aktive Speicher berücksichtigt
verfügbare SOC-Reserve (bzw. Abstand zum Ladeziel), Kapazität und einstellbare
Gewichtung. Bei 0 % Gewichtung wird nach Kapazität verteilt, bei 100 % zusätzlich
nach SOC-Reserve; Mindest-/Maximalleistungen können die ideale Verteilung ändern.

Bei SOC ≤ Mindest-SOC wird das Gerät gesperrt. Ab Mindest-SOC + Wiederfreigabe-
Differenz (und oberhalb des Mindest-SOC) wird es entsperrt. Sperrzustände aus dem
aktiven Betrieb werden gespeichert; bei unbekanntem Zustand innerhalb der
Hysterese ist ein Gerät konservativ gesperrt. Das Ladeziel stoppt Laden.
Regelung verwendet ausschließlich die AC-Aktionsschnittstelle; direkte
DC-PV-Ladung wird nicht separat gesteuert.

## Schnittstellen

- **Indevolt:** `indevolt.charge` / `indevolt.discharge`, Felder `device_id`,
  `power`, `target_soc`. Die offiziellen HA-Referenzen dokumentieren 0–2400 W,
  daher bleibt der Adapter hart auf diesen Bereich begrenzt. Ein 3000-W-Gerät
  kann somit mit diesem Adapter **nicht** bis 3000 W angesteuert werden.
- **signed_number (experimentell):** Geräte anderer Hersteller oder dokumentierte
  externe Setpoint-Anbindung: eine bidirektionale `number`-Entität wählen, Einheit
  W, 0 W Stopp, ganzzahlige 1-W-Schrittweite; intern positive Leistung =
  Entladung, negative = Ladung, wahlweise Vorzeichenumkehr. Keine beliebige
  Leistungsbegrenzungsentität als Sollwert verwenden. Der Hersteller muss den
  Stopp und die Sollwertsemantik ausdrücklich bestätigen. SOC-Schutz beim
  generischen Adapter beruht zusätzlich auf Software: eigene Geräteschutzgrenzen
  beibehalten, nicht auf Smart NE allein vertrauen.
- MQTT: keine MQTT-Installation, keine Topic-/Broker-Konfiguration durch Smart NE.
  Wenn du HA-Sensorupdates per MQTT bereits auf 5 s gebracht hast, ist das
  voreingestellte Intervall dafür passend. Die echte Rückmeldung hängt von
  Messintervall, Verarbeitung und Gerät ab. Gleiche Messwerte müssen als neue
  HA-Zustandsberichte ankommen, damit der Regler sie als frisch erkennt.

## Fehlerverhalten und Einschränkungen

Bei fehlendem/veraltetem Gesamt-Netzwert oder SOC eines eingeschalteten Speichers,
Kommunikationsfehler oder Zählerwechsel wird die Steuerfreigabe verlassen;
0 W wird versucht. Fehlgeschlagene Stopps werden im laufenden HA weiter versucht.
**Bei Netzwerkfehler, HA-Ausfall, Stromausfall oder Absturz kann die Software
keinen sicheren Stopp garantieren.** Ein zuletzt gesendeter Sollwert kann
hardwareseitig bestehen bleiben. Geräteeigene Sicherheitsgrenzen und Überwachung
sind unverzichtbar. Stopps, Betriebsmodi und tatsächliche Leistungen manuell prüfen.
Die Freigabe aus bedeutet nicht, dass die physische Batterie zwingend stillsteht.

Der erste Release enthält keine automatische Moduswiederherstellung, keine
integrierte HA-Karte, keine native MQTT-Schnittstelle, keine automatische
Geräteerkennung oder automatische Modell-Leistungsgrenzen, kein direktes
Firmware-API-Handling, keine Zeitplanfunktion, keine getrennte PV-Erzeugungs-
messung und keine geräteseitige Leistungsbestätigung.

## Marketplace / HACS: Installation und Updates

Smart NE wird als benutzerdefiniertes Repository bereitgestellt.

1. Vor Installation/Update einer bestehenden Instanz die Steuerfreigabe ausschalten,
   den tatsächlichen Stopp am Speicher prüfen und die HA-Konfiguration sichern.
2. In HA ab 2026.11 unter **Einstellungen → Marketplace** das Repository
   `https://github.com/Halo1344/smart-ne` per „Aus Link hinzufügen“ eintragen.
   Bei älteren Versionen über HACS → Benutzerdefinierte Repositories,
   Kategorie Integration.
3. Smart NE herunterladen/installieren und Home Assistant neu starten.
   Bei bestehender Smart-NE-Konfiguration die Integration nicht entfernen und
   nicht erneut hinzufügen. Die Domain und Entitätskennungen bleiben unverändert.
4. Bei einer Erstinstallation Smart NE unter Einstellungen → Geräte & Dienste
   hinzufügen. Bei Updates zunächst den Trockenlauf und die Diagnose prüfen.
5. Weitere veröffentlichte Versionen über die Update-Entität bzw.
   **Einstellungen → Updates** installieren. Vor jedem Update Schritt 1 beachten,
   nach dem Update HA neu starten und das Verhalten kontrollieren.

Die Versionsnummer 0.1.1 gehört zu einer Alpha-Entwicklungsfassung.
Die Installation über Marketplace wurde noch nicht an einer realen HA-Instanz
geprüft. Smart NE ist nicht im öffentlichen Marketplace-Katalog gelistet.

## Tests

`python -m unittest discover -s tests -v`

`python -m compileall -q custom_components`

27 Tests laufen mit Python 3.12 ohne HA: 14 Reglerlogik-Tests (inkl. 2000
zufälliger Kombinationen) und 13 Tests mit nachgebildeten HA-Diensten.
Sie sind keine echten HA- oder Hardwaretests; die neue Version muss an der
HA-Instanz und Hardware noch praktisch verifiziert werden.

## English summary

Install `custom_components/smart_ne` into your HA config directory; restart,
add Smart NE, select total grid power sensor and the correct sign, then battery
adapter and SOC. Configure per-device SOC/power limits and system limits.
Begins disarmed, with global AC surplus charging disabled. Verify dry-run
values and the real zero-W behavior before arming. Adding/editing/removing
devices and staging thresholds is available via Options. Official Indevolt
actions cap power at 2400 W; experimental signed-number adapter requires a
documented 1 W bidirectional setpoint with zero stop. The earlier alpha was
tested on an SF3000 Hybrid Pro; this diagnostic update has not yet been tested
on real HA/hardware. This is alpha software, not certified export protection.
All control may fail on communication loss; monitor and maintain hardware
limits. See German commissioning instructions above.

## References

- https://www.home-assistant.io/integrations/indevolt/
- https://www.home-assistant.io/actions/indevolt.charge/
- https://www.home-assistant.io/actions/indevolt.discharge/
- https://developers.home-assistant.io/docs/config_entries_config_flow_handler/
- https://developers.home-assistant.io/docs/config_entries_options_flow_handler/
