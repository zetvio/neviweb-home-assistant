"""The Neviweb integration."""

import asyncio
from datetime import timedelta
import logging

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed

from .api import (
    NeviwebAuthError,
    NeviwebClient,
    NeviwebDeviceInfo,
    NeviwebGroup,
)
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    NEVIWEB_GATEWAY_SKU,
    NEVIWEB_PLATFORMS,
)
from .coordinator import NeviwebCoordinator

_LOGGER = logging.getLogger(__name__)

INITIAL_REFRESH_TIMEOUT = 30
INITIAL_REFRESH_CONCURRENCY = 2


async def async_setup(hass, hass_config):
    """Set up neviweb."""
    _LOGGER.debug("async_setup init.py")
    if hass_config.get(DOMAIN, {}):
        _LOGGER.error(
            "Neviweb must now be setup via Settings / Devices & services. "
            "Please remove your existing yaml config and restart Home Assistant."
        )
        return False
    return True


async def _async_refresh_device(coordinator, semaphore):
    """Refresh a single device coordinator during setup without failing setup."""
    async with semaphore:
        try:
            await asyncio.wait_for(
                coordinator.async_config_entry_first_refresh(),
                timeout=INITIAL_REFRESH_TIMEOUT,
            )
        except UpdateFailed as err:
            _LOGGER.warning(
                "Unable to refresh Neviweb device %s during setup: %s",
                coordinator.device_id,
                err,
            )
        except ConfigEntryNotReady as err:
            _LOGGER.warning(
                "Unable to refresh Neviweb device %s during setup; "
                "it will be retried during normal polling: %s",
                coordinator.device_id,
                err,
            )
        except asyncio.TimeoutError:
            _LOGGER.warning(
                "Timed out refreshing Neviweb device %s during setup; "
                "it will be retried during normal polling",
                coordinator.device_id,
            )


async def async_setup_entry(hass, entry):
    """Set up neviweb via a config entry."""
    _LOGGER.debug("async_setup_entry init.py")
    email = entry.data[CONF_EMAIL]
    password = entry.data[CONF_PASSWORD]

    session = async_get_clientsession(hass)
    client = NeviwebClient(session, email, password)
    try:
        await client.async_login()
    except NeviwebAuthError as err:
        raise ConfigEntryAuthFailed(
            f"Invalid Neviweb credentials: {err}"
        ) from err

    try:
        locations = await client.async_get_locations()
        devices = []
        for location in locations:
            raw_devices = await client.async_get_location_devices(location.id)
            groups = await client.async_get_location_groups(location.id)
            for device_data in raw_devices:
                group_id = device_data.get("group$id")
                group = groups.get(group_id) if group_id is not None else None
                devices.append(
                    NeviwebDeviceInfo(
                        device_data,
                        location,
                        group if group is not None else NeviwebGroup(None),
                    )
                )
    except Exception:
        await client.async_logout()
        raise

    if not devices:
        _LOGGER.error("No neviweb devices found.")
        await client.async_logout()
        return False

    scan_interval = timedelta(
        seconds=entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    )
    data = NeviwebData(hass, client, devices, scan_interval)
    entry.runtime_data = data

    semaphore = asyncio.Semaphore(INITIAL_REFRESH_CONCURRENCY)
    await asyncio.gather(
        *(
            _async_refresh_device(coordinator, semaphore)
            for coordinator in data.coordinators.values()
        )
    )

    _LOGGER.debug("Setting scan interval to: %s", scan_interval)

    device_registry = dr.async_get(hass)
    gateway_registry_ids = {}
    for device in devices:
        if device.sku in NEVIWEB_GATEWAY_SKU:
            registry_device = device_registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={
                    (DOMAIN, device.id),
                    (DOMAIN, device.identifier),
                },
                manufacturer=device.vendor,
                name=device.name,
                model=device.sku,
                sw_version=device.software_version,
                suggested_area=device.group.name,
            )
            gateway_registry_ids[device.id] = registry_device.id

    for device in devices:
        if device.parent_id is not None:
            device.via_device_id = gateway_registry_ids.get(str(device.parent_id))

    try:
        await hass.config_entries.async_forward_entry_setups(
            entry, NEVIWEB_PLATFORMS
        )
    except Exception:
        await client.async_logout()
        raise

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_reload_entry(hass, entry):
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, NEVIWEB_PLATFORMS
    )
    if unload_ok:
        data = entry.runtime_data
        for coordinator in data.coordinators.values():
            await coordinator.async_shutdown()
        await data.neviweb_client.async_logout()
    return unload_ok


class NeviwebData:
    """Runtime data stored on a Neviweb config entry."""

    def __init__(self, hass, client, devices, scan_interval):
        """Init the neviweb data object."""
        self.neviweb_client = client
        self.devices = devices
        self.coordinators = {
            device.id: NeviwebCoordinator(hass, client, device, scan_interval)
            for device in devices
            if device.sku not in NEVIWEB_GATEWAY_SKU
            and NeviwebCoordinator._get_attributes(device)
        }
