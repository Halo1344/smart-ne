"""Generate matching German and English translation dictionaries."""
import json
from pathlib import Path

ROOT = Path(__file__).parent / "custom_components" / "smart_ne"
labels = {
"name": ("Name","Name"), "meter": ("Netzleistungssensor","Grid power sensor"),
"meter_reverse": ("Vorzeichen umkehren (Netzbezug negativ)","Reverse sign (import negative)"),
"backup": ("Ersatz-Netzleistungssensor (optional)","Backup grid power sensor (optional)"),
"backup_reverse": ("Vorzeichen des Ersatzsensors umkehren","Reverse backup sensor sign"),
"adapter": ("Steuerungsschnittstelle","Control interface"), "device": ("Indevolt-Gerät","Indevolt device"),
"soc": ("Gesamt-SOC-Sensor","Total battery SOC sensor"), "capacity": ("Nutzbare Kapazität","Usable capacity"),
"control": ("Signierter Leistungssollwert (number)","Signed power setpoint (number)"),
"reverse": ("Leistungsrichtung umkehren (positiv = Laden)","Reverse setpoint sign (positive = charging)"),
"min_soc": ("Minimaler SOC / Entladesperre","Minimum SOC / discharge lock"),
"release": ("Wiederfreigabe über min. SOC","Unlock above min. SOC"),
"max_soc": ("Maximaler Lade-SOC","Maximum charging SOC"),
"dmin": ("Min. aktive Entladeleistung","Min. active discharge power"), "dmax": ("Max. Entladeleistung","Max. discharge power"),
"cmin": ("Min. aktive Ladeleistung","Min. active charge power"), "cmax": ("Max. Ladeleistung","Max. charge power"),
"enabled": ("Speicher in Regelung einbeziehen","Include battery in control"),
"discharge_enabled": ("Entladung erlauben","Allow discharge"),
"charge_enabled": ("PV-Überschussladung erlauben","Allow surplus charging"),
"target": ("Netzsollwert","Grid target"), "deadband": ("Hysterese ±","Deadband ±"), "interval": ("Regelintervall","Control interval"),
"meter_timeout": ("Max. Alter Netzmesswert","Max. grid reading age"),
"soc_timeout": ("Max. Alter SOC","Max. SOC reading age"),
"gain": ("Regelverstärkung","Control gain"), "ramp": ("Max. Änderung der Gesamtanforderung pro Zyklus","Max. total request change per cycle"),
"discharge_limit": ("Gesamte Entladegrenze","Total discharge limit"),
"charge_limit": ("Gesamte Ladegrenze","Total charge limit"),
"rotation": ("SOC-Wechseldifferenz","SOC rotation difference"),
"weight": ("SOC-Gewichtung","SOC weighting"),
"battery": ("Speicher","Battery"), "direction": ("Richtung (discharge = Entladen, charge = Laden)","Direction"),
"stage": ("Anzahl aktiver Speicher","Number of active batteries"),
"on": ("Zuschalten ab Gesamtanforderung","Add at total demand"),
"off": ("Abschalten bis Gesamtanforderung","Remove at total demand"),
}
errors = {
"invalid_meter": ("Bitte unterschiedliche Zähler und einen Namen auswählen.","Choose distinct meters and a name."),
"invalid_battery": ("Ungültige SOC-, Kapazitäts- oder Leistungsgrenzen.","Invalid SOC, capacity or power limits."),
"invalid_mapping": ("Der SOC-Sensor muss zum gewählten Indevolt-Gerät gehören.","SOC sensor must belong to the selected Indevolt device."),
"duplicate_battery": ("Gerät, SOC oder Steuerschnittstelle bereits eingerichtet.","Device, SOC or control is already configured."),
"invalid_settings": ("Messwert-Timeout muss mindestens dem Regelintervall entsprechen.","Meter timeout must be at least the control interval."),
"invalid_thresholds": ("Abschaltschwelle kleiner als Zuschaltung; Stufen streng aufsteigend.","Off threshold must be lower than on; stages must strictly increase."),
}
aborts = {
"already_configured": ("Eine zentrale Smart-NE-Regelung ist bereits eingerichtet.","A central Smart NE controller is already configured."),
"disarm_first": ("Bitte die Steuerfreigabe ausschalten und prüfen, dass kein Stopp mehr aussteht.","Disarm first and ensure no stop is pending."),
"last_battery": ("Mindestens ein Speicher muss eingerichtet bleiben.","Keep at least one configured battery."),
"one_battery": ("Schaltschwellen sind erst ab zwei Speichern erforderlich.","Staging requires at least two batteries."),
}
battery_keys = ["name","soc","device","control","reverse","capacity","min_soc","release","max_soc","dmin","dmax","cmin","cmax","enabled","discharge_enabled","charge_enabled"]
battery_desc = ("Indevolt: Gerät und zugehörigen Gesamt-SOC wählen. Nur bestätigte Leistungsgrenzen setzen (Aktionen max. 2400 W). Alternativ: signierter number-Sollwert in W, 0 = Stopp, Schrittweite 1 W. Die reale Hardware muss das unterstützen.",
                "Indevolt: Select device and its total SOC. Use verified limits only (actions max 2400 W). Alternatively a signed number setpoint in W, zero = stop, 1 W step. Hardware must support this.")
adapter_desc = ("indevolt = offizielle HA-Aktionen; signed_number = dokumentierte bidirektionale number-Entität mit 0 W Stopp.",
                "indevolt = official HA actions; signed_number = documented bidirectional number entity with zero stop.")
meter_desc = ("Gesamtleistung am Netzanschlusspunkt wählen, nicht eine Phase oder den PV-Ertrag. Import ist intern positiv, Export negativ. Keine Befehle beim Einrichten.",
              "Select total power at the grid connection, not a phase or PV production. Internal import is positive, export negative. Setup sends no commands.")
setting_keys = ["target","deadband","interval","meter_timeout","soc_timeout","gain","ramp","discharge_limit","charge_limit","rotation","weight","charge_enabled","discharge_enabled"]
sensor = {
"grid_power": ("Netzleistung","Grid power"), "planned_power": ("Berechnete Leistung","Planned power"),
"commanded_power": ("Zuletzt gesendete Leistung","Last sent power"), "status": ("Regelstatus","Control status"),
"source": ("Aktiver Netzsensor","Active grid sensor"), "error": ("Letzter Fehler","Last error"),
"active_devices": ("Regelnde Speicher","Controlling batteries"),"soc": ("Gesamt-SOC","Total SOC"),
"discharge_lock": ("Entladesperre","Discharge lock"),
"meter_age": ("Alter Netzmesswert","Grid reading age"),
"meter_health": ("Status Netzmesswert","Grid reading status"),
"backup_age": ("Alter Ersatzmesswert","Backup reading age"),
"backup_health": ("Status Ersatzmesswert","Backup reading status"),
"soc_age": ("Alter SOC-Messwert","SOC reading age"),
"soc_health": ("Status SOC-Messwert","SOC reading status"),
"last_data_fault": ("Letzte Messwertstörung","Last reading fault"),
"data_fault_count": ("Messwertstörungen seit Integrationsstart","Reading faults since load"),
}
reading_states = {
    "ok": ("Aktuell","Fresh"), "not_configured": ("Nicht eingerichtet","Not configured"),
    "missing": ("Entität fehlt","Entity missing"), "unknown": ("Unbekannt","Unknown"),
    "unavailable": ("Nicht verfügbar","Unavailable"), "stale": ("Veraltet","Stale"),
    "invalid_value": ("Ungültiger Wert","Invalid value"), "invalid_unit": ("Falsche Einheit","Invalid unit"),
    "invalid_timestamp": ("Ungültiger Zeitstempel","Invalid timestamp"),
    "future_timestamp": ("Zeitstempel liegt in Zukunft","Timestamp in future"),
    "invalid_config": ("Ungültige Konfiguration","Invalid configuration"),
}
states = {"dry_run":("Trockenlauf","Dry run"),"active":("Aktiv","Active"),"waiting":("Warte auf Messwert","Waiting for reading"),
"fault":("Störung – Freigabe aus","Fault – disarmed"),"stop_failed":("Stopp fehlgeschlagen","Stop failed"),
"missing_data":("Messwerte fehlen","Missing readings"),"locked":("Gesperrt","Locked"),"unlocked":("Freigegeben","Unlocked")}

for i, lang in enumerate(("de","en")):
    def trans(d): return {k:v[i] for k,v in d.items()}
    def form(title, desc, keys):
        return {"title":title[i],"description":desc[i],"data":{k:labels[k][i] for k in keys}}
    steps = {
        "user": form(("Smart NE einrichten","Set up Smart NE"),meter_desc,["name","meter","meter_reverse","backup","backup_reverse"]),
        "adapter":form(("Speicher-Schnittstelle","Battery interface"),adapter_desc,["adapter"]),
        "battery":form(("Speicher konfigurieren","Configure battery"),battery_desc,battery_keys),
    }
    opts = {
        "init":{"title":("Smart NE konfigurieren","Configure Smart NE")[i],
                "menu_options":trans({"meter":("Netzmessung","Grid measurement"),"settings":("Regelparameter","Control settings"),
                  "add":("Speicher hinzufügen","Add battery"),"edit":("Speicher bearbeiten","Edit battery"),
                  "remove":("Speicher entfernen","Remove battery"),"threshold":("Geräte-Schaltschwellen","Staging thresholds")})},
        "meter":form(("Netzmessung","Grid measurement"),meter_desc,["meter","meter_reverse","backup","backup_reverse"]),
        "settings":form(("Regelparameter","Control settings"),
            ("Parameter gelten für das Gesamtsystem. Ladefreigabe ist anfangs aus. Die Steuerfreigabe bleibt nach Neustart aus.",
             "Settings apply system-wide. Charging starts disabled. Hardware control is off after restart."),setting_keys),
        "add":form(("Speicher hinzufügen","Add battery"),adapter_desc,["adapter"]),
        "edit":form(("Speicher auswählen","Select battery"),("Adaptertyp kann nur durch Entfernen und Neuanlegen geändert werden.","To change adapter type, remove and add the battery again."),["battery"]),
        "remove":form(("Speicher entfernen","Remove battery"),("Nur nach geprüftem Stopp entfernen.","Remove only after verifying stop."),["battery"]),
        "battery":steps["battery"],
        "threshold":form(("Gerätestufe","Device stage"),("Richtung und Stufe auswählen, z.B. ab zwei Geräten.","Select direction and stage, e.g. two devices."),["direction","stage"]),
        "stage":form(("Schaltschwellen","Staging thresholds"),("Stufe {stage}, Richtung {direction}. Die Zuschaltung liegt oberhalb der Abschaltung.","Stage {stage}, direction {direction}. On must exceed off."),["on","off"]),
    }
    entity = {"sensor":{k:{"name":v[i]} for k,v in sensor.items()},
              "switch":{k:{"name":v[i]} for k,v in {
                  "armed":("Steuerfreigabe (echte Befehle)","Hardware control enable"),
                  "charge_enabled":labels["charge_enabled"],"discharge_enabled":labels["discharge_enabled"]}.items()},
              "number":{k:{"name":labels[k][i]} for k in setting_keys if k not in ("charge_enabled","discharge_enabled")}}
    entity["sensor"]["status"]["state"] = {k:states[k][i] for k in ("dry_run","active","waiting","fault","stop_failed","missing_data")}
    entity["sensor"]["discharge_lock"]["state"] = {k:states[k][i] for k in ("locked","unlocked")}
    for key in ("meter_health", "backup_health", "soc_health"):
        entity["sensor"][key]["state"] = trans(reading_states)
    data = {"title":"Smart NE – Multi Battery Control","config":{"step":steps,"error":trans(errors),"abort":trans(aborts)},
            "options":{"step":opts,"error":trans(errors),"abort":trans(aborts)},"entity":entity}
    (ROOT/"translations"/f"{lang}.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    if lang=="en": (ROOT/"strings.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
