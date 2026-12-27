# Home Assistant Neviweb Custom Component

Home Assistant custom integration for [Neviweb](https://neviweb.com/) by Sinopé Technologies (and compatible Ouellet devices), configured through the Home Assistant UI via `config_flow`.

## Supported Devices & Platforms

Devices are discovered automatically across all locations on your Neviweb account.

| Platform | Device types / SKUs | Notes |
| --- | --- | --- |
| **climate** | Types `10`, `20`, `21` (TH1120RF, TH1121RF, TH1300RF, TH1400RF, TH1400WF, TH1500RF, Ouellet OTH2750-GT / OTH3600-GA-GT) | Supports `off`, `auto`, `heat` modes and `none`, `away`, `temporary` presets |
| **light** | Types `102` (SW2500RF), `112` (DM2500RF) | On/off and dimmer brightness control |
| **switch** | Type `120` (load controllers), outlets `SP2600ZB`, `SP2610ZB`, Calypso `RM3500ZB` | Load controller and outlet/switch control |
| **valve** | `VA4200WZ`, `VA4201WZ`, `VA4200ZB` | Water valve position control |
| **select** | `RM3200RF`, `RM3250RF` | Operation mode (`auto` / `manual`) |
| **sensor** | Type `120` (load controllers) | Instantaneous power (`W`) and today's energy (`kWh`) |

Gateways (`GT125`, `GT130`) are registered in the Home Assistant device registry so child devices link via `via_device_id`.

## Installation

### HACS
Add this repository in HACS as a custom integration, install **Sinope Neviweb**, and restart Home Assistant.

### Manual
Copy `custom_components/neviweb` into your Home Assistant `config/custom_components/` directory and restart Home Assistant:

```text
config/
  custom_components/
    neviweb/
      __init__.py
      api.py
      climate.py
      config_flow.py
      const.py
      coordinator.py
      entity.py
      light.py
      manifest.json
      select.py
      sensor.py
      services.yaml
      strings.json
      switch.py
      valve.py
      translations/
```

## Configuration

YAML configuration is no longer supported. Set up the integration from **Settings → Devices & services → Add integration → neviweb (by sinopé)**.

| Field | Required | Default | Description |
| --- | --- | --- | --- |
| **Email** | Yes | — | Your Neviweb account email |
| **Password** | Yes | — | Your Neviweb password |
| **Scan interval (seconds)** | No | `540` | Polling interval (`60`–`600`). Sinopé recommends at least `300s`; keep `<= 600s` to avoid session expiration. |

### Updating options or credentials
- **Configure button:** Adjust `scan_interval` (reloads the integration automatically when saved).
- **`⋮` → Reconfigure:** Update your Neviweb credentials without deleting the integration.
- **Reauthentication:** If Neviweb rejects your credentials (e.g., after a password change), Home Assistant will prompt you to reauthenticate in the UI.
- **Session recovery:** Expired sessions (`USRSESSEXP`) automatically re-authenticate once and retry the request.

## Services

| Service | Fields | Values |
| --- | --- | --- |
| `neviweb.set_light_operation_mode` | `entity_id`, `operation_mode` | `auto`, `manual` |
| `neviweb.set_light_occupancy_mode` | `entity_id`, `occupancy_mode` | `home`, `away` |
| `neviweb.set_switch_operation_mode` | `entity_id`, `operation_mode` | `auto`, `manual` |
| `neviweb.set_switch_occupancy_mode` | `entity_id`, `occupancy_mode` | `home`, `away` |

## Entity Naming

This integration uses `has_entity_name = True`:
- Primary entities inherit the Neviweb device name directly.
- Secondary entities (`Operation mode`, `Current power`, `Today energy`) use localized translation keys.
- Existing entities already in the Home Assistant entity registry keep their previous `entity_id`.

## Troubleshooting

Enable debug logging in `configuration.yaml`:

```yaml
logger:
  default: warning
  logs:
    custom_components.neviweb: debug
```
