# WallboxControll – Huawei SCharger-22KT-S0 Lastmanagement

Ein Python-Programm zur lokalen Steuerung einer **Huawei SCharger-22KT-S0** Wallbox im Heimnetzwerk.  
Ziel ist es, die Ladeleistung der Wallbox dynamisch so zu regeln, dass der gesamte Hausstromverbrauch (gemessen über **iAcMeter**) einen konfigurierbaren Maximalwert – standardmäßig **9 kW** – nicht überschreitet.

---

## Wichtige Merkmale

- **Leicht anpassbares Limit:** Der Grenzwert `MAX_HOUSE_POWER_KW = 9.0` (sowie Sicherheitsreserve, Hysterese und IP-Adressen) steht direkt ganz oben in `main.py`.
- **Hardware-angepasste Protokolle:**
  - **OCPP 1.6J Server (`ocpp`)**: Empfohlen für die Wallbox **Huawei SCharger-22KT-S0** mit Firmware **`FusionCharge V100R022C10SPC070`**. Bei dieser Firmware ist eine direkte Modbus-TCP-Steuerung durch Drittsysteme meist gesperrt; OCPP 1.6J (`SetChargingProfile`) funktioniert hingegen lokal im Heimnetz.
  - **Modbus TCP (`modbus`)**: Alternativ verfügbar, falls die Wallbox auf Firmware **`V100R023C10SPC200`** oder neuer aktualisiert wurde.
  - **iAcMeter Auslesung**: Über Huawei Modbus TCP (Smart Dongle / Wechselrichter, Port `502`, Standardregister `37113`).
- **Überlastschutz & Fail-Safe:**
  - Bei Überschreitung des 9-kW-Limits wird sofort heruntergeregelt (ohne Hysterese-Wartezeit).
  - Fällt die Verbindung zum `iAcMeter` aus, pausiert die Wallbox automatisch (`0 A`), um eine Überlastung sicher zu verhindern.
- **Trockenlauf / Simulation (`--dry-run`):** Testbar ohne angeschlossene Hardware.

---

## Projektstruktur

```text
WallboxControll/
├── main.py                      # Einstiegspunkt mit Benutzerkonfiguration am Dateianfang
├── requirements.txt             # Python-Abhängigkeiten
├── .env.example                 # Optionale Umgebungsvariablen
├── README.md                    # Diese Dokumentation
├── CHANGELOG.md                 # Änderungshistorie
├── AGENT.md                     # Leitfaden für KI-Coding-Agents
├── wallbox_control/
│   ├── __init__.py
│   ├── config.py                # Konfigurations-Dataclasses
│   ├── meter.py                 # iAcMeter / Modbus-TCP & Simulation
│   ├── wallbox.py               # OCPP 1.6J Server, Modbus-TCP & Simulation
│   └── controller.py            # LoadManager (Regelkreis, Hysterese, Fail-Safe)
└── tests/
    └── test_load_manager.py     # Unit-Tests für Regelung und Sicherheit
```

---

## Installation

1. Virtuelle Umgebung aktivieren (oder erstellen) und Abhängigkeiten installieren:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. Zentrale Parameter direkt am Anfang von `main.py` prüfen und an das eigene Heimnetz anpassen:
   - `MAX_HOUSE_POWER_KW = 9.0` (gewünschtes Hauslimit in kW)
   - `METER_HOST` (IP-Adresse des Huawei Smart Dongle / Wechselrichters)
   - `WALLBOX_MODE` (`"ocpp"` empfohlen für `V100R022C10SPC070`)

---

## Einrichtung in der FusionSolar App (Heimnetz)

### 1. iAcMeter / Smart Dongle (Modbus TCP aktivieren)
1. In der **FusionSolar App** als **Installateur** anmelden.
2. Unter *Einstellungen -> Kommunikationskonfiguration -> Dongle-Parametereinstellungen*:
   - **Modbus-TCP** auf **Aktivieren (Unbeschränkt)** stellen.
   - Standardport ist `502`, typische Unit-ID des Dongles ist `100` (je nach Anlage ggf. `1`).

### 2. Wallbox SCharger-22KT-S0 (OCPP 1.6J verbinden)
1. Direkt mit dem lokalen WLAN der Wallbox verbinden und als Installateur in der FusionSolar App anmelden.
2. Unter *O&M -> Drittanbieter-Managementsystem -> OCPP-Einstellungen*:
   - **Server-URL**: `ws://<IP-DIESES-RECHNERS>:8887/SCharger-22KT-S0`
   - Authentifizierung deaktiviert / lokal ohne TLS (im Heimnetz).
3. Lademodus lokal auf *Freies Laden / Autostart* stellen, damit das Python-Programm den Ladestrom dynamisch vorgeben kann.

> **Hinweis zur Firmware `V100R022C10SPC070`:** Sollte OCPP auf diesem Firmware-Stand in der App nicht erscheinen oder abbrechen, empfiehlt sich ein Firmware-Update über den Installateur/Huawei-Support auf `V100R023C10SPC200` oder neuer (dies schaltet zudem stabiles OCPP 1.6J und Modbus TCP frei).

---

## Nutzung & Tests

### Trockenlauf ohne Hardware
```powershell
.\.venv\Scripts\python.exe main.py --dry-run --steps 5
```

### Produktivbetrieb im Heimnetz
```powershell
.\.venv\Scripts\python.exe main.py
```

### Unit-Tests ausführen
```powershell
.\.venv\Scripts\pytest.exe -v
```
