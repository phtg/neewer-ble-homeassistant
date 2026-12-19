"""Config flow for Neewer BLE Lights integration."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from bleak.backends.device import BLEDevice

from homeassistant import config_entries
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.data_entry_flow import FlowResult

from . import get_disconnect_after
from .const import (
    CONF_DEFAULT_BRIGHTNESS,
    CONF_DEFAULT_COLOR_TEMP,
    CONF_DISCONNECT_AFTER,
    DEFAULT_BRIGHTNESS,
    DEFAULT_COLOR_TEMP,
    DOMAIN,
    MAX_DISCONNECT_AFTER,
)

_LOGGER = logging.getLogger(__name__)


class NeewerBLEConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Neewer BLE Lights."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._discovered_devices: dict[str, BLEDevice] = {}
        self._discovery_info: BluetoothServiceInfoBleak | None = None

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Get the options flow for this handler."""
        return NeewerBLEOptionsFlow()

    @staticmethod
    def _is_neewer_device(name: str | None) -> bool:
        """Check if a device name indicates a Neewer device."""
        if not name:
            return False
        name_upper = name.upper()
        return (
            name_upper.startswith("NEEWER")
            or name_upper.startswith("NW-")
            or name_upper.startswith("MS150B")
        )

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> FlowResult:
        """Handle the bluetooth discovery step."""
        _LOGGER.debug("Bluetooth discovery: %s", discovery_info)

        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()

        self._discovery_info = discovery_info

        # Check if this looks like a Neewer device
        name = discovery_info.name or ""
        if not self._is_neewer_device(name):
            return self.async_abort(reason="not_neewer_device")

        self.context["title_placeholders"] = {"name": name}

        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm discovery of a Neewer device."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._discovery_info.name or "Neewer Light",
                data={
                    CONF_ADDRESS: self._discovery_info.address,
                    CONF_NAME: self._discovery_info.name,
                },
            )

        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={
                "name": self._discovery_info.name or "Unknown",
                "address": self._discovery_info.address,
            },
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            address = user_input.get(CONF_ADDRESS)

            # Check if user selected manual entry
            if address == "manual":
                return await self.async_step_manual()

            if address in self._discovered_devices:
                device = self._discovered_devices[address]
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=device.name or "Neewer Light",
                    data={
                        CONF_ADDRESS: address,
                        CONF_NAME: device.name,
                    },
                )
            else:
                errors["base"] = "device_not_found"

        # Read devices from Home Assistant's shared Bluetooth scanner cache.
        await self._async_discover_devices()

        # Build the selection schema - always include manual option
        device_options = {
            address: f"{device.name or 'Unknown'} ({address})"
            for address, device in self._discovered_devices.items()
        }
        # Add manual entry option
        device_options["manual"] = "Enter address manually..."

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(device_options),
                }
            ),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle manual address entry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            name = user_input.get(CONF_NAME, "Neewer Light")

            if re.fullmatch(r"[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}", address) is None:
                errors["base"] = "invalid_address"
            else:
                address = address.upper()
                await self.async_set_unique_id(address)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=name,
                    data={
                        CONF_ADDRESS: address,
                        CONF_NAME: name,
                    },
                )

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): str,
                    vol.Optional(CONF_NAME, default="Neewer Light"): str,
                }
            ),
            errors=errors,
        )

    async def _async_discover_devices(self) -> None:
        """Discover Neewer BLE devices."""
        self._discovered_devices = {}

        for discovery_info in async_discovered_service_info(
            self.hass, connectable=True
        ):
            if self._is_neewer_device(discovery_info.name):
                self._discovered_devices[discovery_info.address] = (
                    discovery_info.device
                )

        _LOGGER.debug("Discovered %d Neewer device(s)", len(self._discovered_devices))


class NeewerBLEOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Neewer BLE Lights."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        # Get current values or defaults
        current_brightness = self.config_entry.options.get(
            CONF_DEFAULT_BRIGHTNESS, DEFAULT_BRIGHTNESS
        )
        current_color_temp = self.config_entry.options.get(
            CONF_DEFAULT_COLOR_TEMP, DEFAULT_COLOR_TEMP
        )
        current_disconnect_after = get_disconnect_after(self.config_entry)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_DEFAULT_BRIGHTNESS,
                        default=current_brightness,
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
                    vol.Optional(
                        CONF_DEFAULT_COLOR_TEMP,
                        default=current_color_temp,
                    ): vol.All(vol.Coerce(int), vol.Range(min=2700, max=10000)),
                    vol.Optional(
                        CONF_DISCONNECT_AFTER,
                        default=current_disconnect_after,
                    ): vol.All(
                        vol.Coerce(int), vol.Range(min=0, max=MAX_DISCONNECT_AFTER)
                    ),
                }
            ),
        )
