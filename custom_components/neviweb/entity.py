"""Shared base entity for Neviweb platforms."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NeviwebClient, NeviwebDeviceInfo
from .const import DOMAIN
from .coordinator import NeviwebCoordinator


class NeviwebEntity(CoordinatorEntity):
    """Base entity shared by all Neviweb platforms."""

    _attr_has_entity_name = True

    def __init__(
        self,
        client: NeviwebClient | None,
        device: NeviwebDeviceInfo,
        coordinator: NeviwebCoordinator,
    ) -> None:
        """Initialize the base Neviweb entity."""
        super().__init__(coordinator)
        self._client = client
        self._device = device
        self._attr_unique_id = device.id
        self._attr_name = None

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry information."""
        device_info: DeviceInfo = {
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
