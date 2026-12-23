"""Tests for the opt-in iBBQ battery poll."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from bleak.backends.device import BLEDevice
from bleak.exc import BleakCharacteristicNotFoundError
from bluetooth_data_tools import monotonic_time_coarse
from habluetooth import BluetoothServiceInfoBleak

from inkbird_ble.parser import (
    IBBQ_ACCOUNT_VERIFY_UUID,
    IBBQ_BATTERY_COMMAND,
    IBBQ_CREDENTIALS,
    IBBQ_SEEN_RECENTLY,
    IBBQ_SETTINGS_DATA_UUID,
    IBBQ_SETTINGS_RESULT_UUID,
    MIN_BATTERY_POLL_INTERVAL,
    INKBIRDBluetoothDeviceData,
    Model,
)

ADDRESS = "aa:bb:cc:dd:ee:ff"
# Captured from a real iBBQ-4: voltage 6451 of max 6523.
REAL_REPLY = bytes.fromhex("2433197b1900")


def _service_info(age: float = 0.0) -> BluetoothServiceInfoBleak:
    """Return an iBBQ-4 advertisement seen ``age`` seconds ago."""
    return BluetoothServiceInfoBleak(
        name="iBBQ",
        manufacturer_data={
            0: b"\x00\x000\xe2\x83}\xb5\x02\x04\x01\xfa\x00\x04\x01\xfa\x00"
        },
        service_uuids=["0000fff0-0000-1000-8000-00805f9b34fb"],
        address=ADDRESS,
        rssi=-60,
        service_data={},
        source="local",
        device=BLEDevice(name="iBBQ", address=ADDRESS, details={}),
        time=monotonic_time_coarse() - age,
        advertisement=None,
        connectable=True,
        tx_power=0,
        raw=None,
    )


def _mock_client(reply: bytes | None) -> MagicMock:
    """Return a client that answers the battery command with ``reply``."""
    notify: dict[str, Any] = {}
    chars = {
        IBBQ_ACCOUNT_VERIFY_UUID: MagicMock(properties=["write"]),
        IBBQ_SETTINGS_DATA_UUID: MagicMock(properties=["write-without-response"]),
    }

    async def start_notify(_uuid: Any, callback: Any) -> None:
        notify["cb"] = callback

    async def write_gatt_char(char: Any, data: bytes, response: bool) -> None:
        if data == IBBQ_BATTERY_COMMAND and reply is not None:
            notify["cb"](None, bytearray(b"\x23\x00\x00"))  # unrelated frame
            notify["cb"](None, bytearray(reply))

    client = MagicMock(
        start_notify=AsyncMock(side_effect=start_notify),
        stop_notify=AsyncMock(),
        write_gatt_char=AsyncMock(side_effect=write_gatt_char),
        disconnect=AsyncMock(),
    )
    client.services.get_characteristic = chars.get
    return client


def _battery(update: Any) -> Any:
    for key, value in update.entity_values.items():
        if key.key == "battery":
            return value.native_value
    return None


def test_battery_poll_off_by_default() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4)
    service_info = _service_info()
    parser.update(service_info)
    assert parser.poll_needed(service_info, None) is False


def test_battery_poll_only_for_bbq_models() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBS_TH, battery_poll_interval=600)
    assert parser.supports_battery_poll is False
    assert INKBIRDBluetoothDeviceData(Model.IBBQ_4).supports_battery_poll is True


def test_battery_poll_gating() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    fresh = _service_info()
    parser.update(fresh)
    assert parser.poll_needed(fresh, None) is True
    assert parser.poll_needed(fresh, 300) is False
    assert parser.poll_needed(fresh, 601) is True
    # A probe that has gone quiet (switched off) is never connected to.
    stale = _service_info(age=IBBQ_SEEN_RECENTLY + 1)
    assert parser.poll_needed(stale, None) is False


def test_battery_poll_interval_has_a_floor() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=1)
    service_info = _service_info()
    parser.update(service_info)
    assert parser.poll_needed(service_info, MIN_BATTERY_POLL_INTERVAL - 1) is False


@pytest.mark.asyncio
async def test_battery_poll_reads_battery() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    service_info = _service_info()
    parser.update(service_info)
    client = _mock_client(REAL_REPLY)
    with patch("inkbird_ble.parser.establish_connection", return_value=client):
        update = await parser.async_poll(service_info.device)
    assert _battery(update) == 99
    writes = [
        (c.args[1], c.kwargs["response"]) for c in client.write_gatt_char.call_args_list
    ]
    assert writes == [(IBBQ_CREDENTIALS, True), (IBBQ_BATTERY_COMMAND, False)]
    client.start_notify.assert_awaited_once()
    assert client.start_notify.call_args.args[0] == IBBQ_SETTINGS_RESULT_UUID
    client.stop_notify.assert_awaited_once()
    client.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_battery_poll_zero_max_voltage_uses_default() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    service_info = _service_info()
    parser.update(service_info)
    reply = b"\x24" + (3275).to_bytes(2, "little") + b"\x00\x00"
    with patch(
        "inkbird_ble.parser.establish_connection", return_value=_mock_client(reply)
    ):
        update = await parser.async_poll(service_info.device)
    assert _battery(update) == 50


@pytest.mark.asyncio
async def test_battery_poll_no_reply() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    service_info = _service_info()
    parser.update(service_info)
    client = _mock_client(None)
    with (
        patch("inkbird_ble.parser.IBBQ_BATTERY_REPLY_TIMEOUT", 0.05),
        patch("inkbird_ble.parser.establish_connection", return_value=client),
    ):
        update = await parser.async_poll(service_info.device)
    assert _battery(update) is None
    client.stop_notify.assert_awaited_once()
    client.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_battery_poll_missing_characteristic() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    service_info = _service_info()
    parser.update(service_info)
    client = _mock_client(REAL_REPLY)
    client.services.get_characteristic = lambda _uuid: None
    client.clear_cache = AsyncMock()
    with (
        patch("inkbird_ble.parser.establish_connection", return_value=client),
        pytest.raises(BleakCharacteristicNotFoundError),
    ):
        await parser.async_poll(service_info.device)
    client.clear_cache.assert_awaited_once()


@pytest.mark.asyncio
async def test_battery_poll_zero_voltage_is_dropped() -> None:
    parser = INKBIRDBluetoothDeviceData(Model.IBBQ_4, battery_poll_interval=600)
    service_info = _service_info()
    parser.update(service_info)
    # Captured from a real iBBQ-4 on charge: voltage 0 of max 6523.
    reply = bytes.fromhex("2400007b1900")
    with patch(
        "inkbird_ble.parser.establish_connection", return_value=_mock_client(reply)
    ):
        update = await parser.async_poll(service_info.device)
    assert _battery(update) is None
