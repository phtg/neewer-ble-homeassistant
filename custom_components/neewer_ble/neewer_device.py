"""Neewer BLE device communication handler."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import platform
import subprocess

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import establish_connection, BleakClientWithServiceCache

from .const import (
    NEEWER_WRITE_CHARACTERISTIC_UUID,
    CONNECT_TIMEOUT,
    DEFAULT_DISCONNECT_AFTER,
    PACKET_GAP,
    REACHABLE_GRACE,
    SUPPORTED_MODELS,
    MAX_CONNECTION_RETRIES,
)

_LOGGER = logging.getLogger(__name__)

# Protocol constants (from NeewerLite-Python)
# Standard protocol: [0x78, CMD, LEN, ...params, checksum]
# Infinity protocol: [0x78, CMD, LEN, MAC(6), ...params, checksum]

# Standard protocol command bytes
STD_POWER_CMD = 0x81   # 129 - Power on/off
STD_BRI_CMD = 0x82     # 130 - Brightness only (for old CCT lights)
STD_TEMP_CMD = 0x83    # 131 - Color temperature only (for old CCT lights)
STD_HSI_CMD = 0x86     # 134 - HSI mode (hue, sat, brightness)
STD_CCT_CMD = 0x87     # 135 - CCT mode (brightness, temp, GM)

# Infinity protocol command bytes
INF_POWER_CMD = 0x8D   # 141 - Power on/off
INF_CCT_CMD = 0x90     # 144 - CCT mode
INF_HSI_CMD = 0x8F     # 143 - HSI mode (NOT 0x91!)


class NeewerLightDevice:
    """Represents a Neewer BLE light device.

    The Bluetooth connection stays open for a while after a command, so the next
    command does not have to connect again. Commands for one light never overlap.

    The connection handling is based on the work of dani-carbonell in
    darinlarimore/neewer-ble-homeassistant#12.
    """

    def __init__(
        self,
        ble_device: BLEDevice,
        model_info: dict | None = None,
        default_brightness: int = 100,
        default_color_temp: int = 3200,
        disconnect_after: int = DEFAULT_DISCONNECT_AFTER,
        ble_device_callback: Callable[[], BLEDevice | None] | None = None,
    ) -> None:
        """Initialize the Neewer light device."""
        self._ble_device = ble_device
        self._ble_device_callback = ble_device_callback
        self._client: BleakClient | None = None
        self._command_lock = asyncio.Lock()
        self._disconnect_after = disconnect_after
        self._disconnect_timer: asyncio.TimerHandle | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._last_reached: float | None = None
        self._stopped = False

        # Device info
        self._address = ble_device.address
        self._name = ble_device.name or "Unknown Neewer Light"
        self._model_info = model_info or self._detect_model()

        # Hardware MAC address (needed for Infinity protocol)
        # On macOS, bleak returns UUIDs, not real MAC addresses
        self._hw_mac_address: str | None = None

        # Default values (configurable via options)
        self._default_brightness = default_brightness
        self._default_color_temp = default_color_temp

        # State - initialize to defaults
        self._is_on = False
        self._brightness = default_brightness
        self._kelvin = self._snap_kelvin(default_color_temp)
        self._hue = 0
        self._saturation = 100

    def _detect_model(self) -> dict:
        """Detect model info from device name.

        Light types per NeewerLite-Python:
          0 = Standard: CCT uses [0x78, 0x87, 0x02, bri, temp] (5 bytes, no GM)
          1 = Infinity: Full infinity protocol with MAC address
          2 = Infinity-hybrid: CCT uses [0x78, 0x87, 0x03, bri, temp, GM] (6 bytes)

        cct_only lights use separate 0x82 (brightness) and 0x83 (temp) commands.
        """
        name = self._name.upper()

        # Remove common prefixes for matching
        name_clean = name.replace("NEEWER-", "").replace("NEEWER", "").replace("-", "").replace(" ", "")

        # Prefer the most specific matching model code. This prevents names such
        # as RGB168 from being incorrectly detected as the shorter RGB1 model.
        matches = []
        for code, info in SUPPORTED_MODELS.items():
            code_clean = code.upper().replace("-", "").replace(" ", "")
            if code_clean in name_clean:
                matches.append((len(code_clean), info))

        if matches:
            _, info = max(matches, key=lambda match: match[0])
            _LOGGER.debug(
                "Detected model: %s (light_type=%d, cct_only=%s)",
                info["name"],
                info.get("light_type", 0),
                info.get("cct_only", False),
            )
            return info

        # Default to generic standard protocol light
        _LOGGER.debug("Unknown model, using defaults for: %s", self._name)
        return {
            "name": "Unknown",
            "rgb": False,
            "cct_range": (3200, 5600),
            "cct_only": False,
            "light_type": 0,
        }

    @property
    def address(self) -> str:
        """Return the BLE address."""
        return self._address

    @property
    def name(self) -> str:
        """Return the device name."""
        return self._name

    @property
    def model_name(self) -> str:
        """Return the model name."""
        return self._model_info.get("name", "Unknown")

    @property
    def supports_rgb(self) -> bool:
        """Return True if device supports RGB."""
        return self._model_info.get("rgb", False)

    @property
    def light_type(self) -> int:
        """Return the light type (0=standard, 1=infinity, 2=infinity-hybrid)."""
        return self._model_info.get("light_type", 0)

    @property
    def uses_infinity_protocol(self) -> bool:
        """Return True if device uses the full Infinity protocol (type 1)."""
        return self.light_type == 1

    @property
    def is_cct_only(self) -> bool:
        """Return True if device needs separate brightness/temp commands."""
        return self._model_info.get("cct_only", False)

    @property
    def uses_power_commands(self) -> bool:
        """Return True if the device requires explicit power commands."""
        return self._model_info.get("use_power_commands", False)

    @property
    def color_temp_range(self) -> tuple[int, int]:
        """Return the color temperature range in Kelvin."""
        return self._model_info.get("cct_range", (3200, 5600))

    @property
    def is_on(self) -> bool:
        """Return True if light is on."""
        return self._is_on

    @property
    def brightness(self) -> int:
        """Return brightness (0-100)."""
        return self._brightness

    @property
    def hue(self) -> int:
        """Return hue (0-360)."""
        return self._hue

    @property
    def saturation(self) -> int:
        """Return saturation (0-100)."""
        return self._saturation

    @property
    def color_temp_kelvin(self) -> int:
        """Return color temperature in Kelvin."""
        return self._kelvin

    @property
    def is_connected(self) -> bool:
        """Return True if connected."""
        return self._client is not None and self._client.is_connected

    @property
    def recently_reached(self) -> bool:
        """Return True if the light was connected a moment ago."""
        if self._last_reached is None:
            return False
        return asyncio.get_running_loop().time() - self._last_reached < REACHABLE_GRACE

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call listener when the connection opens or closes; return a remover."""
        self._listeners.append(listener)

        def _remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return _remove

    def _notify_listeners(self) -> None:
        """Tell listeners that the connection opened or closed."""
        for listener in list(self._listeners):
            listener()

    def _mark_reached(self) -> None:
        """Remember when the light was last known to be reachable."""
        self._last_reached = asyncio.get_running_loop().time()

    def _get_hardware_mac_macos(self) -> str | None:
        """Get hardware MAC address on macOS using system_profiler.

        On macOS, bleak returns UUIDs instead of real MAC addresses.
        We need the real MAC for Infinity protocol commands.
        """
        try:
            result = subprocess.run(
                ["system_profiler", "SPBluetoothDataType"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            output = result.stdout

            # Find the device by name
            name_offset = output.find(self._name)
            if name_offset == -1:
                _LOGGER.debug("Device %s not found in system_profiler output", self._name)
                return None

            # Find "Address:" after the device name
            address_offset = output.find("Address:", name_offset)
            if address_offset == -1:
                _LOGGER.debug("Address not found for %s", self._name)
                return None

            # Extract the MAC address (format: XX-XX-XX-XX-XX-XX or XX:XX:XX:XX:XX:XX)
            # Address is 17 chars after "Address: "
            mac_start = address_offset + 9
            mac_str = output[mac_start:mac_start + 17].strip()

            # Validate it looks like a MAC address
            mac_clean = mac_str.replace("-", ":").upper()
            parts = mac_clean.split(":")
            if len(parts) == 6 and all(len(p) == 2 for p in parts):
                _LOGGER.debug("Found hardware MAC for %s: %s", self._name, mac_clean)
                return mac_clean

            _LOGGER.debug("Invalid MAC format found: %s", mac_str)
            return None

        except subprocess.TimeoutExpired:
            _LOGGER.warning("system_profiler timed out")
            return None
        except Exception as err:
            _LOGGER.debug("Error getting hardware MAC: %s", err)
            return None

    def _get_mac_bytes(self) -> list[int]:
        """Convert MAC address string to list of integer bytes."""
        # For Infinity protocol on macOS, we need the real hardware MAC
        if self.uses_infinity_protocol and platform.system() == "Darwin":
            if self._hw_mac_address is None:
                self._hw_mac_address = self._get_hardware_mac_macos()

            if self._hw_mac_address:
                mac = self._hw_mac_address.replace("-", ":")
                parts = mac.split(":")
                if len(parts) == 6:
                    return [int(p, 16) for p in parts]

            _LOGGER.warning(
                "Could not get hardware MAC for %s on macOS, Infinity commands may fail",
                self._name
            )

        # For non-macOS or non-Infinity, use the BLE address directly
        mac = self._address.replace("-", ":")
        parts = mac.split(":")
        if len(parts) == 6:
            return [int(p, 16) for p in parts]

        # Fallback - return zeros if MAC format is unexpected
        _LOGGER.warning("Unexpected MAC format: %s", self._address)
        return [0, 0, 0, 0, 0, 0]

    def _calculate_checksum(self, data: list[int]) -> int:
        """Calculate checksum for command (sum of all bytes & 0xFF)."""
        checksum = 0
        for byte in data:
            if byte < 0:
                checksum += byte + 256
            else:
                checksum += byte
        return checksum & 0xFF

    def _add_checksum(self, cmd: list[int]) -> list[int]:
        """Add checksum byte to command."""
        return cmd + [self._calculate_checksum(cmd)]

    async def _ensure_connected(self) -> None:
        """Connect if there is no open connection. Call with the command lock held.

        Raises BleakError, TimeoutError or OSError if the light cannot be reached.
        """
        if self._stopped:
            raise BleakError("the light was removed from Home Assistant")
        if self.is_connected:
            return

        _LOGGER.debug("Connecting to %s", self._address)
        if self._ble_device_callback is not None:
            self._ble_device = self._ble_device_callback() or self._ble_device
        async with asyncio.timeout(CONNECT_TIMEOUT):
            self._client = await establish_connection(
                BleakClientWithServiceCache,
                self._ble_device,
                self._name,
                disconnected_callback=self._handle_disconnect,
                max_attempts=MAX_CONNECTION_RETRIES,
                ble_device_callback=self._ble_device_callback,
            )
        if self._stopped:
            # Removed while connecting: fail the command, which closes the connection.
            raise BleakError("the light was removed from Home Assistant")
        _LOGGER.info("Connected to %s", self._name)
        self._mark_reached()
        self._notify_listeners()

    def _handle_disconnect(self, client: BleakClient) -> None:
        """Handle a connection that the light or the Bluetooth link closed."""
        if client is not self._client:
            return
        _LOGGER.debug("Disconnected from %s", self._name)
        self._client = None
        self._cancel_disconnect_timer()
        self._mark_reached()
        self._notify_listeners()

    def _cancel_disconnect_timer(self) -> None:
        """Stop the idle countdown."""
        if self._disconnect_timer is not None:
            self._disconnect_timer.cancel()
            self._disconnect_timer = None

    def _start_disconnect_timer(self) -> None:
        """Close the connection once no command has come in for a while."""
        self._cancel_disconnect_timer()
        if self.is_connected:
            self._disconnect_timer = asyncio.get_running_loop().call_later(
                self._disconnect_after, self._handle_idle_timeout
            )

    def _handle_idle_timeout(self) -> None:
        """Start closing the idle connection."""
        self._disconnect_timer = None
        self._idle_task = asyncio.get_running_loop().create_task(
            self._idle_disconnect()
        )

    async def _idle_disconnect(self) -> None:
        """Close the connection unless a command came in meanwhile."""
        async with self._command_lock:
            if self._disconnect_timer is None:
                _LOGGER.debug("Closing idle connection to %s", self._name)
                await self._close()

    async def _after_command(self) -> None:
        """Keep the connection open for a while, or close it right away when set to 0."""
        self._mark_reached()
        if self._disconnect_after > 0:
            self._start_disconnect_timer()
        else:
            await self._close()

    async def _close(self) -> None:
        """Close the connection, if there is one."""
        self._cancel_disconnect_timer()
        client, self._client = self._client, None
        if client is None:
            return
        self._mark_reached()
        try:
            # Add timeout to prevent hanging on disconnect
            await asyncio.wait_for(client.disconnect(), timeout=5.0)
        except TimeoutError:
            _LOGGER.warning("Timeout disconnecting from %s, forcing cleanup", self._name)
        except Exception as err:
            _LOGGER.debug("Error disconnecting from %s: %s", self._name, err)
        self._notify_listeners()

    async def disconnect(self) -> None:
        """Disconnect for good, when the light is removed or reloaded."""
        self._stopped = True
        await self._close()

    async def _send_packets(self, packets: list[list[int]]) -> bool:
        """Send the packets of one command, connecting first if needed.

        An open connection that turns out to be dead is replaced once, and the whole
        command is sent again.
        """
        async with self._command_lock:
            for attempt in (1, 2):
                had_connection = self.is_connected
                self._cancel_disconnect_timer()
                try:
                    await self._ensure_connected()
                    for index, packet in enumerate(packets):
                        if index:
                            await asyncio.sleep(PACKET_GAP)
                        if (client := self._client) is None:
                            raise BleakError("connection closed")
                        _LOGGER.info(
                            "Sending to %s: %s (decimal: %s)",
                            self._name,
                            [hex(b) for b in packet],
                            packet,
                        )
                        await client.write_gatt_char(
                            NEEWER_WRITE_CHARACTERISTIC_UUID,
                            bytes(packet),
                            response=False,
                        )
                except asyncio.CancelledError:
                    self._start_disconnect_timer()
                    raise
                except (BleakError, TimeoutError, OSError) as err:
                    await self._close()
                    if had_connection and attempt == 1:
                        _LOGGER.debug(
                            "Connection to %s was dead (%s), reconnecting",
                            self._name,
                            err,
                        )
                        continue
                    _LOGGER.error(
                        "Failed to send to %s: %s",
                        self._name,
                        err or type(err).__name__,
                    )
                    return False
                except Exception:
                    _LOGGER.exception("Unexpected error sending to %s", self._name)
                    await self._close()
                    return False
                await self._after_command()
                return True
        return False

    def _build_cct_command(self, brightness: int, temp_byte: int) -> list[int]:
        """Build a CCT (brightness + color temperature) command.

        From NeewerLite-Python, based on light_type:
        - Type 0 (standard): [0x78, 0x87, 0x02, brightness, temp] + checksum (5 bytes, no GM)
        - Type 1 (infinity): [0x78, 0x90, 0x0B, MAC(6), 0x87, brightness, temp, GM, 0x04] + checksum
        - Type 2 (infinity-hybrid): [0x78, 0x87, 0x03, brightness, temp, GM] + checksum (6 bytes)

        Args:
            brightness: 0-100
            temp_byte: color temperature in hundreds of Kelvin
        """
        gm_value = 50  # Neutral green-magenta tint

        if self.light_type == 1:
            # Infinity (type 1): [0x78, 0x90, 0x0B, MAC(6), 0x87, brightness, temp, GM, 0x04] + checksum
            cmd = [0x78, INF_CCT_CMD, 0x0B]
            cmd.extend(self._get_mac_bytes())
            cmd.extend([STD_CCT_CMD, brightness, temp_byte, gm_value, 0x04])
        elif self.light_type == 2:
            # Infinity-hybrid (type 2): [0x78, 0x87, 0x03, brightness, temp, GM] + checksum
            # Some models expect extra trailing bytes, which also count in the length byte.
            params = [
                brightness,
                temp_byte,
                gm_value,
                *self._model_info.get("cct_suffix", ()),
            ]
            cmd = [0x78, STD_CCT_CMD, len(params), *params]
        else:
            # Standard (type 0): [0x78, 0x87, 0x02, brightness, temp] + checksum (no GM!)
            cmd = [0x78, STD_CCT_CMD, 0x02, brightness, temp_byte]

        return self._add_checksum(cmd)

    def _build_hsi_command(self, hue: int, saturation: int, intensity: int) -> list[int]:
        """Build an HSI (hue, saturation, intensity) command for RGB lights.

        From NeewerLite-Python:
        - Standard: [120, 134, 4, hue_low, hue_high, saturation, brightness] + checksum
        - Infinity: [120, 143, 11, MAC(6), 134, hue_low, hue_high, saturation, brightness] + checksum

        Args:
            hue: 0-360
            saturation: 0-100
            intensity: 0-100 (brightness)
        """
        # Hue is sent as two bytes (little endian)
        hue_low = hue & 0xFF
        hue_high = (hue >> 8) & 0xFF

        if self.uses_infinity_protocol:
            # Infinity: [0x78, 0x8F, 0x0B, MAC(6), 0x86, hue_low, hue_high, sat, brightness] + checksum
            cmd = [0x78, INF_HSI_CMD, 0x0B]
            cmd.extend(self._get_mac_bytes())
            cmd.extend([STD_HSI_CMD, hue_low, hue_high, saturation, intensity])
        else:
            # Standard: [0x78, 0x86, 0x04, hue_low, hue_high, saturation, brightness] + checksum
            cmd = [0x78, STD_HSI_CMD, 0x04, hue_low, hue_high, saturation, intensity]

        return self._add_checksum(cmd)

    def _build_power_command(self, on: bool) -> list[int]:
        """Build a power on/off command.

        From NeewerLite-Python:
        - Standard: [120, 129, 1, 1/2] + checksum (1=on, 2=off)
        - Infinity: [120, 141, 8, MAC(6), 129, 1/2] + checksum (1=on, 2=off)
          (NeewerLite-Python sends 0 for off; 2 is confirmed on an RGB1.)
        """
        if self.uses_infinity_protocol:
            # Infinity: [0x78, 0x8D, 0x08, MAC(6), 0x81, on/off] + checksum
            cmd = [0x78, INF_POWER_CMD, 0x08]
            cmd.extend(self._get_mac_bytes())
            cmd.extend([STD_POWER_CMD, 1 if on else 2])
        else:
            # Standard: [0x78, 0x81, 0x01, on/off] + checksum (1=on, 2=off)
            cmd = [0x78, STD_POWER_CMD, 0x01, 1 if on else 2]

        return self._add_checksum(cmd)

    def _build_brightness_only_command(self, brightness: int) -> list[int]:
        """Build a brightness-only command for old CCT lights.

        From NeewerLite-Python:
        - [120, 130, 1, brightness] + checksum

        Args:
            brightness: 0-100
        """
        cmd = [0x78, STD_BRI_CMD, 0x01, brightness]
        return self._add_checksum(cmd)

    def _build_temp_only_command(self, temp_byte: int) -> list[int]:
        """Build a color temperature-only command for old CCT lights.

        From NeewerLite-Python:
        - [120, 131, 1, temp] + checksum
          where temp is the color temperature in hundreds of Kelvin

        Args:
            temp_byte: color temperature in hundreds of Kelvin
        """
        cmd = [0x78, STD_TEMP_CMD, 0x01, temp_byte]
        return self._add_checksum(cmd)

    def _snap_kelvin(self, kelvin: int) -> int:
        """Fit a color temperature to the light's range and its steps of 100 K."""
        min_k, max_k = self.color_temp_range
        return round(max(min_k, min(max_k, kelvin)) / 100) * 100

    def _with_power_on(self, packets: list[list[int]]) -> list[list[int]]:
        """Put a power-on packet first for lights that need real power commands."""
        if self.uses_power_commands:
            return [self._build_power_command(on=True), *packets]
        return packets

    async def turn_on(
        self,
        brightness: int | None = None,
        color_temp_kelvin: int | None = None,
        hue: int | None = None,
        saturation: int | None = None,
    ) -> bool:
        """Turn on the light with optional parameters."""
        # For RGB lights with hue/saturation
        if self.supports_rgb and hue is not None:
            return await self.set_rgb(
                hue,
                self._saturation if saturation is None else saturation,
                brightness,
            )

        new_brightness = self._brightness
        if brightness is not None:
            new_brightness = max(0, min(100, brightness))

        new_kelvin = self._kelvin
        if color_temp_kelvin is not None:
            new_kelvin = self._snap_kelvin(color_temp_kelvin)
        temp_byte = new_kelvin // 100

        # CCT mode - per NeewerLite-Python:
        # - cct_only lights (old bi-color) use separate 0x82/0x83 commands
        # - other lights use combined CCT command (format depends on light_type)
        if self.is_cct_only:
            packets = [
                self._build_brightness_only_command(new_brightness),
                self._build_temp_only_command(temp_byte),
            ]
        else:
            packets = [self._build_cct_command(new_brightness, temp_byte)]

        success = await self._send_packets(self._with_power_on(packets))
        if success:
            self._is_on = True
            self._brightness = new_brightness
            self._kelvin = new_kelvin
        return success

    async def turn_off(self) -> bool:
        """Turn off the light.

        Most lights get brightness=0, because the power command puts some lights
        into deep sleep with Bluetooth disabled. Models with use_power_commands
        get the power command instead.
        """
        if self.uses_power_commands:
            cmd = self._build_power_command(on=False)
        elif self.is_cct_only:
            # Old CCT-only lights use separate brightness command
            cmd = self._build_brightness_only_command(0)
        else:
            # Standard/Infinity lights use CCT command with brightness=0
            cmd = self._build_cct_command(0, self._kelvin // 100)

        success = await self._send_packets([cmd])
        if success:
            self._is_on = False
        return success

    async def set_rgb(self, hue: int, saturation: int, brightness: int | None = None) -> bool:
        """Set RGB color using HSI values."""
        if not self.supports_rgb:
            _LOGGER.warning("Device %s does not support RGB", self._name)
            return False

        new_hue = max(0, min(360, hue))
        new_saturation = max(0, min(100, saturation))
        new_brightness = self._brightness
        if brightness is not None:
            new_brightness = max(0, min(100, brightness))

        cmd = self._build_hsi_command(new_hue, new_saturation, new_brightness)
        success = await self._send_packets(self._with_power_on([cmd]))
        if success:
            self._hue = new_hue
            self._saturation = new_saturation
            self._brightness = new_brightness
            self._is_on = True
        return success

    def set_defaults(
        self,
        brightness: int,
        color_temp_kelvin: int,
        disconnect_after: int = DEFAULT_DISCONNECT_AFTER,
    ) -> None:
        """Update default values (called when options change)."""
        self._default_brightness = brightness
        self._default_color_temp = color_temp_kelvin
        self._disconnect_after = disconnect_after
        if self._disconnect_timer is not None:
            # Apply the new time to the connection that is open now.
            self._start_disconnect_timer()
        _LOGGER.debug(
            "Updated defaults for %s: brightness=%d, color_temp=%dK, disconnect_after=%ds",
            self._name,
            brightness,
            color_temp_kelvin,
            disconnect_after,
        )
