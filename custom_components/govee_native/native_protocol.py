"""Model-gated native frames; no assumptions based on an advertising name.

Masked ceiling-light protocol adapted from lasswellt/govee-homeassistant.
See THIRD_PARTY_NOTICES.md for attribution and the MIT license.

LOCAL PATCH (Max, 2026-12-03): experimental H70A1 Bluetooth support.
Maintained in the andriensis/govee_native fork on top of upstream releases.
"""
from .const import COLOR, ON_OFF, RANGE, SEGMENT, TOGGLE
from .h6199 import control_frames as h6199_frames, frame
from .capabilities import MASKED_RING_MODELS
from .h617a_scenes import H617A_SCENES

BLE_MODELS = {"H6199", "H1270", "H70A1", "H617A"}

# LOCAL PATCH: H617A (Bluetooth-only RGBIC strip), power/brightness/colour.
# If brightness 100% looks dim, the strip wants 0..255: set this to 255.
H617A_BRIGHTNESS_MAX = 100

# H70A1 Outdoor Strip Light Pro: 15 colour segments plus warm/cool white LEDs.
# Uses the generic Govee 0x33 frame family (same as H1270), 2-byte segment mask.
H70A1_SEGMENTS = 15
# If brightness 50% looks almost full, the strip wants 0..255: set this to 255.
H70A1_BRIGHTNESS_MAX = 100

# Snapshots replayed over Bluetooth, captured from the Govee Home app
# (2026-12-03). Matched by the snapshot's name in the Govee account.
# The app's own leading brightness frame is left out so brightness stays
# under Home Assistant's control.
H70A1_SNAPSHOTS = {
    "natale": [
        "a3000107020326000000040201994b03801414d4",
        "a3010300140500c81e00ff00ffff0000ff000066",
        "a302c81e0000800000800023000205030201ffac",
        "a3036503d1141401ea1404ff3f420781ffff7f97",
        "a30400ff0000000080000080012300020603027f",
        "a30501ff6503d1141401ea1404ff0000ff5d074e",
        "a3ffffffff8b00ff0000800000800100000000d6",
        "33050492130000000000000000000000000000b3",
    ],
    "halloween": [
        "a3000103018306fff5000500ffffff0500ffe9c6",
        "a301ff0500ffffff0500ffe9d90500fff8ff0696",
        "a3ff0004ff1e00ff5a00ff3200ff780000000056",
        "3305046e0000000000000000000000000000005c",
    ],
}


def control_frames(device, kind, instance, value):
    if device.sku.upper() == "H6199":
        return h6199_frames(device, kind, instance, value)
    if device.sku.upper() in MASKED_RING_MODELS:
        if device.sku.upper() == "H1252" and kind == TOGGLE and instance in ("nativeMainPanel", "nativeRing", "mainLightToggle", "backgroundLightToggle"):
            return [frame(0x33, 0x30, 0 if instance in ("nativeMainPanel", "mainLightToggle") else 1, int(bool(value)))]
        if kind == SEGMENT and instance in ("segmentedColorRgb", "segmentedBrightness"):
            indices = value["segment"]
            if not indices or any(type(i) is not int or not 0 <= i < 16 for i in indices):
                raise ValueError("Ring segments must be 0..15")
            mask = sum(1 << i for i in set(indices))
            return masked_frame(instance, value, mask)
        if kind == "govee_native.zone" and instance in ("mainPanel", "ring"):
            mask = 1 << 16 if instance == "mainPanel" else 0xFFFF
            return masked_frame(value["instance"], value, mask)
    if device.sku.upper() == "H1270":
        if kind == ON_OFF and instance == "powerSwitch":
            return [frame(0x33, 1, int(bool(value)))]
        if kind == RANGE and instance == "brightness":
            return [frame(0x33, 4, round(value * 255 / 100))]
        if kind == COLOR and instance == "colorRgb":
            return [frame(0x33, 5, 0x15, 1, value >> 16 & 255, value >> 8 & 255, value & 255,
                          0, 0, 0, 0, 0, 0xFF, 0x7F)]
    if device.sku.upper() == "H617A":
        if instance == "lightScene":
            for code, frames in H617A_SCENES.values():
                if code == value:
                    return [bytes.fromhex(f) for f in frames]
            return None
        if kind == ON_OFF and instance == "powerSwitch":
            return [frame(0x33, 1, int(bool(value)))]
        if kind == RANGE and instance == "brightness":
            level = max(1, min(100, round(value)))
            return [frame(0x33, 4, round(level * H617A_BRIGHTNESS_MAX / 100))]
        if kind == COLOR and instance == "colorRgb":
            return [frame(0x33, 5, 0x15, 1, value >> 16 & 255, value >> 8 & 255, value & 255,
                          0, 0, 0, 0, 0, 0xFF, 0x7F)]
    if device.sku.upper() == "H70A1":
        return h70a1_frames(device, kind, instance, value)
    return None


def h70a1_frames(device, kind, instance, value):
    """Return None for anything not covered, so other transports handle it."""
    if instance == "snapshot":
        for label, item in getattr(device, "scene_labels", {}).items():
            if item.get("instance") == "snapshot" and item.get("value") == value:
                name = label.split(":", 1)[-1].strip().lower()
                frames = H70A1_SNAPSHOTS.get(name)
                return [bytes.fromhex(f) for f in frames] if frames else None
        return None
    full = (1 << H70A1_SEGMENTS) - 1
    if kind == ON_OFF and instance == "powerSwitch":
        return [frame(0x33, 1, int(bool(value)))]
    if kind == RANGE and instance == "brightness":
        level = max(1, min(100, round(value)))
        return [frame(0x33, 4, round(level * H70A1_BRIGHTNESS_MAX / 100))]
    if kind == COLOR and instance == "colorRgb":
        return [_h70a1_rgb(value, full)]
    if kind == COLOR and instance == "colorTemperatureK":
        return [_h70a1_kelvin(int(value), full)]
    if kind == SEGMENT and instance == "segmentedColorRgb":
        indices = value["segment"]
        if not indices or any(type(i) is not int or not 0 <= i < H70A1_SEGMENTS for i in indices):
            raise ValueError("H70A1 segments must be 0..14")
        return [_h70a1_rgb(value["rgb"], sum(1 << i for i in set(indices)))]
    return None


def _h70a1_rgb(rgb, mask):
    return frame(0x33, 5, 0x15, 1, rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255,
                 0, 0, 0, 0, 0, mask & 255, mask >> 8 & 255)


def _h70a1_kelvin(kelvin, mask):
    from homeassistant.util.color import color_temperature_to_rgb
    r, g, b = (round(c) for c in color_temperature_to_rgb(kelvin))
    return frame(0x33, 5, 0x15, 1, 255, 255, 255, kelvin >> 8 & 255, kelvin & 255,
                 r, g, b, mask & 255, mask >> 8 & 255)


def masked_frame(instance, value, mask):
    if instance == "segmentedBrightness":
        return [frame(0x33, 5, 0x15, 2, value["brightness"], mask & 255, mask >> 8 & 255, mask >> 16 & 255)]
    if instance == "segmentedColorTemperature":
        from homeassistant.util.color import color_temperature_to_rgb
        kelvin = value["kelvin"]
        white = [round(c) for c in color_temperature_to_rgb(kelvin)]
        return [frame(0x33, 5, 0x15, 1, 255, 255, 255, kelvin >> 8, kelvin & 255,
                      *white, mask & 255, mask >> 8 & 255, mask >> 16 & 255)]
    rgb = value["rgb"]
    return [frame(0x33, 5, 0x15, 1, rgb >> 16 & 255, rgb >> 8 & 255, rgb & 255,
                  0, 0, 0, 0, 0, mask & 255, mask >> 8 & 255, mask >> 16 & 255)]
