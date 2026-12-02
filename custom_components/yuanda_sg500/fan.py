"""Fan platform for Yuanda SG500 (power + speed 1-50)."""
import logging
from typing import Any

from homeassistant.components.fan import (
    FanEntity, FanEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .hub import YuandaHub

_LOGGER = logging.getLogger(__name__)

SPEED_MIN = 1
SPEED_MAX = 50


def _speed_to_pct(speed: int) -> int:
    return round((speed - SPEED_MIN) / (SPEED_MAX - SPEED_MIN) * 100)


def _pct_to_speed(percentage: int) -> int:
    return max(SPEED_MIN, min(SPEED_MAX,
             round(SPEED_MIN + percentage / 100 * (SPEED_MAX - SPEED_MIN))))


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: YuandaHub = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([YuandaFan(hub, entry.entry_id)])


class YuandaFan(FanEntity):
    """Representation of the Yuanda SG500 fan."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:fan"
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = 50

    def __init__(self, hub: YuandaHub, entry_id: str):
        self.hub = hub
        self._attr_unique_id = f"{entry_id}_fan"
        self._attr_device_info = hub.device_info

    async def async_added_to_hass(self):
        self.async_on_remove(self.hub.async_add_listener(self._handle_update))

    @callback
    def _handle_update(self):
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.hub.available

    @property
    def is_on(self) -> bool | None:
        p = self.hub.state.get("power")
        return None if p is None else bool(p)

    @property
    def percentage(self) -> int | None:
        # Device reports 1..50; HA fan UI expects 0..100%.
        speed = self.hub.state.get("speed")
        return None if speed is None else _speed_to_pct(speed)

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage is None:
            return
        await self.hub.async_set_speed(_pct_to_speed(percentage))

    async def async_turn_on(self, percentage: int | None = None,
                            preset_mode: str | None = None,
                            **kwargs: Any) -> None:
        if percentage is not None:
            await self.async_set_percentage(percentage)
        else:
            await self.hub.async_set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hub.async_set_power(False)
