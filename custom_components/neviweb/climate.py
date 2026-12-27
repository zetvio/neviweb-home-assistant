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

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
    PRESET_AWAY,
    PRESET_NONE,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature

from .const import (
    ATTR_OUTPUT_PERCENT_DISPLAY,
    ATTR_ROOM_SETPOINT,
    ATTR_ROOM_SETPOINT_MAX,
    ATTR_ROOM_SETPOINT_MIN,
    ATTR_ROOM_TEMPERATURE,
    ATTR_RSSI,
    ATTR_SETPOINT_MODE,
    LOW_VOLTAGE_THERMOSTAT_TYPES,
    MODE_AUTO,
    MODE_AUTO_BYPASS,
    MODE_AWAY,
    MODE_MANUAL,
    MODE_OFF,
    THERMOSTAT_TYPES,
)
from .coordinator import _value
from .entity import NeviwebEntity

_LOGGER = logging.getLogger(__name__)

SUPPORT_FLAGS = (
    ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.PRESET_MODE
)

PARALLEL_UPDATES = 1

SUPPORTED_HVAC_MODES = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.HEAT,
]

PRESET_BYPASS = "temporary"
PRESET_MODES = [
    PRESET_NONE,
    PRESET_AWAY,
    PRESET_BYPASS,
]


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up neviweb thermostats."""
    _LOGGER.debug("Entering climate setup_entry")
    data = config_entry.runtime_data
    entities = [
        NeviwebThermostat(
            data.neviweb_client, device, data.coordinators[device.id]
        )
        for device in data.devices
        if device.type in THERMOSTAT_TYPES
    ]
    async_add_entities(entities)


class NeviwebThermostat(NeviwebEntity, ClimateEntity):
    """Implementation of a Neviweb thermostat."""

    _attr_supported_features = SUPPORT_FLAGS
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = SUPPORTED_HVAC_MODES
    _attr_preset_modes = PRESET_MODES

    def __init__(self, client, device, coordinator):
        """Initialize."""
        super().__init__(client, device, coordinator)
        self._is_low_voltage = device.type in LOW_VOLTAGE_THERMOSTAT_TYPES
        _LOGGER.debug("Setting up climate %s", self._device.name)

    @property
    def _data(self) -> dict:
        return self.coordinator.data or {}

    @property
    def _operation_mode(self):
        return self._data.get(ATTR_SETPOINT_MODE, MODE_OFF)

    @property
    def _heat_level(self):
        heat_level = self._data.get(ATTR_OUTPUT_PERCENT_DISPLAY)
        return heat_level if heat_level is not None else 0

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        data = {}
        if not self._is_low_voltage:
            wattage = self._data.get("wattage")
            data["wattage"] = wattage if wattage is not None else 0
        data.update(
            {
                "heat_level": self._heat_level,
                "rssi": self._data.get(ATTR_RSSI),
            }
        )
        return data

    @property
    def min_temp(self):
        """Return the min temperature."""
        min_temp = self._data.get(ATTR_ROOM_SETPOINT_MIN)
        return min_temp if min_temp is not None else 0

    @property
    def max_temp(self):
        """Return the max temperature."""
        max_temp = self._data.get(ATTR_ROOM_SETPOINT_MAX)
        return max_temp if max_temp is not None else 0

    @property
    def hvac_mode(self):
        """Return current operation."""
        mode = self._operation_mode
        if mode == MODE_OFF:
            return HVACMode.OFF
        if mode in (MODE_AUTO, MODE_AUTO_BYPASS):
            return HVACMode.AUTO
        return HVACMode.HEAT

    @property
    def current_temperature(self):
        """Return the current temperature."""
        cur_temp = _value(self._data.get(ATTR_ROOM_TEMPERATURE))
        return float(cur_temp) if cur_temp is not None else None

    @property
    def target_temperature(self):
        """Return the temperature we try to reach."""
        if self._operation_mode == MODE_OFF:
            return None
        target_temp = _value(self._data.get(ATTR_ROOM_SETPOINT))
        return float(target_temp) if target_temp is not None else None

    @property
    def preset_mode(self):
        """Return current preset mode."""
        mode = self._operation_mode
        if mode == MODE_AUTO_BYPASS:
            return PRESET_BYPASS
        if mode == MODE_AWAY:
            return PRESET_AWAY
        return PRESET_NONE

    @property
    def hvac_action(self):
        """Return current HVAC action."""
        if self._operation_mode == MODE_OFF:
            return HVACAction.OFF
        if self._heat_level == 0:
            return HVACAction.IDLE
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
            await self._client.async_set_setpoint_mode(
                self.unique_id, MODE_MANUAL
            )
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
                await self._client.async_set_setpoint_mode(
                    self.unique_id, MODE_AUTO_BYPASS
                )
        elif preset_mode == PRESET_NONE:
            await self.async_set_hvac_mode(self.hvac_mode)
        else:
            _LOGGER.error("Unable to set preset mode: %s.", preset_mode)
            return
        await self.coordinator.async_request_refresh()
