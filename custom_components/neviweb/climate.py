"""
Support for Neviweb thermostat.
type 10 = thermostat TH1120RF 3000W and 4000W,
type 10 = thermostat TH1121RF 3000W and 4000W, (Public place)
type 20 = thermostat TH1300RF 3600W floor, 
type 20 = thermostat TH1500RF double pole thermostat,
type 21 = thermostat TH1400RF low voltage,
type 21 = thermostat TH1400WF low voltage, (wifi)
For more details about this platform, please refer to the documentation at  
https://www.sinopetech.com/en/support/#api
"""
import logging

import voluptuous as vol
import time

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    PRESET_AWAY,
    PRESET_NONE,
    HVACMode,
    HVACAction,
    ClimateEntity,
    ClimateEntityFeature,
)
from homeassistant.const import (
    UnitOfTemperature,
    ATTR_TEMPERATURE,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from datetime import timedelta

import custom_components.neviweb as neviweb
from . import (
    NeviwebClient,
    NeviwebDeviceInfo,
)
from .const import (
    DOMAIN,
    ATTR_RSSI,
    ATTR_SETPOINT_MODE,
    ATTR_ROOM_SETPOINT,
    ATTR_OUTPUT_PERCENT_DISPLAY,
    ATTR_ROOM_TEMPERATURE,
    ATTR_ROOM_SETPOINT_MIN,
    ATTR_ROOM_SETPOINT_MAX,
    ATTR_WATTAGE,
    MODE_AUTO,
    MODE_AUTO_BYPASS,
    MODE_MANUAL,
    MODE_OFF,
    MODE_AWAY,
)
from .coordinator import NeviwebCoordinator, _value

_LOGGER = logging.getLogger(__name__)

SUPPORT_FLAGS = (
    ClimateEntityFeature.TARGET_TEMPERATURE |
    ClimateEntityFeature.PRESET_MODE
)

PARALLEL_UPDATES = 1

UPDATE_ATTRIBUTES = [
    ATTR_SETPOINT_MODE,
    ATTR_RSSI,
    ATTR_ROOM_SETPOINT,
    ATTR_OUTPUT_PERCENT_DISPLAY,
    ATTR_ROOM_TEMPERATURE,
    ATTR_ROOM_SETPOINT_MIN,
    ATTR_ROOM_SETPOINT_MAX,
]

SUPPORTED_HVAC_MODES = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.HEAT,
]

PRESET_BYPASS = 'temporary'
PRESET_MODES = [
    PRESET_NONE,
    PRESET_AWAY,
    PRESET_BYPASS,
]

IMPLEMENTED_LOW_VOLTAGE = [21]
IMPLEMENTED_THERMOSTAT = [10, 20]
IMPLEMENTED_DEVICE_TYPES = IMPLEMENTED_THERMOSTAT + IMPLEMENTED_LOW_VOLTAGE

async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb thermostats."""
    _LOGGER.debug("Entering climate setup_entry")
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.type in IMPLEMENTED_DEVICE_TYPES:
            entities.append(NeviwebThermostat(
                data.neviweb_client, device, data.coordinators[device.id]))
            
    async_add_entities(entities, True)

class NeviwebThermostat(CoordinatorEntity, ClimateEntity):
    """Implementation of a Neviweb thermostat."""

    def __init__(self, client: NeviwebClient, device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator):
        """Initialize."""
        super().__init__(coordinator)
        self._device = device
        self._client = client
        self._wattage = 0
        #self._wattage_override = device_info["wattageOverride"]
        self._min_temp = 0
        self._max_temp = 0
        self._target_temp = None
        self._cur_temp = None
        self._rssi = None
        #self._alarm = None
        self._operation_mode = None
        self._heat_level = 0
        self._is_low_voltage = device.type in IMPLEMENTED_LOW_VOLTAGE
        _LOGGER.debug("Setting up climate %s", self._device.name)

    def _handle_coordinator_update(self, write_state=True):
        data = self.coordinator.data or {}
        cur_temp = _value(data.get(ATTR_ROOM_TEMPERATURE))
        self._cur_temp = float(cur_temp) if cur_temp is not None else None
        self._operation_mode = data.get(ATTR_SETPOINT_MODE, MODE_OFF)
        target_temp = _value(data.get(ATTR_ROOM_SETPOINT))
        self._target_temp = (
            float(target_temp)
            if self._operation_mode != MODE_OFF and target_temp is not None
            else None
        )
        heat_level = data.get(ATTR_OUTPUT_PERCENT_DISPLAY)
        self._heat_level = heat_level if heat_level is not None else 0
        self._rssi = data.get(ATTR_RSSI)
        min_temp = data.get(ATTR_ROOM_SETPOINT_MIN)
        self._min_temp = min_temp if min_temp is not None else 0
        max_temp = data.get(ATTR_ROOM_SETPOINT_MAX)
        self._max_temp = max_temp if max_temp is not None else 0
        if not self._is_low_voltage:
            wattage = data.get("wattage")
            self._wattage = wattage if wattage is not None else 0
        if write_state:
            super()._handle_coordinator_update()

    async def async_update(self):
        """Get the latest data from Neviweb and update the state."""
        self._handle_coordinator_update(False)

    @property
    def unique_id(self):
        """Return unique ID based on Neviweb device ID."""
        return self._device.id

    @property
    def name(self):
        """Return the name of the thermostat."""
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
    def extra_state_attributes(self):
        """Return the state attributes."""
        data = {}
        if not self._is_low_voltage:
            data = {'wattage': self._wattage}
        data.update ({'heat_level': self._heat_level,
                      'rssi': self._rssi})
        return data

    @property
    def supported_features(self):
        """Return the list of supported features."""
        return SUPPORT_FLAGS

    @property
    def min_temp(self):
        """Return the min temperature."""
        return self._min_temp

    @property
    def max_temp(self):
        """Return the max temperature."""
        return self._max_temp

    @property
    def temperature_unit(self):
        """Return the unit of measurement."""
        return UnitOfTemperature.CELSIUS

    @property
    def hvac_mode(self):
        """Return current operation"""
        if self._operation_mode == MODE_OFF:
            return HVACMode.OFF
        elif self._operation_mode in [MODE_AUTO, MODE_AUTO_BYPASS]:
            return HVACMode.AUTO
        else:
            return HVACMode.HEAT

    @property
    def hvac_modes(self):
        """Return the list of available operation modes."""
        return SUPPORTED_HVAC_MODES

    @property
    def current_temperature(self):
        """Return the current temperature."""
        return self._cur_temp
    
    @property
    def target_temperature (self):
        """Return the temperature we try to reach."""
        return self._target_temp

    @property
    def preset_modes(self):
        """Return available preset modes."""
        return PRESET_MODES

    @property
    def preset_mode(self):
        """Return current preset mode."""
        if self._operation_mode in [MODE_AUTO_BYPASS]:
            return PRESET_BYPASS
        elif self._operation_mode == MODE_AWAY:
            return PRESET_AWAY
        else:
            return PRESET_NONE

    @property
    def hvac_action(self):
        """Return current HVAC action."""
        if self._operation_mode == MODE_OFF:
            return HVACAction.OFF
        elif self._heat_level == 0:
            return HVACAction.IDLE
        else:
            return HVACAction.HEATING

    async def async_set_temperature(self, **kwargs):
        """Set new target temperature."""
        hvac_mode = kwargs.get(ATTR_HVAC_MODE)
        temperature = kwargs.get(ATTR_TEMPERATURE)
        
        if hvac_mode is not None:
            await self.async_set_hvac_mode(hvac_mode)
        if temperature is not None:
            await self._client.async_set_temperature(self.unique_id, temperature)
        await self.coordinator.async_request_refresh()
        

    async def async_set_hvac_mode(self, hvac_mode):
        """Set new hvac mode."""
        if hvac_mode == HVACMode.OFF:
            await self._client.async_set_setpoint_mode(self.unique_id, MODE_OFF)
        elif hvac_mode == HVACMode.HEAT:
            await self._client.async_set_setpoint_mode(self.unique_id, MODE_MANUAL)
        elif hvac_mode == HVACMode.AUTO:
            await self._client.async_set_setpoint_mode(self.unique_id, MODE_AUTO)
        else:
            _LOGGER.error("Unable to set hvac mode: %s.", hvac_mode)
            return
        await self.coordinator.async_request_refresh()

    async def async_set_preset_mode(self, preset_mode):
        """Activate a preset."""
        if preset_mode == self.preset_mode:
            return

        if preset_mode == PRESET_AWAY:
            await self._client.async_set_setpoint_mode(self.unique_id, MODE_AWAY)
        elif preset_mode == PRESET_BYPASS:
            if self._operation_mode == MODE_AUTO:
                await self._client.async_set_setpoint_mode(self.unique_id, MODE_AUTO_BYPASS)
        elif preset_mode == PRESET_NONE:
            # Re-apply current hvac_mode without any preset
            await self.async_set_hvac_mode(self.hvac_mode)
        else:
            _LOGGER.error("Unable to set preset mode: %s.", preset_mode)
            return
        await self.coordinator.async_request_refresh()
