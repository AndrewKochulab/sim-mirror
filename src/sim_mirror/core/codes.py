# SPDX-License-Identifier: Apache-2.0
"""Why something an agent or a script asked for was not done, as one word a program can act on.

The sentence beside it says what happened and what to do next, and may be worded anew in any release; the code stays. A
code nobody chose is ``refused``: the sentence says why.
"""

from __future__ import annotations

from typing import Literal, get_args

Code = Literal[
    # The call itself is wrong: an argument missing, malformed or out of bounds. Nothing was done.
    "bad_arguments",
    # There is no tool of that name.
    "no_such_tool",
    # A setting, the host or observe mode keeps it from being done; a person can change that.
    "not_allowed",
    # Another agent works on the device, or started what the call would end.
    "held",
    # The device is busy with a build, a test run or another change.
    "busy",
    # A person is using the device, or has paused agents on it.
    "person",
    # This device, or what shows it, cannot do it.
    "unsupported",
    # There is no device to do it on: none was found, or it cannot be used now.
    "unavailable",
    # Nobody has chosen a device, and none is started unasked: the message names those there are.
    "not_chosen",
    # The device is still starting: the same call works in a moment.
    "not_ready",
    # What the call names is not there: a ref not on screen, a page, a file, a build, a baseline.
    "not_found",
    # What is named is on the screen more than once: say which.
    "several",
    # A step was played, and what it was to bring about did not come: the message says what was there instead.
    "not_met",
    # The screen changed since the snapshot the ref is from: look again.
    "changed",
    # Something is in front of it, so a touch would land on that.
    "covered",
    # The screen could not be read.
    "unreadable",
    # The device, or the program that does it, failed.
    "failed",
    # The device was shut down outside SimMirror.
    "shut_down",
    # A build or a test run was not started, or what it built was not installed.
    "build_refused",
    # Anything else: the message says why.
    "refused",
]
CODES: tuple[Code, ...] = get_args(Code)


def code_of(exc: BaseException, default: Code = "refused") -> Code:
    """The code an exception carries, or `default` when it carries none."""
    found = getattr(exc, "code", None)
    return found if found in CODES else default
