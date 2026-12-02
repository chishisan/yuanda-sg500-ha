"""The Yuanda SG500 integration."""
import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.const import Platform

from .const import (
    DOMAIN, CONF_BRIDGE_URL, CONF_SCAN_INTERVAL,
    DEFAULT_BRIDGE_URL, DEFAULT_SCAN_INTERVAL,
)
from .hub import YuandaHub

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.FAN, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Yuanda SG500 from a config entry."""
    config = {**entry.data, **entry.options}
    hub = YuandaHub(
        hass,
        bridge_url=config.get(CONF_BRIDGE_URL, DEFAULT_BRIDGE_URL),
        scan_interval=config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
    )
    await hub.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info("Yuanda SG500 integration loaded (bridge %s)", hub.bridge_url)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    hub: YuandaHub = hass.data[DOMAIN][entry.entry_id]
    await hub.async_stop()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
