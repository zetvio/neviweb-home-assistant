"""Support for Neviweb water valves."""

import logging

from homeassistant.components.valve import (
    ValveDeviceClass,
    ValveEntity,
    ValveEntityFeature,
)

from .const import ATTR_MOTOR_TARGET_POSITION, VALVE_SKUS
from .entity import NeviwebEntity

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up Neviweb valves."""
    _LOGGER.debug("Entering valve setup_entry")
    data = config_entry.runtime_data
    entities = [
        NeviwebValve(data.neviweb_client, device, data.coordinators[device.id])
        for device in data.devices
        if device.sku in VALVE_SKUS
    ]
    async_add_entities(entities)


class NeviwebValve(NeviwebEntity, ValveEntity):
    """Implementation of a Neviweb water valve."""

    _attr_device_class = ValveDeviceClass.WATER
    _attr_reports_position = True
    _attr_supported_features = ValveEntityFeature.SET_POSITION

    def __init__(self, client, device, coordinator):
        """Initialize the valve."""
        super().__init__(client, device, coordinator)
        _LOGGER.debug("Setting up valve %s", self._device.name)

    @property
    def _data(self) -> dict:
        return self.coordinator.data or {}

    @property
    def current_valve_position(self):
        """Return the current valve position as a percentage."""
        position = self._data.get("motor_position")
        if position is None:
            return None
        return max(0, min(100, int(float(position))))

    async def async_set_valve_position(self, **kwargs):
        """Set the valve position."""
        position = kwargs["position"]
        await self._client.async_set_motor_position(self.unique_id, position)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        """Return the target motor position."""
        return {
            ATTR_MOTOR_TARGET_POSITION: self._data.get("motor_target_position"),
        }
