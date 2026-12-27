# SPDX-License-Identifier: Apache-2.0
"""`sim_matrix`: its bounds, its description and its input schema."""

from __future__ import annotations

from typing import Any

from sim_mirror.core.actions import MAX_STEPS
from sim_mirror.core.recordings import LABEL_LENGTH as RECORDING_LABEL_LENGTH
from sim_mirror.platform.simctl import CONTENT_SIZES
from sim_mirror.tools.schemas.common import REGION, STEAL, Schema, schema
from sim_mirror.tools.schemas.device import ROTATIONS

#: `sim_matrix`'s bounds: cells in all, values on one axis, devices, seconds in all, and each picture's width.
MATRIX_CELLS_MAX = 32
MATRIX_AXIS_MAX = 6
MATRIX_DEVICES_MAX = 4
MATRIX_MAX_S = (30, 600)
MATRIX_WIDTH = (160, 1200)
_SWITCH_VALUES: dict[str, Any] = {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "boolean"}}
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Sweep a screen across the settings that change how it is drawn: the same steps (as sim_act takes them) and "
    "a picture in every combination -- a cell -- of orientation, text_size, appearance, contrast and "
    "reduce_motion values you list, optionally on several devices (UDIDs from sim_device list that no other "
    "agent uses). In each cell the settings are made, relaunch (a bundle id) starts the app fresh, the steps "
    'play, the wait is waited (default {"settle_ms": 500}), the screen is read and a picture taken, of region '
    "if given. Answers per cell: steps ok or failed, the snapshot digest, the saved picture's path, and how "
    "much of the picture differs from the base cell's (cell 1 unless base says; another shape is not compared). "
    f"At most {MATRIX_CELLS_MAX} cells and max_s seconds (default 300); a cell not started in time is skipped. "
    "Every setting is put back as the device had it, however the sweep ends; a setting the device refuses (a "
    "simulator's reduce_motion) ends it. audit: true also runs sim_audit in every cell and counts its findings. "
    "A contact sheet of every cell and the report are kept in the recording folder's matrix folder; "
    "return_image shows the sheet.",
    schema(
        {
            "orientation": {
                "type": "array",
                "minItems": 1,
                "maxItems": len(ROTATIONS),
                "items": {"type": "string", "enum": list(ROTATIONS)},
            },
            "text_size": {
                "type": "array",
                "minItems": 1,
                "maxItems": MATRIX_AXIS_MAX,
                "items": {"type": "string", "enum": list(CONTENT_SIZES)},
            },
            "appearance": {
                "type": "array",
                "minItems": 1,
                "maxItems": 2,
                "items": {"type": "string", "enum": ["light", "dark"]},
            },
            "contrast": {**_SWITCH_VALUES, "description": "increased contrast off, on or both: [false, true]"},
            "reduce_motion": {**_SWITCH_VALUES, "description": "a real device's or an Android device's"},
            "devices": {
                "type": "array",
                "minItems": 1,
                "maxItems": MATRIX_DEVICES_MAX,
                "items": {"type": "string", "maxLength": 64},
                "description": "run every combination on each of these devices, by UDID; default your own",
            },
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_STEPS,
                "items": {"type": "object"},
                "description": "steps to play in every cell, as sim_act takes them, after the settings are made",
            },
            "relaunch": {"type": "string", "description": "the bundle id of an app to start fresh in every cell"},
            "wait": {
                "type": "object",
                "description": "a wait as sim_act takes it, in every cell before the picture",
            },
            "region": {
                **REGION,
                "description": 'the part of the screen to take: a ref, {"view": ref} or {x, y, w, h}',
            },
            "width": {
                "type": "integer",
                "minimum": MATRIX_WIDTH[0],
                "maximum": MATRIX_WIDTH[1],
                "description": "each picture's width in pixels (default 300)",
            },
            "base": {
                "type": "integer",
                "minimum": 1,
                "maximum": MATRIX_CELLS_MAX,
                "description": "the cell every other cell's picture is compared with (default 1)",
            },
            "max_s": {
                "type": "integer",
                "minimum": MATRIX_MAX_S[0],
                "maximum": MATRIX_MAX_S[1],
                "description": "the longest the sweep runs, in seconds (default 300)",
            },
            "label": {
                "type": "string",
                "minLength": 1,
                "maxLength": RECORDING_LABEL_LENGTH,
                "description": "joined into the evidence folder's name, as letters, digits and dashes",
            },
            "return_image": {"type": "boolean", "description": "also show the contact sheet"},
            "audit": {
                "type": "boolean",
                "description": "also run sim_audit's native and web checks in every cell: each cell's findings "
                "counted by severity and kind, the first few listed; findings never fail a cell",
            },
            "confirm": {
                "type": "boolean",
                "description": "this call's steps may touch what observe mode keeps agents off (agent.observe)",
            },
            "allow_stale": {
                "type": "boolean",
                "description": "touch refs as your last snapshot has them, without reading the screen again",
            },
            "steal": STEAL,
        }
    ),
)
