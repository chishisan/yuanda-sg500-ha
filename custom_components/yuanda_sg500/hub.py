"""Hub for the Yuanda SG500.

Two back ends are supported:

* ``local``  - the integration itself listens on :9000, stands in for the
  vendor cloud and injects commands (no external process at all).
* ``bridge`` - an external bridge service is polled over HTTP (the standalone
  ``bridge/yuanda_ha_bridge.py`` for setups where HA cannot bind :9000).
"""
from __future__ import annotations

import asyncio
import logging
import time

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    DOMAIN,
    MANUFACTURER,
    MODEL,
    MODE_LOCAL,
)
from .local_bridge import LocalBridge

_LOGGER = logging.getLogger(__name__)

STATE_KEYS = (
    "power", "speed", "co2", "airflow",
    "indoor_temp", "outdoor_temp", "fresh_temp", "exhaust_temp",
)


def _be(data: bytes, index: int) -> int:
    return int.from_bytes(data[index:index + 2], "big")


def _temp(data: bytes, index: int) -> float | None:
    raw = _be(data, index)
    return None if raw == 0 else round((raw - 250) / 10, 1)


class YuandaHub:
    """Owns device state and the transport to the air handler."""

    def __init__(
        self,
        hass: HomeAssistant,
        mode: str = MODE_LOCAL,
        bridge_url: str = "",
        listen_port: int = 9000,
        cloud_host: str = "111.230.217.138",
        cloud_port: int = 9000,
        scan_interval: int = 5,
    ):
        self.hass = hass
        self.mode = mode
        self.bridge_url = (bridge_url or "").rstrip("/")
        self.listen_port = listen_port
        self.cloud_host = cloud_host
        self.cloud_port = cloud_port
        self.scan_interval = scan_interval
        self.state: dict[str, object] = {key: None for key in STATE_KEYS}
        self.online = False
        self.last_seen: float | None = None
        self._listeners = []
        self._poll_task = None
        self._bridge: LocalBridge | None = None
        self._loop = hass.loop
        self.device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, "yuanda_sg500")},
            name="远大新风 SG500",
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    @property
    def available(self) -> bool:
        return self.online

    def async_add_listener(self, callback):
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback)

    def _notify(self) -> None:
        for callback in list(self._listeners):
            callback()

    # ------------------------------------------------------------- lifecycle

    async def async_start(self) -> None:
        if self.mode == MODE_LOCAL:
            self._bridge = LocalBridge(self, self.cloud_host, self.cloud_port, self.listen_port)
            await self._bridge.async_start()
        else:
            self._poll_task = asyncio.create_task(self._poll_loop())

    async def async_stop(self) -> None:
        if self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None
        if self._bridge is not None:
            await self._bridge.async_stop()
            self._bridge = None

    # ---------------------------------------------------------- state updates

    def async_set_online(self, online: bool) -> None:
        """Called from the proxy when the module connects or drops."""
        if self.online == online:
            return
        self.online = online
        if not online:
            self.last_seen = time.time()
        self._notify()

    def apply_status_frame(self, data: bytes) -> None:
        """Decode a 179-byte status frame into ``self.state``."""
        changed = False
        speed = data[37]
        if 1 <= speed <= 50 and self.state["speed"] != speed:
            self.state["speed"] = speed
            changed = True

        co2 = _be(data, 46)
        if 0 < co2 < 10000 and self.state["co2"] != co2:
            self.state["co2"] = co2
            changed = True

        airflow = _be(data, 50)
        if 0 <= airflow < 10000 and self.state["airflow"] != airflow:
            self.state["airflow"] = airflow
            changed = True

        for key, offset in (
            ("indoor_temp", 38), ("outdoor_temp", 40),
            ("fresh_temp", 42), ("exhaust_temp", 44),
        ):
            value = _temp(data, offset)
            if value is not None and self.state[key] != value:
                self.state[key] = value
                changed = True

        # Real power flag lives in the periodic func=0x05 frame at byte 33.
        if len(data) > 33 and data[32] == 0x05 and data[33] in (0, 1):
            power = 1 if data[33] == 1 else 0
            if self.state["power"] != power:
                self.state["power"] = power
                changed = True

        self.last_seen = time.time()
        if not self.online:
            self.online = True
            changed = True
        if changed:
            self._notify()

    # ------------------------------------------------------- external bridge

    async def _poll_loop(self) -> None:
        session = async_get_clientsession(self.hass)
        while True:
            try:
                async with session.get(
                    f"{self.bridge_url}/status", timeout=aiohttp.ClientTimeout(total=5)
                ) as resp:
                    data = await resp.json(content_type=None)
                changed = False
                for key in self.state:
                    value = data.get(key)
                    if self.state.get(key) != value:
                        self.state[key] = value
                        changed = True
                online = bool(data.get("online"))
                if online != self.online:
                    self.online = online
                    changed = True
                if changed:
                    self._notify()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                _LOGGER.debug("Bridge poll failed: %s", exc)
                if self.online:
                    self.online = False
                    self._notify()
            await asyncio.sleep(self.scan_interval)

    async def _command(self, path: str) -> None:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                f"{self.bridge_url}{path}", timeout=aiohttp.ClientTimeout(total=5)
            ) as resp:
                await resp.read()
        except Exception as exc:
            _LOGGER.error("Bridge command %s failed: %s", path, exc)

    # -------------------------------------------------------------- commands

    async def async_set_power(self, on: bool) -> None:
        if self.mode == MODE_LOCAL:
            if self._bridge is None:
                raise RuntimeError("local proxy not running")
            await self._bridge.async_set_power(on)
        else:
            await self._command(f"/power?on={'1' if on else '0'}")
        self.state["power"] = 1 if on else 0
        self._notify()

    async def async_set_speed(self, speed: int) -> None:
        if not 1 <= speed <= 50:
            raise ValueError("speed must be 1..50")
        if self.mode == MODE_LOCAL:
            if self._bridge is None:
                raise RuntimeError("local proxy not running")
            await self._bridge.async_set_speed(speed)
        else:
            await self._command(f"/set?speed={speed}")
        self.state["speed"] = speed
        self._notify()
