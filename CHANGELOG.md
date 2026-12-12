# Changelog

Alle wesentlichen Änderungen an diesem Projekt werden in dieser Datei dokumentiert.  
Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [0.1.0] - 2026-12-12

### Hinzugefügt
- Initiale Projektstruktur im Paket `wallbox_control/` (`config.py`, `meter.py`, `wallbox.py`, `controller.py`).
- Zentrale, leicht anpassbare Benutzerkonfiguration direkt am Anfang von `main.py` (`MAX_HOUSE_POWER_KW = 9.0` als Standard).
- `LoadManager` mit 9-kW-Hausanschlussbegrenzung, Sicherheitsreserve, Hysterese, Mindestschaltintervall, sofortiger Überlastabsenkung und Fail-Safe-Pause (`0 A`) bei Zählerausfall.
- `OCPPWallboxController` (OCPP 1.6J WebSocket-Server) für die **Huawei SCharger-22KT-S0** (`FusionCharge V100R022C10SPC070`).
- `ModbusWallboxController` als Alternative für neuere Firmware-Stände (`V100R023C10SPC200+`).
- `HuaweiModbusMeterReader` zum Auslesen der Hausleistung über `iAcMeter` / Huawei Smart Dongle (Modbus TCP Port `502`, Register `37113`).
- `SimulatedMeterReader` und `SimulatedWallboxController` sowie CLI-Optionen `--dry-run` und `--steps`.
- Unit-Tests in `tests/test_load_manager.py` inkl. `pytest`-Lauf.
- Dokumentation: `README.md`, `CHANGELOG.md`, `AGENT.md`, `.env.example`, `requirements.txt`, `.gitignore`.
