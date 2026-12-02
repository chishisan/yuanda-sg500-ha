"""The Yuanda SG500 integration."""
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.const import Platform

from .const import (
    DOMAIN,
    CONF_MODE,
    CONF_BRIDGE_URL,
    CONF_SCAN_INTERVAL,
    CONF_LISTEN_PORT,
    CONF_CLOUD_HOST,
    CONF_CLOUD_PORT,
    DEFAULT_MODE,
    DEFAULT_BRIDGE_URL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_LISTEN_PORT,
    DEFAULT_CLOUD_HOST,
    DEFAULT_CLOUD_PORT,
    MODE_LOCAL,
    MODE_BRIDGE,
)
from .hub import YuandaHub

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.FAN, Platform.SENSOR]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate old entries to the version that supports the local proxy."""
    version = entry.version or 1
    if version < 3:
        data = dict(entry.data)
        # v1 entries were configured against an external bridge service, so
        # keep them on that back end instead of silently switching transports.
        data[CONF_MODE] = MODE_BRIDGE if data.get(CONF_BRIDGE_URL) else DEFAULT_MODE
        try:
            hass.config_entries.async_update_entry(entry, data=data, version=3)
            _LOGGER.info(
                "Yuanda SG500 entry migrated to version 3 (mode=%s)", data[CONF_MODE]
            )
        except Exception as exc:  # pragma: no cover - defensive
            _LOGGER.error("Yuanda SG500 entry migration failed: %s", exc)
            return False
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Yuanda SG500 from a config entry."""
    config = {**entry.data, **entry.options}
    hub = YuandaHub(
        hass,
        mode=config.get(CONF_MODE, DEFAULT_MODE),
        bridge_url=config.get(CONF_BRIDGE_URL, DEFAULT_BRIDGE_URL),
        listen_port=config.get(CONF_LISTEN_PORT, DEFAULT_LISTEN_PORT),
        cloud_host=config.get(CONF_CLOUD_HOST, DEFAULT_CLOUD_HOST),
        cloud_port=config.get(CONF_CLOUD_PORT, DEFAULT_CLOUD_PORT),
        scan_interval=config.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
    )
    await hub.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = hub
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_options))
    if hub.mode == MODE_LOCAL:
        _LOGGER.info("Yuanda SG500 loaded (local proxy on :%s)", hub.listen_port)
    else:
        _LOGGER.info("Yuanda SG500 loaded (bridge %s)", hub.bridge_url)
    return True


async def _async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    hub: YuandaHub = hass.data[DOMAIN][entry.entry_id]
    await hub.async_stop()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
