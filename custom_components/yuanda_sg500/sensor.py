"""Sensor platform for Yuanda SG500."""
import logging

from homeassistant.components.sensor import (
    SensorEntity, SensorDeviceClass, SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, SENSOR_TYPES
from .hub import YuandaHub

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    hub: YuandaHub = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([
        YuandaSensor(hub, entry.entry_id, key) for key in SENSOR_TYPES
    ])


class YuandaSensor(SensorEntity):
    """A sensor fed from the device status frame."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, hub: YuandaHub, entry_id: str, key: str):
        self.hub = hub
        self._key = key
        name, unit, icon, device_class = SENSOR_TYPES[key]
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = icon
        if device_class == "temperature":
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
        self._attr_unique_id = f"{entry_id}_{key}"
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
    def native_value(self):
        return self.hub.state.get(self._key)
