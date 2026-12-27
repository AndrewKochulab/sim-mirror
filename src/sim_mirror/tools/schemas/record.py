# SPDX-License-Identifier: Apache-2.0
"""`sim_record`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.recordings import FPS as RECORDING_FPS
from sim_mirror.core.recordings import LABEL_LENGTH as RECORDING_LABEL_LENGTH
from sim_mirror.core.recordings import MAX_SECONDS as RECORDING_MAX_SECONDS
from sim_mirror.core.recordings import PRESETS as RECORDING_PRESETS
from sim_mirror.core.recordings import QUALITIES as RECORDING_QUALITIES
from sim_mirror.core.recordings import WIDTHS as RECORDING_WIDTHS
from sim_mirror.tools.schemas.common import Schema, schema

#: The tool's description and input schema.
SCHEMA: Schema = (
    "Record the device's screen as an MP4, a GIF or both, each touch drawn where it landed -- for a demo, a bug "
    "report or a pull request. start begins (format, touches, speed, status_bar, width, quality, fps and preset "
    "change the settings for this one; region keeps part of the screen; max_seconds says how long it may run, "
    "label names its file); stop keeps it and answers its files' paths and sizes and how fast the screen sent "
    "pictures, warning when it stuttered -- also after it stopped by itself at its limit -- or, when rendering "
    "takes over a minute, where they will be; status says whether one is under way or still rendering; list gives "
    'those kept and still rendering. For a pull request, start with preset: "pr" -- an MP4 450 wide, about 3 MB '
    'a minute, that GitHub plays inline -- or give also: "pr" to keep that copy beside a full-size one. A GIF '
    "under 10 MB shows inline on GitHub. fps 60 or 120 keeps a short animation smooth.",
    schema(
        {
            "action": {"type": "string", "enum": ["start", "stop", "status", "list"]},
            "format": {"type": "string", "enum": ["mp4", "gif", "both"]},
            "touches": {"type": "boolean", "description": "draw where each touch landed (default: the setting)"},
            "speed": {"type": "string", "enum": ["1", "1.5", "2", "4"], "description": "play faster than it was"},
            "status_bar": {"type": "boolean", "description": "a demo status bar while recording"},
            "width": {
                "type": "integer",
                "minimum": RECORDING_WIDTHS[0],
                "maximum": RECORDING_WIDTHS[1],
                "description": "how wide the MP4 and GIF are, in pixels (default: the settings)",
            },
            "quality": {
                "type": "string",
                "enum": list(RECORDING_QUALITIES),
                "description": "the MP4's bitrate for its size: low is a fraction of high",
            },
            "fps": {
                "type": "integer",
                "enum": list(RECORDING_FPS),
                "description": "on start: frames a second in the MP4 (default: recording.fps)",
            },
            "region": {
                "oneOf": [{"type": "string"}, {"type": "object"}],
                "description": 'on start: keep only this part of the screen: a ref like "e4" or {x, y, w, h} in points',
            },
            "preset": {
                "type": "string",
                "enum": list(RECORDING_PRESETS),
                "description": "pr is an MP4 for a pull request: 450 wide, H.264, medium quality",
            },
            "also": {
                "type": "string",
                "enum": list(RECORDING_PRESETS),
                "description": "on start or stop: also keep a copy as this preset beside the full-size file",
            },
            "max_seconds": {
                "type": "integer",
                "minimum": RECORDING_MAX_SECONDS[0],
                "maximum": RECORDING_MAX_SECONDS[1],
                "description": "on start: stop by itself after this many seconds (default: recording.max_seconds)",
            },
            "label": {
                "type": "string",
                "minLength": 1,
                "maxLength": RECORDING_LABEL_LENGTH,
                "description": "on start: joined into the file name, as letters, digits and dashes; not a path",
            },
            "steal": {
                "type": "boolean",
                "description": "take the device over from another agent driving it, or stop a recording another "
                "agent started; only when the person asked for it",
            },
        }
    ),
)
