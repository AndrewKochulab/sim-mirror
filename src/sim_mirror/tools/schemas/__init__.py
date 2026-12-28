# SPDX-License-Identifier: Apache-2.0
"""Every agent tool's description and input schema, and the instructions an MCP client is given -- the one catalogue.

Each tool has a file of its own here, with its bounds; `common` holds what several share, `instructions` what a client
is told of using them together. All of it is importable from this package.

The tool names are part of SimMirror's public surface: an agent's prompts, a plugin's skill and a host's permissions
name them. `scripts/gen_docs.py` writes `docs/reference/tools.md` from here.
"""

from __future__ import annotations

from sim_mirror.tools.schemas import (
    act,
    app,
    audit,
    build,
    compare,
    device,
    flow,
    matrix,
    motion,
    record,
    screenshot,
    snapshot,
    test,
    web,
)
from sim_mirror.tools.schemas.app import APP_ACTIONS, CRASH_SINCE_S, LAUNCH_ARGS_MAX, LOG_LINES, LOG_SINCE_S, LOG_SKIP
from sim_mirror.tools.schemas.audit import AUDIT_CHECKS, AUDIT_FINDINGS, AUDIT_MIN_TARGET
from sim_mirror.tools.schemas.build import BUILD_WAIT_BOUNDS, BUILD_WAIT_S
from sim_mirror.tools.schemas.common import Schema, schema
from sim_mirror.tools.schemas.compare import COMPARE_MASKS_MAX, COMPARE_SCALE, COMPARE_WIDTH
from sim_mirror.tools.schemas.device import BASELINE_ACTIONS, DEVICE_ACTIONS, ROTATIONS
from sim_mirror.tools.schemas.flow import FLOW_ACTIONS, FLOW_TAGS_MAX, FLOW_WAIT_BOUNDS, FLOW_WAIT_S
from sim_mirror.tools.schemas.instructions import BUILD_INSTRUCTIONS, LOOK_AND_ACT, SHELL_INSTRUCTIONS
from sim_mirror.tools.schemas.matrix import (
    MATRIX_AXIS_MAX,
    MATRIX_CELLS_MAX,
    MATRIX_DEVICES_MAX,
    MATRIX_MAX_S,
    MATRIX_WIDTH,
)
from sim_mirror.tools.schemas.motion import (
    MOTION_BEFORE_MS,
    MOTION_FPS,
    MOTION_IGNORE_MAX,
    MOTION_MAX_MS,
    MOTION_SETTLE_MS,
    MOTION_TRACK_MAX,
    MOTION_WIDTH,
)
from sim_mirror.tools.schemas.screenshot import SAVE_TO_MAX
from sim_mirror.tools.schemas.test import TEST_RETRIES_BOUNDS
from sim_mirror.tools.schemas.web import (
    WEB_ACTIONS,
    WEB_DEPTH,
    WEB_EXPRESSION_MAX,
    WEB_NODES,
    WEB_PROPERTIES_MAX,
    WEB_SELECTOR_MAX,
    WEB_SINCE_S,
)

__all__ = [
    "APP_ACTIONS",
    "AUDIT_CHECKS",
    "AUDIT_FINDINGS",
    "AUDIT_MIN_TARGET",
    "BASELINE_ACTIONS",
    "BUILD_INSTRUCTIONS",
    "BUILD_WAIT_BOUNDS",
    "BUILD_WAIT_S",
    "COMPARE_MASKS_MAX",
    "COMPARE_SCALE",
    "COMPARE_WIDTH",
    "CRASH_SINCE_S",
    "DEVICE_ACTIONS",
    "FLOW_ACTIONS",
    "FLOW_TAGS_MAX",
    "FLOW_WAIT_BOUNDS",
    "FLOW_WAIT_S",
    "LAUNCH_ARGS_MAX",
    "LOG_LINES",
    "LOG_SINCE_S",
    "LOG_SKIP",
    "LOOK_AND_ACT",
    "MATRIX_AXIS_MAX",
    "MATRIX_CELLS_MAX",
    "MATRIX_DEVICES_MAX",
    "MATRIX_MAX_S",
    "MATRIX_WIDTH",
    "MOTION_BEFORE_MS",
    "MOTION_FPS",
    "MOTION_IGNORE_MAX",
    "MOTION_MAX_MS",
    "MOTION_SETTLE_MS",
    "MOTION_TRACK_MAX",
    "MOTION_WIDTH",
    "ROTATIONS",
    "SAVE_TO_MAX",
    "SCHEMAS",
    "SHELL_INSTRUCTIONS",
    "TEST_RETRIES_BOUNDS",
    "WEB_ACTIONS",
    "WEB_DEPTH",
    "WEB_EXPRESSION_MAX",
    "WEB_NODES",
    "WEB_PROPERTIES_MAX",
    "WEB_SELECTOR_MAX",
    "WEB_SINCE_S",
    "Schema",
    "schema",
]

#: Each tool's description and input schema, by name, in the order a manifest lists them.
SCHEMAS: dict[str, Schema] = {
    "sim_device": device.SCHEMA,
    "sim_snapshot": snapshot.SCHEMA,
    "sim_screenshot": screenshot.SCHEMA,
    "sim_act": act.SCHEMA,
    "sim_app": app.SCHEMA,
    "sim_record": record.SCHEMA,
    "sim_motion": motion.SCHEMA,
    "sim_web": web.SCHEMA,
    "sim_audit": audit.SCHEMA,
    "sim_matrix": matrix.SCHEMA,
    "sim_compare": compare.SCHEMA,
    "sim_flow": flow.SCHEMA,
    "sim_build_run": build.SCHEMA,
    "sim_test": test.SCHEMA,
}
