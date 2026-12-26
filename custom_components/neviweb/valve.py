"""Support for Neviweb water valves."""

import logging

from homeassistant.components.valve import (
    ValveDeviceClass,
    ValveEntity,
    ValveEntityFeature,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import NeviwebClient, NeviwebDeviceInfo
from .const import (
    ATTR_MOTOR_TARGET_POSITION,
    DOMAIN,
)
from .coordinator import NeviwebCoordinator

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1

IMPLEMENTED_VALVE_SKU = ["VA4200WZ", "VA4201WZ", "VA4200ZB"]


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up Neviweb valves."""
    _LOGGER.debug("Entering valve setup_entry")
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.sku in IMPLEMENTED_VALVE_SKU:
            entities.append(NeviwebValve(
                data.neviweb_client, device, data.coordinators[device.id]))

    async_add_entities(entities, True)


class NeviwebValve(CoordinatorEntity, ValveEntity):
    """Implementation of a Neviweb water valve."""

    _attr_device_class = ValveDeviceClass.WATER
    _attr_reports_position = True
    _attr_supported_features = ValveEntityFeature.SET_POSITION

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize the valve."""
        super().__init__(coordinator)
        self._device = device
        self._client = client
        self._motor_position = None
        self._motor_target_position = None
        _LOGGER.debug("Setting up valve %s", self._device.name)

    @property
    def unique_id(self):
        """Return unique ID based on Neviweb device ID."""
        return self._device.id

    @property
    def name(self):
        """Return the name of the valve."""
        return self._device.formatted_name

    @property
    def device_info(self):
        """Return device registry information."""
        device_info = {
            "identifiers": {
                (DOMAIN, self.unique_id),
                (DOMAIN, self._device.identifier),
            },
            "name": self._device.name,
            "manufacturer": self._device.vendor,
            "model": self._device.sku,
            "sw_version": self._device.software_version,
            "suggested_area": self._device.group.name,
            "configuration_url": self._device.configuration_url,
        }
        if self._device.via_device_id:
            device_info["via_device_id"] = self._device.via_device_id
        return device_info

    @property
    def current_valve_position(self):
        """Return the current valve position as a percentage."""
        if self._motor_position is None:
            return None
        return max(0, min(100, int(float(self._motor_position))))

    def _handle_coordinator_update(self):
        data = self.coordinator.data or {}
        self._motor_position = data.get("motor_position")
        self._motor_target_position = data.get("motor_target_position")
        super()._handle_coordinator_update()

    async def async_set_valve_position(self, **kwargs):
        """Set the valve position."""
        position = kwargs["position"]
        await self._client.async_set_motor_position(self.unique_id, position)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        """Return the target motor position."""
        return {
            ATTR_MOTOR_TARGET_POSITION: self._motor_target_position,
        }
