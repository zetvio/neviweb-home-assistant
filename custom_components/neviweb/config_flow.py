"""Config flow for neviweb integration."""
import logging
import asyncio
from aiohttp import ClientError
import voluptuous as vol

from homeassistant import config_entries, core
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import (
    NeviwebAuthError,
    NeviwebClient,
    NeviwebCommunicationError,
    PyNeviwebError,
)
from .const import DOMAIN, DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

MIN_SCAN_INTERVAL = 60
MAX_SCAN_INTERVAL = 600

DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
        ),
    }
)


async def async_validate_input(hass: core.HomeAssistant, data):
    """Validate the user input allows us to connect.

    Data has the keys from DATA_SCHEMA with values provided by the user.
    """
    session = async_get_clientsession(hass)
    client = NeviwebClient(session, data[CONF_EMAIL], data[CONF_PASSWORD])
    try:
        await client.async_login()
    finally:
        try:
            await client.async_logout()
        except Exception:  # pylint: disable=broad-except
            _LOGGER.warning("Unable to close Neviweb validation session")


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for neviweb."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL])
            self._abort_if_unique_id_configured()

            try:
                await async_validate_input(self.hass, user_input)
                return self.async_create_entry(
                    title=user_input[CONF_EMAIL], data=user_input
                )
            except (asyncio.TimeoutError, ClientError, NeviwebCommunicationError):
                errors["base"] = "cannot_connect"
            except NeviwebAuthError:
                _LOGGER.error("Authentication failed for neviweb")
                errors["base"] = "invalid_auth"
            except PyNeviwebError as err:
                _LOGGER.error("Neviweb error during setup: %s", err)
                errors["base"] = "unknown"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"

        return self.async_show_form(
            step_id="user", data_schema=DATA_SCHEMA, errors=errors
        )