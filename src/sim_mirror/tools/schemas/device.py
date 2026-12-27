# SPDX-License-Identifier: Apache-2.0
"""`sim_device`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.device_settings import SPEED_BOUNDS, WAYPOINTS_MAX
from sim_mirror.platform.simctl import CONTENT_SIZES
from sim_mirror.tools.schemas.common import STEAL, Schema, schema

DEVICE_ACTIONS = (
    "windows",
    "window",
    "info",
    "list",
    "choose",
    "boot",
    "restart",
    "stop",
    "appearance",
    "status_bar",
    "location",
    "clear_location",
    "text_size",
    "contrast",
    "reduce_motion",
    "rotate",
    "health",
    "state",
)
#: What `sim_device state` does with the device's baseline: save the state now as it, or put the device back to it.
BASELINE_ACTIONS = ("save", "reset")
#: The ways `sim_device rotate` turns a simulator, named as the app's interface then lies.
ROTATIONS = ("portrait", "landscape_left", "landscape_right", "upside_down")
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Your iOS Simulator, a real iPhone or iPad, or an Android emulator or phone. info: which device, its state "
    "and how to build for it (does not start it). list: the simulators and connected devices you could use. "
    "choose: switch to one by udid -- your own: other agents keep theirs, and the viewer follows when you are the "
    "only agent here or pass default: true. boot: start it and wait until it is ready; on a real "
    "device, open a session (it is never powered on). restart: shut it down and start it again -- for when its "
    "apps stop answering sim_snapshot, as they can after UI tests; a real device is never restarted: its session "
    "is reconnected; a macOS app is quit and opened again, losing what it had open. stop: end your session on "
    "it and let it go; shutdown: true shuts a simulator or an emulator down too, never a real device. "
    "appearance: light or "
    "dark. status_bar: preset demo (9:41, full signal and battery) or clear. location: latitude and longitude, or "
    "waypoints and a speed in m/s to move along them; clear_location ends it. text_size: size. contrast, "
    "reduce_motion: on. A real device gets back what these changed when it is let go. rotate: turn a simulator "
    "as Simulator.app's Device > Rotate does, or an Android device, to the way the app should lie; it answers "
    "how the app on screen "
    "then lies -- one that runs only upright stays portrait -- and the device stays turned until turned back. "
    "health: whether the device can be seen, read and touched now, each checked on the device -- call it before a "
    "run of steps on a real device, and when it says not ready, tell the person what stands in the way. "
    "state: how the device is now -- orientation, appearance, text size, contrast, reduce motion, status bar, "
    "location, the app in front and the apps running, their permissions (bundle_id adds an app), the input path "
    "touches take, and a system alert in front; baseline: save keeps it as this device's baseline, and every agent "
    "is told at its first call when the device no longer matches it; baseline: reset puts it back.",
    schema(
        {
            "action": {"type": "string", "enum": list(DEVICE_ACTIONS)},
            "udid": {"type": "string", "maxLength": 64},
            "window": {
                "oneOf": [{"type": "integer", "minimum": 1}, {"type": "string", "minLength": 1, "maxLength": 200}],
                "description": "window: a window ID or unique title from sim_device windows, within this app",
            },
            "mode": {"type": "string", "enum": ["light", "dark"]},
            "preset": {"type": "string", "enum": ["demo", "clear"]},
            "latitude": {"type": "number", "minimum": -90, "maximum": 90},
            "longitude": {"type": "number", "minimum": -180, "maximum": 180},
            "waypoints": {
                "type": "array",
                "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                "minItems": 2,
                "maxItems": WAYPOINTS_MAX,
                "description": "[[latitude, longitude], ...] to move along, in order",
            },
            "speed": {"type": "number", "minimum": SPEED_BOUNDS[0], "maximum": SPEED_BOUNDS[1]},
            "size": {"type": "string", "enum": list(CONTENT_SIZES)},
            "on": {"type": "boolean"},
            "shutdown": {"type": "boolean", "description": "stop: shut the simulator down too"},
            "default": {
                "type": "boolean",
                "description": "choose: make it the project's own device too, which the viewer shows and agents "
                "that chose none are given",
            },
            "steal": STEAL,
            "to": {
                "type": "string",
                "enum": list(ROTATIONS),
                "description": "rotate: how the app's interface lies, as its snapshots will say it; landscape_left "
                "has the app's top along the screen's left edge",
            },
            "baseline": {
                "type": "string",
                "enum": list(BASELINE_ACTIONS),
                "description": "state: save the device's state as its baseline, or reset the device to it",
            },
            "bundle_id": {
                "type": "string",
                "maxLength": 255,
                "description": "state: an app whose permissions to read, beside the apps running",
            },
        }
    ),
)
