# SPDX-License-Identifier: Apache-2.0
"""`sim_act`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.core.actions import MAX_STEPS
from sim_mirror.tools.schemas.common import STEAL, TIMELINE, Schema, schema

#: The tool's description and input schema.
SCHEMA: Schema = (
    "Touch the device: a batch of steps in one call, played in order, each drawn live for anyone watching. "
    f"At most {MAX_STEPS} steps a call: split a longer walkthrough into several calls. "
    'Steps: {"tap": T}, {"long_press": T, "ms": 800}, {"swipe": {"from": T, "direction": "up"}} or {"swipe": '
    '{"from": T, "to": [x, y]}}, each with an optional "ms": 300, {"drag": {"path": [[x, y], ...], "ms": 600}}, '
    '{"pinch": T, "scale": 2} (two fingers around T: above 1 spreads them, zooming in; below 1, from 0.2 to 5, '
    'brings them together; optional "ms": 400; on a simulator or an Android device with scrcpy), '
    '{"type": "Groceries", "into": T, "clear": true, "submit": true} (the words to type are the value of "type"; '
    'typing adds to what a field already holds, "clear": true replaces it), {"press": "home" | "lock" | "return" '
    '| "back" | "delete" | "w" ...} -- back, app_switch and the volume on Android --, {"keys": "cmd+shift+t '
    'alt+left"} (chords, space-separated), {"pause": ms}. {"tap": T, "count": 2} double-taps or double-clicks. '
    '{"press": T, "hold_ms": 400, "capture": true} holds a finger on T, takes the pressed picture before lifting '
    'it, and answers with it, the element at rest beside it pressed, and how much changed ("capture": {"frames": '
    '3, "interval_ms": 100, "width": 600} for more; a simulator or Android). '
    '"modifiers": ["command", "shift", "option", "control"] (cmd, alt, ctrl too) on press -- {"press": "w", '
    '"modifiers": ["command"]} -- and, on a macOS app, on tap, long_press, drag, right_click, hover and scroll. '
    'A macOS app also takes {"tap": T, "button": "secondary" | "middle"}, {"right_click": T, "item": "Copy"}, '
    '{"hover": T}, {"scroll": {"at": T, "dx": 0, "dy": 200}} and {"menu": ["File", "Save"]}; a touch screen '
    "has no button, hover or held modifier: those are refused. A key a step "
    'does not take is refused, inside a swipe or a drag too. T is a ref like "e4", a point [x, y], or a '
    'whole name on the screen as it is then: {"button": "Save"}, {"field": "Title"}, {"text": "Milk"}, {"id": '
    '"save-note"}. Two that match are refused and both listed: say which with "in", words of the row or dialog it '
    'stands in ({"button": "Delete", "in": "Milk"}), or with "near". {"scroll_to": {"row": "Berlin"}} scrolls until '
    'that is on the screen, down to the end and then up ("way": "up", "left" or "right" to look there first; "in" is '
    'the list to scroll). "expect" beside any step, or as a step of its own, is what must come of it, one check or a '
    'list: {"see": N}, {"gone": N}, {"on": N}, {"off": N}, {"disabled": N}, {"count": 3, "of": N} or {"value": '
    '"Milk", "of": N}, each with "within": "3s" (default 5s); N is a whole name on the screen, such as "Saved" or '
    '{"button": "Save"}. The step goes on as soon as all of them hold; one that does not come fails the step and says '
    "what was there instead: better than a pause and a guess. A pause is "
    "up to 30000 ms, and a call's pauses up to 120000 in all; every step is checked before any plays. wait after "
    'the steps: {"for": X}, {"gone": X}, {"stable": {"for": X, "ms": 3000}} (X on screen for all of that time) or '
    '{"settle_ms": 400} for an animation, with "timeout_ms" up to 120000 (default 5000). X is text found in a '
    'label or value ignoring case -- "Locked" also finds Unlocked -- or {"exact": "Locked"} for the whole label or '
    'value, {"regex": "^Lock"}, or {"text": "Locked", "case": true}. A wait only reads: other agents may act '
    "during it. Waits over 60 s need a client that allows tool calls that long. Answers ok/error per step with "
    "+ms since the call began, the read that saw what the wait looked for as ms after the last step -- this "
    "Mac's clock, not the device's -- then what changed on screen; a failed step or a wait not met is an error. "
    "A touch reads the screen again first when it may have changed out of sight -- a pause, a snapshot older "
    "than 2 s, another agent -- and refuses a ref that moved or changed: call sim_snapshot, or pass allow_stale: "
    "true. Where one agent drives a device at a time (device.exclusive: every device, by default), another "
    "agent's call is refused while it has acted in the last 2 minutes. Where agents only observe, "
    "a tap or typing on something like Delete, Save or Sign out or on a switch, a sideways swipe on a list row, or "
    "submit where such a button is, is refused: pass confirm: true only when the person asked for exactly that. "
    "timeline: true adds, under each step, the app's log lines, crash reports and web console lines that came "
    "while it ran.",
    schema(
        {
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_STEPS,
                "items": {"type": "object"},
                "description": "One operation per step. Refs must come from this session's screen. Completed "
                "steps stay done if a later step fails; inspect the result before retrying.",
                "examples": [
                    [{"tap": "e4"}],
                    [{"tap": {"button": "Save"}}],
                    [{"type": "Milk", "into": "e7", "clear": True}],
                    [{"tap": "e4", "count": 2}],
                    [{"press": "w", "modifiers": ["command"]}],
                    [{"press": "e4", "hold_ms": 400, "capture": True}],
                    [{"tap": {"button": "Save"}, "expect": {"see": "Saved", "within": "3s"}}],
                ],
            },
            "wait": {
                "type": "object",
                "description": "Wait after the steps; a wait failure does not undo them. Exact text avoids "
                "substring ambiguity; settling alone does not prove the requested outcome.",
                "examples": [{"for": {"exact": "Saved"}}, {"gone": "Loading"}, {"settle_ms": 400}],
            },
            "snapshot": {"type": "string", "enum": ["diff", "full", "none"]},
            "confirm": {
                "type": "boolean",
                "description": "this call may touch what observe mode keeps agents off (agent.observe)",
            },
            "allow_stale": {
                "type": "boolean",
                "description": "touch refs as your last snapshot has them, without reading the screen again when "
                "it may have changed since",
            },
            "steal": STEAL,
            "timeline": TIMELINE,
        },
        required=("steps",),
    ),
)
