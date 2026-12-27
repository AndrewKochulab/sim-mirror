# SPDX-License-Identifier: Apache-2.0
"""What an inspectable page is, and what SimMirror asks of one, whichever inspector reaches it.

A `WebPage` evaluates an expression and answers its value, outlines a rectangle of its viewport (what lets SimMirror
find the page on the screen, `geometry`), and gives the console messages it has kept. Each inspector opens one for a
call and closes it after: nothing stays attached to an app between calls.
"""

from __future__ import annotations

import contextlib
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from sim_mirror.connectors.base import ConnectorError

#: How long one inspector request may take, in seconds.
REQUEST_TIMEOUT_S = 5.0
#: The most console messages a page keeps for SimMirror to give.
CONSOLE_MAX = 200
#: The most of one text a page says -- a label, a title -- that is put into a line.
SAID_MAX = 200
#: The most of a page's address its line says: one can hold a whole picture.
URL_MAX = 500
#: How deep what a page answers may nest, and how large a number in it may be, before it is no page's answer.
NESTED_MAX = 100
NUMBER_MAX = 1e12
#: What ends a line, or moves about in one: a text a page says stays on the line it is put into.
_BREAKS = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")


class WebInspectorError(ConnectorError):
    """An inspector that could not be reached or did not answer: why, said for the agent."""


class ScriptFailed(WebInspectorError):
    """A script the page ran threw: what it threw."""


@dataclass(frozen=True)
class PageInfo:
    """An inspectable page of an app, as its inspector lists it."""

    #: The inspector's own id for it: what `sim_web page` takes.
    id: str
    app: str
    #: The app's bundle id or package, where its inspector says one.
    bundle_id: str
    pid: int | None
    title: str
    url: str
    #: Whether its app is the one in front, where the inspector says.
    active: bool = False

    def line(self) -> str:
        where = f" {one_line(self.url, URL_MAX)}" if self.url else ""
        title = f' "{one_line(self.title)}"' if self.title else ""
        front = " (in front)" if self.active else ""
        pid = f" pid {self.pid}" if self.pid is not None else ""
        return f"page {one_line(self.id)}: {one_line(self.app)}{pid}{front}{title}{where}"


@dataclass(frozen=True)
class ConsoleMessage:
    level: str
    text: str
    #: Seconds since the epoch, where the inspector says when; None where it does not.
    at: float | None = None
    source: str = ""
    #: When SimMirror heard it, in seconds since the epoch on this Mac's clock: a timeline places a message by it where
    #: the inspector says no time of its own (WebKit's are not the epoch's). None for one replayed or never heard.
    heard: float | None = field(default=None, compare=False)

    @property
    def when(self) -> float | None:
        """When it was logged, as near as is known: the inspector's time, else when it was heard."""
        return self.at if self.at is not None else self.heard

    def line(self, now: float) -> str:
        ago = f"{max(0.0, now - self.at):.1f}s ago " if self.at is not None else ""
        return f"{ago}{self.level}: {self.text}"


class WebPage(Protocol):
    info: PageInfo

    @property
    def alive(self) -> bool:
        """Whether the page still answers."""
        ...

    async def evaluate(self, expression: str) -> Any:
        """The value of `expression`, run in the page, as JSON gives it. Raises `ScriptFailed` when it throws."""
        ...

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        """Fill a rectangle of the page's viewport, in CSS pixels, with the outline colour, until `hide`."""
        ...

    async def hide(self) -> None:
        """Take the outline away."""
        ...

    async def console(self) -> list[ConsoleMessage]:
        """The console messages the page has kept, oldest first."""
        ...

    async def close(self) -> None:
        """Let go of the page: it is no longer inspected."""
        ...


def evaluated(result: Any) -> Any:
    """What a ``Runtime.evaluate`` answered -- WebKit's or Chrome's, which differ in how an exception is said -- as its
    value, or `ScriptFailed`."""
    if not isinstance(result, dict):
        raise WebInspectorError("the inspector answered an evaluation with nothing")
    remote = result.get("result")
    remote = remote if isinstance(remote, dict) else {}
    details = result.get("exceptionDetails")
    if result.get("wasThrown") or details:
        said = remote.get("description") or (details or {}).get("text") or remote.get("value") or "an exception"
        raise ScriptFailed(f"the page's script threw: {one_line(said, 300)}")
    return remote.get("value")


def mapping(value: object) -> dict[str, Any]:
    """`value` when it is a JSON object, else an empty one: an inspector's answers are read without trusting them."""
    return value if isinstance(value, dict) else {}


def listed(value: object) -> list[Any]:
    """`value` when it is a JSON array, else an empty one."""
    return value if isinstance(value, list) else []


def one_line(value: object, most: int = SAID_MAX) -> str:
    """What a page says, as text that stays on one line and is at most `most` characters: a page writes its own names,
    and one with a line's end in it would write lines of its own into what an agent reads."""
    text = str(value)
    return _BREAKS.sub(" ", text if len(text) <= most else text[: most - 1] + "…")


def read_json(raw: str | bytes) -> Any:
    """The JSON `raw` holds. Raises `ValueError` when it holds none, and for what nests deeper than can be read."""
    try:
        return json.loads(raw)
    except RecursionError as exc:
        raise ValueError("nested deeper than can be read") from exc


def sound(value: Any) -> bool:
    """Whether an answer is one a page can give: no number that is none or past `NUMBER_MAX`, nothing nested deeper
    than `NESTED_MAX`. A page can put its own script in place of the browser's, and answer anything."""
    level = [value]
    for _ in range(NESTED_MAX):
        below: list[Any] = []
        for one in level:
            if isinstance(one, dict):
                below.extend(one.values())
            elif isinstance(one, list):
                below.extend(one)
            elif isinstance(one, int | float) and not measured(one):
                return False
        if not below:
            return True
        level = below
    return False


def measured(value: float) -> bool:
    """Whether a number is one a page can measure: finite, and not past `NUMBER_MAX`."""
    return abs(value) <= NUMBER_MAX and math.isfinite(value)


@contextlib.contextmanager
def reading() -> Iterator[None]:
    """Reads what a page answered: whatever is wrong with it is said as an inspector's error, never raised as one of
    SimMirror's own."""
    try:
        yield
    except (ArithmeticError, AttributeError, LookupError, RecursionError, TypeError, ValueError) as exc:
        raise WebInspectorError("the page answered something SimMirror cannot read") from exc
