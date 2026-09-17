"""Shared per-device data polling for Neviweb entities."""

from datetime import timedelta
import logging

from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import (
    ATTR_INTENSITY,
    ATTR_MOTOR_POSITION,
    ATTR_MOTOR_TARGET_POSITION,
    ATTR_OCCUPANCY_MODE,
    ATTR_ONOFF,
    ATTR_OUTPUT_PERCENT_DISPLAY,
    ATTR_POWER_MODE,
    ATTR_RSSI,
    ATTR_ROOM_SETPOINT,
    ATTR_ROOM_SETPOINT_MAX,
    ATTR_ROOM_SETPOINT_MIN,
    ATTR_ROOM_TEMPERATURE,
    ATTR_SETPOINT_MODE,
    ATTR_WATTAGE,
    ATTR_WATTAGE_INSTANT,
    ATTR_WATTAGE_OVERRIDE,
    MODE_MANUAL,
)

_LOGGER = logging.getLogger(__name__)

LOAD_CONTROLLER_TYPE = 120
THERMOSTAT_TYPES = {10, 20, 21}
LIGHT_TYPES = {102, 112}
VALVE_SKUS = {"VA4200WZ", "VA4201WZ", "VA4200ZB"}
OUTLET_SKUS = {"SP2600ZB", "SP2610ZB", "RM3500ZB"}
SELECT_SKUS = {"RM3200RF", "RM3250RF"}

THERMOSTAT_ATTRIBUTES = {
    ATTR_SETPOINT_MODE,
    ATTR_RSSI,
    ATTR_ROOM_SETPOINT,
    ATTR_ROOM_TEMPERATURE,
    ATTR_ROOM_SETPOINT_MIN,
    ATTR_ROOM_SETPOINT_MAX,
    ATTR_OUTPUT_PERCENT_DISPLAY,
    ATTR_WATTAGE,
}
LIGHT_ATTRIBUTES = {
    ATTR_POWER_MODE,
    ATTR_INTENSITY,
    ATTR_RSSI,
    ATTR_WATTAGE_OVERRIDE,
    ATTR_OCCUPANCY_MODE,
}
LOAD_CONTROLLER_ATTRIBUTES = {
    ATTR_POWER_MODE,
    ATTR_INTENSITY,
    ATTR_RSSI,
    ATTR_WATTAGE,
    ATTR_WATTAGE_INSTANT,
    ATTR_OCCUPANCY_MODE,
}
VALVE_ATTRIBUTES = {ATTR_MOTOR_POSITION, ATTR_MOTOR_TARGET_POSITION}
OUTLET_ATTRIBUTES = {ATTR_ONOFF, ATTR_WATTAGE_INSTANT}


def _value(value, default=None):
    """Return scalar API values, including values wrapped in a dictionary."""
    if isinstance(value, dict):
        return value.get("value", default)
    return value if value is not None else default


class NeviwebCoordinator(DataUpdateCoordinator):
    """Poll and cache all API data needed by one Neviweb device."""

    def __init__(self, hass, client, device, update_interval: timedelta):
        self.client = client
        self.device = device
        self.device_id = device.id
        self.attributes = self._get_attributes(device)
        super().__init__(
            hass,
            logger=_LOGGER,
            name=f"neviweb_{device.id}",
            update_interval=update_interval,
        )
    @staticmethod
    def _get_attributes(device):
        attributes = set()
        if device.type in THERMOSTAT_TYPES:
            attributes.update(THERMOSTAT_ATTRIBUTES)
        if device.type in LIGHT_TYPES:
            attributes.update(LIGHT_ATTRIBUTES)
        if device.type == LOAD_CONTROLLER_TYPE:
            attributes.update(LOAD_CONTROLLER_ATTRIBUTES)
        if device.sku in SELECT_SKUS:
            attributes.add(ATTR_POWER_MODE)
        if device.sku in VALVE_SKUS:
            attributes.update(VALVE_ATTRIBUTES)
        if device.sku in OUTLET_SKUS:
            attributes.update(OUTLET_ATTRIBUTES)
        return sorted(attributes)

    async def _async_update_data(self):
        """Fetch and normalize the state for this device."""
        try:
            raw_data = await self.client.async_get_device_attributes(
                self.device_id,
                self.attributes,
            )
            if "error" in raw_data or "errorCode" in raw_data:
                raise UpdateFailed(
                    f"Unable to update device {self.device_id}: {raw_data}")

            data = dict(raw_data)
            data.update({
                "brightness": _value(raw_data.get(ATTR_INTENSITY), 0.0),
                "operation_mode": raw_data.get(ATTR_POWER_MODE)
                    or MODE_MANUAL,
                "current_power_w": _value(
                    raw_data.get(ATTR_WATTAGE_INSTANT)),
                "wattage": _value(raw_data.get(ATTR_WATTAGE), 0),
                "wattage_override": _value(
                    raw_data.get(ATTR_WATTAGE_OVERRIDE), 0),
                "occupancy": raw_data.get(ATTR_OCCUPANCY_MODE),
                "motor_position": _value(
                    raw_data.get(ATTR_MOTOR_POSITION), 0.0),
                "motor_target_position": _value(
                    raw_data.get(ATTR_MOTOR_TARGET_POSITION), 0.0),
                "on_off": raw_data.get(ATTR_ONOFF),
            })

            if self.device.type == LOAD_CONTROLLER_TYPE:
                daily_stats = await self.client.async_get_device_daily_stats(
                    self.device_id)
                data["today_energy_kwh"] = (
                    daily_stats[0] / 1000
                    if daily_stats and daily_stats[0] is not None else None
                )
            return data
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(
                f"Error communicating with device {self.device_id}: {err}"
            ) from err
