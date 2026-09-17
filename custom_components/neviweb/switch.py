"""Support for Neviweb switches."""

import asyncio
import logging

import voluptuous as vol

from homeassistant.const import STATE_ON, STATE_OFF
from homeassistant.components.switch import SwitchEntity, SwitchDeviceClass
from homeassistant.helpers import entity_platform
from homeassistant.helpers.update_coordinator import CoordinatorEntity

import custom_components.neviweb as neviweb
from . import NeviwebClient, NeviwebDeviceInfo
from .const import (
    DOMAIN,
    ATTR_MOTOR_POSITION,
    ATTR_MOTOR_TARGET_POSITION,
    ATTR_ONOFF,
    ATTR_WATTAGE_INSTANT,
    MODE_MANUAL,
    SERVICE_SET_SWITCH_OPERATION_MODE,
    SERVICE_SET_SWITCH_OCCUPANCY_MODE,
    SERVICE_SET_OPERATION_MODE_SCHEMA,
    SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
)
from .coordinator import NeviwebCoordinator

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1

IMPLEMENTED_LOAD_CONTROLLER_TYPES = [120]
IMPLEMENTED_VALVE_SKU = ["VA4200WZ", "VA4201WZ", "VA4200ZB"]
IMPLEMENTED_OUTLET_SKU = ["SP2600ZB", "SP2610ZB"]
IMPLEMENTED_CALYPSO_SKU = ["RM3500ZB"]


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb switch."""
    _LOGGER.debug("Entering switch setup_entry")
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.type in IMPLEMENTED_LOAD_CONTROLLER_TYPES:
            entities.append(NeviwebSwitchLoadController(
                data.neviweb_client, device, data.coordinators[device.id]))
        elif device.sku in IMPLEMENTED_VALVE_SKU:
            entities.append(NeviwebSwitchValve(
                data.neviweb_client, device, data.coordinators[device.id]))
        elif device.sku in IMPLEMENTED_OUTLET_SKU or \
            device.sku in IMPLEMENTED_CALYPSO_SKU:
            entities.append(NeviwebSwitchOutlet(
                data.neviweb_client, device, data.coordinators[device.id]))

    async_add_entities(entities, True)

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


class NeviwebSwitchBase(CoordinatorEntity, SwitchEntity):
    """Implementation shared by Neviweb switches."""

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(coordinator)
        self._device = device
        self._client = client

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

    async def async_set_operation_mode(self, operation_mode):
        _LOGGER.debug("async_set_operation_mode %s for %s ", operation_mode,
            self._device.name)
        await self._client.async_set_operation_mode(self.unique_id, operation_mode)
        await self.coordinator.async_request_refresh()

    async def async_set_occupancy_mode(self, occupancy_mode):
        _LOGGER.debug("async_set_occupancy_mode %s for %s ", occupancy_mode,
            self._device.name)
        await self._client.async_set_occupancy_mode(self.unique_id, occupancy_mode)
        await self.coordinator.async_request_refresh()

class NeviwebSwitchLoadController(NeviwebSwitchBase):
    """Implementation of a Neviweb load controller."""

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        self._coordinator = coordinator
        self._wattage = 0 # keyCheck("wattage", device_info, 0, name)
        self._brightness = 0
        self._operation_mode = 1
        self._current_power_w = None
        self._rssi = None
        self._occupancy = None
        _LOGGER.debug("Setting up switch %s", self._device.name)

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        self._brightness = data.get("brightness", 0)
        self._operation_mode = data.get("operation_mode", MODE_MANUAL)
        self._current_power_w = data.get("current_power_w")
        self._wattage = data.get("wattage", 0)
        self._rssi = data.get("rssi")
        self._occupancy = data.get("occupancy")
        if write_state:
            super()._handle_coordinator_update()

    async def async_update(self):
        """Get the latest data from Neviweb and update the state."""
        self._handle_coordinator_update(False)

    @property
    def is_on(self):
        """Return current operation i.e. ON, OFF """
        return self._brightness != 0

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
        return {'operation_mode': self.operation_mode,
                'rssi': self._rssi,
                'occupancy': self._occupancy,
                'wattage': self._wattage}

    @property
    def operation_mode(self):
        return self._operation_mode

    @property
    def is_standby(self):
        """Return true if device is in standby."""
        return self._current_power_w == 0

class NeviwebSwitchValve(NeviwebSwitchBase):
    """Implementation of a Neviweb water valve switch."""
    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        self._motor_position = 0
        self._motor_target_position = 0
        _LOGGER.debug("Setting up valve %s", self._device.name)

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        self._motor_position = data.get("motor_position", 0.0)
        self._motor_target_position = data.get("motor_target_position", 0.0)
        if write_state:
            super()._handle_coordinator_update()

    async def async_update(self):
        """Get the latest data from Neviweb and update the state."""
        self._handle_coordinator_update(False)

    @property
    def is_on(self):
        """Return current operation i.e. ON, OFF """
        return self._motor_position != 0

    async def async_turn_on(self, **kwargs):
        """Turn the device on."""
        await self._client.async_set_motor_position(self.unique_id, 100)
        await asyncio.sleep(7)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs):
        """Turn the device off."""
        await self._client.async_set_motor_position(self.unique_id, 0)
        await asyncio.sleep(7)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        return {'motor_target_position': self._motor_target_position}


class NeviwebSwitchOutlet(NeviwebSwitchBase):
    """Implementation of a Neviweb outlet switch."""
    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        self._on_off = ""
        self._wattage_instant = 0
        _LOGGER.debug("Setting up outlet %s", self._device.name)

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        self._on_off = data.get("on_off", "")
        self._wattage_instant = data.get("current_power_w", 0)
        if write_state:
            super()._handle_coordinator_update()

    async def async_update(self):
        """Get the latest data from Neviweb and update the state."""
        self._handle_coordinator_update(False)

    @property
    def is_on(self):
        """Return current operation i.e. ON, OFF """
        return self._on_off == STATE_ON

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
        return self._wattage_instant

    @property
    def device_class(self):
        """Return the class of this device"""
        if self._device.sku in IMPLEMENTED_CALYPSO_SKU:
            return SwitchDeviceClass.SWITCH
        return SwitchDeviceClass.OUTLET