# SPDX-License-Identifier: Apache-2.0
"""Layout and accessibility problems, found by measuring what the screen's readers say (`sim_audit`).

Native checks read a snapshot's elements -- whichever reader found them, accessibility on iOS and uiautomator on Android
-- and their frames in the interface's points: a control smaller than a finger, two controls on top of each other, one
off the screen or under a bar, one with nothing to say what it does, text that reads as cut short. Web checks are made
in the page (`sim_mirror.web.scripts.AUDIT`) and placed on the screen here. Each `Finding` says what was measured, so an
agent can tell a real problem from a design's choice.

XCUITest's own ``performAccessibilityAudit`` runs only inside a UI test, so it is not run here: a project's UI tests can
call it, and `sim_test` runs them.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from sim_mirror.perception.model import Frame
from sim_mirror.perception.snapshot import Element, Snapshot
from sim_mirror.web.page import mapping, one_line, sound

#: The kinds of line a person acts on: what must be big enough, apart and labeled.
CONTROLS = frozenset({"button", "link", "switch", "field", "secure", "search", "tab", "slider", "stepper", "segments",
                      "picker"})  # fmt: skip
#: How much of the smaller of two controls another must cover for them to count as on top of each other.
OVERLAP_SHARE = 0.25
#: How much smaller than the smallest target a control may measure and pass: frames are read in fractions.
TARGET_SLACK_PT = 0.5
#: How far past an edge of the screen a control may reach, in points, before it counts as off it.
EDGE_SLACK_PT = 1.0
SEVERITIES = ("error", "warning", "info")
#: Each severity's outline in a marked screenshot.
COLOURS = {"error": (230, 30, 60), "warning": (245, 150, 0), "info": (40, 120, 230)}
CUT_SHORT = ("…", "...")
#: The most of what a page calls an element, or says of it, that a finding says.
PATH_MAX = 500


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    #: What the finding is about: a snapshot's ref, or a page's element as a CSS path.
    ref: str
    #: What it says, or its element's name.
    label: str
    message: str
    #: Where it is, in the interface's points; None where it is not on the screen.
    frame: Frame | None = None
    measured: dict[str, Any] = field(default_factory=dict)
    #: ``native`` or ``web``.
    source: str = "native"

    def line(self, number: int) -> str:
        where = ""
        if self.frame is not None:
            f = self.frame
            where = f" at ({round(f.x + f.width / 2)},{round(f.y + f.height / 2)}) {_n(f.width)}x{_n(f.height)}pt"
        label = f' "{self.label}"' if self.label else ""
        measured = ", ".join(f"{key} {_said(value)}" for key, value in self.measured.items() if value is not None)
        said = f" [{measured}]" if measured and self.kind != "small_target" else ""
        return f"#{number} {self.severity} {self.kind} {self.source} {self.ref}{label}{where}: {self.message}{said}"

    def data(self) -> dict[str, Any]:
        frame = self.frame
        return {
            "kind": self.kind,
            "severity": self.severity,
            "ref": self.ref,
            "label": self.label,
            "message": self.message,
            "source": self.source,
            "measured": self.measured,
            "frame": None if frame is None else {"x": frame.x, "y": frame.y, "w": frame.width, "h": frame.height},
        }


def _n(value: float) -> str:
    return f"{round(value, 2):g}"


def _said(value: Any) -> str:
    """A measured value, short."""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int | float):
        return _n(value)
    if isinstance(value, list | tuple):
        return "x".join(_said(item) for item in value)
    if isinstance(value, dict):
        return " ".join(f"{key} {_said(item)}" for key, item in value.items())
    return str(value)


def _area(frame: Frame) -> float:
    return max(frame.width, 0.0) * max(frame.height, 0.0)


def _shared(one: Frame, other: Frame) -> float:
    width = min(one.x + one.width, other.x + other.width) - max(one.x, other.x)
    height = min(one.y + one.height, other.y + other.height) - max(one.y, other.y)
    return width * height if width > 0 and height > 0 else 0.0


def _within(inner: Frame, outer: Frame) -> bool:
    return (
        inner.x >= outer.x - EDGE_SLACK_PT
        and inner.y >= outer.y - EDGE_SLACK_PT
        and inner.x + inner.width <= outer.x + outer.width + EDGE_SLACK_PT
        and inner.y + inner.height <= outer.y + outer.height + EDGE_SLACK_PT
    )


def _ref(element: Element) -> str:
    return element.ref or "(no ref)"


def native_findings(snapshot: Snapshot, width_pt: float, height_pt: float, min_target: float) -> list[Finding]:
    """What a snapshot's elements show wrong, measured against a screen `width_pt` by `height_pt` points."""
    found: list[Finding] = []
    controls = [e for e in snapshot.elements if e.kind in CONTROLS and e.frame is not None and not e.key]
    screen = Frame(0.0, 0.0, width_pt, height_pt)
    for element in controls:
        frame = element.frame
        assert frame is not None
        if frame.width < min_target - TARGET_SLACK_PT or frame.height < min_target - TARGET_SLACK_PT:
            found.append(
                Finding(
                    "small_target",
                    "warning",
                    _ref(element),
                    element.label,
                    f"{_n(frame.width)}x{_n(frame.height)}pt, under {_n(min_target)}pt",
                    frame,
                    {"width": frame.width, "height": frame.height, "minimum": min_target},
                )
            )
        if not _within(frame, screen):
            inside = _shared(frame, screen)
            past = {
                "left": max(0.0, -frame.x),
                "top": max(0.0, -frame.y),
                "right": max(0.0, frame.x + frame.width - width_pt),
                "bottom": max(0.0, frame.y + frame.height - height_pt),
            }
            edges = ", ".join(f"{_n(v)}pt past the {k}" for k, v in past.items() if v > EDGE_SLACK_PT)
            found.append(
                Finding(
                    "off_screen",
                    "warning" if inside > 0 else "info",
                    _ref(element),
                    element.label,
                    f"reaches {edges}" if inside > 0 else "entirely off the screen",
                    frame,
                    {"past": past},
                )
            )
        if element.covered:
            found.append(
                Finding(
                    "covered",
                    "warning",
                    _ref(element),
                    element.label,
                    f"under the {element.covered}: a tap at its point lands on the {element.covered}",
                    frame,
                    {"covered_by": element.covered},
                )
            )
        if not element.label and not (element.value or "") and not element.identifier:
            found.append(
                Finding("unlabeled", "warning", _ref(element), "", f"a {element.kind} with no label", frame, {})
            )
    for index, one in enumerate(controls):
        for other in controls[index + 1 :]:
            assert one.frame is not None and other.frame is not None
            shared = _shared(one.frame, other.frame)
            smaller = min(_area(one.frame), _area(other.frame))
            nested = _within(one.frame, other.frame) or _within(other.frame, one.frame)
            if smaller > 0 and shared / smaller >= OVERLAP_SHARE and not nested:
                found.append(
                    Finding(
                        "overlap",
                        "warning",
                        f"{_ref(one)}+{_ref(other)}",
                        f"{one.label} / {other.label}",
                        f"{round(100 * shared / smaller)}% of the smaller one is under the other",
                        one.frame,
                        {"shared_pt2": round(shared, 2), "smaller_pt2": round(smaller, 2)},
                    )
                )
    for element in snapshot.elements:
        label = element.says[0] if element.says else element.label
        if element.ref and label.rstrip().endswith(CUT_SHORT) and len(label) > 3:
            found.append(
                Finding(
                    "truncated_text",
                    "info",
                    element.ref,
                    element.label,
                    "reads as cut short: it ends in an ellipsis",
                    element.frame,
                    {},
                )
            )
    return found


def web_findings(raw: Iterable[Any], place: Any) -> list[Finding]:
    """A page's findings (`scripts.AUDIT`), each placed on the screen by `place` -- a `geometry.Layout`, or None."""
    found: list[Finding] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        placed = place.rect(item.get("rect")) if place is not None else None
        measured = mapping(item.get("measured"))
        severity = item.get("severity") if item.get("severity") in SEVERITIES else "warning"
        found.append(
            Finding(
                one_line(item.get("kind") or "web"),
                str(severity),
                one_line(item.get("path") or item.get("name") or "", PATH_MAX),
                one_line(item.get("name") or "", PATH_MAX),
                one_line(item.get("message") or "", PATH_MAX),
                Frame(*placed) if placed is not None else None,
                # A page can answer numbers nothing measures, which nobody could write down.
                measured if sound(measured) else {},
                "web",
            )
        )
    return found


def without_repeats(native: Sequence[Finding], web: Sequence[Finding]) -> list[Finding]:
    """The native findings a web finding of the same kind in the same place does not already say: a page read in place
    of accessibility gives its controls to both."""
    kept = []
    for finding in native:
        frame = finding.frame
        if frame is not None and any(
            other.kind == finding.kind
            and other.frame is not None
            and abs(other.frame.x - frame.x) <= 1
            and abs(other.frame.y - frame.y) <= 1
            and abs(other.frame.width - frame.width) <= 1
            for other in web
        ):
            continue
        kept.append(finding)
    return kept


def ordered(findings: Iterable[Finding]) -> list[Finding]:
    """Errors first, then warnings, then the rest; top to bottom within each."""
    return sorted(
        findings,
        key=lambda f: (SEVERITIES.index(f.severity), f.frame.y if f.frame else 1e9, f.frame.x if f.frame else 0),
    )


def marked(jpeg: bytes, findings: Sequence[Finding], width_pt: float, quality: int = 80) -> bytes:
    """A screenshot of the interface, upright, with each finding's frame outlined in its severity's colour and its
    number beside it."""
    with Image.open(BytesIO(jpeg)) as opened:
        picture = opened.convert("RGB")
    draw = ImageDraw.Draw(picture)
    scale = picture.width / width_pt if width_pt else 1.0
    line = max(2, round(scale))
    font = ImageFont.load_default(size=11 * line)
    for number, finding in enumerate(findings, 1):
        frame = finding.frame
        if frame is None:
            continue
        colour = COLOURS.get(finding.severity, COLOURS["info"])
        box = [frame.x * scale, frame.y * scale, (frame.x + frame.width) * scale, (frame.y + frame.height) * scale]
        draw.rectangle(box, outline=colour, width=line)
        tag = [box[0], max(0.0, box[1] - 13 * line), box[0] + 7 * line * len(str(number)) + 4 * line, box[1]]
        draw.rectangle(tag, fill=colour)
        draw.text((tag[0] + 2 * line, tag[1]), str(number), fill=(255, 255, 255), font=font)
    written = BytesIO()
    picture.save(written, format="JPEG", quality=quality)
    return written.getvalue()
