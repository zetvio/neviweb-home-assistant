import logging
import asyncio
import time
from datetime import timedelta
from aiohttp import ClientTimeout
from tenacity import (
    retry,
    wait_random_exponential,
    retry_if_exception_type,
    stop_after_attempt,
)

from homeassistant.const import (
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.exceptions import ConfigEntryNotReady
from .const import (
    DOMAIN,
    ATTR_ONOFF,
    ATTR_INTENSITY,
    ATTR_POWER_MODE,
    ATTR_MOTOR_TARGET_POSITION,
    ATTR_OCCUPANCY_MODE,
    ATTR_SETPOINT_MODE,
    ATTR_ROOM_SETPOINT,
    ATTR_SIGNATURE,
    NEVIWEB_URL,
    NEVIWEB_PLATFORMS,
    DEFAULT_SCAN_INTERVAL,
    NEVIWEB_GATEWAY_SKU,
)
from .coordinator import NeviwebCoordinator


_LOGGER = logging.getLogger(__name__)

API_URL = "https://neviweb.com/api"
HTTP_GET = "GET"
HTTP_POST = "POST"
HTTP_PUT = "PUT"
RATELIMIT_PER_SECOND = 10
REQUEST_TIMEOUT = 30
INITIAL_REFRESH_TIMEOUT = 30

async def async_setup(hass, hass_config):
    """Set up neviweb."""
    _LOGGER.debug("async_setup init.py")
    config = hass_config.get(DOMAIN, {})
    if config:
        _LOGGER.error("Neviweb must now be setup via Configuration / \
        Integrations menu. Please remove your existing yaml config and \
        restart Home Assistant.")
        return False
    return True

def _neviweb_retry_wait(retry_state):
    """Wait for the rate-limit window or back off API communication retries."""
    return wait_random_exponential(multiplier=1, max=15)(retry_state)

async def async_setup_entry(hass, entry):
    """Set up neviweb via a config entry."""
    _LOGGER.debug("async_setup_entry init.py")
    email = entry.data[CONF_EMAIL]
    password = entry.data[CONF_PASSWORD]

    session = async_get_clientsession(hass)
    client = NeviwebClient(session, email, password)
    await client.async_login()

    try:
        locations = await client.async_get_locations()
        devices = []
        for location in locations:
            raw_devices = await client.async_get_location_devices(location.id)
            groups = await client.async_get_location_groups(location.id)
            for device_data in raw_devices:
                group_id = device_data.get("group$id")
                group = groups.get(group_id) if group_id is not None else None
                devices.append(
                    NeviwebDeviceInfo(
                        device_data,
                        location,
                        group if group is not None else NeviwebGroup(None),
                    )
                )
    except Exception:
        await client.async_logout()
        raise

    if len(devices) == 0:
        _LOGGER.error("No neviweb devices found.")
        await client.async_logout()
        return False

    scan_interval = timedelta(
        seconds=entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    )
    data = NeviwebData(hass, client, devices, scan_interval)
    hass.data[DOMAIN] = data

    for coordinator in data.coordinators.values():
        try:
            await asyncio.wait_for(
                coordinator.async_config_entry_first_refresh(),
                timeout=INITIAL_REFRESH_TIMEOUT,
            )
        except UpdateFailed as err:
            _LOGGER.warning(
                "Unable to refresh Neviweb device %s during setup: %s",
                coordinator.device_id,
                err,
            )
        except ConfigEntryNotReady as err:
            _LOGGER.warning(
                "Unable to refresh Neviweb device %s during setup; "
                "it will be retried during normal polling: %s",
                coordinator.device_id,
                err,
            )
        except asyncio.TimeoutError:
            _LOGGER.warning(
                "Timed out refreshing Neviweb device %s during setup; "
                "it will be retried during normal polling",
                coordinator.device_id,
            )

    _LOGGER.debug("Setting scan interval to: %s", scan_interval)

    device_registry = dr.async_get(hass)
    gateway_registry_ids = {}
    for device in devices:
        if device.sku in NEVIWEB_GATEWAY_SKU:
            registry_device = device_registry.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={
                    (DOMAIN, device.id),
                    (DOMAIN, device.identifier)
                },
                manufacturer=device.vendor,
                name=device.name,
                model=device.sku,
                sw_version=device.software_version,
                suggested_area=device.group.name
            )
            gateway_registry_ids[device.id] = registry_device.id

    for device in devices:
        if device.parent_id is not None:
            device.via_device_id = gateway_registry_ids.get(str(device.parent_id))
    
    try:
        await hass.config_entries.async_forward_entry_setups(
            entry, NEVIWEB_PLATFORMS)
    except Exception:
        await client.async_logout()
        raise

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    return True


async def async_reload_entry(hass, entry):
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, NEVIWEB_PLATFORMS
    )
    if unload_ok:
        for coordinator in hass.data[DOMAIN].coordinators.values():
            await coordinator.async_shutdown()
        await hass.data[DOMAIN].neviweb_client.async_logout()
        hass.data.pop(DOMAIN)
    return unload_ok


class NeviwebData:

    def __init__(self, hass, client, devices, scan_interval):
        """Init the neviweb data object."""
        # from pyneviweb import NeviwebClient
        self.neviweb_client = client
        self.devices = devices
        self.coordinators = {
            device.id: NeviwebCoordinator(
                hass, client, device, scan_interval)
            for device in devices
            if device.sku not in NEVIWEB_GATEWAY_SKU
            and NeviwebCoordinator._get_attributes(device)
        }


# According to HA:
# https://developers.home-assistant.io/docs/en/creating_component_code_review.html
# "All API specific code has to be part of a third party library hosted on PyPi. 
# Home Assistant should only interact with objects and not make direct calls to the API."
# So all code below this line should eventually be integrated in a PyPi project.

#from PY_Sinope import pyneviweb

class PyNeviwebError(Exception):
    pass


class NeviwebAuthError(PyNeviwebError):
    """An authentication failure against the Neviweb API."""


class NeviwebCommunicationError(PyNeviwebError):
    """A temporary Neviweb device communication failure."""

class NeviwebAccount(object):
    def __init__(self, account_data):
        self.id = account_data.get("id")

class NeviwebLocation(object):
    def __init__(self, location_data):
        self.id = location_data.get("id")
        self.name = location_data.get("name")
        self.mode = location_data.get("mode")

class NeviwebGroup(object):
    def __init__(self, group_data):
        self.id = ""
        self.name = ""
        if group_data is not None:
            self.id = group_data.get("id")
            self.name = group_data.get("name")

class NeviwebDeviceInfo(object):
    def __init__(self,
        device_info: dict,
        location: NeviwebLocation,
        group: NeviwebGroup):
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
        self.formatted_name = '{} {} {}'.format(DOMAIN, self.location.name,
                self.name)
        self.configuration_url = f"{NEVIWEB_URL}/locations/{self.location.id}/devices/{self.id}/settings"

class NeviwebClient(object):

    def __init__(self, session, email, password):
        """Initialize the client object."""
        self._session = session
        self._email = email
        self._password = password
        self._headers = {}
        self._account = None
        self._request_lock = asyncio.Lock()
        self._last_request = 0.0

    async def async_login(self):
        url = API_URL + "/login"
        json = {
            "username": self._email,
            "password": self._password,
            "interface": "neviweb",
            "stayConnected": 1
        }
        response = await self._async_http_request(HTTP_POST, url, json=json)
        self._headers["Session-Id"] = response["session"]
        self._account = NeviwebAccount(response["account"])

    async def async_logout(self):
        """Close the active Neviweb session."""
        if "Session-Id" not in self._headers:
            return
        try:
            await self._async_http_request(HTTP_GET, API_URL + "/logout")
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Unable to close Neviweb session: %s", err)
        finally:
            self._headers.pop("Session-Id", None)
            self._account = None

    async def async_get_locations(self):
        url = API_URL + "/locations"
        params = {
            "account$id": self._account.id
        }
        response = await self._async_http_request(HTTP_GET, url, params=params)
        _LOGGER.debug("Found %s location(s): %s", len(response), response)
        
        locations = []
        for location_data in response:
            locations.append(NeviwebLocation(location_data))

        return locations

    async def async_get_location_devices(self, location_id):
        url = API_URL + "/devices" #TODO: use /devices?account$id=9999 to get all devices no matter the location
        params = {
            "location$id": location_id
        }
        devices = await self._async_http_request(HTTP_GET, url, params=params)

        available_devices = []
        for device in devices:
            try:
                attributes = await self.async_get_device_attributes(
                    device["id"], [ATTR_SIGNATURE])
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
        devices = available_devices
        _LOGGER.debug("Found %s device(s) in location %s: %s", len(devices),
            location_id, devices)

        return devices

    async def async_get_location_groups(self, location_id):
        url = API_URL + "/groups"
        params = {
            "location$id": location_id
        }
        response = await self._async_http_request(HTTP_GET, url, params=params)
        _LOGGER.debug("Found %s group(s) in location %s: %s", len(response),
            location_id, response)

        groups = {}
        for group_data in response:
            groups[group_data["id"]] = NeviwebGroup(group_data)
        
        return groups

    async def async_get_device_attributes(self, device_id, attributes):
        url = API_URL + f"/device/{device_id}/attribute"
        params = {
            "attributes": ",".join(attributes)
        }
        request = self._async_http_request.retry_with(
            stop=stop_after_attempt(1))
        return await request(
            self,
            HTTP_GET,
            url,
            params=params,
            device_id=device_id,
            retry_communication=False,
        )

    async def async_get_device_daily_stats(self, device_id):
        url = API_URL + f"/device/{device_id}/statistics/30days"
        response = await self._async_http_request(HTTP_GET, url)
        _LOGGER.debug("Daily stats for %s: %s", device_id, response)
        if "values" in response:
            return response["values"]
        return []

    async def async_get_device_hourly_stats(self, device_id):
        url = API_URL + f"/device/{device_id}/statistics/24hours"
        response = await self._async_http_request(HTTP_GET, url)
        _LOGGER.debug("Hourly stats for %s: %s", device_id, response)
        if "values" in response:
            return response["values"]
        return []

    async def async_set_brightness(self, device_id, brightness):
        """Set device brightness."""
        data = {ATTR_INTENSITY: brightness}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_operation_mode(self, device_id, mode):
        """Set device operation mode."""
        data = {ATTR_POWER_MODE: mode}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_occupancy_mode(self, device_id, mode):
        """Set device occupancy mode."""
        data = {ATTR_OCCUPANCY_MODE: mode}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_setpoint_mode(self, device_id, mode):
        """Set thermostat operation mode."""
        data = {ATTR_SETPOINT_MODE: mode}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_temperature(self, device_id, temperature):
        """Set device temperature."""
        data = {ATTR_ROOM_SETPOINT: temperature}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_motor_position(self, device_id, position):
        """Set device motor position."""
        data = {ATTR_MOTOR_TARGET_POSITION: position}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_on_off(self, device_id, state):
        """Set device on/off state."""
        data = {ATTR_ONOFF: state}
        await self.async_set_device_attributes(device_id, data)

    async def async_set_device_attributes(self, device_id, data):
        url = API_URL + f"/device/{device_id}/attribute"
        _LOGGER.debug("Setting device %s attributes: %s", device_id, data)
        return await self._async_http_request(HTTP_PUT, url, data=data)

    @retry(wait=_neviweb_retry_wait,
           retry=retry_if_exception_type(NeviwebCommunicationError),
           stop=stop_after_attempt(10),
           reraise=True,
           sleep=asyncio.sleep)
    async def _async_http_request(self, method, url, params=None, json=None,
        data=None, device_id=None, retry_communication=True):
        # _LOGGER.debug("%s %s params=%s, json=%s, data=%s", method, url, 
        #     params, json, data)
        async with self._request_lock:
            elapsed = time.monotonic() - self._last_request
            wait_time = (1 / RATELIMIT_PER_SECOND) - elapsed
            if wait_time > 0:
                await asyncio.sleep(wait_time)
            self._last_request = time.monotonic()
        async with self._session.request(
            method, url, headers=self._headers, params=params, json=json,
            data=data, timeout=ClientTimeout(total=REQUEST_TIMEOUT)) as resp:
            if resp.status != 200:
                _LOGGER.error("Bad response status %s", resp)
                raise PyNeviwebError("Bad response status")
            ret = await resp.json()
            # _LOGGER.debug("response json: %s", ret)
            self._handle_errors(ret, device_id, retry_communication)
            return ret

    def _handle_errors(
        self, response, device_id=None, retry_communication=True):
        if "error" in response:
            error_code = response["error"]["code"]
            if error_code == "USRSESSEXP":
                _LOGGER.error("Session expired. Set a scan_interval less" +
                "than 10 minutes, otherwise the session will end. %s",
                response)
                raise PyNeviwebError("Session expired")
            if error_code == "ACCSESSEXC":
                _LOGGER.error("Too many active sessions. Close all Neviweb " +
                "sessions you have opened on other platform (mobile, browser" +
                ", ...), wait a few minutes, then reboot Home Assistant. %s",
                response)
                raise PyNeviwebError("Too many sessions")
            if error_code == "USRINVUP":
                # This error is expected during login with bad credentials
                raise NeviwebAuthError("Invalid credentials")
            if error_code == "DVCCOMMTO":
                _LOGGER.warning(
                    "Neviweb device %s communication timeout%s: %s",
                    device_id or "unknown",
                    "; retrying" if retry_communication else "",
                    response,
                )
                raise NeviwebCommunicationError(
                    f"Device communication timeout: {response}")
            _LOGGER.error(
                "Neviweb device %s returned error %s. Full response: %s",
                device_id or "unknown",
                error_code,
                response,
            )
            raise PyNeviwebError(f"Neviweb error for device {device_id}: "
                                 f"{error_code}")
            