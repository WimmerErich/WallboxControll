"""Schnittstellen zum Auslesen des Hausstromzählers (iAcMeter / Huawei Smart Dongle)."""

from __future__ import annotations

import logging
import struct
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

from pymodbus.client import AsyncModbusTcpClient

from wallbox_control.config import MeterConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MeterReading:
    """Aktueller Messwert des Hausanschlusses."""

    house_power_w: float
    timestamp: float
    source: str


class MeterReader(ABC):
    """Abstrakte Basisklasse für Stromzähler-Adapter."""

    @abstractmethod
    async def connect(self) -> None:
        """Stellt die Verbindung zum Zähler her."""

    @abstractmethod
    async def close(self) -> None:
        """Schließt die Verbindung zum Zähler."""

    @abstractmethod
    async def read_house_power_w(self) -> MeterReading:
        """Liest die aktuelle Gesamtleistung des Hauses in Watt."""


class HuaweiModbusMeterReader(MeterReader):
    """Liest die Netz-/Hausleistung über Huawei Modbus TCP (iAcMeter / SDongle)."""

    def __init__(self, config: MeterConfig) -> None:
        self.config = config
        self._client: AsyncModbusTcpClient | None = None

    async def connect(self) -> None:
        if self._client is None:
            self._client = AsyncModbusTcpClient(
                host=self.config.host,
                port=self.config.port,
                timeout=self.config.timeout_s,
            )
        if not self._client.connected:
            ok = await self._client.connect()
            if not ok:
                raise ConnectionError(
                    f"Keine Modbus-TCP-Verbindung zum Zähler unter "
                    f"{self.config.host}:{self.config.port} möglich."
                )

    async def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    async def read_house_power_w(self) -> MeterReading:
        await self.connect()
        assert self._client is not None

        response = await self._client.read_holding_registers(
            address=self.config.power_register,
            count=2,
            device_id=self.config.unit_id,
        )
        if response.isError():
            raise RuntimeError(f"Modbus-Lesefehler vom Zähler: {response}")

        regs = response.registers
        if len(regs) < 2:
            raise RuntimeError(f"Unerwartete Registeranzahl vom Zähler: {regs}")

        raw_bytes = struct.pack(">HH", regs[0], regs[1])
        power_w = float(int.from_bytes(raw_bytes, byteorder="big", signed=True))
        if self.config.invert_sign:
            power_w = -power_w

        return MeterReading(
            house_power_w=power_w,
            timestamp=time.monotonic(),
            source=f"modbus://{self.config.host}:{self.config.port}",
        )


class SimulatedMeterReader(MeterReader):
    """Simulierter Hauszähler für Tests und Dry-Run ohne Hardware."""

    def __init__(
        self,
        base_load_fn: Callable[[], float] | None = None,
        wallbox_power_fn: Callable[[], float] | None = None,
    ) -> None:
        self._base_load_fn = base_load_fn or (lambda: 3500.0)
        self._wallbox_power_fn = wallbox_power_fn or (lambda: 0.0)

    async def connect(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def read_house_power_w(self) -> MeterReading:
        total_w = self._base_load_fn() + self._wallbox_power_fn()
        return MeterReading(
            house_power_w=total_w,
            timestamp=time.monotonic(),
            source="simulation",
        )
