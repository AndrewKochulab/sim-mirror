# SPDX-License-Identifier: Apache-2.0
"""`sim_screenshot`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.pressed import HOLD_BOUNDS as PRESS_HOLD_MS
from sim_mirror.tools.schemas.common import STEAL, Schema, schema

#: The longest file name or path a screenshot is saved to.
SAVE_TO_MAX = 1024
#: The tool's description and input schema.
SCHEMA: Schema = (
    "A JPEG of the screen, or a region ({view: ref} for exact bounds, a ref for context, or {x, y, w, h} in "
    "points). frames > 1 takes that many, "
    "interval_ms apart, to see an animation. Costs far more than sim_snapshot: use it to check how something "
    "looks. save_to also writes it to a file -- with return_image: false, only the file -- for evidence. press: T "
    "takes the pictures while a finger is held on T for hold_ms, to see its pressed state.",
    schema(
        {
            "width": {"type": "integer", "minimum": 160, "maximum": 1200},
            "region": {"oneOf": [{"type": "string"}, {"type": "object"}]},
            "frames": {"type": "integer", "minimum": 1, "maximum": 6},
            "interval_ms": {"type": "integer", "minimum": 50, "maximum": 2000},
            "save_to": {
                "type": "string",
                "minLength": 1,
                "maxLength": SAVE_TO_MAX,
                "description": "a file name or path in your folder, another checkout of its repository, or the "
                "recording folder; .jpg (default) or "
                ".png; numbered -1, -2 ... with frames > 1",
            },
            "return_image": {"type": "boolean", "description": "false sends no image, only where it was saved"},
            "press": {
                "oneOf": [{"type": "string"}, {"type": "array"}],
                "description": "a ref or a point [x, y] to hold a finger on while the pictures are taken: its "
                "pressed state; drives the device, as sim_act does",
            },
            "hold_ms": {
                "type": "integer",
                "minimum": PRESS_HOLD_MS[0],
                "maximum": PRESS_HOLD_MS[1],
                "description": "with press: how long the finger is down before the first picture (default 300)",
            },
            "confirm": {
                "type": "boolean",
                "description": "with press: it may touch what observe mode keeps agents off (agent.observe)",
            },
            "steal": STEAL,
        }
    ),
)
