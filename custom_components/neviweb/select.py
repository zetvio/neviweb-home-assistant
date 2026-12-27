"""Support for Neviweb mode select entities."""

import logging

from homeassistant.components.select import SelectEntity

from .const import MODE_AUTO, MODE_MANUAL, SELECT_SKUS
from .entity import NeviwebEntity

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up Neviweb select entities."""
    _LOGGER.debug("Entering select setup_entry")
    data = config_entry.runtime_data
    entities = [
        NeviwebSelect(data.neviweb_client, device, data.coordinators[device.id])
        for device in data.devices
        if device.sku in SELECT_SKUS
    ]
    async_add_entities(entities)


class NeviwebSelect(NeviwebEntity, SelectEntity):
    """Select entity for Neviweb device operation mode."""

    _attr_options = [MODE_AUTO, MODE_MANUAL]
    _attr_translation_key = "operation_mode"

    @property
    def current_option(self):
        """Return the currently selected operation mode."""
        return (self.coordinator.data or {}).get("operation_mode", MODE_MANUAL)

    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        await self._client.async_set_operation_mode(self.unique_id, option)
        await self.coordinator.async_request_refresh()
