# SPDX-License-Identifier: Apache-2.0
"""`sim_build_run`: its bounds, its description and its input schema."""

from __future__ import annotations

from typing import Any

from sim_mirror.build.checkouts import FOLDER_MAX
from sim_mirror.tools.schemas.common import STEAL, Schema, schema
from sim_mirror.validation import XCODE_NAME_MAX

#: How long a build call waits before answering with its build id; within a relay's own limit for a call.
BUILD_WAIT_S = 120
BUILD_WAIT_BOUNDS = (0, 600)
NAME: dict[str, Any] = {"type": "string", "maxLength": XCODE_NAME_MAX}
BUILD_PROPERTIES: dict[str, Any] = {
    "steal": STEAL,
    "folder": {
        "type": "string",
        "maxLength": FOLDER_MAX,
        "description": "the folder to build: give your working folder when it is another checkout of the project, "
        "such as a git worktree; kept for your later builds, tests, app info and saved screenshots (default: the one "
        "you gave before, else the folder your client works in, else the one SimMirror was started in)",
    },
    "scheme": {**NAME, "description": "needed only when the project has several"},
    "project": {"type": "string", "description": "a .xcodeproj in your folder, when it has several"},
    "workspace": {"type": "string", "description": "a .xcworkspace in your folder, when it has several"},
    "configuration": {**NAME, "description": "the scheme's, as Xcode runs or tests it, unless the settings chose one"},
    "warnings": {"type": "boolean", "description": "list warnings too, not only errors"},
    "catalyst": {
        "type": "boolean",
        "description": "build or test the selected macOS app using the Mac Catalyst destination",
    },
    "wait_s": {"type": "integer", "minimum": BUILD_WAIT_BOUNDS[0], "maximum": BUILD_WAIT_BOUNDS[1]},
    "build_id": {"type": "string", "description": "a run that answered still running: wait for it again"},
}
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Build the app in your folder with xcodebuild for your simulator -- with Gradle for an Android device -- then "
    "install and launch it. Answers ok, or "
    "each error as file:line and message. A build longer than wait_s answers with its build_id: call again with "
    "that build_id to keep waiting.",
    schema(BUILD_PROPERTIES),
)
