"""Support for Neviweb switches."""

import logging

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.helpers import entity_platform

from .const import (
    CALYPSO_SKUS,
    LOAD_CONTROLLER_TYPE,
    MODE_MANUAL,
    SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
    SERVICE_SET_OPERATION_MODE_SCHEMA,
    SERVICE_SET_SWITCH_OCCUPANCY_MODE,
    SERVICE_SET_SWITCH_OPERATION_MODE,
    SWITCH_OUTLET_SKUS,
)
from .entity import NeviwebEntity

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb switch."""
    _LOGGER.debug("Entering switch setup_entry")
    data = config_entry.runtime_data
    entities = []
    for device in data.devices:
        if device.type == LOAD_CONTROLLER_TYPE:
            entities.append(
                NeviwebSwitchLoadController(
                    data.neviweb_client, device, data.coordinators[device.id]
                )
            )
        elif device.sku in SWITCH_OUTLET_SKUS:
            entities.append(
                NeviwebSwitchOutlet(
                    data.neviweb_client, device, data.coordinators[device.id]
                )
            )

    async_add_entities(entities)

    platform = entity_platform.current_platform.get()
    platform.async_register_entity_service(
        SERVICE_SET_SWITCH_OPERATION_MODE,
        SERVICE_SET_OPERATION_MODE_SCHEMA,
        "async_set_operation_mode",
    )
    platform.async_register_entity_service(
        SERVICE_SET_SWITCH_OCCUPANCY_MODE,
        SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
        "async_set_occupancy_mode",
    )


class NeviwebSwitchBase(NeviwebEntity, SwitchEntity):
    """Implementation shared by Neviweb switches."""

    @property
    def _data(self) -> dict:
        return self.coordinator.data or {}

    async def async_set_operation_mode(self, operation_mode):
        """Set the device operation mode."""
        _LOGGER.debug(
            "async_set_operation_mode %s for %s",
            operation_mode,
            self._device.name,
        )
        await self._client.async_set_operation_mode(
            self.unique_id, operation_mode
        )
        await self.coordinator.async_request_refresh()

    async def async_set_occupancy_mode(self, occupancy_mode):
        """Set the device occupancy mode."""
        _LOGGER.debug(
            "async_set_occupancy_mode %s for %s",
            occupancy_mode,
            self._device.name,
        )
        await self._client.async_set_occupancy_mode(
            self.unique_id, occupancy_mode
        )
        await self.coordinator.async_request_refresh()


class NeviwebSwitchLoadController(NeviwebSwitchBase):
    """Implementation of a Neviweb load controller."""

    def __init__(self, client, device, coordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        _LOGGER.debug("Setting up switch %s", self._device.name)

    @property
    def is_on(self):
        """Return current operation i.e. ON, OFF."""
        return self._data.get("brightness", 0) != 0

    async def async_turn_on(self, **kwargs):
        """Turn the device on."""
        await self._client.async_set_brightness(self.unique_id, 100)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs):
        """Turn the device off."""
        await self._client.async_set_brightness(self.unique_id, 0)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        return {
            "operation_mode": self.operation_mode,
            "rssi": self._data.get("rssi"),
            "occupancy": self._data.get("occupancy"),
            "wattage": self._data.get("wattage", 0),
        }

    @property
    def operation_mode(self):
        """Return the device operation mode."""
        return self._data.get("operation_mode", MODE_MANUAL)


class NeviwebSwitchOutlet(NeviwebSwitchBase):
    """Implementation of a Neviweb outlet switch."""

    def __init__(self, client, device, coordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        _LOGGER.debug("Setting up outlet %s", self._device.name)

    @property
    def is_on(self):
        """Return current operation i.e. ON, OFF."""
        return self._data.get("on_off", "") == STATE_ON

    async def async_turn_on(self, **kwargs):
        """Turn the device on."""
        await self._client.async_set_on_off(self.unique_id, STATE_ON)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs):
        """Turn the device off."""
        await self._client.async_set_on_off(self.unique_id, STATE_OFF)
        await self.coordinator.async_request_refresh()

    @property
    def current_power_w(self):
        """Return the current power usage in W."""
        return self._data.get("current_power_w", 0)

    @property
    def device_class(self):
        """Return the class of this device."""
        if self._device.sku in CALYPSO_SKUS:
            return SwitchDeviceClass.SWITCH
        return SwitchDeviceClass.OUTLET
