"""Neviweb cloud API client and data models."""

import asyncio
import logging
import time

from aiohttp import ClientTimeout
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from .const import (
    ATTR_INTENSITY,
    ATTR_MOTOR_TARGET_POSITION,
    ATTR_OCCUPANCY_MODE,
    ATTR_ONOFF,
    ATTR_POWER_MODE,
    ATTR_ROOM_SETPOINT,
    ATTR_SETPOINT_MODE,
    ATTR_SIGNATURE,
    DOMAIN,
    NEVIWEB_URL,
)

_LOGGER = logging.getLogger(__name__)

API_URL = "https://neviweb.com/api"
HTTP_GET = "GET"
HTTP_POST = "POST"
HTTP_PUT = "PUT"
RATELIMIT_PER_SECOND = 10
REQUEST_TIMEOUT = 30
MAX_RETRY_ATTEMPTS = 5


def _neviweb_retry_wait(retry_state):
    """Back off API communication retries."""
    return wait_random_exponential(multiplier=1, max=15)(retry_state)


class PyNeviwebError(Exception):
    """Base exception for Neviweb API errors."""


class NeviwebAuthError(PyNeviwebError):
    """An authentication failure against the Neviweb API."""


class NeviwebSessionExpiredError(PyNeviwebError):
    """The active Neviweb session has expired."""


class NeviwebCommunicationError(PyNeviwebError):
    """A temporary Neviweb device communication failure."""


class NeviwebAccount:
    """Represents a Neviweb user account."""

    def __init__(self, account_data: dict) -> None:
        self.id = account_data.get("id")


class NeviwebLocation:
    """Represents a Neviweb location."""

    def __init__(self, location_data: dict) -> None:
        self.id = location_data.get("id")
        self.name = location_data.get("name")
        self.mode = location_data.get("mode")


class NeviwebGroup:
    """Represents a Neviweb device group/room."""

    def __init__(self, group_data: dict | None) -> None:
        self.id = ""
        self.name = ""
        if group_data is not None:
            self.id = group_data.get("id")
            self.name = group_data.get("name")


class NeviwebDeviceInfo:
    """Metadata for a discovered Neviweb device."""

    def __init__(
        self,
        device_info: dict,
        location: NeviwebLocation,
        group: NeviwebGroup,
    ) -> None:
        self.id = str(device_info.get("id"))
        self.identifier = device_info.get("identifier")
        self.parent_id = device_info.get("parentDevice$id")
        self.name = device_info.get("name")
        self.vendor = device_info.get("vendor")
        self.sku = device_info.get("sku")
        signature = device_info.get("signature") or {}
        soft_version = signature.get("softVersion") or {}
        if soft_version:
            self.software_version = "{}.{}.{}".format(
                soft_version.get("major", 0),
                soft_version.get("middle", 0),
                soft_version.get("minor", 0),
            )
        else:
            self.software_version = None
        self.type = signature.get("type", "")
        self.location = location
        self.group = group
        self.via_device_id = None
        self.formatted_name = f"{DOMAIN} {self.location.name} {self.name}"
        self.configuration_url = (
            f"{NEVIWEB_URL}/locations/{self.location.id}/devices/{self.id}/settings"
        )


class NeviwebClient:
    """Async HTTP client for the Neviweb cloud API."""

    def __init__(self, session, email: str, password: str) -> None:
        """Initialize the client object."""
        self._session = session
        self._email = email
        self._password = password
        self._headers: dict[str, str] = {}
        self._account: NeviwebAccount | None = None
        self._request_lock = asyncio.Lock()
        self._last_request = 0.0

    async def async_login(self) -> None:
        """Authenticate and open a Neviweb session."""
        url = API_URL + "/login"
        payload = {
            "username": self._email,
            "password": self._password,
            "interface": "neviweb",
            "stayConnected": 1,
        }
        response = await self._async_http_request(HTTP_POST, url, json=payload)
        self._headers["Session-Id"] = response["session"]
        self._account = NeviwebAccount(response["account"])

    async def async_logout(self) -> None:
        """Close the active Neviweb session."""
        if "Session-Id" not in self._headers:
            return
        try:
            await self._async_request_once(HTTP_GET, API_URL + "/logout")
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Unable to close Neviweb session: %s", err)
        finally:
            self._headers.pop("Session-Id", None)
            self._account = None

    async def async_get_locations(self) -> list[NeviwebLocation]:
        """Return locations associated with the logged-in account."""
        url = API_URL + "/locations"
        params = {"account$id": self._account.id}
        response = await self._async_http_request(HTTP_GET, url, params=params)
        _LOGGER.debug("Found %s location(s): %s", len(response), response)
        return [NeviwebLocation(location_data) for location_data in response]

    async def async_get_location_devices(self, location_id) -> list[dict]:
        """Return available devices with signatures for a location."""
        url = API_URL + "/devices"
        params = {"location$id": location_id}
        devices = await self._async_http_request(HTTP_GET, url, params=params)

        available_devices = []
        for device in devices:
            try:
                attributes = await self.async_get_device_attributes(
                    device["id"], [ATTR_SIGNATURE]
                )
            except NeviwebCommunicationError as err:
                _LOGGER.warning(
                    "Skipping unavailable Neviweb device %s: %s",
                    device["id"],
                    err,
                )
                continue
            if ATTR_SIGNATURE in attributes:
                device[ATTR_SIGNATURE] = attributes[ATTR_SIGNATURE]
            available_devices.append(device)
        _LOGGER.debug(
            "Found %s device(s) in location %s: %s",
            len(available_devices),
            location_id,
            available_devices,
        )
        return available_devices

    async def async_get_location_groups(self, location_id) -> dict:
        """Return groups keyed by group ID for a location."""
        url = API_URL + "/groups"
        params = {"location$id": location_id}
        response = await self._async_http_request(HTTP_GET, url, params=params)
        _LOGGER.debug(
            "Found %s group(s) in location %s: %s",
            len(response),
            location_id,
            response,
        )
        return {
            group_data["id"]: NeviwebGroup(group_data) for group_data in response
        }

    async def async_get_device_attributes(self, device_id, attributes):
        """Fetch device attributes once without retrying communication timeouts."""
        url = API_URL + f"/device/{device_id}/attribute"
        params = {"attributes": ",".join(attributes)}
        return await self._async_request_once(
            HTTP_GET,
            url,
            params=params,
            device_id=device_id,
            retry_communication=False,
        )

    async def async_get_device_daily_stats(self, device_id) -> list:
        """Return 30-day daily energy statistics for a device."""
        url = API_URL + f"/device/{device_id}/statistics/30days"
        response = await self._async_http_request(
            HTTP_GET, url, device_id=device_id
        )
        _LOGGER.debug("Daily stats for %s: %s", device_id, response)
        if "values" in response:
            return response["values"]
        return []

    async def async_set_brightness(self, device_id, brightness) -> None:
        """Set device brightness."""
        await self.async_set_device_attributes(
            device_id, {ATTR_INTENSITY: brightness}
        )

    async def async_set_operation_mode(self, device_id, mode) -> None:
        """Set device operation mode."""
        await self.async_set_device_attributes(device_id, {ATTR_POWER_MODE: mode})

    async def async_set_occupancy_mode(self, device_id, mode) -> None:
        """Set device occupancy mode."""
        await self.async_set_device_attributes(
            device_id, {ATTR_OCCUPANCY_MODE: mode}
        )

    async def async_set_setpoint_mode(self, device_id, mode) -> None:
        """Set thermostat operation mode."""
        await self.async_set_device_attributes(
            device_id, {ATTR_SETPOINT_MODE: mode}
        )

    async def async_set_temperature(self, device_id, temperature) -> None:
        """Set device temperature."""
        await self.async_set_device_attributes(
            device_id, {ATTR_ROOM_SETPOINT: temperature}
        )

    async def async_set_motor_position(self, device_id, position) -> None:
        """Set device motor position."""
        await self.async_set_device_attributes(
            device_id, {ATTR_MOTOR_TARGET_POSITION: position}
        )

    async def async_set_on_off(self, device_id, state) -> None:
        """Set device on/off state."""
        await self.async_set_device_attributes(device_id, {ATTR_ONOFF: state})

    async def async_set_device_attributes(self, device_id, data):
        """Update one or more attributes on a device."""
        url = API_URL + f"/device/{device_id}/attribute"
        _LOGGER.debug("Setting device %s attributes: %s", device_id, data)
        return await self._async_http_request(
            HTTP_PUT, url, data=data, device_id=device_id
        )

    @retry(
        wait=_neviweb_retry_wait,
        retry=retry_if_exception_type(NeviwebCommunicationError),
        stop=stop_after_attempt(MAX_RETRY_ATTEMPTS),
        reraise=True,
        sleep=asyncio.sleep,
    )
    async def _async_http_request(
        self,
        method: str,
        url: str,
        params=None,
        json=None,
        data=None,
        device_id=None,
        retry_communication: bool = True,
    ):
        """Execute a rate-limited HTTP request with retry on DVCCOMMTO."""
        return await self._async_request_once(
            method,
            url,
            params=params,
            json=json,
            data=data,
            device_id=device_id,
            retry_communication=retry_communication,
        )

    async def _async_request_once(
        self,
        method: str,
        url: str,
        params=None,
        json=None,
        data=None,
        device_id=None,
        retry_communication: bool = True,
    ):
        """Execute a single rate-limited HTTP request."""
        async with self._request_lock:
            elapsed = time.monotonic() - self._last_request
            wait_time = (1 / RATELIMIT_PER_SECOND) - elapsed
            if wait_time > 0:
                await asyncio.sleep(wait_time)
            self._last_request = time.monotonic()
        async with self._session.request(
            method,
            url,
            headers=self._headers,
            params=params,
            json=json,
            data=data,
            timeout=ClientTimeout(total=REQUEST_TIMEOUT),
        ) as resp:
            if resp.status != 200:
                _LOGGER.error("Bad response status %s", resp)
                raise PyNeviwebError("Bad response status")
            ret = await resp.json()
            self._handle_errors(ret, device_id, retry_communication)
            return ret

    def _handle_errors(
        self,
        response: dict,
        device_id=None,
        retry_communication: bool = True,
    ) -> None:
        """Raise typed exceptions for Neviweb API error payloads."""
        if "error" not in response:
            return
        error_code = response["error"]["code"]
        if error_code == "USRSESSEXP":
            _LOGGER.error(
                "Session expired. Set a scan_interval less than 10 minutes, "
                "otherwise the session will end. %s",
                response,
            )
            raise NeviwebSessionExpiredError("Session expired")
        if error_code == "ACCSESSEXC":
            _LOGGER.error(
                "Too many active sessions. Close all Neviweb sessions you "
                "have opened on other platforms (mobile, browser, ...), wait "
                "a few minutes, then reboot Home Assistant. %s",
                response,
            )
            raise PyNeviwebError("Too many sessions")
        if error_code == "USRINVUP":
            raise NeviwebAuthError("Invalid credentials")
        if error_code == "DVCCOMMTO":
            _LOGGER.warning(
                "Neviweb device %s communication timeout%s: %s",
                device_id or "unknown",
                "; retrying" if retry_communication else "",
                response,
            )
            raise NeviwebCommunicationError(
                f"Device communication timeout: {response}"
            )
        _LOGGER.error(
            "Neviweb device %s returned error %s. Full response: %s",
            device_id or "unknown",
            error_code,
            response,
        )
        raise PyNeviwebError(
            f"Neviweb error for device {device_id}: {error_code}"
        )
