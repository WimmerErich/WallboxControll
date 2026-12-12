"""Unit-Tests für das Wallbox-Lastmanagement."""

import asyncio
import time

import pytest

from wallbox_control.config import ControlConfig
from wallbox_control.controller import LoadManager
from wallbox_control.meter import MeterReader, MeterReading, SimulatedMeterReader
from wallbox_control.wallbox import SimulatedWallboxController


class FailingMeterReader(MeterReader):
    """Hilfsklasse zur Simulation eines ausgefallenen Stromzählers."""

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def read_house_power_w(self) -> MeterReading:
        raise TimeoutError("Modbus-Timeout vom iAcMeter")


def test_respects_9kw_limit_3phase() -> None:
    cfg = ControlConfig(max_house_power_w=9000.0, safety_margin_w=200.0, phases=3, grid_voltage_v=230.0)
    wb = SimulatedWallboxController(phases=3, grid_voltage_v=230.0)
    meter = SimulatedMeterReader(base_load_fn=lambda: 3500.0, wallbox_power_fn=lambda: wb._status.power_w)
    manager = LoadManager(config=cfg, meter=meter, wallbox=wb)

    # Verfügbar: 9000 - 200 - 3500 = 5300 W -> 5300 / 690 = 7.68 A -> abgerundet 7.6 A
    target_a = asyncio.run(manager.step(now=100.0))
    assert target_a == pytest.approx(7.6, abs=0.01)
    assert (3500.0 + wb._status.power_w) <= 9000.0


def test_pauses_charging_when_house_load_too_high() -> None:
    cfg = ControlConfig(max_house_power_w=9000.0, safety_margin_w=200.0, phases=3, grid_voltage_v=230.0)
    wb = SimulatedWallboxController(phases=3, grid_voltage_v=230.0)
    # 6000 W Grundlast -> nur 2800 W frei, unterhalb von 6 A * 690 W = 4140 W -> 0 A (Pause)
    meter = SimulatedMeterReader(base_load_fn=lambda: 6000.0, wallbox_power_fn=lambda: wb._status.power_w)
    manager = LoadManager(config=cfg, meter=meter, wallbox=wb)

    target_a = asyncio.run(manager.step(now=100.0))
    assert target_a == 0.0
    assert wb._status.charging is False


def test_overload_reduces_immediately_ignoring_switch_interval() -> None:
    cfg = ControlConfig(
        max_house_power_w=9000.0,
        safety_margin_w=200.0,
        min_switch_interval_s=30.0,
        phases=3,
        grid_voltage_v=230.0,
    )
    base_load = {"w": 2000.0}
    wb = SimulatedWallboxController(phases=3, grid_voltage_v=230.0)
    meter = SimulatedMeterReader(base_load_fn=lambda: base_load["w"], wallbox_power_fn=lambda: wb._status.power_w)
    manager = LoadManager(config=cfg, meter=meter, wallbox=wb)

    first_a = asyncio.run(manager.step(now=100.0))
    assert first_a > 6.0

    # Sprung auf 6000 W Grundlast nur 2 Sekunden später -> Überlast (> 9000 W) muss sofort pausieren
    base_load["w"] = 6000.0
    second_a = asyncio.run(manager.step(now=102.0))
    assert second_a == 0.0


def test_hysteresis_prevents_frequent_small_increases() -> None:
    cfg = ControlConfig(
        max_house_power_w=9000.0,
        safety_margin_w=200.0,
        hysteresis_w=500.0,
        min_switch_interval_s=10.0,
        phases=3,
        grid_voltage_v=230.0,
    )
    base_load = {"w": 3500.0}
    wb = SimulatedWallboxController(phases=3, grid_voltage_v=230.0)
    meter = SimulatedMeterReader(base_load_fn=lambda: base_load["w"], wallbox_power_fn=lambda: wb._status.power_w)
    manager = LoadManager(config=cfg, meter=meter, wallbox=wb)

    first_a = asyncio.run(manager.step(now=100.0))
    # Kleine Entlastung um 150 W (< hysteresis_w=500 W) nach Ablauf des Schaltintervalls
    base_load["w"] = 3350.0
    second_a = asyncio.run(manager.step(now=120.0))
    assert second_a == first_a


def test_failsafe_pauses_on_meter_error() -> None:
    cfg = ControlConfig(max_house_power_w=9000.0)
    wb = SimulatedWallboxController(phases=3, grid_voltage_v=230.0)
    asyncio.run(wb.set_current_limit(10.0))
    manager = LoadManager(config=cfg, meter=FailingMeterReader(), wallbox=wb)

    target_a = asyncio.run(manager.step(now=time.monotonic()))
    assert target_a == 0.0
    assert wb._status.current_limit_a == 0.0
