# SPDX-License-Identifier: Apache-2.0
"""`sim_app`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.build.checkouts import FOLDER_MAX
from sim_mirror.tools.schemas.common import STEAL, Schema, schema

LAUNCH_ARGS_MAX = 20
LOG_SINCE_S = (1, 300)
LOG_LINES = (1, 200)
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Apps on the device. launch or terminate a bundle_id -- launching an app that is already running only brings "
    "it to the front, so give relaunch: true to start it fresh; install a built .app, or an .apk on Android (a "
    "path in a folder you may install from, or DerivedData); open_url; logs: the device log for the last "
    "since_s seconds, for a bundle_id (else errors and faults), optionally filtered; info: the app installed "
    "under a bundle_id, and for one sim_build_run stamped with its commit (build.stamp_source), whether it is the "
    "code in your folder now. launch, terminate, install and open_url change the device: where one agent drives "
    "it at a time, they are refused while another agent has acted on it in the last 2 minutes.",
    schema(
        {
            "action": {"type": "string", "enum": ["launch", "terminate", "install", "open_url", "logs", "info"]},
            "bundle_id": {"type": "string"},
            "relaunch": {"type": "boolean"},
            "path": {"type": "string"},
            "url": {"type": "string"},
            "args": {"type": "array", "items": {"type": "string"}, "maxItems": LAUNCH_ARGS_MAX},
            "since_s": {"type": "integer", "minimum": LOG_SINCE_S[0], "maximum": LOG_SINCE_S[1]},
            "filter": {"type": "string"},
            "lines": {"type": "integer", "minimum": LOG_LINES[0], "maximum": LOG_LINES[1]},
            "folder": {
                "type": "string",
                "maxLength": FOLDER_MAX,
                "description": "info: the checkout to compare the app with (default: the folder builds run in)",
            },
            "steal": STEAL,
        },
        required=("action",),
    ),
)
