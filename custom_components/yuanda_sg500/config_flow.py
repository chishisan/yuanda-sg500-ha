"""Config flow for Yuanda SG500 integration."""
import logging
import socket

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    DOMAIN,
    CONF_MODE,
    CONF_BRIDGE_URL,
    CONF_SCAN_INTERVAL,
    CONF_LISTEN_PORT,
    CONF_CLOUD_HOST,
    CONF_CLOUD_PORT,
    MODE_LOCAL,
    MODE_BRIDGE,
    DEFAULT_MODE,
    DEFAULT_BRIDGE_URL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_LISTEN_PORT,
    DEFAULT_CLOUD_HOST,
    DEFAULT_CLOUD_PORT,
)

_LOGGER = logging.getLogger(__name__)


def _build_schema(current: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_MODE, default=current.get(CONF_MODE, DEFAULT_MODE)): SelectSelector(
            SelectSelectorConfig(
                options=[MODE_LOCAL, MODE_BRIDGE],
                mode=SelectSelectorMode.LIST,
                translation_key="mode",
            )
        ),
        vol.Optional(
            CONF_LISTEN_PORT,
            default=current.get(CONF_LISTEN_PORT, DEFAULT_LISTEN_PORT),
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Optional(
            CONF_BRIDGE_URL,
            default=current.get(CONF_BRIDGE_URL, DEFAULT_BRIDGE_URL),
        ): str,
        vol.Optional(
            CONF_CLOUD_HOST,
            default=current.get(CONF_CLOUD_HOST, DEFAULT_CLOUD_HOST),
        ): str,
        vol.Optional(
            CONF_CLOUD_PORT,
            default=current.get(CONF_CLOUD_PORT, DEFAULT_CLOUD_PORT),
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Optional(
            CONF_SCAN_INTERVAL,
            default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
    })


def _port_free(port: int) -> bool:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


class YuandaSG500ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yuanda SG500."""

    VERSION = 3

    async def async_step_user(self, user_input=None) -> FlowResult:
        errors = {}
        if user_input is not None:
            if user_input[CONF_MODE] == MODE_LOCAL:
                if not _port_free(user_input[CONF_LISTEN_PORT]):
                    errors["base"] = "port_in_use"
            else:
                import aiohttp
                from homeassistant.helpers.aiohttp_client import async_get_clientsession

                url = user_input[CONF_BRIDGE_URL].rstrip("/")
                try:
                    session = async_get_clientsession(self.hass)
                    async with session.get(
                        f"{url}/status", timeout=aiohttp.ClientTimeout(total=5)
                    ) as resp:
                        await resp.json(content_type=None)
                except Exception:
                    errors["base"] = "cannot_connect"

            if not errors:
                await self.async_set_unique_id("yuanda_sg500")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="远大新风 SG500", data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=_build_schema({}), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return YuandaSG500OptionsFlow()


class YuandaSG500OptionsFlow(config_entries.OptionsFlow):
    """Options flow."""

    async def async_step_init(self, user_input=None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init", data_schema=_build_schema(current)
        )
