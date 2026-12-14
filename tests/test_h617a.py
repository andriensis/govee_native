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
