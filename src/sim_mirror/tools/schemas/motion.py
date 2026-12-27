# SPDX-License-Identifier: Apache-2.0
"""`sim_motion`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.actions import MAX_STEPS
from sim_mirror.core.recordings import LABEL_LENGTH as RECORDING_LABEL_LENGTH
from sim_mirror.perception.motion.checks import CHECKS_MAX as MOTION_CHECKS_MAX
from sim_mirror.tools.schemas.common import STEAL, TIMELINE, Schema, schema

#: `sim_motion`'s bounds: pictures a second, their width, and the times before, to settle and in all, in milliseconds.
MOTION_FPS = (10, 120)
MOTION_WIDTH = (120, 600)
MOTION_BEFORE_MS = (0, 2000)
MOTION_SETTLE_MS = (100, 5000)
MOTION_MAX_MS = (500, 15000)
MOTION_TRACK_MAX = 4
MOTION_IGNORE_MAX = 8
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Verify motion without watching a recording: play steps (as sim_act takes them) while taking pictures of the "
    "screen up to fps a second, until it holds still for settle_ms, then answer with what moved -- runs of motion, "
    "holds and hitches mid-motion, jumps (a change in one picture with stillness either side), when it settled "
    "-- and each tracked region's path in points: how far, how fast, overshoot, one direction or not. track "
    'names regions to follow ({"header": {"view": "e4"}, "list": {"x": 0, "y": 200, "w": 402, "h": 300}}); '
    '{"ref": "e4"} follows an element by re-reading its bounds as it moves rather than by its pixels. On Android '
    "the app's own frame statistics are read too (app names it; else the app in front), and a host may give "
    "its own. ignore leaves parts out, such as a clock or a caret. expect lists checks, each passed, failed (with "
    "the "
    'picture and time) or not judged: {"max_hitch_ms": 50}, {"min_fps": 50}, {"settles_within_ms": 600}, '
    '{"no_jump": true} or {"no_jump": "header"}, {"responds_within_ms": 100, "region": "button"}, '
    '{"moves_with": ["header", "list"], "tolerance_pt": 2}, {"monotonic": "list", "axis": "y"}, {"returns": '
    '"header"}, {"stays": "bar"}, {"still": "bar", "max_changed_pct": 1}, {"no_layout_shift": "label"} (moved '
    'with no gesture), and from frame timings {"jank_pct": 5}, {"max_frame_ms": 32}, {"max_long_task_ms": 50} '
    "(an Android app's own; web_timings: true measures an inspectable web view's page). "
    "A failed step or a check that failed or was not judged makes the answer an error. A contact sheet and the "
    "report are kept in the recording folder's motion folder; return_image shows the sheet. Pictures come as fast "
    "as the device's screenshots: the answer says how many a second it got. timeline: true adds what the app "
    "logged, crashed with or printed to a web console while each step ran.",
    schema(
        {
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_STEPS,
                "items": {"type": "object"},
                "description": "steps to play while measuring, as sim_act takes them; leave out to measure the "
                "screen as it is",
            },
            "track": {
                "type": "object",
                "maxProperties": MOTION_TRACK_MAX,
                "additionalProperties": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                "description": 'regions to follow, by a name of your own: {"view": "e4"} for an element\'s '
                'bounds then followed by its pixels, {"ref": "e4"} for the element followed by its bounds, read '
                'again as it moves, or {"x", "y", "w", "h"} in points',
            },
            "app": {
                "type": "string",
                "maxLength": 200,
                "description": "the app whose own frame timings to read (an Android package; default: the one in "
                "front)",
            },
            "web_timings": {
                "type": "boolean",
                "description": "also measure the frames of the web view's page in front (or the app's, with "
                "app) through its inspector: requestAnimationFrame intervals, and long tasks and layout shifts "
                "where its engine reports them (Chrome's WebView does; WebKit does not); the page must be "
                "inspectable, as sim_web says",
            },
            "ignore": {
                "type": "array",
                "maxItems": MOTION_IGNORE_MAX,
                "items": {"oneOf": [{"type": "string"}, {"type": "object"}]},
                "description": "parts of the screen that never count as moving, named as track's regions are",
            },
            "expect": {
                "type": "array",
                "maxItems": MOTION_CHECKS_MAX,
                "items": {"type": "object"},
                "description": "checks to judge, each an object naming one check, with its options beside it",
                "examples": [
                    [{"moves_with": ["header", "list"], "tolerance_pt": 2}, {"returns": "header"}],
                    [{"max_hitch_ms": 50}, {"settles_within_ms": 600}, {"no_jump": True}],
                ],
            },
            "fps": {
                "type": "integer",
                "minimum": MOTION_FPS[0],
                "maximum": MOTION_FPS[1],
                "description": "pictures a second to ask for (default 60)",
            },
            "width": {
                "type": "integer",
                "minimum": MOTION_WIDTH[0],
                "maximum": MOTION_WIDTH[1],
                "description": "how wide each picture is, in pixels (default 240): wider is finer, and slower",
            },
            "before_ms": {
                "type": "integer",
                "minimum": MOTION_BEFORE_MS[0],
                "maximum": MOTION_BEFORE_MS[1],
                "description": "pictures taken before the steps play (default 200)",
            },
            "settle_ms": {
                "type": "integer",
                "minimum": MOTION_SETTLE_MS[0],
                "maximum": MOTION_SETTLE_MS[1],
                "description": "how long the screen must hold still after the steps for the capture to end "
                "(default 500)",
            },
            "max_ms": {
                "type": "integer",
                "minimum": MOTION_MAX_MS[0],
                "maximum": MOTION_MAX_MS[1],
                "description": "the longest the capture runs, from its start (default 5000)",
            },
            "label": {
                "type": "string",
                "minLength": 1,
                "maxLength": RECORDING_LABEL_LENGTH,
                "description": "joined into the evidence's file names, as letters, digits and dashes",
            },
            "evidence": {
                "type": "boolean",
                "description": "keep the contact sheet and the report (default true)",
            },
            "return_image": {"type": "boolean", "description": "also show the contact sheet"},
            "confirm": {
                "type": "boolean",
                "description": "this call's steps may touch what observe mode keeps agents off (agent.observe)",
            },
            "allow_stale": {
                "type": "boolean",
                "description": "touch refs as your last snapshot has them, without reading the screen again",
            },
            "steal": STEAL,
            "timeline": TIMELINE,
        }
    ),
)
