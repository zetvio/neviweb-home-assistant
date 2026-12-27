"""Sensors for Neviweb load controllers."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower

from .const import LOAD_CONTROLLER_TYPE
from .entity import NeviwebEntity


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up load-controller sensors."""
    data = config_entry.runtime_data
    entities = []
    for device in data.devices:
        if device.type != LOAD_CONTROLLER_TYPE:
            continue
        coordinator = data.coordinators[device.id]
        entities.extend(
            (
                NeviwebLoadControllerPowerSensor(
                    data.neviweb_client, device, coordinator
                ),
                NeviwebLoadControllerEnergySensor(
                    data.neviweb_client, device, coordinator
                ),
            )
        )
    async_add_entities(entities)


class NeviwebLoadControllerSensor(NeviwebEntity, SensorEntity):
    """Base class for load-controller sensors."""


class NeviwebLoadControllerPowerSensor(NeviwebLoadControllerSensor):
    """Instantaneous power sensor."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, client, device, coordinator):
        super().__init__(client, device, coordinator)
        self._attr_unique_id = f"{device.id}_current_power_w"
        self._attr_name = f"{device.formatted_name} current power"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("current_power_w")


class NeviwebLoadControllerEnergySensor(NeviwebLoadControllerSensor):
    """Today's energy sensor."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, client, device, coordinator):
        super().__init__(client, device, coordinator)
        self._attr_unique_id = f"{device.id}_today_energy_kwh"
        self._attr_name = f"{device.formatted_name} today energy"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("today_energy_kwh")
