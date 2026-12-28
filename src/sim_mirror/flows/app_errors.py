# SPDX-License-Identifier: Apache-2.0
"""Which lines of an app's log are errors of the app's own.

A process's log is not only the app's: the parts of the system it runs with write errors there too, in every app and on
a good day. So a line counts when it is an error or a fault, and nothing says that a part of the system wrote it:

* **A simulator, a macOS app**: ``log show --style compact``. ``2026-12-28 10:00:00.123 E  Notes[412:9c1]
  [com.example.Notes:sync] …``, and between the two in round brackets the library that wrote it, where that was not the
  app itself.
* **A real iPhone**: syslog. ``Dec 28 10:00:00.123 iPhone Notes(CFNetwork)[412] <Error>: …``.
* **Android**: logcat. ``2026-12-28 10:00:00.123 10123  412  433 E Notes: …``. It says a tag and not who wrote it, so
  each error of the app's processes counts.

What Apple's frameworks say an app does wrong (``com.apple.runtime-issues``) is the app's fault, and counts.
"""

from __future__ import annotations

import re

#: How much of a line is said.
SAID_MAX = 200
_STAMP = r"\A\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[.\d]*(?:[+-]\d{4})?\s+"
_COMPACT = re.compile(
    rf"{_STAMP}[EF]\s+(?P<process>[^\[]+)\[[^\]]*\]\s*(?:\((?P<by>[^)]*)\)\s*)?(?:\[(?P<sub>[^:\]]*)[^\]]*\])?"
)
_LOGCAT = re.compile(rf"{_STAMP}(?:\S+\s+)?\d+\s+\d+\s+[EF]\s")
_SYSLOG = re.compile(
    r"\A\w{3}\s+\d+\s+[\d:.]+\s+\S+\s+(?P<process>[^\s(\[]+)(?:\((?P<by>[^)]*)\))?(?:\[\d+\])?\s+<(?:Error|Fault)>:"
)
#: What Apple writes about what the app does wrong.
_ABOUT_THE_APP = "com.apple.runtime-issues"


def is_error(line: str) -> bool:
    """Whether this line is an error the app is to blame for."""
    if _LOGCAT.match(line):
        return True
    found = _COMPACT.match(line) or _SYSLOG.match(line)
    if found is None:
        return False
    said = found.groupdict()
    subsystem = said.get("sub") or ""
    if subsystem:
        return subsystem == _ABOUT_THE_APP or not subsystem.startswith("com.apple.")
    library, process = said.get("by") or "", said["process"].strip()
    # A debug build keeps the app's own code in a library named for it.
    return library in ("", process, f"{process}.debug.dylib")


def short(line: str) -> str:
    line = " ".join(line.split())
    return line if len(line) <= SAID_MAX else line[: SAID_MAX - 1] + "…"
