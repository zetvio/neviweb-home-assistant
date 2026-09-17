import logging
import asyncio

import voluptuous as vol
import time

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from datetime import timedelta

import custom_components.neviweb as neviweb
from . import (
    NeviwebClient,
    NeviwebDeviceInfo,
)
from .const import (
    DOMAIN,
    MODE_AUTO,
    MODE_MANUAL,
    ATTR_POWER_MODE,
)
from .coordinator import NeviwebCoordinator

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

IMPLEMENTED_POWER_MODE_SKU = ["RM3200RF", "RM3250RF"]
IMPLEMENTED_OCCUPANCY_MODE_SKU = ["RM3200RF", "RM3250RF"]

UPDATE_ATTRIBUTES_POWER_MODE = [ATTR_POWER_MODE]

async def async_setup_entry(hass, config_entry, async_add_entities):
    _LOGGER.debug("Entering select setup_entry")
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.sku in IMPLEMENTED_POWER_MODE_SKU:
            entities.append(NeviwebSelect(
                data.neviweb_client, device, data.coordinators[device.id]))

    async_add_entities(entities, True)


class NeviwebSelect(CoordinatorEntity, SelectEntity):

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(coordinator)
        self._device = device
        self._client = client
        self._attr_current_option = None
        self._attr_options = [MODE_AUTO, MODE_MANUAL]

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        self._attr_current_option = data.get(
            "operation_mode", MODE_MANUAL)
        if write_state:
            super()._handle_coordinator_update()

    @property
    def unique_id(self):
        """Return unique ID based on Neviweb device ID."""
        return self._device.id

    @property
    def name(self):
        """Return the name of the switch."""
        return self._device.formatted_name

    @property
    def device_info(self):
        device_info = {
            "identifiers": {
                (DOMAIN, self.unique_id),
                (DOMAIN, self._device.identifier)
            },
            "name": self._device.name,
            "manufacturer": self._device.vendor,
            "model": self._device.sku,
            "sw_version": self._device.software_version,
            "suggested_area": self._device.group.name,
            "configuration_url": self._device.configuration_url
        }
        if self._device.via_device_id:
            device_info["via_device_id"] = self._device.via_device_id
        return device_info

    # @property
    # def options(self) -> list[str]:
    #     """Return a set of selectable options."""
    #     return [MODE_AUTO, MODE_MANUAL]

    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        await self._client.async_set_operation_mode(self.unique_id, option)
        await self.coordinator.async_request_refresh()

    async def async_update(self):
        """Get the latest data from Neviweb and update the state."""
        self._handle_coordinator_update(False)
