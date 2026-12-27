"""Config flow for neviweb integration."""
import logging
import asyncio
from aiohttp import ClientError
import voluptuous as vol

from homeassistant import config_entries, core
from homeassistant.core import callback
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    NeviwebAuthError,
    NeviwebClient,
    NeviwebCommunicationError,
    NeviwebTransientError,
    PyNeviwebError,
)
from .const import DOMAIN, DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

MIN_SCAN_INTERVAL = 60
MAX_SCAN_INTERVAL = 600

SCAN_INTERVAL_VALIDATOR = vol.All(
    vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL)
)

DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): (
            SCAN_INTERVAL_VALIDATOR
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


async def _async_validate_and_get_errors(hass: core.HomeAssistant, data):
    """Validate credentials and return a form errors dict."""
    errors = {}
    try:
        await async_validate_input(hass, data)
    except (
        asyncio.TimeoutError,
        ClientError,
        NeviwebCommunicationError,
        NeviwebTransientError,
    ):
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
    return errors


def _credential_schema(default_email: str) -> vol.Schema:
    """Build the credentials form schema pre-filled with the account email."""
    return vol.Schema(
        {
            vol.Required(CONF_EMAIL, default=default_email): str,
            vol.Required(CONF_PASSWORD): str,
        }
    )


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for neviweb."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow for this handler."""
        return NeviwebOptionsFlow()

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_EMAIL])
            self._abort_if_unique_id_configured()

            errors = await _async_validate_and_get_errors(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_EMAIL], data=user_input
                )

        return self.async_show_form(
            step_id="user", data_schema=DATA_SCHEMA, errors=errors
        )

    async def async_step_reconfigure(self, user_input=None):
        """Handle reconfiguration of existing credentials."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            errors = await _async_validate_and_get_errors(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(user_input[CONF_EMAIL])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates={
                        CONF_EMAIL: user_input[CONF_EMAIL],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        schema = _credential_schema(reconfigure_entry.data.get(CONF_EMAIL, ""))
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_reauth(self, entry_data):
        """Handle reauthentication when credentials become invalid."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """Confirm updated credentials for reauthentication."""
        reauth_entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            errors = await _async_validate_and_get_errors(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(user_input[CONF_EMAIL])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={
                        CONF_EMAIL: user_input[CONF_EMAIL],
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        schema = _credential_schema(reauth_entry.data.get(CONF_EMAIL, ""))
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )


class NeviwebOptionsFlow(config_entries.OptionsFlow):
    """Handle Neviweb integration options."""

    async def async_step_init(self, user_input=None):
        """Manage the Neviweb options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current_interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL,
            self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=current_interval
                ): SCAN_INTERVAL_VALIDATOR,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)