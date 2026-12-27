# SPDX-License-Identifier: Apache-2.0
"""`sim_audit`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.tools.schemas.common import Schema, schema

#: `sim_audit`'s checks and bounds.
AUDIT_CHECKS = ("all", "native", "web")
AUDIT_MIN_TARGET = (8, 96)
AUDIT_FINDINGS = (1, 200)
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Find layout glitches and accessibility problems on the screen now, measured rather than looked for. Native, "
    "from the element tree (any device): controls smaller than min_target points, controls overlapping each "
    "other, off the screen or covered by a bar or the keyboard, controls with no label, text read as cut short. "
    "Web (an inspectable web view, as sim_web reads it): text clamped or ellipsized with content hidden "
    "(scrollHeight > clientHeight), content wider than the viewport, controls another element covers at their "
    "middle, controls under min_target CSS pixels, fixed elements outside the viewport, unlabeled controls. Each "
    "finding has its ref (a snapshot ref, or the element's CSS path and a tap point), kind, severity and what was "
    "measured; return_image also shows a screenshot with each finding outlined and numbered.",
    schema(
        {
            "checks": {
                "type": "string",
                "enum": list(AUDIT_CHECKS),
                "description": "native, web, or all (default)",
            },
            "min_target": {
                "type": "integer",
                "minimum": AUDIT_MIN_TARGET[0],
                "maximum": AUDIT_MIN_TARGET[1],
                "description": "the smallest a control may be, in points or CSS pixels (default 44; 48 on Android)",
            },
            "page": {
                "type": "string",
                "maxLength": 200,
                "description": "the page whose web content is checked, as sim_web takes it (default: the app in "
                "front's)",
            },
            "max_findings": {
                "type": "integer",
                "minimum": AUDIT_FINDINGS[0],
                "maximum": AUDIT_FINDINGS[1],
                "description": "the most findings listed (default 50)",
            },
            "return_image": {
                "type": "boolean",
                "description": "also show a screenshot with each finding outlined and numbered",
            },
        }
    ),
)
