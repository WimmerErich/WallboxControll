"""
Haupteinstiegspunkt für die Heimnetz-Steuerung der Huawei SCharger-22KT-S0 Wallbox.

WICHTIG: Alle zentralen Grenzwerte und Netzwerkparameter stehen direkt hier am
Dateianfang und lassen sich ohne Eingriff in die Programmlogik anpassen.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os

from wallbox_control.config import ControlConfig, MeterConfig, WallboxConfig
from wallbox_control.controller import LoadManager
from wallbox_control.meter import HuaweiModbusMeterReader, MeterReader, SimulatedMeterReader
from wallbox_control.wallbox import (
    ModbusWallboxController,
    OCPPWallboxController,
    SimulatedWallboxController,
    WallboxController,
)

# ==============================================================================
# BENUTZERKONFIGURATION (Hier Grenzwerte & Heimnetz-IPs einfach anpassen)
# ==============================================================================

# Maximal erlaubter Gesamthausverbrauch in kW (Standard: 9.0 kW = 9000 W)
MAX_HOUSE_POWER_KW: float = float(os.getenv("MAX_HOUSE_POWER_KW", "9.0"))

# Sicherheitsreserve unterhalb des Limits in Watt (verhindert kurze Spitzen)
SAFETY_MARGIN_W: float = float(os.getenv("SAFETY_MARGIN_W", "200"))

# Hysterese in Watt & Mindestabstand zwischen Erhöhungen in Sekunden
HYSTERESIS_W: float = 300.0
POLL_INTERVAL_S: float = 5.0
MIN_SWITCH_INTERVAL_S: float = 15.0

# Elektrische Anschlusswerte der Wallbox (3-phasig 230 V, 6 A bis 32 A)
WALLBOX_PHASES: int = 3
GRID_VOLTAGE_V: float = 230.0
MIN_CHARGING_CURRENT_A: float = 6.0
MAX_CHARGING_CURRENT_A: float = 32.0

# Betriebsmodus:
#   "ocpp"       -> Empfohlen für Huawei SCharger-22KT-S0 (FusionCharge V100R022C10SPC070)
#   "modbus"     -> Für Huawei SCharger ab Firmware V100R023C10SPC200 mit Modbus TCP
#   "simulation" -> Trockenlauf ohne echte Hardware zum Testen
WALLBOX_MODE: str = os.getenv("WALLBOX_MODE", "ocpp")
METER_MODE: str = os.getenv("METER_MODE", "modbus")  # "modbus" oder "simulation"

# IP-Adresse des Huawei Smart Dongle / Wechselrichters (stellt iAcMeter per Modbus TCP bereit)
METER_HOST: str = os.getenv("METER_HOST", "192.168.1.100")
METER_PORT: int = int(os.getenv("METER_PORT", "502"))
METER_UNIT_ID: int = int(os.getenv("METER_UNIT_ID", "100"))
METER_POWER_REGISTER: int = int(os.getenv("METER_POWER_REGISTER", "37113"))
METER_INVERT_SIGN: bool = True  # Huawei 37113: negativ = Netzbezug -> True macht Bezug positiv
METER_INCLUDES_WALLBOX: bool = True  # True, wenn der Zähler am Hausanschluss sitzt

# OCPP 1.6J Server-Einstellungen (Wallbox verbindet sich per WLAN/LAN mit diesem PC/Raspi)
OCPP_LISTEN_HOST: str = os.getenv("OCPP_LISTEN_HOST", "0.0.0.0")
OCPP_PORT: int = int(os.getenv("OCPP_PORT", "8887"))
OCPP_STATION_ID: str = os.getenv("OCPP_STATION_ID", "SCharger-22KT-S0")

# Modbus TCP Einstellungen der Wallbox (nur relevant bei WALLBOX_MODE = "modbus")
WALLBOX_MODBUS_HOST: str = os.getenv("WALLBOX_MODBUS_HOST", "192.168.1.150")
WALLBOX_MODBUS_PORT: int = int(os.getenv("WALLBOX_MODBUS_PORT", "502"))
WALLBOX_MODBUS_UNIT_ID: int = int(os.getenv("WALLBOX_MODBUS_UNIT_ID", "1"))

# ==============================================================================


def build_components(dry_run: bool = False) -> tuple[ControlConfig, MeterReader, WallboxController]:
    """Erzeugt die Konfiguration sowie die gewählten Zähler- und Wallbox-Adapter."""
    control_cfg = ControlConfig(
        max_house_power_w=MAX_HOUSE_POWER_KW * 1000.0,
        safety_margin_w=SAFETY_MARGIN_W,
        hysteresis_w=HYSTERESIS_W,
        poll_interval_s=POLL_INTERVAL_S,
        min_switch_interval_s=MIN_SWITCH_INTERVAL_S,
        phases=WALLBOX_PHASES,
        grid_voltage_v=GRID_VOLTAGE_V,
        min_current_a=MIN_CHARGING_CURRENT_A,
        max_current_a=MAX_CHARGING_CURRENT_A,
        meter_includes_wallbox=METER_INCLUDES_WALLBOX,
    )

    wb_mode = "simulation" if dry_run else WALLBOX_MODE.lower()
    m_mode = "simulation" if dry_run else METER_MODE.lower()

    if wb_mode == "ocpp":
        wallbox: WallboxController = OCPPWallboxController(
            WallboxConfig(
                mode="ocpp",
                ocpp_listen_host=OCPP_LISTEN_HOST,
                ocpp_port=OCPP_PORT,
                ocpp_station_id=OCPP_STATION_ID,
            )
        )
    elif wb_mode == "modbus":
        wallbox = ModbusWallboxController(
            WallboxConfig(
                mode="modbus",
                modbus_host=WALLBOX_MODBUS_HOST,
                modbus_port=WALLBOX_MODBUS_PORT,
                modbus_unit_id=WALLBOX_MODBUS_UNIT_ID,
            )
        )
    elif wb_mode == "simulation":
        wallbox = SimulatedWallboxController(phases=WALLBOX_PHASES, grid_voltage_v=GRID_VOLTAGE_V)
    else:
        raise ValueError(f"Unbekannter WALLBOX_MODE: {WALLBOX_MODE}")

    if m_mode == "modbus":
        meter: MeterReader = HuaweiModbusMeterReader(
            MeterConfig(
                mode="modbus",
                host=METER_HOST,
                port=METER_PORT,
                unit_id=METER_UNIT_ID,
                power_register=METER_POWER_REGISTER,
                invert_sign=METER_INVERT_SIGN,
            )
        )
    elif m_mode == "simulation":
        if isinstance(wallbox, SimulatedWallboxController):
            meter = SimulatedMeterReader(
                base_load_fn=lambda: 3500.0,
                wallbox_power_fn=lambda: wallbox._status.power_w,
            )
        else:
            meter = SimulatedMeterReader(base_load_fn=lambda: 3500.0)
    else:
        raise ValueError(f"Unbekannter METER_MODE: {METER_MODE}")

    return control_cfg, meter, wallbox


async def async_main(dry_run: bool = False, max_steps: int | None = None) -> None:
    """Startet den asynchronen Regelkreis."""
    control_cfg, meter, wallbox = build_components(dry_run=dry_run)
    manager = LoadManager(config=control_cfg, meter=meter, wallbox=wallbox)

    if max_steps is not None:
        await wallbox.start()
        await meter.connect()
        try:
            for _ in range(max_steps):
                await manager.step()
                await asyncio.sleep(0.1 if dry_run else control_cfg.poll_interval_s)
        finally:
            await meter.close()
            await wallbox.stop()
        return

    await manager.run()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Lastmanagement für Huawei SCharger-22KT-S0 mit iAcMeter (9 kW Hauslimit)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Startet im Simulationsmodus ohne echte Wallbox-/Zähler-Hardware.",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=None,
        help="Optional: Nach N Regelzyklen automatisch beenden (nützlich für Tests).",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("LOG_LEVEL", "INFO"),
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Log-Level für die Konsolenausgabe.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        asyncio.run(async_main(dry_run=args.dry_run, max_steps=args.steps))
    except KeyboardInterrupt:
        logging.info("Programm durch Benutzer (Strg+C) beendet.")


if __name__ == "__main__":
    main()
