# SPDX-License-Identifier: Apache-2.0
"""`sim_snapshot`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.tools.schemas.common import Schema, schema

#: The tool's description and input schema.
SCHEMA: Schema = (
    "What is on screen as short lines -- one per button, field, text or heading, each with a ref (e4) and where a "
    'tap lands. A line ending "covered by tab bar" (or toolbar, navigation bar, status bar, bar, keyboard) is '
    "under it: a tap there would hit the bar, so scroll it into view first. Cheap: prefer it to a screenshot. mode "
    "diff (default) gives only what changed since you last looked; full gives the whole screen. On a real device "
    "a screen WebDriverAgent is slow to read -- a long list -- is read from its pixels instead, and the snapshot "
    "says so.",
    schema(
        {
            "mode": {"type": "string", "enum": ["diff", "full"]},
            "max_elements": {
                "type": "integer",
                "minimum": 1,
                "maximum": 400,
                "description": "list at most this many lines, in reading order, when the first few are all you "
                "need; the rest are counted, and the screen is read whole either way. Default and most: "
                "agent.snapshot_max_elements (120)",
            },
        }
    ),
)
