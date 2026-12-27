# SPDX-License-Identifier: Apache-2.0
"""`sim_test`: its bounds, its description and its input schema."""

from __future__ import annotations

from typing import Any

from sim_mirror.build.destination import KEYS as DESTINATION_KEYS
from sim_mirror.build.destination import TEXT_MAX as DESTINATION_TEXT_MAX
from sim_mirror.build.run_options import CHECKERS, LANGUAGE, REGION, UNTIL_FAILURE_BOUNDS
from sim_mirror.build.runner import TEST_ID_MAX, TESTS_MAX
from sim_mirror.tools.schemas.build import BUILD_PROPERTIES, NAME
from sim_mirror.tools.schemas.common import Schema, schema

#: How many extra goes a failing test may be given. Bounded low: each one runs the test again, and a test that needs
#: four attempts has told you what you needed to know by the second.
TEST_RETRIES_BOUNDS = (0, 3)
_TEST_IDS = {
    "type": "array",
    "items": {"type": "string", "maxLength": TEST_ID_MAX},
    "maxItems": TESTS_MAX,
    "description": "tests as a failure names them: AppTests, AppTests/LoginTests or AppTests/LoginTests/testLogin",
}
_DESTINATION_TEXT: dict[str, Any] = {"type": "string", "maxLength": DESTINATION_TEXT_MAX}
_DESTINATION = {
    "type": "object",
    "properties": {key: _DESTINATION_TEXT for key in sorted(DESTINATION_KEYS)},
    "additionalProperties": False,
    "description": 'another simulator on this Mac: {"name": "iPhone 17"} or {"udid": ...}, with "runtime": '
    '"iOS 26.5" to choose between simulators of one name; for an Android device, another one running here',
}
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Run the scheme's tests (unit and UI; an Android project's instrumented tests) on your device, or on another "
    "one with destination. Answers with the "
    "counts and each failure where it happened, named as only_testing takes it back -- or, when the tests do not "
    "build, with the compile errors. While they run your device takes no sim_act steps. A test that fails, is "
    "retried and then passes is reported as flaky: worth knowing before you treat a green run as a fix. "
    "coverage, checker, until_failure, language and region are Xcode's: an Android project's tests take none.",
    schema(
        {
            **BUILD_PROPERTIES,
            "only_testing": _TEST_IDS,
            "skip_testing": _TEST_IDS,
            "test_plan": {
                **NAME,
                "description": "one of the scheme's test plans; leave out to run what the scheme runs by default",
            },
            "retries": {
                "type": "integer",
                "minimum": TEST_RETRIES_BOUNDS[0],
                "maximum": TEST_RETRIES_BOUNDS[1],
                "description": "more goes for a failing test",
            },
            "until_failure": {
                "type": "integer",
                "minimum": UNTIL_FAILURE_BOUNDS[0],
                "maximum": UNTIL_FAILURE_BOUNDS[1],
                "description": "run each test again until it fails, at most this many times: for one that fails now "
                "and then. Name it with only_testing. Not with retries",
            },
            "coverage": {
                "type": "boolean",
                "description": "also say how much of the app's code ran, and how that changed since the same tests ran "
                "before",
            },
            "checker": {
                "type": "string",
                "enum": list(CHECKERS),
                "description": "build and run with a checker: memory (used after it was freed, or past its end) or "
                "threads (data races; not on a real device). Slower, and the app is built anew",
            },
            "language": {
                "type": "string",
                "pattern": LANGUAGE,
                "description": "the language the tests run in, such as de or zh-Hans",
            },
            "region": {
                "type": "string",
                "pattern": REGION,
                "description": "the region they run in, such as DE",
            },
            "destination": _DESTINATION,
        }
    ),
)
