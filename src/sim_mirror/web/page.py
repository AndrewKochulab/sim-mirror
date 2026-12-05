# SPDX-License-Identifier: Apache-2.0
"""What an inspectable page is, and what SimMirror asks of one, whichever inspector reaches it.

A `WebPage` evaluates an expression and answers its value, outlines a rectangle of its viewport (what lets SimMirror
find the page on the screen, `geometry`), and gives the console messages it has kept. Each inspector opens one for a
call and closes it after: nothing stays attached to an app between calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from sim_mirror.connectors.base import ConnectorError

#: How long one inspector request may take, in seconds.
REQUEST_TIMEOUT_S = 5.0
#: The most console messages a page keeps for SimMirror to give.
CONSOLE_MAX = 200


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
        where = f" {self.url}" if self.url else ""
        title = f' "{self.title}"' if self.title else ""
        front = " (in front)" if self.active else ""
        pid = f" pid {self.pid}" if self.pid is not None else ""
        return f"page {self.id}: {self.app}{pid}{front}{title}{where}"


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
        raise ScriptFailed(f"the page's script threw: {str(said)[:300]}")
    return remote.get("value")


def mapping(value: object) -> dict[str, Any]:
    """`value` when it is a JSON object, else an empty one: an inspector's answers are read without trusting them."""
    return value if isinstance(value, dict) else {}


def listed(value: object) -> list[Any]:
    """`value` when it is a JSON array, else an empty one."""
    return value if isinstance(value, list) else []
