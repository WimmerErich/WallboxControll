"""Lastmanagement-Regelkreis zur Einhaltung des maximalen Hausanschluss-Limits."""

from __future__ import annotations

import asyncio
import logging
import math
import time

from wallbox_control.config import ControlConfig
from wallbox_control.meter import MeterReader
from wallbox_control.wallbox import WallboxController

logger = logging.getLogger(__name__)


class LoadManager:
    """Regelt die Wallbox-Leistung so, dass der Hausverbrauch unter dem Limit bleibt."""

    def __init__(
        self,
        config: ControlConfig,
        meter: MeterReader,
        wallbox: WallboxController,
    ) -> None:
        self.config = config
        self.meter = meter
        self.wallbox = wallbox
        self._last_limit_a: float | None = None
        self._last_switch_time: float = 0.0

    @property
    def power_per_amp_w(self) -> float:
        return self.config.phases * self.config.grid_voltage_v

    def compute_target_current_a(
        self,
        house_power_w: float,
        wallbox_power_w: float,
        now: float | None = None,
    ) -> float:
        """Berechnet den zulässigen Ladestrom in Ampere unter Einhaltung des Hauslimits."""
        current_time = time.monotonic() if now is None else now

        if self.config.meter_includes_wallbox:
            other_house_load_w = max(0.0, house_power_w - wallbox_power_w)
        else:
            other_house_load_w = max(0.0, house_power_w)

        available_for_wallbox_w = (
            self.config.max_house_power_w
            - self.config.safety_margin_w
            - other_house_load_w
        )

        min_wallbox_w = self.config.min_current_a * self.power_per_amp_w
        if available_for_wallbox_w < min_wallbox_w:
            desired_a = 0.0
        else:
            raw_a = available_for_wallbox_w / self.power_per_amp_w
            clamped_a = min(self.config.max_current_a, max(self.config.min_current_a, raw_a))
            # Auf 0.1 A abrunden, um das Limit niemals durch Rundung zu überschreiten
            desired_a = math.floor(clamped_a * 10.0) / 10.0

        # Überlastschutz: Wenn der Gesamthausverbrauch aktuell über dem Limit liegt,
        # sofort herunterregeln/pausieren (ohne Hysterese-Verzögerung).
        is_overload = house_power_w > self.config.max_house_power_w
        if is_overload or self._last_limit_a is None:
            return desired_a

        # Hysterese & Mindestschaltintervall gegen häufiges Takten
        if desired_a == self._last_limit_a:
            return desired_a

        if (current_time - self._last_switch_time) < self.config.min_switch_interval_s:
            # Herunterregeln bei starkem Anstieg weiterhin sofort zulassen
            if desired_a < self._last_limit_a:
                return desired_a
            return self._last_limit_a

        power_delta_w = abs(desired_a - self._last_limit_a) * self.power_per_amp_w
        if desired_a > 0.0 and self._last_limit_a > 0.0 and power_delta_w < self.config.hysteresis_w:
            return self._last_limit_a

        return desired_a

    async def step(self, now: float | None = None) -> float:
        """Führt einen einzelnen Mess- und Regelzyklus aus. Gibt den gesetzten Strom zurück."""
        current_time = time.monotonic() if now is None else now
        try:
            reading = await self.meter.read_house_power_w()
        except Exception as exc:
            logger.error(
                "Fehler beim Auslesen des Zählers (%s). Fail-Safe: Wallbox pausieren (0 A).",
                exc,
            )
            await self.wallbox.set_current_limit(0.0)
            self._last_limit_a = 0.0
            self._last_switch_time = current_time
            return 0.0

        status = await self.wallbox.get_status()
        target_a = self.compute_target_current_a(
            house_power_w=reading.house_power_w,
            wallbox_power_w=status.power_w,
            now=current_time,
        )

        if self._last_limit_a is None or abs(target_a - self._last_limit_a) >= 0.05:
            await self.wallbox.set_current_limit(target_a)
            self._last_limit_a = target_a
            self._last_switch_time = current_time
            logger.info(
                "Regelung: Haus=%.0f W | Wallbox=%.0f W | Limit=%.0f W -> Ziel=%.1f A",
                reading.house_power_w,
                status.power_w,
                self.config.max_house_power_w,
                target_a,
            )
        else:
            logger.debug(
                "Unverändert: Haus=%.0f W | Wallbox=%.0f W | Ziel=%.1f A",
                reading.house_power_w,
                status.power_w,
                target_a,
            )
        return target_a

    async def run(self, stop_event: asyncio.Event | None = None) -> None:
        """Startet die Zähler-/Wallbox-Verbindungen und führt den Regelkreis dauerhaft aus."""
        await self.wallbox.start()
        await self.meter.connect()
        logger.info(
            "Lastmanagement gestartet (Maximalleistung Haus: %.2f kW, Intervall: %.1f s).",
            self.config.max_house_power_w / 1000.0,
            self.config.poll_interval_s,
        )
        try:
            while stop_event is None or not stop_event.is_set():
                await self.step()
                if stop_event is None:
                    await asyncio.sleep(self.config.poll_interval_s)
                else:
                    try:
                        await asyncio.wait_for(stop_event.wait(), timeout=self.config.poll_interval_s)
                    except asyncio.TimeoutError:
                        pass
        finally:
            await self.meter.close()
            await self.wallbox.stop()
            logger.info("Lastmanagement sauber beendet.")
