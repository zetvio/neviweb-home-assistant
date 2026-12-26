"""
Support for Neviweb light switch/dimmer.
type 102 = light switch SW2500RF,
type 112 = light dimmer DM2500RF
For more details about this platform, please refer to the documentation at  
https://www.sinopetech.com/en/support/#api
"""
import logging

import voluptuous as vol
import time

from homeassistant.components.light import ( 
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ColorMode,
    LightEntity,
)
from homeassistant.helpers import (entity_platform, service)
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from datetime import timedelta

import custom_components.neviweb as neviweb
from . import (
    NeviwebClient,
    NeviwebDeviceInfo,
)
from .const import (
    DOMAIN,
    ATTR_POWER_MODE,
    ATTR_INTENSITY,
    ATTR_RSSI,
    ATTR_WATTAGE_OVERRIDE,
    # MODE_AUTO,
    MODE_MANUAL,
    ATTR_OCCUPANCY_MODE,
    SERVICE_SET_LIGHT_OPERATION_MODE,
    SERVICE_SET_LIGHT_OCCUPANCY_MODE,
    SERVICE_SET_OPERATION_MODE_SCHEMA,
    SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
)
from .coordinator import NeviwebCoordinator

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

UPDATE_ATTRIBUTES = [
    ATTR_POWER_MODE,
    ATTR_INTENSITY,
    ATTR_RSSI,
    ATTR_WATTAGE_OVERRIDE,
    ATTR_OCCUPANCY_MODE,
]

DEVICE_TYPE_DIMMER = [112]
DEVICE_TYPE_LIGHT = [102]
IMPLEMENTED_DEVICE_TYPES = DEVICE_TYPE_LIGHT + DEVICE_TYPE_DIMMER

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb light."""
    _LOGGER.debug("Entering light setup_entry")
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.type in IMPLEMENTED_DEVICE_TYPES:
            entities.append(NeviwebLight(
                data.neviweb_client, device, data.coordinators[device.id]))

    async_add_entities(entities, True)

    platform = entity_platform.current_platform.get()

    platform.async_register_entity_service(
        SERVICE_SET_LIGHT_OPERATION_MODE,
        SERVICE_SET_OPERATION_MODE_SCHEMA,
        "async_set_operation_mode",
    )

    platform.async_register_entity_service(
        SERVICE_SET_LIGHT_OCCUPANCY_MODE,
        SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
        "async_set_occupancy_mode",
    )

def brightness_to_percentage(brightness):
    """Convert brightness from absolute 0..255 to percentage."""
    return int((brightness * 100.0) / 255.0)

def brightness_from_percentage(percent):
    """Convert percentage to absolute value 0..255."""
    return int((percent * 255.0) / 100.0)

class NeviwebLight(CoordinatorEntity, LightEntity):
    """Implementation of a neviweb light."""

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(coordinator)
        self._device = device
        self._client = client
        self._wattage_override = 0 # keyCheck("wattageOverride", device_info, 0, name)
        self._brightness_pct = 0
        self._operation_mode = 1
        self._rssi = None
        self._occupancy = None
        self._is_dimmable = device.type in DEVICE_TYPE_DIMMER
        _LOGGER.debug("Setting up light %s", self._device.name)

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        self._brightness_pct = data.get("brightness", 0.0)
        self._operation_mode = data.get("operation_mode", MODE_MANUAL)
        self._rssi = data.get(ATTR_RSSI)
        self._wattage_override = data.get("wattage_override", 0)
        self._occupancy = data.get("occupancy")
        if write_state:
            super()._handle_coordinator_update()

    async def async_update(self):
        """Get the latest data from neviweb and update the state."""
        self._handle_coordinator_update(False)

    @property
    def supported_color_modes(self):
        """Return the list of supported ColorMode."""
        if self._is_dimmable:
            return {ColorMode.BRIGHTNESS}
        return {ColorMode.ONOFF}

    @property
    def color_mode(self):
        """Get ColorMode."""
        if self._is_dimmable:
            return ColorMode.BRIGHTNESS
        return ColorMode.ONOFF

    @property
    def unique_id(self):
        """Return unique ID based on Neviweb device ID."""
        return self._device.id

    @property
    def name(self):
        """Return the name of the light."""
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

    @property
    def brightness(self):
        """Return intensity of light"""
        return brightness_from_percentage(self._brightness_pct)

    @property
    def is_on(self):
        """Return true if device is on."""
        return self._brightness_pct != 0

    async def async_turn_on(self, **kwargs):
        """Turn the light on."""
        brightness_pct = 100
        if kwargs.get(ATTR_BRIGHTNESS):
            brightness_pct = \
                brightness_to_percentage(int(kwargs.get(ATTR_BRIGHTNESS)))
        elif self._is_dimmable:
            brightness_pct = 101 # Sets the light to last known brightness.
        await self._client.async_set_brightness(self.unique_id, brightness_pct)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs):
        """Turn the light off."""
        await self._client.async_set_brightness(self.unique_id, 0)
        await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        data = {}
        if self._is_dimmable and self._brightness_pct:
            data = {ATTR_BRIGHTNESS_PCT: self._brightness_pct}
        data.update({#'alarm': self._alarm,
                     'operation_mode': self.operation_mode,
                     'rssi': self._rssi,
                     'occupancy': self._occupancy,
                     'wattage_override': self._wattage_override})
        return data

    @property
    def operation_mode(self):
        return self._operation_mode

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
        