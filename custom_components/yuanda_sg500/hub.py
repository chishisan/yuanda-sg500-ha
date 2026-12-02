"""Hub: talks to the Yuanda bridge service over HTTP.

The bridge (a small Python service) owns the TCP proxy to the WiFi module and
the cloud. This integration polls its /status endpoint and sends commands to
it, so Home Assistant gets proper device/entities that automations can use.
"""
import asyncio
import logging

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, MANUFACTURER, MODEL

_LOGGER = logging.getLogger(__name__)


class YuandaHub:
    """Poll the bridge and expose its state to HA entities."""

    def __init__(self, hass: HomeAssistant, bridge_url: str, scan_interval: int = 5):
        self.hass = hass
        self.bridge_url = bridge_url.rstrip("/")
        self.scan_interval = scan_interval
        self.state = {
            "power": None, "speed": None, "co2": None, "airflow": None,
            "indoor_temp": None, "outdoor_temp": None,
            "fresh_temp": None, "exhaust_temp": None,
        }
        self.online = False
        self._listeners = []
        self._poll_task = None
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

    def _notify(self):
        for cb in list(self._listeners):
            cb()

    async def async_start(self):
        self._poll_task = asyncio.create_task(self._poll_loop())

    async def async_stop(self):
        if self._poll_task:
            self._poll_task.cancel()

    async def _poll_loop(self):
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

    async def _command(self, path: str):
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                f"{self.bridge_url}{path}", timeout=aiohttp.ClientTimeout(total=5)
            ) as resp:
                await resp.read()
        except Exception as exc:
            _LOGGER.error("Bridge command %s failed: %s", path, exc)

    async def async_set_power(self, on: bool):
        await self._command(f"/power?on={'1' if on else '0'}")
        self.state["power"] = 1 if on else 0
        self._notify()

    async def async_set_speed(self, speed: int):
        if not 1 <= speed <= 50:
            raise ValueError("speed must be 1..50")
        await self._command(f"/set?speed={speed}")
        self.state["speed"] = speed
        self._notify()
