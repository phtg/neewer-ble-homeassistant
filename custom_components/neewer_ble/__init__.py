"""The Neewer BLE Lights integration."""

from __future__ import annotations

import logging

from bleak.backends.device import BLEDevice
from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_DEFAULT_BRIGHTNESS,
    CONF_DEFAULT_COLOR_TEMP,
    CONF_DISCONNECT_AFTER,
    CONF_KEEP_CONNECTED,
    DEFAULT_BRIGHTNESS,
    DEFAULT_COLOR_TEMP,
    DEFAULT_DISCONNECT_AFTER,
    DOMAIN,
    MAX_DISCONNECT_AFTER,
)
from .neewer_device import NeewerLightDevice

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.LIGHT]

type NeewerBLEConfigEntry = ConfigEntry[NeewerLightDevice]


def get_disconnect_after(entry: ConfigEntry) -> int:
    """Return how many seconds the connection stays open after the last command."""
    if CONF_DISCONNECT_AFTER in entry.options:
        return entry.options[CONF_DISCONNECT_AFTER]
    if entry.options.get(CONF_KEEP_CONNECTED):
        # Chosen before 0.4.0-beta.6: keep the connection open as long as possible.
        return MAX_DISCONNECT_AFTER
    return DEFAULT_DISCONNECT_AFTER


async def async_setup_entry(
    hass: HomeAssistant, entry: NeewerBLEConfigEntry
) -> bool:
    """Set up Neewer BLE Lights from a config entry."""
    address: str = entry.data[CONF_ADDRESS]
    name: str = entry.data.get("name", "Neewer Light")

    _LOGGER.info("Setting up Neewer BLE device: %s (%s)", name, address)

    def _ble_device_callback() -> BLEDevice | None:
        """Return the freshest BLE device from Home Assistant's shared scanner."""
        return async_ble_device_from_address(
            hass, address.upper(), connectable=True
        )

    ble_device = _ble_device_callback()

    if ble_device is None:
        raise ConfigEntryNotReady(
            f"Bluetooth device {name} ({address}) is not currently available"
        )

    _LOGGER.info("Found BLE device: %s (%s)", ble_device.name, ble_device.address)

    # Get options with defaults
    default_brightness = entry.options.get(CONF_DEFAULT_BRIGHTNESS, DEFAULT_BRIGHTNESS)
    default_color_temp = entry.options.get(CONF_DEFAULT_COLOR_TEMP, DEFAULT_COLOR_TEMP)
    disconnect_after = get_disconnect_after(entry)

    # Create the device handler
    device = NeewerLightDevice(
        ble_device,
        default_brightness=default_brightness,
        default_color_temp=default_color_temp,
        disconnect_after=disconnect_after,
        ble_device_callback=_ble_device_callback,
    )
    _LOGGER.info(
        "Created device handler - Model: %s, RGB: %s, Infinity: %s, Default Bri: %d, Default CT: %dK, Disconnect after: %ds",
        device.model_name,
        device.supports_rgb,
        device.uses_infinity_protocol,
        default_brightness,
        default_color_temp,
        disconnect_after,
    )

    entry.runtime_data = device

    async def _async_stop(_event: Event) -> None:
        """Close the connection when Home Assistant stops.

        A light that stays connected does not advertise, so Home Assistant would not
        find it after the restart.
        """
        await device.disconnect()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop)
    )

    # Set up platforms
    _LOGGER.debug("Forwarding setup to platforms: %s", PLATFORMS)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Listen for options updates
    entry.async_on_unload(entry.add_update_listener(async_update_options))

    _LOGGER.info("Setup complete for %s", name)
    return True


async def async_update_options(
    hass: HomeAssistant, entry: NeewerBLEConfigEntry
) -> None:
    """Handle options update."""
    device = entry.runtime_data

    default_brightness = entry.options.get(CONF_DEFAULT_BRIGHTNESS, DEFAULT_BRIGHTNESS)
    default_color_temp = entry.options.get(CONF_DEFAULT_COLOR_TEMP, DEFAULT_COLOR_TEMP)
    disconnect_after = get_disconnect_after(entry)

    device.set_defaults(default_brightness, default_color_temp, disconnect_after)
    _LOGGER.info(
        "Updated defaults for %s - Brightness: %d, Color Temp: %dK, Disconnect after: %ds",
        device.name,
        default_brightness,
        default_color_temp,
        disconnect_after,
    )


async def async_unload_entry(
    hass: HomeAssistant, entry: NeewerBLEConfigEntry
) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Neewer BLE device: %s", entry.data.get(CONF_ADDRESS))

    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        await entry.runtime_data.disconnect()

    return unload_ok


async def async_migrate_entry(
    hass: HomeAssistant, entry: NeewerBLEConfigEntry
) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", entry.version)

    # No migrations needed yet
    return True
