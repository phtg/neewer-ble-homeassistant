# Neewer BLE Lights for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://www.hacs.xyz/)
[![HACS validation](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/hacs.yml/badge.svg)](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/hacs.yml)
[![Hassfest validation](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/hassfest.yml/badge.svg)](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/hassfest.yml)
[![Tests](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/tests.yml/badge.svg)](https://github.com/phtg/neewer-ble-homeassistant/actions/workflows/tests.yml)

A Home Assistant custom integration for controlling Neewer LED lights via Bluetooth Low Energy (BLE).

## Supported Devices

This integration supports Neewer lights that use Bluetooth for control, including:

### Tested

- **GL1 Pro** - Key Light
- **PL60C** - RGB Panel Light (`NW-20220016&*`)

### Should Work (Untested)

- MS60C - 65W RGB COB Light
- RGB660 / RGB660 PRO - Panel Lights
- RGB450 / RGB480 / RGB530 / RGB530 PRO - Panel Lights
- RGB176 - Panel Light
- RGB960 - Panel Light
- RGB512 / RGB800 - Panel Lights
- SL-80 - Bi-Color Panel
- SNL-1320 / SNL-660 / SNL-530 / SNL-480 - Bi-Color Panels
- GL1 - Key Light
- CB100C / CB300B - COB Lights
- TL60 RGB - Tube Light

### Beta - Community Testing Needed

- **MS150B** - `MS150B-*` Bluetooth name variant
- **AP150C** - RGB Panel Light (`NW-20240075&*`)
- **RGB168** - RGB Panel Light
- **MS150C** - RGB COB Light (`NW-20250031&*`), commands confirmed by an owner in [upstream #19](https://github.com/darinlarimore/neewer-ble-homeassistant/pull/19)
- **RGB1** - Light Wand (`NW-20200015&*`), commands confirmed by an owner in [upstream #11](https://github.com/darinlarimore/neewer-ble-homeassistant/pull/11)
- **SL90 Pro** - RGB Panel Light (`NW-20240073&*`)
- **TL120C** - RGB Tube Light (`NW-20240047&*`), packets confirmed by an owner in [NeewerLite #124](https://github.com/keefo/NeewerLite/issues/124)

Unless noted otherwise, the beta profiles are based on published protocol implementations and manufacturer specifications, but have not yet been confirmed with physical hardware in this integration.

## Supported models

Model capabilities from [`SUPPORTED_MODELS`](custom_components/neewer_ble/const.py). Alternate advertised names for the same model are listed once.

| Model | RGB | Colour temperature range | Protocol |
| --- | --- | --- | --- |
| MS150B | No | 2700–6500 K | Infinity |
| MS60C | Yes | 2700–6500 K | Infinity |
| MS150C | Yes | 2700–6500 K | Infinity |
| PL60C | Yes | 2500–10000 K | Infinity |
| AP150C | Yes | 2500–10000 K | Infinity |
| SL90 Pro | Yes | 2500–10000 K | Infinity |
| RGB450 | Yes | 3200–5600 K | Standard |
| RGB660 PRO | Yes | 3200–5600 K | Standard |
| RGB660 | Yes | 3200–5600 K | Standard |
| RGB480 | Yes | 3200–5600 K | Standard |
| RGB530 | Yes | 3200–5600 K | Standard |
| RGB530 PRO | Yes | 3200–5600 K | Standard |
| RGB176 | Yes | 3200–5600 K | Standard |
| RGB960 | Yes | 3200–5600 K | Standard |
| RGB168 | Yes | 2500–8500 K | Standard |
| SL-80 | No | 3200–8500 K | Standard |
| SNL-1320 | No | 3200–5600 K | Standard |
| SNL-660 | No | 3200–5600 K | Standard |
| SNL-530 | No | 3200–5600 K | Standard |
| SNL-480 | No | 3200–5600 K | Standard |
| GL1 Pro | No | 2900–7000 K | Standard |
| GL1 | No | 2900–7000 K | Infinity |
| CB100C | Yes | 2700–6500 K | Infinity |
| CB300B | No | 2700–6500 K | Infinity |
| RGB512 | Yes | 2500–10000 K | Standard |
| RGB800 | Yes | 2500–10000 K | Standard |
| RGB1 (`NW-20200015`) | Yes | 3200–5600 K | Infinity |
| RGB1 (other names) | Yes | 3200–5600 K | Standard |
| TL120C | Yes | 2500–10000 K | Standard |
| TL60 RGB | Yes | 2700–6500 K | Standard |

RGB168, RGB512, RGB800 and TL120C use the Infinity-hybrid profile: standard protocol commands with an extended CCT packet that includes green-magenta adjustment.

## Features

- **Brightness control** (0-100%)
- **Color temperature control** (varies by model, typically 2700K-6500K)
- **RGB color control** (for supported models)
- **Auto-discovery** via Home Assistant's Bluetooth integration
- **Manual device entry** for devices not auto-discovered
- **Fast follow-up commands**: the Bluetooth connection stays open for a while after each command
- **Availability**: a light that is unplugged or out of range shows as unavailable

## Requirements

- Home Assistant 2024.5.0 or newer for the v0.4 beta line
- Bluetooth adapter on your Home Assistant host
- OR an ESPHome Bluetooth Proxy

## Installation

### HACS (Recommended)

1. Open HACS in Home Assistant
2. Click the three dots in the top right corner
3. Select "Custom repositories"
4. Add this repository URL: `https://github.com/phtg/neewer-ble-homeassistant`
5. Select "Integration" as the category
6. Click "Add"
7. Search for "Neewer BLE" and install it
8. Restart Home Assistant

Beta releases are hidden by default. To help test a prerelease, open the Neewer BLE Lights repository in HACS, enable **Show beta versions**, choose the beta version, download it, and restart Home Assistant.

### Manual Installation

1. Download the `custom_components/neewer_ble` folder from this repository
2. Copy it to your Home Assistant `config/custom_components/` directory
3. Restart Home Assistant

## Configuration

### Automatic Discovery

If your Neewer light is powered on and in range, Home Assistant should automatically discover it. You'll see a notification to configure the new device.

### Manual Setup

1. Go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "Neewer BLE"
4. Select your light from the discovered devices, or enter the Bluetooth address manually

### Options

Open **Settings** → **Devices & Services** → **Neewer BLE Lights**, select **Configure**, and adjust:

- **Default brightness** used when turning on without an explicit brightness
- **Default color temperature** used when turning on without an explicit color temperature
- **Keep the Bluetooth connection open**: seconds the connection stays open after the last command (600 by default, 0 closes it after every command)

While the connection is open, commands arrive faster, but the Neewer app or another controller cannot connect. Each open connection also uses a connection slot on your Bluetooth adapter or ESPHome proxy. Choose a shorter time if you have many lights and few proxies.

It can take several minutes before an unplugged light shows as unavailable.

## Usage

Once configured, your Neewer light will appear as a light entity in Home Assistant. You can:

- Turn it on/off
- Adjust brightness
- Change color temperature (in Kelvin)
- Set RGB colors (if supported by your model)

### Example Automations

```yaml
# Turn on light when camera is active
automation:
  - alias: "Studio Light On When Recording"
    trigger:
      - platform: state
        entity_id: binary_sensor.camera_active
        to: "on"
    action:
      - service: light.turn_on
        target:
          entity_id: light.neewer_ms150b
        data:
          brightness_pct: 80
          color_temp_kelvin: 5600
```

```yaml
# Dim lights for video call
script:
  video_call_lighting:
    sequence:
      - service: light.turn_on
        target:
          entity_id: light.neewer_ms150b
        data:
          brightness_pct: 60
          color_temp_kelvin: 4500
```

## Troubleshooting

### Light Not Discovered

1. Make sure the light is powered on
2. Ensure Bluetooth is enabled on your Home Assistant host
3. Try moving the light closer to your Bluetooth adapter
4. Check that no other device (like the Neewer app) is connected to the light

### Connection Issues

Bluetooth connections can be finicky. Try:

- Restarting the light
- Restarting Home Assistant
- Using an ESPHome Bluetooth Proxy for better range/reliability

### Light Not Responding

Some Neewer lights use different BLE protocols. If your light isn't responding:

1. Disconnect the Neewer mobile or desktop app from the light
2. Enable debug logging and retry the command
3. [Open a bug report](https://github.com/phtg/neewer-ble-homeassistant/issues/new?template=bug_report.yml) with the exact model, Bluetooth advertised name, and sanitized logs

### Debug Logging

Add this to `configuration.yaml` and restart Home Assistant:

```yaml
logger:
  logs:
    custom_components.neewer_ble: debug
```

Reproduce the problem, then open **Settings** → **System** → **Logs**. Remove Bluetooth addresses or other private data before attaching logs to an issue.

## Known Limitations

- The integration controls the light over Bluetooth only; it does not use the light's Wi-Fi connection.
- Changes made from the Neewer app or another computer are not reflected in Home Assistant. Brightness and color state in Home Assistant are optimistic and represent the most recent command Home Assistant sent.
- Failed Bluetooth commands are reported in Home Assistant and do not update the assumed entity state.
- A Bluetooth light generally accepts one active controller. Disconnect the Neewer app before using Home Assistant. To use the app, wait until the connection closes or set **Keep the Bluetooth connection open** to 0.
- Devices in the beta list need confirmation from owners with physical hardware.

## Removal

1. Open **Settings** → **Devices & Services** → **Neewer BLE Lights** and delete each configured light.
2. In HACS, open **Neewer BLE Lights**, choose **Remove**, and restart Home Assistant.
3. For a manual installation, remove `custom_components/neewer_ble` from the Home Assistant configuration directory and restart.

## Contributing

Contributions and hardware test results are welcome. Use the [device support and beta feedback form](https://github.com/phtg/neewer-ble-homeassistant/issues/new?template=device_support.yml) for a light that is missing or needs confirmation. See [CONTRIBUTING.md](CONTRIBUTING.md) before submitting code.

## Adding a New Model

To add support for a new Neewer light model, add an entry to the
`SUPPORTED_MODELS` dictionary in
`custom_components/neewer_ble/const.py`:

```python
"MODEL_CODE": {
    "name": "Display Name",
    "rgb": bool,                    # Supports RGB/HSI mode
    "cct_range": (min_kelvin, max_kelvin),
    "cct_only": bool,               # Uses separate CCT-only commands (older bi-color lights)
    "light_type": int,              # 0=standard, 1=infinity, 2=infinity-hybrid (replaces the older boolean "infinity" field)
}
```

The dictionary key is a model code that the integration searches for
within the device's Bluetooth advertised name. During detection, the
integration normalises both the advertised name and each model code
(upper-cased; common prefixes like `NEEWER-` stripped; hyphens and spaces
removed) and selects the model code that gives the longest match. For
example, a device advertising as `NEEWER-RGB660` matches the `"RGB660"`
entry, and `NW-20220016&123456` matches the `"20220016"` entry.

Optional fields:

- **`use_power_commands`** (`bool`): set to `True` for models that need
  separate power-on and power-off packets rather than toggling the general
  mode byte.
- **`cct_suffix`** (`tuple[int, ...]`): extra bytes at the end of the
  Infinity-hybrid (`light_type` 2) white packet, for models that need them.

### Example

The `RGB660` panel light (which already exists in `const.py`):

```python
"RGB660": {"name": "RGB660", "rgb": True, "cct_range": (3200, 5600), "cct_only": False, "light_type": 0},
```

This tells the integration that the device:
- Advertises as `RGB660` over BLE
- Has a display name of `"RGB660"`
- Supports RGB colour control (`"rgb": True`)
- Has a colour-temperature range of 3200–5600 K
- Does **not** use the CCT-only command path (`"cct_only": False`)
- Uses the standard protocol (`"light_type": 0`)

For a light that is bi‑colour only (no RGB), omit or set `"rgb": False` and
choose a `"cct_range"` that matches the manufacturer's specifications. For
an Infinity‑protocol light, set `"light_type": 1` instead of `0`.

See `const.py` for all currently supported models and their field values.

## Protocol Information

This integration is based on the reverse-engineered Neewer BLE protocol from:

- [NeewerLite](https://github.com/keefo/NeewerLite) (macOS)
- [NeewerLite-Python](https://github.com/taburineagle/NeewerLite-Python) (Cross-platform)

## License

MIT License - see [LICENSE](LICENSE) for details.

## Disclaimer

This is an unofficial integration and is not affiliated with or endorsed by Neewer.
