# SPDX-License-Identifier: Apache-2.0
"""Which lines of a log are errors of the app's own."""

from __future__ import annotations

import pytest

from sim_mirror.flows.app_errors import SAID_MAX, is_error, short

AT = "2026-12-28 10:00:00.123"


@pytest.mark.parametrize(
    "line",
    [
        f"{AT} E  Notes[412:9c1] [com.example.Notes:sync] could not save",
        f"{AT} F  Notes[412:9c1] a fault",
        f"{AT} E  Notes[412:9c1] (Notes.debug.dylib) [com.example.Notes:sync] could not save",
        f"{AT} E  Notes[412:9c1] (Notes.debug.dylib) could not save",
        f"{AT} F  Notes[412:9c1] (SwiftUICore) [com.apple.runtime-issues:SwiftUI] state changed while drawing",
        f"{AT} 10123  412  433 E Notes: could not save",
        f"{AT}  412  433 F libc: Fatal signal 11",
        f"{AT}+0000 10123  412  433 E Notes: could not save",
        "Dec 28 10:00:00.123 iPhone Notes[412] <Error>: could not save",
        "Dec 28 10:00:00.123 iPhone Notes(Notes)[412] <Fault>: could not save",
    ],
)
def test_an_error_of_the_app_counts(line: str) -> None:
    assert is_error(line)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "    a second line of something, Error",
        f"{AT} Df Notes[412:9c1] [com.example.Notes:sync] Error is only a word here",
        f"{AT} I  Notes[412:9c1] saved",
        f"{AT} E  Notes[412:9c1] (Network) [com.apple.network:connection] nw_socket failed",
        f"{AT} E  Notes[412:9c1] (UIKitCore) a library's own",
        f"{AT} 10123  412  433 W Notes: E is a letter",
        "Dec 28 10:00:00.123 iPhone Notes(CFNetwork)[412] <Error>: a library's own",
        "Dec 28 10:00:00.123 iPhone Notes[412] <Notice>: saved",
    ],
)
def test_what_is_no_error_or_the_system_s_does_not(line: str) -> None:
    assert not is_error(line)


def test_a_long_line_is_cut() -> None:
    assert short("a  b\tc") == "a b c"
    assert len(short("x" * 1000)) == SAID_MAX and short("x" * 1000).endswith("…")
