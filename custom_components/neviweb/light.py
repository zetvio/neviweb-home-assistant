"""
Support for Neviweb light switch/dimmer.
type 102 = light switch SW2500RF,
type 112 = light dimmer DM2500RF
For more details about this platform, please refer to the documentation at
https://www.sinopetech.com/en/support/#api
"""

import logging

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ColorMode,
    LightEntity,
)
from homeassistant.helpers import entity_platform

from .const import (
    ATTR_RSSI,
    LIGHT_DIMMER_TYPES,
    LIGHT_TYPES,
    MODE_MANUAL,
    SERVICE_SET_LIGHT_OCCUPANCY_MODE,
    SERVICE_SET_LIGHT_OPERATION_MODE,
    SERVICE_SET_OCCUPANCY_MODE_SCHEMA,
    SERVICE_SET_OPERATION_MODE_SCHEMA,
)
from .entity import NeviwebEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb light."""
    _LOGGER.debug("Entering light setup_entry")
    data = config_entry.runtime_data
    entities = [
        NeviwebLight(data.neviweb_client, device, data.coordinators[device.id])
        for device in data.devices
        if device.type in LIGHT_TYPES
    ]
    async_add_entities(entities)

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


class NeviwebLight(NeviwebEntity, LightEntity):
    """Implementation of a neviweb light."""

    def __init__(self, client, device, coordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        self._is_dimmable = device.type in LIGHT_DIMMER_TYPES
        _LOGGER.debug("Setting up light %s", self._device.name)

    @property
    def _data(self) -> dict:
        return self.coordinator.data or {}

    @property
    def _brightness_pct(self):
        return self._data.get("brightness", 0.0)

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
    def brightness(self):
        """Return intensity of light."""
        return brightness_from_percentage(self._brightness_pct)

    @property
    def is_on(self):
        """Return true if device is on."""
        return self._brightness_pct != 0

    async def async_turn_on(self, **kwargs):
        """Turn the light on."""
        brightness_pct = 100
        if kwargs.get(ATTR_BRIGHTNESS):
            brightness_pct = brightness_to_percentage(
                int(kwargs.get(ATTR_BRIGHTNESS))
            )
        elif self._is_dimmable:
            brightness_pct = 101  # Sets the light to last known brightness.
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
            data[ATTR_BRIGHTNESS_PCT] = self._brightness_pct
        data.update(
            {
                "operation_mode": self.operation_mode,
                "rssi": self._data.get(ATTR_RSSI),
                "occupancy": self._data.get("occupancy"),
                "wattage_override": self._data.get("wattage_override", 0),
            }
        )
        return data

    @property
    def operation_mode(self):
        """Return the device operation mode."""
        return self._data.get("operation_mode", MODE_MANUAL)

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
