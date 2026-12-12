"""Konfigurationsmodelle für das Wallbox-Lastmanagement."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ControlConfig:
    """Parameter für den Regelkreis und das Lastlimit."""

    max_house_power_w: float = 9000.0
    safety_margin_w: float = 200.0
    hysteresis_w: float = 300.0
    poll_interval_s: float = 5.0
    min_switch_interval_s: float = 15.0
    phases: int = 3
    grid_voltage_v: float = 230.0
    min_current_a: float = 6.0
    max_current_a: float = 32.0
    meter_includes_wallbox: bool = True

    def __post_init__(self) -> None:
        if self.max_house_power_w <= 0:
            raise ValueError("max_house_power_w muss größer als 0 sein.")
        if self.phases not in (1, 3):
            raise ValueError("phases muss 1 oder 3 sein.")
        if self.min_current_a < 6.0 or self.max_current_a < self.min_current_a:
            raise ValueError("Ungültiger Strombereich (min_current_a / max_current_a).")


@dataclass(frozen=True)
class MeterConfig:
    """Verbindungsparameter für den Stromzähler (iAcMeter / Huawei Smart Dongle)."""

    mode: str = "simulation"  # "modbus" oder "simulation"
    host: str = "192.168.1.100"
    port: int = 502
    unit_id: int = 100
    power_register: int = 37113
    invert_sign: bool = True  # Huawei 37113: negativ = Netzbezug, positiv = Einspeisung
    timeout_s: float = 3.0


@dataclass(frozen=True)
class WallboxConfig:
    """Verbindungsparameter für die Huawei SCharger-22KT-S0."""

    mode: str = "simulation"  # "ocpp", "modbus" oder "simulation"
    # OCPP 1.6J Server (Wallbox verbindet sich aktiv mit diesem Python-Skript)
    ocpp_listen_host: str = "0.0.0.0"
    ocpp_port: int = 8887
    ocpp_station_id: str = "SCharger-22KT-S0"
    ocpp_connector_id: int = 1
    # Modbus TCP (nur falls Firmware >= V100R023C10SPC200 & Modbus TCP aktiviert)
    modbus_host: str = "192.168.1.150"
    modbus_port: int = 502
    modbus_unit_id: int = 1
    modbus_current_register: int = 2002  # Konfigurierbares Zielregister für Ladestrom
    modbus_power_register: int = 2004    # Konfigurierbares Register für aktuelle Ladeleistung
    modbus_timeout_s: float = 3.0
