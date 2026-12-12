"""Schnittstellen zur Steuerung der Huawei SCharger-22KT-S0 Wallbox."""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import websockets
from ocpp.routing import on
from ocpp.v16 import ChargePoint, call, call_result
from ocpp.v16.enums import (
    Action,
    AuthorizationStatus,
    ChargingProfileKindType,
    ChargingProfilePurposeType,
    ChargingRateUnitType,
    RegistrationStatus,
)
from pymodbus.client import AsyncModbusTcpClient

from wallbox_control.config import WallboxConfig

logger = logging.getLogger(__name__)


@dataclass
class WallboxStatus:
    """Aktueller Zustand der Wallbox."""

    connected: bool = False
    charging: bool = False
    current_limit_a: float = 0.0
    power_w: float = 0.0
    transaction_id: int | None = None


class WallboxController(ABC):
    """Abstrakte Basisklasse für Wallbox-Steuerungen."""

    @abstractmethod
    async def start(self) -> None:
        """Startet die Kommunikation mit der Wallbox."""

    @abstractmethod
    async def stop(self) -> None:
        """Beendet die Kommunikation mit der Wallbox."""

    @abstractmethod
    async def get_status(self) -> WallboxStatus:
        """Liefert den aktuellen Wallbox-Status."""

    @abstractmethod
    async def set_current_limit(self, current_a: float) -> None:
        """Setzt das Ladestrom-Limit in Ampere (0.0 = Laden pausieren)."""


class _HuaweiOCPPChargePoint(ChargePoint):
    """OCPP 1.6J ChargePoint-Handler für die Huawei SCharger-22KT-S0."""

    def __init__(self, cp_id: str, connection: Any, status: WallboxStatus) -> None:
        super().__init__(cp_id, connection)
        self.status = status
        self._next_tx_id = 1

    @on(Action.boot_notification)
    def on_boot_notification(self, charge_point_vendor: str, charge_point_model: str, **kwargs: Any):
        logger.info(
            "Wallbox BootNotification: vendor=%s model=%s extra=%s",
            charge_point_vendor,
            charge_point_model,
            kwargs,
        )
        self.status.connected = True
        return call_result.BootNotification(
            current_time=datetime.now(timezone.utc).isoformat(),
            interval=30,
            status=RegistrationStatus.accepted,
        )

    @on(Action.heartbeat)
    def on_heartbeat(self):
        return call_result.Heartbeat(current_time=datetime.now(timezone.utc).isoformat())

    @on(Action.authorize)
    def on_authorize(self, id_tag: str):
        return call_result.Authorize(id_tag_info={"status": AuthorizationStatus.accepted})

    @on(Action.status_notification)
    def on_status_notification(self, connector_id: int, error_code: str, status: str, **kwargs: Any):
        logger.debug("StatusNotification connector=%s status=%s error=%s", connector_id, status, error_code)
        self.status.connected = True
        self.status.charging = status == "Charging"
        if status in ("Available", "Finishing", "Faulted"):
            self.status.power_w = 0.0
        return call_result.StatusNotification()

    @on(Action.start_transaction)
    def on_start_transaction(self, connector_id: int, id_tag: str, meter_start: int, timestamp: str, **kwargs: Any):
        tx_id = self._next_tx_id
        self._next_tx_id += 1
        self.status.transaction_id = tx_id
        self.status.charging = True
        logger.info("Ladevorgang gestartet (transaction_id=%s, id_tag=%s)", tx_id, id_tag)
        return call_result.StartTransaction(
            transaction_id=tx_id,
            id_tag_info={"status": AuthorizationStatus.accepted},
        )

    @on(Action.stop_transaction)
    def on_stop_transaction(self, meter_stop: int, timestamp: str, transaction_id: int, **kwargs: Any):
        logger.info("Ladevorgang beendet (transaction_id=%s)", transaction_id)
        self.status.transaction_id = None
        self.status.charging = False
        self.status.power_w = 0.0
        return call_result.StopTransaction(id_tag_info={"status": AuthorizationStatus.accepted})

    @on(Action.meter_values)
    def on_meter_values(self, connector_id: int, meter_value: list[dict[str, Any]], **kwargs: Any):
        for entry in meter_value:
            for sample in entry.get("sampled_value", []):
                measurand = sample.get("measurand", "Energy.Active.Import.Register")
                unit = sample.get("unit", "")
                try:
                    value = float(sample.get("value", 0.0))
                except (TypeError, ValueError):
                    continue
                if measurand == "Power.Active.Import":
                    self.status.power_w = value * 1000.0 if unit == "kW" else value
        return call_result.MeterValues()


class OCPPWallboxController(WallboxController):
    """Steuert die Huawei SCharger-22KT-S0 lokal als OCPP 1.6J Central System."""

    def __init__(self, config: WallboxConfig) -> None:
        self.config = config
        self._status = WallboxStatus()
        self._charge_point: _HuaweiOCPPChargePoint | None = None
        self._server: Any = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await websockets.serve(
            self._on_connect,
            self.config.ocpp_listen_host,
            self.config.ocpp_port,
            subprotocols=["ocpp1.6"],
        )
        logger.info(
            "OCPP 1.6J Server lauscht auf ws://%s:%s",
            self.config.ocpp_listen_host,
            self.config.ocpp_port,
        )

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        self._charge_point = None
        self._status.connected = False

    async def _on_connect(self, websocket: Any) -> None:
        path = getattr(getattr(websocket, "request", None), "path", None) or getattr(websocket, "path", "/")
        cp_id = path.strip("/") or self.config.ocpp_station_id
        logger.info("Wallbox per OCPP verbunden: %s", cp_id)
        cp = _HuaweiOCPPChargePoint(cp_id, websocket, self._status)
        self._charge_point = cp
        self._status.connected = True
        try:
            await cp.start()
        except websockets.ConnectionClosed:
            logger.warning("OCPP-Verbindung zur Wallbox %s getrennt.", cp_id)
        finally:
            if self._charge_point is cp:
                self._charge_point = None
                self._status.connected = False
                self._status.charging = False
                self._status.power_w = 0.0

    async def get_status(self) -> WallboxStatus:
        return WallboxStatus(
            connected=self._status.connected,
            charging=self._status.charging,
            current_limit_a=self._status.current_limit_a,
            power_w=self._status.power_w,
            transaction_id=self._status.transaction_id,
        )

    async def set_current_limit(self, current_a: float) -> None:
        async with self._lock:
            target_a = max(0.0, round(current_a, 1))
            if self._charge_point is None:
                logger.warning("OCPP-SetChargingProfile übersprungen: Keine Wallbox verbunden.")
                self._status.current_limit_a = target_a
                return

            has_tx = self._status.transaction_id is not None
            purpose = (
                ChargingProfilePurposeType.tx_profile
                if has_tx
                else ChargingProfilePurposeType.tx_default_profile
            )
            profile: dict[str, Any] = {
                "chargingProfileId": 1,
                "stackLevel": 1,
                "chargingProfilePurpose": purpose,
                "chargingProfileKind": ChargingProfileKindType.relative,
                "chargingSchedule": {
                    "chargingRateUnit": ChargingRateUnitType.amps,
                    "chargingSchedulePeriod": [{"startPeriod": 0, "limit": target_a}],
                },
            }
            if has_tx:
                profile["transactionId"] = self._status.transaction_id

            req = call.SetChargingProfile(
                connector_id=self.config.ocpp_connector_id,
                cs_charging_profiles=profile,
            )
            resp = await self._charge_point.call(req)
            logger.info("SetChargingProfile -> %.1f A (Antwort: %s)", target_a, resp.status)
            self._status.current_limit_a = target_a


class ModbusWallboxController(WallboxController):
    """Steuert die Huawei SCharger-22KT-S0 über Modbus TCP (ab Firmware V100R023C10SPC200)."""

    def __init__(self, config: WallboxConfig) -> None:
        self.config = config
        self._client: AsyncModbusTcpClient | None = None
        self._status = WallboxStatus()

    async def start(self) -> None:
        if self._client is None:
            self._client = AsyncModbusTcpClient(
                host=self.config.modbus_host,
                port=self.config.modbus_port,
                timeout=self.config.modbus_timeout_s,
            )
        if not self._client.connected:
            ok = await self._client.connect()
            self._status.connected = ok
            if not ok:
                raise ConnectionError(
                    f"Keine Modbus-TCP-Verbindung zur Wallbox unter "
                    f"{self.config.modbus_host}:{self.config.modbus_port} möglich."
                )

    async def stop(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
        self._status.connected = False

    async def get_status(self) -> WallboxStatus:
        await self.start()
        assert self._client is not None
        resp = await self._client.read_holding_registers(
            address=self.config.modbus_power_register,
            count=2,
            device_id=self.config.modbus_unit_id,
        )
        if not resp.isError() and len(resp.registers) >= 2:
            raw = (resp.registers[0] << 16) | resp.registers[1]
            self._status.power_w = float(raw)
            self._status.charging = self._status.power_w > 100.0
        return WallboxStatus(
            connected=self._status.connected,
            charging=self._status.charging,
            current_limit_a=self._status.current_limit_a,
            power_w=self._status.power_w,
            transaction_id=None,
        )

    async def set_current_limit(self, current_a: float) -> None:
        await self.start()
        assert self._client is not None
        target_a = max(0.0, round(current_a, 1))
        scaled_value = int(round(target_a * 10))  # 0.1 A Auflösung
        resp = await self._client.write_register(
            address=self.config.modbus_current_register,
            value=scaled_value,
            device_id=self.config.modbus_unit_id,
        )
        if resp.isError():
            raise RuntimeError(f"Modbus-Schreibfehler an Wallbox: {resp}")
        self._status.current_limit_a = target_a
        logger.info("Modbus-Ladestromlimit gesetzt: %.1f A", target_a)


class SimulatedWallboxController(WallboxController):
    """Simulierte Wallbox für Tests und lokalen Dry-Run."""

    def __init__(self, phases: int = 3, grid_voltage_v: float = 230.0) -> None:
        self.phases = phases
        self.grid_voltage_v = grid_voltage_v
        self._status = WallboxStatus(connected=True, charging=False, current_limit_a=0.0, power_w=0.0)
        self.history: list[tuple[float, float]] = []

    async def start(self) -> None:
        self._status.connected = True

    async def stop(self) -> None:
        self._status.connected = False

    async def get_status(self) -> WallboxStatus:
        return WallboxStatus(
            connected=self._status.connected,
            charging=self._status.charging,
            current_limit_a=self._status.current_limit_a,
            power_w=self._status.power_w,
            transaction_id=1 if self._status.charging else None,
        )

    async def set_current_limit(self, current_a: float) -> None:
        target_a = max(0.0, round(current_a, 1))
        self._status.current_limit_a = target_a
        self._status.charging = target_a >= 6.0
        self._status.power_w = target_a * self.phases * self.grid_voltage_v if self._status.charging else 0.0
        self.history.append((time.monotonic(), target_a))
