# AGENT.md – Leitfaden für KI-Coding-Agents

Diese Datei beschreibt Architektur, Konventionen und wichtige Hardware-Rahmenbedingungen für Agents, die an diesem Repository arbeiten.

## Projektziel

Lokale Heimnetz-Steuerung einer **Huawei SCharger-22KT-S0** Wallbox (Firmware `FusionCharge V100R022C10SPC070`), sodass der Gesamthausverbrauch über den Zähler **iAcMeter** ein konfigurierbares Limit (Standard: `9.0 kW`) nicht überschreitet.

## Architekturüberblick

- `main.py`: Einstiegspunkt. **Wichtig:** Die obersten Konstanten (`MAX_HOUSE_POWER_KW`, `SAFETY_MARGIN_W`, `WALLBOX_MODE`, `METER_HOST`, etc.) müssen leicht auffindbar und direkt editierbar bleiben.
- `wallbox_control/config.py`: Unveränderliche (`frozen=True`) Dataclasses `ControlConfig`, `MeterConfig`, `WallboxConfig` mit Validierung in `__post_init__`.
- `wallbox_control/meter.py`: `MeterReader` (ABC), `HuaweiModbusMeterReader` (Modbus TCP via `pymodbus.client.AsyncModbusTcpClient`), `SimulatedMeterReader`.
- `wallbox_control/wallbox.py`: `WallboxController` (ABC), `OCPPWallboxController` (OCPP 1.6J Server via `ocpp` + `websockets`), `ModbusWallboxController`, `SimulatedWallboxController`.
- `wallbox_control/controller.py`: `LoadManager` mit reiner Berechnungslogik (`compute_target_current_a`) und asynchroner Regelschleife (`step`, `run`).
- `tests/test_load_manager.py`: Unit-Tests für Limit-Einhaltung, Pause unter 6 A, Überlast-Sofortreaktion, Hysterese und Fail-Safe bei Zählerfehler.

## Wichtige technische Hinweise

1. **pymodbus >= 3.16 API:** `read_holding_registers` und `write_register` verwenden das Keyword-Argument `device_id=...` (nicht `slave=...`).
2. **Huawei SCharger-22KT-S0 (`V100R022C10SPC070`):** Auf diesem Firmware-Stand ist Modbus TCP auf der Wallbox typischerweise nicht für externe Schreibzugriffe offen. Daher ist `OCPPWallboxController` (`ocpp` 1.6J) der primäre Steuerungsweg, während `ModbusWallboxController` für `V100R023C10SPC200+` bereitsteht.
3. **iAcMeter:** Im Huawei-Ökosystem repräsentiert `iAcMeter` den AC-Zähler bzw. virtuellen Dongle-Zähler am Huawei Smart Dongle / Wechselrichter (Modbus TCP Port `502`, Register `37113`, `int32` big-endian).
4. **Sicherheitsregeln im Regelkreis:**
   - Zielströme werden auf `0.1 A` **abgerundet** (`math.floor`), um das 9-kW-Limit niemals durch Rundung zu überschreiten.
   - Überlast (`house_power_w > max_house_power_w`) und Zählerfehler müssen immer **sofort** ohne Hysterese-Verzögerung reagieren.

## Befehle zur Verifikation

Nach Änderungen immer ausführen:
```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\python.exe main.py --dry-run --steps 3
```
