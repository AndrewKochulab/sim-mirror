# SPDX-License-Identifier: Apache-2.0
"""Layout and accessibility findings: measured from a snapshot's elements, placed from a page's, ordered, without
repeats, and outlined on a screenshot."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace

from PIL import Image

from sim_mirror.perception.audit import Finding, marked, native_findings, ordered, web_findings, without_repeats
from sim_mirror.perception.model import Frame
from sim_mirror.perception.snapshot import Element
from sim_mirror.testing.web import square_shot
from sim_mirror.web.geometry import Layout


def control(ref: str, label: str, x: float, y: float, w: float, h: float, **more: object) -> Element:
    frame = Frame(x, y, w, h)
    return Element(ref, more.pop("kind", "button"), label, None, x + w / 2, y + h / 2, frame=frame, **more)  # type: ignore[arg-type]


def kinds(findings: list[Finding]) -> list[tuple[str, str]]:
    return [(finding.kind, finding.ref) for finding in findings]


def test_a_snapshot_s_controls_are_measured_against_a_finger_and_the_screen() -> None:
    elements = [
        control("e1", "Tiny", 10, 100, 20, 20),
        control("e2", "A", 100, 200, 100, 44),
        control("e3", "B", 150, 200, 100, 44),
        control("e4", "", 300, 300, 60, 60),
        control("e5", "Edge", 380, 400, 60, 44),
        control("e6", "Gone", 500, 900, 60, 44),
        control("e7", "Tab", 10, 820, 60, 50, covered="tab bar"),
        control("e8", "Outer", 0, 500, 200, 100),
        control("e9", "Inner", 10, 510, 50, 50),
        control("e10", "Just", 0, 700, 43.6, 44),
        control("e11", "Key", 0, 0, 10, 10, key=True),
        control("e12", "", 200, 700, 60, 60, identifier="close"),
        Element("e13", "text", "A title that is cut…", None, 50, 760, frame=Frame(0, 750, 200, 20)),
        Element("e14", "text", "Plain", None, 50, 790, frame=Frame(0, 780, 200, 20), says=("Plain and whole...",)),
        Element(None, "text", "Unreffed...", None, 0, 0),
        Element("e15", "text", "...", None, 0, 0),
        Element("e16", "button", "No frame", None, 0, 0),
    ]
    found = native_findings(SimpleNamespace(elements=elements), 402, 874, 44)  # type: ignore[arg-type]
    assert sorted(kinds(found)) == [
        ("covered", "e7"),
        ("off_screen", "e5"),
        ("off_screen", "e6"),
        ("overlap", "e2+e3"),
        ("small_target", "e1"),
        ("truncated_text", "e13"),
        ("truncated_text", "e14"),
        ("unlabeled", "e4"),
    ]
    by = {finding.kind + finding.ref: finding for finding in found}
    assert by["small_targete1"].message == "20x20pt, under 44pt" and by["small_targete1"].measured["minimum"] == 44
    assert by["off_screene5"].severity == "warning" and by["off_screene5"].message == "reaches 38pt past the right"
    assert by["off_screene6"].severity == "info" and by["off_screene6"].message == "entirely off the screen"
    assert by["coverede7"].message.startswith("under the tab bar")
    assert by["overlape2+e3"].message == "50% of the smaller one is under the other"
    assert by["overlape2+e3"].line(1) == (
        '#1 warning overlap native e2+e3 "A / B" at (150,222) 100x44pt: 50% of the smaller one is under the other '
        "[shared_pt2 2200, smaller_pt2 4400]"
    )


def test_a_page_s_findings_are_placed_on_the_screen_or_left_unplaced() -> None:
    raw = [
        {
            "kind": "clamped_text",
            "severity": "error",
            "path": "#tip",
            "name": "p#tip",
            "message": "cut",
            "rect": {"x": 16, "y": 68, "w": 240, "h": 44},
            "measured": {
                "scroll_height": 110,
                "clamped": True,
                "size": [1, 2],
                "at": {"x": 1},
                "note": "x",
                "none": None,
            },
        },
        {"kind": "small_target", "severity": "odd", "name": "button", "message": "small", "rect": None, "measured": []},
        "nonsense",
        {},
    ]
    placed = web_findings(raw, Layout(0, 62, 1.0))
    assert [(f.kind, f.severity, f.ref, f.source) for f in placed] == [
        ("clamped_text", "error", "#tip", "web"),
        ("small_target", "warning", "button", "web"),
        ("web", "warning", "", "web"),
    ]
    assert placed[0].frame == Frame(16, 130, 240, 44) and placed[1].frame is None and placed[1].measured == {}
    assert placed[0].line(2) == (
        '#2 error clamped_text web #tip "p#tip" at (136,152) 240x44pt: cut [scroll_height 110, clamped true, size 1x2, '
        "at x 1, note x]"
    )
    assert placed[1].line(3) == '#3 warning small_target web button "button": small'
    assert web_findings(raw[:1], None)[0].frame is None
    assert placed[0].data()["frame"] == {"x": 16, "y": 130, "w": 240, "h": 44} and placed[1].data()["frame"] is None


def test_findings_are_ordered_by_severity_then_place_and_a_page_s_repeats_dropped() -> None:
    web = Finding("small_target", "warning", "#more", "", "", Frame(16, 203, 43, 24), source="web")
    native = [
        Finding("small_target", "warning", "e1", "More", "", Frame(16, 203, 43, 24)),
        Finding("small_target", "warning", "e2", "Save", "", Frame(16, 300, 43, 24)),
        Finding("unlabeled", "warning", "e3", "", "", None),
        Finding("off_screen", "warning", "e4", "", "", Frame(16, 203, 43, 24)),
    ]
    kept = without_repeats(native, [web, Finding("x", "info", "d", "", "", None, source="web")])
    assert [finding.ref for finding in kept] == ["e2", "e3", "e4"]
    error = Finding("obscured", "error", "#h", "", "", Frame(0, 500, 1, 1))
    info = Finding("truncated_text", "info", "e9", "", "", Frame(0, 0, 1, 1))
    assert [f.ref for f in ordered([info, *kept, error])] == ["#h", "e4", "e2", "e3", "e9"]


def test_a_marked_screenshot_outlines_each_placed_finding_in_its_severity_s_colour() -> None:
    shot = square_shot(402, 874)
    findings = [
        Finding("obscured", "error", "#h", "", "", Frame(10, 100, 100, 50)),
        Finding("small_target", "warning", "e1", "", "", Frame(200, 5, 40, 20)),
        Finding("page_overflow", "warning", "document", "", "", None),
    ]
    picture = Image.open(BytesIO(marked(shot.jpeg, findings, 402)))
    assert picture.size == (402, 874)
    red, green, _ = picture.convert("RGB").getpixel((60, 149))
    assert red > 140 and green < 110
    orange = picture.convert("RGB").getpixel((220, 24))
    assert orange[0] > 200 and 100 < orange[1] < 200
    assert marked(shot.jpeg, [], 0) != b""
