"""Light platform for Neewer BLE Lights."""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from . import NeewerBLEConfigEntry
from .const import DOMAIN, REACHABLE_GRACE
from .neewer_device import NeewerLightDevice

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NeewerBLEConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Neewer BLE light from a config entry."""
    _LOGGER.debug("Setting up light entity for entry: %s", entry.entry_id)

    device = entry.runtime_data

    _LOGGER.debug(
        "Creating light entity - Name: %s, Model: %s, RGB: %s, Infinity: %s",
        device.name,
        device.model_name,
        device.supports_rgb,
        device.uses_infinity_protocol,
    )

    async_add_entities([NeewerBLELight(device, entry)])


class NeewerBLELight(LightEntity):
    """Representation of a Neewer BLE Light."""

    _attr_has_entity_name = True
    _attr_name = None  # Use device name
    _attr_should_poll = False
    _attr_assumed_state = True

    def __init__(
        self, device: NeewerLightDevice, entry: NeewerBLEConfigEntry
    ) -> None:
        """Initialize the light."""
        self._device = device
        self._entry = entry
        self._command_lock = asyncio.Lock()
        self._command_generation = 0
        self._pending: dict[str, Any] = {}
        self._heard = False  # heard on Bluetooth lately; set when the entity is added
        self._cancel_grace: CALLBACK_TYPE | None = None

        # Entity attributes
        self._attr_unique_id = device.address.replace(":", "_").lower()

        # Determine supported color modes
        if device.supports_rgb:
            self._attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.HS}
            self._attr_color_mode = ColorMode.COLOR_TEMP
        else:
            self._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
            self._attr_color_mode = ColorMode.COLOR_TEMP

        # Color temperature range
        min_kelvin, max_kelvin = device.color_temp_range
        self._attr_min_color_temp_kelvin = min_kelvin
        self._attr_max_color_temp_kelvin = max_kelvin

        # Device info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device.address)},
            name=entry.data.get(CONF_NAME, device.name),
            manufacturer="Neewer",
            model=device.model_name,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the light's advertisements and its connection."""
        await super().async_added_to_hass()
        address = self._device.address
        self._heard = bluetooth.async_address_present(
            self.hass, address, connectable=True
        )
        self.async_on_remove(self._device.add_listener(self._handle_connection_change))
        self.async_on_remove(self._stop_grace_timer)
        self.async_on_remove(
            bluetooth.async_register_callback(
                self.hass,
                self._handle_advertisement,
                {"address": address, "connectable": True},
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )
        self.async_on_remove(
            bluetooth.async_track_unavailable(
                self.hass, self._handle_unavailable, address, connectable=True
            )
        )

    @callback
    def _stop_grace_timer(self) -> None:
        """Cancel the pending availability check."""
        if self._cancel_grace is not None:
            self._cancel_grace()
            self._cancel_grace = None

    @callback
    def _handle_connection_change(self) -> None:
        """Update availability when the connection opens or closes."""
        self._stop_grace_timer()
        if not self._device.is_connected:
            # Check again when the light had time to start advertising.
            self._cancel_grace = async_call_later(
                self.hass, REACHABLE_GRACE + 1, self._handle_grace_over
            )
        self.async_write_ha_state()

    @callback
    def _handle_grace_over(self, _now: datetime) -> None:
        """Update availability some time after the connection closed."""
        self._cancel_grace = None
        self.async_write_ha_state()

    @callback
    def _handle_advertisement(
        self,
        _service_info: bluetooth.BluetoothServiceInfoBleak,
        _change: bluetooth.BluetoothChange,
    ) -> None:
        """Mark the light as available when it is heard."""
        if not self._heard:
            self._heard = True
            self.async_write_ha_state()

    @callback
    def _handle_unavailable(
        self, _service_info: bluetooth.BluetoothServiceInfoBleak
    ) -> None:
        """Handle a light that has not been heard for a while.

        A connected light does not advertise, so this does not always mean it is gone.
        """
        self._heard = False
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        """Return true if light is on."""
        return self._device.is_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness of this light between 0..255."""
        # Convert 0-100 to 0-255
        return (self._device.brightness * 255 + 50) // 100

    @property
    def color_temp_kelvin(self) -> int | None:
        """Return the color temperature in Kelvin."""
        return self._device.color_temp_kelvin

    @property
    def hs_color(self) -> tuple[float, float] | None:
        """Return the hue and saturation color value."""
        if self._device.supports_rgb:
            return (self._device.hue, self._device.saturation)
        return None

    @property
    def available(self) -> bool:
        """Return True if the light is connected or was heard on Bluetooth lately."""
        return (
            self._heard or self._device.is_connected or self._device.recently_reached
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the light."""
        # Collect what the waiting commands asked for, so that skipping an older one
        # does not lose, for example, the color it set.
        if ATTR_HS_COLOR in kwargs:
            self._pending.pop(ATTR_COLOR_TEMP_KELVIN, None)
        elif ATTR_COLOR_TEMP_KELVIN in kwargs:
            self._pending.pop(ATTR_HS_COLOR, None)
        self._pending.update(kwargs)

        self._command_generation += 1
        command_generation = self._command_generation

        async with self._command_lock:
            if command_generation != self._command_generation:
                _LOGGER.debug(
                    "Skipping superseded command for %s", self._device.name
                )
                return
            pending, self._pending = self._pending, {}
            await self._async_turn_on(command_generation, **pending)

    async def _async_turn_on(
        self, command_generation: int, **kwargs: Any
    ) -> None:
        """Send the latest turn-on command while holding the command lock."""
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        color_temp_kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        hs_color = kwargs.get(ATTR_HS_COLOR)

        # Convert HA brightness (0-255) to Neewer (0-100)
        brightness_pct = None
        if brightness is not None:
            brightness_pct = (
                max(1, (brightness * 100 + 127) // 255) if brightness > 0 else 0
            )
        new_color_mode = self._attr_color_mode

        if hs_color is not None and self._device.supports_rgb:
            # Explicitly setting RGB mode
            hue, saturation = hs_color
            success = await self._device.set_rgb(
                hue=int(hue),
                saturation=int(saturation),
                brightness=brightness_pct,
            )
            new_color_mode = ColorMode.HS
        elif color_temp_kelvin is not None:
            # Explicitly setting CCT mode
            success = await self._device.turn_on(
                brightness=brightness_pct,
                color_temp_kelvin=color_temp_kelvin,
            )
            new_color_mode = ColorMode.COLOR_TEMP
        elif self._attr_color_mode == ColorMode.HS and self._device.supports_rgb:
            # A brightness-only update must preserve the current RGB color.
            success = await self._device.set_rgb(
                hue=self._device.hue,
                saturation=self._device.saturation,
                brightness=brightness_pct,
            )
        else:
            # Default to CCT mode (or preserve the existing CCT mode).
            success = await self._device.turn_on(
                brightness=brightness_pct,
                color_temp_kelvin=None,
            )
            new_color_mode = ColorMode.COLOR_TEMP

        if not success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"name": self._device.name},
            )

        self._attr_color_mode = new_color_mode
        if command_generation == self._command_generation:
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the light."""
        self._pending = {}
        self._command_generation += 1
        command_generation = self._command_generation

        async with self._command_lock:
            if command_generation != self._command_generation:
                _LOGGER.debug(
                    "Skipping superseded command for %s", self._device.name
                )
                return
            if not await self._device.turn_off():
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="command_failed",
                    translation_placeholders={"name": self._device.name},
                )
            if command_generation == self._command_generation:
                self.async_write_ha_state()
