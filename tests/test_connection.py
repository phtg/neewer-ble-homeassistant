"""Tests for the Bluetooth connection of a light."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bleak.exc import BleakError
import pytest

from custom_components.neewer_ble.neewer_device import NeewerLightDevice

MODULE = "custom_components.neewer_ble.neewer_device"
PACKET = [0x78, 0x81, 0x01, 0x01, 0xFB]


class FakeClient:
    """A Bluetooth client that records what is written."""

    def __init__(self, error: Exception | None = None) -> None:
        self.is_connected = True
        self.error = error
        self.written: list[bytes] = []
        self.disconnected_callback = None

    async def write_gatt_char(self, _uuid, data, response) -> None:
        if self.error:
            raise self.error
        self.written.append(data)

    async def disconnect(self) -> None:
        self.is_connected = False

    def drop(self) -> None:
        """Lose the connection, as when the light loses power."""
        self.is_connected = False
        self.disconnected_callback(self)


@pytest.fixture
def establish():
    """Hand out fake clients; add exceptions or clients to .queue to change that."""
    queue: list = []

    async def _establish(*_args, disconnected_callback, **_kwargs):
        result = queue.pop(0) if queue else FakeClient()
        if isinstance(result, Exception):
            raise result
        result.disconnected_callback = disconnected_callback
        mock.clients.append(result)
        return result

    mock = AsyncMock(side_effect=_establish)
    mock.queue = queue
    mock.clients = []
    with (
        patch(f"{MODULE}.establish_connection", new=mock),
        patch(f"{MODULE}.PACKET_GAP", 0),
    ):
        yield mock


def _device(disconnect_after: int = 600, **kwargs) -> NeewerLightDevice:
    return NeewerLightDevice(
        SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="NEEWER-RGB660"),
        disconnect_after=disconnect_after,
        **kwargs,
    )


async def test_connection_is_reused(establish) -> None:
    """Follow-up commands should not connect again."""
    device = _device()

    assert await device._send_packets([PACKET, PACKET])
    assert await device._send_packets([PACKET])

    assert establish.await_count == 1
    assert len(establish.clients[0].written) == 3
    assert device.is_connected
    await device.disconnect()
    assert not device.is_connected


async def test_zero_closes_after_every_command(establish) -> None:
    """0 should release the light right after the whole command."""
    device = _device(disconnect_after=0)

    assert await device._send_packets([PACKET, PACKET])

    assert len(establish.clients[0].written) == 2
    assert not establish.clients[0].is_connected
    assert device._disconnect_timer is None


async def test_idle_connection_is_closed(establish) -> None:
    """The connection should close by itself when no command follows."""
    device = _device(disconnect_after=0.01)

    assert await device._send_packets([PACKET])
    assert device.is_connected
    await asyncio.sleep(0.05)

    assert not device.is_connected
    assert not establish.clients[0].is_connected


async def test_shorter_time_applies_to_open_connection(establish) -> None:
    """Changing the option should not wait for the next command."""
    device = _device()
    assert await device._send_packets([PACKET])

    device.set_defaults(100, 3200, 0)
    await asyncio.sleep(0.01)

    assert not device.is_connected


async def test_dead_connection_is_replaced_once(establish) -> None:
    """The whole command should be sent again over a new connection."""
    device = _device()
    assert await device._send_packets([PACKET])
    establish.clients[0].error = BleakError("gone")

    assert await device._send_packets([PACKET, PACKET])

    assert establish.await_count == 2
    assert not establish.clients[0].is_connected
    assert len(establish.clients[1].written) == 2
    await device.disconnect()


@pytest.mark.parametrize(
    "error", [BleakError("no"), TimeoutError(), OSError("no"), RuntimeError("no")]
)
async def test_failed_connection_is_not_repeated(establish, error) -> None:
    """A light that cannot be reached should fail the command."""
    establish.queue.append(error)
    device = _device()

    assert not await device._send_packets([PACKET])
    assert establish.await_count == 1
    assert not device.is_connected


async def test_failed_write_on_new_connection_closes_it(establish) -> None:
    """A fresh connection that fails should be released, not retried."""
    establish.queue.append(FakeClient(BleakError("no")))
    device = _device()

    assert not await device._send_packets([PACKET])
    assert establish.await_count == 1
    assert not establish.clients[0].is_connected


async def test_connecting_gives_up_after_timeout() -> None:
    """An unpowered light must not block commands forever."""

    async def _never(*_args, **_kwargs):
        await asyncio.Event().wait()

    device = _device()
    with (
        patch(f"{MODULE}.establish_connection", new=_never),
        patch(f"{MODULE}.CONNECT_TIMEOUT", 0.01),
    ):
        assert not await device._send_packets([PACKET])


async def test_dropped_connection_notifies_and_reconnects(establish) -> None:
    """A light that loses power should be noticed, and work again afterwards."""
    device = _device()
    listener = Mock()
    remove = device.add_listener(listener)
    assert not device.recently_reached

    assert await device._send_packets([PACKET])
    assert listener.call_count == 1
    establish.clients[0].drop()

    assert listener.call_count == 2
    assert not device.is_connected
    assert device.recently_reached
    assert device._disconnect_timer is None

    remove()
    assert await device._send_packets([PACKET])
    assert listener.call_count == 2
    # A late report about the old connection must not close the new one.
    establish.clients[0].drop()
    assert device.is_connected
    await device.disconnect()


async def test_commands_do_not_overlap(establish) -> None:
    """Packets of two commands should not be mixed."""
    device = _device()
    other = [0x78, 0x81, 0x01, 0x02, 0xFC]

    assert all(
        await asyncio.gather(
            device._send_packets([PACKET, PACKET]),
            device._send_packets([other, other]),
        )
    )

    assert establish.await_count == 1
    assert establish.clients[0].written == [bytes(p) for p in (PACKET, PACKET, other, other)]
    await device.disconnect()


async def test_cancelled_command_still_releases_connection(establish) -> None:
    """A cancelled command must not keep the light connected forever."""
    device = _device(disconnect_after=0.01)
    assert await device._send_packets([PACKET])
    started = asyncio.Event()

    async def _hang(*_args, **_kwargs):
        started.set()
        await asyncio.Event().wait()

    establish.clients[0].write_gatt_char = _hang
    task = asyncio.create_task(device._send_packets([PACKET]))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.05)

    assert not device.is_connected


async def test_removed_while_connecting_does_not_stay_connected() -> None:
    """Unloading during a connection attempt should not leak the connection."""
    started = asyncio.Event()
    release = asyncio.Event()
    client = FakeClient()

    async def _establish(*_args, **_kwargs):
        started.set()
        await release.wait()
        return client

    device = _device()
    with patch(f"{MODULE}.establish_connection", new=_establish):
        task = asyncio.create_task(device._send_packets([PACKET]))
        await started.wait()
        await device.disconnect()
        release.set()
        assert not await task

    assert not client.is_connected
    assert client.written == []
    assert device._disconnect_timer is None


async def test_connects_through_newest_bluetooth_device(establish) -> None:
    """Home Assistant's freshest device should be used, also for retries."""
    fresh = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="NEEWER-RGB660")
    callback = Mock(return_value=fresh)
    device = _device(ble_device_callback=callback)

    assert await device._send_packets([PACKET])
    assert establish.await_args.args[1] is fresh
    assert establish.await_args.kwargs["ble_device_callback"] is callback

    # Not heard at the moment: fall back to the last known device.
    establish.clients[0].drop()
    callback.return_value = None
    assert await device._send_packets([PACKET])
    assert establish.await_args.args[1] is fresh
    await device.disconnect()
