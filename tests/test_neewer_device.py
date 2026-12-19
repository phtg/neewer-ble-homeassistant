"""Tests for Neewer BLE protocol and connection behavior."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.neewer_ble.const import SUPPORTED_MODELS
from custom_components.neewer_ble.neewer_device import NeewerLightDevice


def _ble_device(name: str = "NEEWER-GL1 PRO") -> SimpleNamespace:
    """Create the BLEDevice surface used by the protocol class."""
    return SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name=name)


@pytest.mark.parametrize(
    ("model_code", "advertised_name"),
    [
        pytest.param(code, name, id=f"{code}-{name}")
        for code in SUPPORTED_MODELS
        for name in (
            f"NEEWER-{code}",
            code,
            *((f"NW-{code}&123456",) if code.isdigit() else ()),
        )
    ],
)
def test_detects_every_supported_model(model_code: str, advertised_name: str) -> None:
    """Every advertised model code should retain its own profile capabilities."""
    profile = SUPPORTED_MODELS[model_code]
    device = NeewerLightDevice(_ble_device(advertised_name))

    assert device.model_name == profile["name"]
    assert device.supports_rgb is profile["rgb"]
    assert device.color_temp_range == profile["cct_range"]
    assert device.is_cct_only is profile["cct_only"]
    assert device.light_type == profile["light_type"]


def test_detects_gl1_pro_capabilities() -> None:
    """GL1 Pro should select its hardware-tested protocol profile."""
    device = NeewerLightDevice(_ble_device())

    assert device.model_name == "GL1 Pro"
    assert device.color_temp_range == (2900, 7000)
    assert device.is_cct_only
    assert device.uses_power_commands
    assert not device.uses_infinity_protocol


def test_temperature_commands_use_gl1_pro_range() -> None:
    """GL1 Pro temperature packets should use its 2900-7000 K range."""
    device = NeewerLightDevice(_ble_device())

    assert device._build_temp_only_command(0) == [0x78, 0x83, 0x01, 29, 0x19]
    assert device._build_temp_only_command(100) == [
        0x78,
        0x83,
        0x01,
        70,
        0x42,
    ]


async def test_turn_on_sends_power_brightness_and_temperature() -> None:
    """GL1 Pro turn-on should send its three-command sequence."""
    device = NeewerLightDevice(_ble_device())
    device._send_command = AsyncMock(return_value=True)

    with patch(
        "custom_components.neewer_ble.neewer_device.asyncio.sleep",
        new=AsyncMock(),
    ):
        result = await device.turn_on(brightness=60, color_temp_kelvin=4500)

    assert result
    commands = [call.args for call in device._send_command.await_args_list]
    assert commands == [
        ([0x78, 0x81, 0x01, 0x01, 0xFB],),
        ([0x78, 0x82, 0x01, 60, 0x37],),
        ([0x78, 0x83, 0x01, 45, 0x29],),
    ]
    assert device._send_command.await_args_list[0].kwargs["keep_connected"]
    assert device._send_command.await_args_list[1].kwargs["keep_connected"]
    assert device.is_on
    assert device.brightness == 60
    assert abs(device.color_temp_kelvin - 4500) <= 1


async def test_turn_on_failure_preserves_assumed_state() -> None:
    """A failed command sequence must not claim the requested state."""
    device = NeewerLightDevice(_ble_device())
    original_temperature = device.color_temp_kelvin
    device._send_command = AsyncMock(return_value=False)

    result = await device.turn_on(brightness=25, color_temp_kelvin=6000)

    assert not result
    assert not device.is_on
    assert device.brightness == 100
    assert device.color_temp_kelvin == original_temperature


async def test_turn_off_uses_explicit_power_command() -> None:
    """GL1 Pro should use the explicit power-off packet."""
    device = NeewerLightDevice(_ble_device())
    device._is_on = True
    device._send_command = AsyncMock(return_value=True)

    result = await device.turn_off()

    assert result
    device._send_command.assert_awaited_once_with(
        [0x78, 0x81, 0x01, 0x02, 0xFC]
    )
    assert not device.is_on


async def test_turn_off_failure_preserves_assumed_state() -> None:
    """A failed power-off command must leave the entity logically on."""
    device = NeewerLightDevice(_ble_device())
    device._is_on = True
    device._send_command = AsyncMock(return_value=False)

    result = await device.turn_off()

    assert not result
    assert device.is_on


def test_detects_beta_device_profiles() -> None:
    """Beta model identifiers should select their intended profiles."""
    cases = (
        ("MS150B-9A785C", "MS150B", (2700, 6500), False, 1),
        ("NW-20220016&776A0500", "PL60C", (2500, 10000), True, 1),
        ("NW-20240075&B4270500", "AP150C", (2500, 10000), True, 1),
        ("NEEWER-AP150C-2", "AP150C", (2500, 10000), True, 1),
        ("NEEWER-RGB168", "RGB168", (2500, 8500), True, 2),
        ("NW-20250031&A6770600", "MS150C", (2700, 6500), True, 1),
        ("NW-20240073&34980400", "SL90 Pro", (2500, 10000), True, 1),
        ("NW-20200015&00000000", "RGB1", (3200, 5600), True, 1),
        ("NW-20240047&34980400", "TL120C", (2500, 10000), True, 2),
        ("NEEWER-RGB450", "RGB450", (3200, 5600), True, 0),
        ("NEEWER-RGB190", "RGB1", (3200, 5600), True, 0),
    )

    for name, model, cct_range, rgb, light_type in cases:
        device = NeewerLightDevice(_ble_device(name))
        assert device.model_name == model
        assert device.color_temp_range == cct_range
        assert device.supports_rgb is rgb
        assert device.light_type == light_type


def test_rgb168_does_not_fall_back_to_rgb1() -> None:
    """The longest model match should win for RGB168."""
    device = NeewerLightDevice(_ble_device("NEEWER-RGB168"))

    assert device._build_cct_command(50, 0) == [
        0x78,
        0x87,
        0x03,
        50,
        25,
        50,
        0x7F,
    ]


async def test_persistent_connection_stays_open_after_command() -> None:
    """Persistent mode should retain a healthy connection."""
    device = NeewerLightDevice(_ble_device("NEEWER-RGB660"), keep_connected=True)
    device.connect = AsyncMock(return_value=True)
    device.disconnect = AsyncMock()
    device._client = SimpleNamespace(write_gatt_char=AsyncMock())

    result = await device._send_command([0x78, 0x81, 0x01, 0x01, 0xFB])

    assert result
    device.disconnect.assert_not_awaited()


async def test_default_connection_disconnects_after_command() -> None:
    """Default mode should release the Bluetooth connection after a write."""
    device = NeewerLightDevice(_ble_device("NEEWER-RGB660"))
    device.connect = AsyncMock(return_value=True)
    device.disconnect = AsyncMock()
    device._client = SimpleNamespace(write_gatt_char=AsyncMock())

    result = await device._send_command([0x78, 0x81, 0x01, 0x01, 0xFB])

    assert result
    device.disconnect.assert_awaited_once()


async def test_persistent_connection_disconnects_after_failed_command() -> None:
    """A failed write should always discard the connection."""
    device = NeewerLightDevice(_ble_device("NEEWER-RGB660"), keep_connected=True)
    device.connect = AsyncMock(return_value=True)
    device.disconnect = AsyncMock()
    device._client = SimpleNamespace(
        write_gatt_char=AsyncMock(side_effect=RuntimeError("write failed"))
    )

    result = await device._send_command([0x78, 0x81, 0x01, 0x01, 0xFB])

    assert not result
    device.disconnect.assert_awaited_once()


async def test_connection_uses_fresh_ble_device_callback() -> None:
    """The retry connector should receive Home Assistant's refresh callback."""
    initial_device = _ble_device()
    refreshed_device = _ble_device()
    callback = lambda: refreshed_device
    connected_client = SimpleNamespace(is_connected=True)
    device = NeewerLightDevice(
        initial_device,
        ble_device_callback=callback,
    )

    with patch(
        "custom_components.neewer_ble.neewer_device.establish_connection",
        new=AsyncMock(return_value=connected_client),
    ) as establish:
        assert await device.connect()

    assert establish.await_args.kwargs["ble_device_callback"] is callback


def _mac_bytes(address: str) -> list[int]:
    """Convert a colon-separated MAC address string to a list of int bytes."""
    return [int(part, 16) for part in address.split(":")]


def _with_checksum(cmd: list[int]) -> list[int]:
    """Append the sum-of-bytes checksum the device itself computes."""
    return cmd + [sum(cmd) & 0xFF]


def test_infinity_protocol_cct_command() -> None:
    """PL60C (light_type 1) CCT commands use the full Infinity layout with MAC bytes."""
    device = NeewerLightDevice(_ble_device("NEEWER-PL60C"))
    assert device.light_type == 1
    mac = _mac_bytes(device.address)

    temp_protocol = device._internal_to_protocol_temp(50)
    expected = _with_checksum(
        [0x78, 0x90, 0x0B, *mac, 0x87, 60, temp_protocol, 50, 0x04]
    )

    assert device._build_cct_command(60, 50) == expected


def test_infinity_protocol_hsi_command() -> None:
    """PL60C (light_type 1) HSI commands use the full Infinity layout with MAC bytes."""
    device = NeewerLightDevice(_ble_device("NEEWER-PL60C"))
    mac = _mac_bytes(device.address)

    hue = 280
    expected = _with_checksum(
        [0x78, 0x8F, 0x0B, *mac, 0x86, hue & 0xFF, (hue >> 8) & 0xFF, 75, 40]
    )

    assert device._build_hsi_command(hue, 75, 40) == expected


def test_infinity_protocol_power_commands() -> None:
    """PL60C (light_type 1) power commands use the full Infinity layout with MAC bytes."""
    device = NeewerLightDevice(_ble_device("NEEWER-PL60C"))
    mac = _mac_bytes(device.address)

    expected_on = _with_checksum([0x78, 0x8D, 0x08, *mac, 0x81, 1])
    expected_off = _with_checksum([0x78, 0x8D, 0x08, *mac, 0x81, 2])

    assert device._build_power_command(on=True) == expected_on
    assert device._build_power_command(on=False) == expected_off


async def test_rgb_failure_preserves_color_state() -> None:
    """Failed RGB writes should not change the assumed color."""
    device = NeewerLightDevice(_ble_device("NEEWER-RGB660"))
    device._send_command = AsyncMock(return_value=False)

    result = await device.set_rgb(280, 75, 40)

    assert not result
    assert device.hue == 0
    assert device.saturation == 100
    assert device.brightness == 100
    assert not device.is_on


@pytest.mark.parametrize("mode", ["cct", "hs_turn_on", "set_rgb"])
async def test_rgb1_powers_on_before_light_command(mode: str) -> None:
    """RGB1 needs an Infinity power-on before every color or white command."""
    device = NeewerLightDevice(_ble_device("NW-20200015&00000000"))
    device._send_command = AsyncMock(return_value=True)

    with patch(
        "custom_components.neewer_ble.neewer_device.asyncio.sleep",
        new=AsyncMock(),
    ):
        if mode == "cct":
            assert await device.turn_on(brightness=30, color_temp_kelvin=5600)
            expected = device._build_cct_command(30, 100)
        elif mode == "hs_turn_on":
            assert await device.turn_on(brightness=30, hue=120, saturation=100)
            expected = device._build_hsi_command(120, 100, 30)
        else:
            assert await device.set_rgb(120, 100, 30)
            expected = device._build_hsi_command(120, 100, 30)

    power, command = device._send_command.await_args_list
    assert power.args == (device._build_power_command(on=True),)
    assert power.kwargs == {"keep_connected": True}
    assert command.args == (expected,)
    assert device.is_on


async def test_rgb1_turns_off_with_infinity_power_command() -> None:
    """Brightness 0 leaves RGB1 lit, so off must be the power command."""
    device = NeewerLightDevice(_ble_device("NW-20200015&00000000"))
    device._is_on = True
    device._send_command = AsyncMock(return_value=True)

    assert await device.turn_off()

    mac = _mac_bytes(device.address)
    device._send_command.assert_awaited_once_with(
        _with_checksum([0x78, 0x8D, 0x08, *mac, 0x81, 2])
    )
    assert not device.is_on


async def test_rgb1_failed_power_on_skips_light_command() -> None:
    """A failed power-on must stop the sequence and preserve the state."""
    device = NeewerLightDevice(_ble_device("NW-20200015&00000000"))
    device._send_command = AsyncMock(return_value=False)

    assert not await device.set_rgb(120, 100, 30)

    device._send_command.assert_awaited_once()
    assert not device.is_on


async def test_other_infinity_lights_get_no_power_command() -> None:
    """Infinity lights without the flag keep the single-command behavior."""
    device = NeewerLightDevice(_ble_device("NW-20250031&A6770600"))
    device._send_command = AsyncMock(return_value=True)

    assert await device.turn_on(brightness=30, color_temp_kelvin=5600)
    device._send_command.assert_awaited_once()


def test_tl120c_packets_match_hardware_tested_layout() -> None:
    """TL120C uses standard commands with a five-byte CCT payload and no MAC."""
    device = NeewerLightDevice(_ble_device("NW-20240047&34980400"))

    assert device._build_cct_command(60, 100) == _with_checksum(
        [0x78, 0x87, 0x05, 60, 100, 50, 0, 0]
    )
    assert device._build_hsi_command(280, 75, 40) == _with_checksum(
        [0x78, 0x86, 0x04, 24, 1, 75, 40]
    )
