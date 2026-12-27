# SPDX-License-Identifier: Apache-2.0
"""`sim_app`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.build.checkouts import FOLDER_MAX
from sim_mirror.tools.schemas.common import STEAL, Schema, schema

APP_ACTIONS = ("launch", "terminate", "install", "open_url", "logs", "crashes", "list", "info")
LAUNCH_ARGS_MAX = 20
LOG_SINCE_S = (1, 300)
LOG_LINES = (1, 200)
#: How many of the newest lines a page of the log, or of crashes, passes over.
LOG_SKIP = (0, 5000)
#: How far back crashes are looked for: up to a week.
CRASH_SINCE_S = (1, 604_800)
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Apps on the device. launch or terminate a bundle_id -- launching an app that is already running only brings "
    "it to the front, so give relaunch: true to start it fresh; install a built .app, or an .apk on Android (a "
    "path in a folder you may install from, or DerivedData); open_url; logs: the device log for the last "
    "since_s seconds, for a bundle_id (else errors and faults), optionally filtered, the newest lines of it -- skip "
    "passes over those read already; crashes: how this simulator's apps crashed in the last since_s seconds (default a "
    "day), and where each report is; list: the apps installed, and which run; info: the app installed "
    "under a bundle_id, and for one sim_build_run stamped with its commit (build.stamp_source), whether it is the "
    "code in your folder now. launch, terminate, install and open_url change the device: where one agent drives "
    "it at a time, they are refused while another agent has acted on it in the last 2 minutes.",
    schema(
        {
            "action": {"type": "string", "enum": list(APP_ACTIONS)},
            "bundle_id": {"type": "string"},
            "relaunch": {"type": "boolean"},
            "path": {"type": "string"},
            "url": {"type": "string"},
            "args": {"type": "array", "items": {"type": "string"}, "maxItems": LAUNCH_ARGS_MAX},
            "since_s": {
                "type": "integer",
                "minimum": LOG_SINCE_S[0],
                "maximum": CRASH_SINCE_S[1],
                "description": f"logs: at most {LOG_SINCE_S[1]}; crashes: at most a week",
            },
            "skip": {"type": "integer", "minimum": LOG_SKIP[0], "maximum": LOG_SKIP[1]},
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
