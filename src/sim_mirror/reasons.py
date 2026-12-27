# SPDX-License-Identifier: Apache-2.0
"""A reason a person is told, and which one it is.

SimMirror says why something is not so in a sentence: a device's reason, what a lesser connector cannot do, input that
was not taken. A viewer has room for a few words and one way on, so it has to know which reason it is, and a sentence is
no name. A `Reason` is that sentence with its name beside it, `code`, and what the few words speak of, `about`.

It is a string, so everything that carries a reason carries it unchanged: an exception -- ``str(exc)`` answers the
reason itself -- a verdict, a device. What builds another sentence out of it makes a plain string, which has no code:
then a viewer shows the sentence. So it does where a host has words of its own in place of SimMirror's (`HostCopy`).

`code_of` and `about_of` read any string. `reason_heard` names what a program beside SimMirror said -- the helper,
Xcode, WebDriverAgent -- by the few words it is known by.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sim_mirror.protocol import ReasonAbout, ReasonCode

#: What programs beside SimMirror are known to say, ignoring case, and which reason that is. The first that fits counts.
_HEARD: tuple[tuple[str, ReasonCode], ...] = (
    ("use the camera", "camera_denied"),
    ("ui automation", "ui_automation_off"),
    ("enabling automation mode", "ui_automation_off"),
    ("not trusted", "trust_developer"),
    ("untrusted developer", "trust_developer"),
    ("developer mode", "developer_mode_off"),
    ("is locked", "locked"),
    ("was locked", "locked"),
)


def about(
    *,
    app: str | None = None,
    agent: str | None = None,
    other: str | None = None,
    device: str | None = None,
    udid: str | None = None,
    count: int | None = None,
) -> ReasonAbout:
    """What a reason speaks of: only what is known."""
    return {"app": app, "agent": agent, "other": other, "device": device, "udid": udid, "count": count}


class Reason(str):
    """A sentence that says why, which reason it is, and what it speaks of."""

    __slots__ = ("about", "code")

    code: ReasonCode | None
    about: ReasonAbout | None

    def __new__(cls, text: str, code: ReasonCode | None, about: ReasonAbout | None = None) -> Reason:
        reason = super().__new__(cls, text)
        reason.code = code
        reason.about = about
        return reason

    def __str__(self) -> str:
        # `str` of an exception is `str` of what it was raised with: the reason, not a copy without its name.
        return self


def code_of(text: str | None) -> ReasonCode | None:
    """Which reason a sentence is; None for one that does not say."""
    return text.code if isinstance(text, Reason) else None


def about_of(text: str | None) -> ReasonAbout | None:
    """What a reason speaks of; None for one that does not say."""
    return text.about if isinstance(text, Reason) else None


def reason_heard(text: str) -> ReasonCode | None:
    """Which reason it is that another program said, by the words it is known by; None when nothing fits."""
    said = text.casefold()
    return next((code for words, code in _HEARD if words in said), None)


def because(text: str, *whys: str | None) -> str:
    """A sentence built out of others -- `whys`, the weightiest first -- which is the first of them that has a name."""
    named = next((why for why in whys if code_of(why) is not None), None)
    return text if named is None else Reason(text, code_of(named), about_of(named))


def joined(reasons: Iterable[str]) -> str:
    """Several reasons as one text, named by the first that has a name."""
    found = list(reasons)
    return because(" ".join(found), *found)
