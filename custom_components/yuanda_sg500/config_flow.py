"""Config flow for Yuanda SG500 integration."""
import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.core import callback

from .const import (
    DOMAIN, CONF_BRIDGE_URL, CONF_SCAN_INTERVAL,
    DEFAULT_BRIDGE_URL, DEFAULT_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema({
    vol.Required(CONF_BRIDGE_URL, default=DEFAULT_BRIDGE_URL): str,
    vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
        vol.Coerce(int), vol.Range(min=1, max=60)
    ),
})


class YuandaSG500ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yuanda SG500."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> FlowResult:
        """Handle the initial step."""
        errors = {}
        if user_input is not None:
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
            else:
                await self.async_set_unique_id("yuanda_sg500")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="远大新风 SG500", data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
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
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_BRIDGE_URL,
                             default=current.get(CONF_BRIDGE_URL, DEFAULT_BRIDGE_URL)): str,
                vol.Optional(CONF_SCAN_INTERVAL,
                             default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)): int,
            }),
        )
