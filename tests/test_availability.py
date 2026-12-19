"""Tests for the availability of a light."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.neewer_ble.const import REACHABLE_GRACE

from test_init import _config_entry, _runtime_device


@pytest.fixture
async def light(hass):
    """Set up a light that was heard, with its Bluetooth callbacks captured."""
    device = _runtime_device()
    device.recently_reached = False
    captured = SimpleNamespace(device=device)
    device.add_listener.side_effect = lambda listener: (
        setattr(captured, "connection", listener) or (lambda: None)
    )

    def _register(_hass, callback, matcher, _mode):
        assert matcher == {"address": device.address, "connectable": True}
        captured.heard = lambda: callback(None, None)
        return lambda: None

    def _track(_hass, callback, address, connectable):
        assert address == device.address
        captured.lost = lambda: callback(None)
        return lambda: None

    entry = _config_entry()
    entry.add_to_hass(hass)
    bluetooth = "custom_components.neewer_ble.light.bluetooth"
    with (
        patch(
            "custom_components.neewer_ble.async_ble_device_from_address",
            return_value=SimpleNamespace(address=device.address, name=device.name),
        ),
        patch("custom_components.neewer_ble.NeewerLightDevice", return_value=device),
        patch(f"{bluetooth}.async_address_present", return_value=True),
        patch(f"{bluetooth}.async_register_callback", side_effect=_register),
        patch(f"{bluetooth}.async_track_unavailable", side_effect=_track),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    captured.state = lambda: hass.states.async_all("light")[0].state
    captured.entry = entry
    return captured


async def test_silent_light_becomes_unavailable_and_returns(hass, light) -> None:
    """Availability should follow the advertisements."""
    assert light.state() == STATE_OFF

    light.lost()
    assert light.state() == STATE_UNAVAILABLE

    light.heard()
    assert light.state() == STATE_OFF


async def test_connected_light_stays_available_without_advertising(hass, light) -> None:
    """A connected light is silent, but not gone."""
    light.device.is_connected = True
    light.connection()
    light.lost()

    assert light.state() == STATE_OFF


async def test_unplugged_connected_light_becomes_unavailable(hass, light) -> None:
    """Losing the connection should count once the grace period is over."""
    light.device.is_connected = True
    light.connection()
    light.lost()

    light.device.is_connected = False
    light.device.recently_reached = True
    light.connection()
    assert light.state() == STATE_OFF

    light.device.recently_reached = False
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=REACHABLE_GRACE + 2)
    )
    await hass.async_block_till_done()
    assert light.state() == STATE_UNAVAILABLE


async def test_unload_cancels_pending_availability_check(hass, light) -> None:
    """Nothing should be left running after the light is removed."""
    light.connection()

    assert await hass.config_entries.async_unload(light.entry.entry_id)
    await hass.async_block_till_done()
