from custom_components.govee_native.capabilities import add_model_capabilities
from custom_components.govee_native.const import COLOR, ON_OFF, RANGE
from custom_components.govee_native.h6199 import valid_frame
from custom_components.govee_native.native_protocol import BLE_MODELS, control_frames
from conftest import make_device


def test_h617a_gets_local_controls():
    device = make_device()
    device.sku = "H617A"
    device.capabilities.clear()
    add_model_capabilities(device)
    assert "H617A" in BLE_MODELS
    for kind, instance, value, head in (
        (ON_OFF, "powerSwitch", 1, "330101"),
        (RANGE, "brightness", 50, "330432"),
        (COLOR, "colorRgb", 0xFF2014, "33051501ff2014"),
    ):
        device.validate(kind, instance, value)
        [data] = control_frames(device, kind, instance, value)
        assert valid_frame(data) and data.hex().startswith(head)


def test_h617a_scenes_send_valid_frames():
    device = make_device()
    device.sku = "H617A"
    device.capabilities.clear()
    device.scene_labels.clear()
    add_model_capabilities(device)
    assert len(device.scene_labels) > 50
    for scene in device.scene_labels.values():
        device.validate(scene["type"], scene["instance"], scene["value"])
        frames = control_frames(device, scene["type"], scene["instance"], scene["value"])
        assert all(valid_frame(f) for f in frames)
        assert frames[-1].hex().startswith("330504")
        if len(frames) > 1:
            assert frames[0].hex().startswith("a30001") and frames[-2].hex().startswith("a3ff")


async def test_h617a_keepalive_holds_link_and_commands_work_without_advertisement():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, patch
    from custom_components.govee_native import bluetooth as module
    from custom_components.govee_native.h6199 import frame

    class Client:
        is_connected = True
        services = SimpleNamespace(get_characteristic=lambda uuid: SimpleNamespace(properties=["write"]))
        write_gatt_char = AsyncMock()
        disconnect = AsyncMock()

    client = Client()
    device = SimpleNamespace(device_id="id", sku="H617A", name="strip", app_data={})
    hass = SimpleNamespace(async_create_background_task=lambda coro, name: asyncio.create_task(coro))
    ble = module.GoveeBluetooth(hass, {"id": "AA:BB:CC:DD:EE:FF"})
    with patch.object(module.bluetooth, "async_address_present", return_value=True) as present, \
         patch.object(module.bluetooth, "async_ble_device_from_address", return_value=object()) as lookup, \
         patch.object(module, "async_supports_encryption", new_callable=AsyncMock, return_value=False), \
         patch.object(module, "establish_connection", new_callable=AsyncMock, return_value=client) as connect, \
         patch.object(module, "KEEPALIVE_SECONDS", 0.01):
        ble.start_keepalive([device])
        await asyncio.sleep(0.2)
        assert client.write_gatt_char.await_count > 2
        # Connected strips stop advertising; commands must still go out.
        present.return_value = False
        lookup.return_value = None
        assert ble.available(device)
        assert await ble.async_write(device, [frame(0x33, 1, 1)])
        connect.assert_awaited_once()
        await ble.async_stop()
        client.disconnect.assert_awaited_once()
    assert not ble._keepers
