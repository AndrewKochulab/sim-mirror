# SPDX-License-Identifier: Apache-2.0
"""`sim_flow`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.flows.read import CHARS_MAX
from sim_mirror.flows.schema import RETRY_MAX, SEEDS
from sim_mirror.tools.schemas.build import BUILD_WAIT_BOUNDS, BUILD_WAIT_S
from sim_mirror.tools.schemas.common import STEAL, Schema, schema
from sim_mirror.tools.schemas.screenshot import SAVE_TO_MAX

FLOW_ACTIONS = ("list", "read", "write", "run", "status", "stop", "result")
FLOW_WAIT_S, FLOW_WAIT_BOUNDS = BUILD_WAIT_S, BUILD_WAIT_BOUNDS
FLOW_TAGS_MAX = 20
FLOW_LINKS_MAX = 20
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Walkthroughs: files (.yaml) with steps and what must be seen, played on your device by a program, with no AI. "
    "list names those in a folder, with their faults; read answers one's text; write checks text and saves it, or "
    "says each fault with its line and saves nothing. run plays a file or a folder and answers with its result, or "
    "with a run_id once wait_s has passed; then status, result (each step of what did not pass; return_image shows "
    "the screen) and stop take the run_id. While it plays, your device takes none of your steps. Results: passed, "
    "failed, flaky (passed when tried again), not judged (nobody can tell; never a pass).",
    schema(
        {
            "action": {"type": "string", "enum": list(FLOW_ACTIONS)},
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": SAVE_TO_MAX,
                "description": "a file, or for list and run a folder too, inside your project",
            },
            "text": {"type": "string", "maxLength": CHARS_MAX, "description": "write: the whole file"},
            "overwrite": {"type": "boolean", "description": "write: replace the walkthrough that is there"},
            "tags": {
                "type": "array",
                "items": {"type": "string", "maxLength": 100},
                "maxItems": FLOW_TAGS_MAX,
                "description": "run: only those with one of these tags",
            },
            "seed": {
                "type": "integer",
                "minimum": SEEDS[0],
                "maximum": SEEDS[1],
                "description": "run: a result's seed, to fill {n} with the same numbers again",
            },
            "retry": {
                "type": "integer",
                "minimum": 0,
                "maximum": RETRY_MAX,
                "description": "run: how often to try again what failed, in place of what each file says",
            },
            "film": {"type": "boolean", "description": "run: keep a film of each (default true)"},
            "may_stay": {
                "type": "boolean",
                "description": "run: files may leave on the device what nothing can take back: pictures in its "
                "library, a push message; only when the person agreed",
            },
            "confirm": {
                "type": "boolean",
                "description": "run: play where agents only observe (agent.observe); only when the person asked for it",
            },
            "open_links": {
                "type": "array",
                "items": {"type": "string", "maxLength": 100},
                "maxItems": FLOW_LINKS_MAX,
                "description": "run: the kinds of links files may open on a real device beside http and https, such as "
                "the app's own: notes. tel, sms, mailto and the like reach somebody; only when the person agreed",
            },
            "steal": STEAL,
            "run_id": {"type": "string", "maxLength": 20},
            "number": {"type": "integer", "minimum": 1, "description": "result: only this one of the run"},
            "return_image": {"type": "boolean", "description": "result: the screen where it did not pass"},
            "wait_s": {"type": "integer", "minimum": FLOW_WAIT_BOUNDS[0], "maximum": FLOW_WAIT_BOUNDS[1]},
        },
        ("action",),
    ),
)
