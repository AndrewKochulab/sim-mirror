# SPDX-License-Identifier: Apache-2.0
"""What the tools' schemas share: the shape of one, and the arguments several tools take."""

from __future__ import annotations

from typing import Any

from sim_mirror.core.lanes import LANE_MAX, LANE_PATTERN

#: A tool's description, and its input schema.
Schema = tuple[str, dict[str, Any]]

#: What `steal` says in each tool that changes the device (`core.drivers`).
STEAL: dict[str, Any] = {
    "type": "boolean",
    "description": "take the device over from another agent that has driven it in the last 2 minutes; only when the "
    "person asked for it",
}
#: A part of the screen, as `sim_screenshot`'s region names it.
REGION: dict[str, Any] = {"oneOf": [{"type": "string"}, {"type": "object"}]}
#: What `lane` says in every tool (`core.lanes`).
LANE: dict[str, Any] = {
    "type": "string",
    "minLength": 1,
    "maxLength": LANE_MAX,
    "pattern": LANE_PATTERN,
    "description": "a name of your own, such as lane-a, when several agents share this connection: each passes its "
    "own on every call and gets a device, folder and snapshots of its own",
}


def schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    """A tool's input schema: these properties -- and `lane`, which every tool takes -- and nothing else."""
    return {
        "type": "object",
        "properties": {**properties, "lane": LANE},
        "required": list(required),
        "additionalProperties": False,
    }


#: `sim_act`'s and `sim_motion`'s timeline: what the app logged, crashed with or printed to a web console during each
#: step (`core.timeline`).
TIMELINE: dict[str, Any] = {
    "oneOf": [{"type": "boolean"}, {"type": "object"}],
    "description": "true, or {bundle_id, filter, max_lines}: under each step, the app's log lines, crash reports and "
    "web console lines that came while it ran, by time -- the app last launched here unless bundle_id names one; "
    "filter keeps lines containing it",
}
