# SPDX-License-Identifier: Apache-2.0
"""How much of an app's code a test run ran, and how that changed since the same tests ran before.

``xcrun xccov view --report --only-targets --json <bundle>`` answers with each target's lines and how many of them ran.
The test bundles themselves are left out: tests run whole, and would only raise the number.

What a run found is kept beside its result bundle (`keep`), with what was run: the tests, the plan and the scheme. The
next run of the same ones is compared with it (`before`), also after SimMirror was started again. A run of other tests
is not a change of the code, so it is never compared.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

#: What a run's coverage file ends with, beside its bundle.
KEPT = ".coverage.json"
#: The most targets listed.
TARGETS_MAX = 20
_TESTS = ".xctest"


@dataclass(frozen=True)
class Covered:
    """One target's code: its lines that can run, and those that did."""

    name: str
    lines: int
    ran: int
    #: The same target's share in the run before, when there was one.
    was: float | None = None

    @property
    def share(self) -> float:
        return self.ran / self.lines if self.lines else 0.0

    @property
    def change(self) -> float | None:
        return None if self.was is None else self.share - self.was


@dataclass(frozen=True)
class Coverage:
    total: Covered
    targets: tuple[Covered, ...]


def _whole(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def coverage(report: object) -> Coverage | None:
    """What a report says, or None when it says nothing about any code but the tests' own."""
    entries = report.get("targets") if isinstance(report, dict) else report
    targets = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        name, lines, ran = entry.get("name"), _whole(entry.get("executableLines")), _whole(entry.get("coveredLines"))
        if isinstance(name, str) and not name.endswith(_TESTS) and lines and ran is not None:
            targets.append(Covered(name, lines, min(ran, lines)))
    return _of(targets) if targets else None


def _of(targets: list[Covered]) -> Coverage:
    total = Covered("", sum(target.lines for target in targets), sum(target.ran for target in targets))
    return Coverage(total, tuple(sorted(targets, key=lambda target: target.name)))


def compared(now: Coverage, was: Coverage | None) -> Coverage:
    """`now`, each target beside its share in `was`."""
    if was is None:
        return now
    shares = {target.name: target.share for target in was.targets}
    return Coverage(
        replace(now.total, was=was.total.share),
        tuple(replace(target, was=shares.get(target.name)) for target in now.targets),
    )


def keep(found: Coverage, bundle: Path, run: dict[str, Any]) -> None:
    """Keep what a run found beside its bundle. One that cannot be kept is only not there to compare with."""
    kept = {"run": run, "targets": [[target.name, target.lines, target.ran] for target in found.targets]}
    try:
        bundle.with_suffix(KEPT).write_text(json.dumps(kept), encoding="utf-8")
    except OSError:
        return


def before(bundle: Path, run: dict[str, Any]) -> Coverage | None:
    """What the newest earlier run of the same tests found, or None. Bundles are named by when they started."""
    own = bundle.with_suffix(KEPT)
    for path in sorted(own.parent.glob(f"*{KEPT}"), reverse=True):
        if path == own:
            continue
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            if kept["run"] == run:
                return _of([Covered(str(name), int(lines), int(ran)) for name, lines, ran in kept["targets"]])
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return None


def _percent(covered: Covered) -> str:
    change = covered.change
    moved = "" if change is None else ", as before" if abs(change) < 0.0005 else f", {change * 100:+.1f} points"
    return f"{covered.share * 100:.1f}%{moved}"


def render_coverage(found: Coverage | None) -> list[str]:
    """The lines a test run that measured coverage adds to its answer."""
    if found is None:
        return ["coverage was not measured: the run's result names no code but the tests'"]
    total = found.total
    lines = [f"coverage {_percent(total)} · {total.ran} of {total.lines} lines ran"]
    if len(found.targets) > 1:
        shown = found.targets[:TARGETS_MAX]
        lines += [f"covered {target.name} {_percent(target)}" for target in shown]
        if len(found.targets) > len(shown):
            lines.append(f"… {len(found.targets) - len(shown)} more targets not listed")
    return lines
