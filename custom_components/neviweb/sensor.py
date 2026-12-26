"""Sensors for Neviweb load controllers."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import LOAD_CONTROLLER_TYPE
from .const import DOMAIN


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up load-controller sensors."""
    data = hass.data[DOMAIN]
    entities = []
    for device in data.devices:
        if device.type != LOAD_CONTROLLER_TYPE:
            continue
        coordinator = data.coordinators[device.id]
        entities.extend((
            NeviwebLoadControllerPowerSensor(device, coordinator),
            NeviwebLoadControllerEnergySensor(device, coordinator),
        ))
    async_add_entities(entities, True)


class NeviwebLoadControllerSensor(CoordinatorEntity, SensorEntity):
    """Base class for load-controller sensors."""

    def __init__(self, device, coordinator):
        super().__init__(coordinator)
        self._device = device
        self._coordinator = coordinator

    @property
    def device_info(self):
        device_info = {
            "identifiers": {
                (DOMAIN, self._device.id),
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

    async def async_update(self):
        return


class NeviwebLoadControllerPowerSensor(NeviwebLoadControllerSensor):
    """Instantaneous power sensor."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, device, coordinator):
        super().__init__(device, coordinator)
        self._attr_unique_id = f"{device.id}_current_power_w"
        self._attr_name = f"{device.formatted_name} current power"

    @property
    def native_value(self):
        return (self._coordinator.data or {}).get("current_power_w")


class NeviwebLoadControllerEnergySensor(NeviwebLoadControllerSensor):
    """Today's energy sensor."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, device, coordinator):
        super().__init__(device, coordinator)
        self._attr_unique_id = f"{device.id}_today_energy_kwh"
        self._attr_name = f"{device.formatted_name} today energy"

    @property
    def native_value(self):
        return (self._coordinator.data or {}).get("today_energy_kwh")
