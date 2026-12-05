# SPDX-License-Identifier: Apache-2.0
"""An Android app's own frame statistics, read from ``dumpsys gfxinfo``, and the app in front from ``dumpsys``."""

from __future__ import annotations

from sim_mirror.connectors.android.gfxinfo import (
    SOURCE,
    foreground,
    frame_times,
    framestats_command,
    parse,
    reset_command,
)

HEADER = "Flags,IntendedVsync,Vsync,OldestInputEvent,FrameCompleted,"
FRAMESTATS = f"""Applications Graphics Acceleration Info:
** Graphics info for pid 4242 [com.example.lab] **

Stats since: 1234ns
Total frames rendered: 42
Janky frames: 5 (11.90%)
50th percentile: 9ms
90th percentile: 17ms
95th percentile: 24ms
99th percentile: 61ms
Number Missed Vsync: 3
Number High input latency: 0

---PROFILEDATA---
{HEADER}
0,1000000000,1000000000,0,1016000000,
1,2000000000,2000000000,0,2100000000,
0,3000000000,3000000000,0,3040000000,
0,4000000000,4000000000,0,3000000000,
0,bad,4000000000,0,5000000000,
0,5000000000
---PROFILEDATA---

View hierarchy:
---PROFILEDATA---
---PROFILEDATA---
---PROFILEDATA---
Nothing,Useful
0,1
---PROFILEDATA---
"""


def test_commands_clear_and_read_the_app_s_statistics() -> None:
    assert reset_command("com.example.lab") == ["dumpsys", "gfxinfo", "com.example.lab", "reset"]
    assert framestats_command("com.example.lab") == ["dumpsys", "gfxinfo", "com.example.lab", "framestats"]


def test_each_frame_with_no_flags_is_timed_from_its_vsync_to_completing() -> None:
    # The flagged row, a row ending before its vsync, a malformed cell and a short row are left out; so are a block
    # with no rows and one without the columns.
    assert frame_times(FRAMESTATS) == [16.0, 40.0]


def test_the_counts_and_percentiles_are_read() -> None:
    found = parse(FRAMESTATS, "com.example.lab")
    assert found.source == SOURCE and found.app == "com.example.lab"
    assert (found.frames, found.janky, found.missed_vsync) == (42, 5, 3)
    assert found.percentiles == {"p50": 9.0, "p90": 17.0, "p95": 24.0, "p99": 61.0}
    assert found.frame_ms == (16.0, 40.0) and found.note == "" and found.measured


def test_an_app_that_drew_nothing_or_said_nothing_says_so() -> None:
    assert parse("Total frames rendered: 0\nJanky frames: 0 (0.00%)\n", "a").note == (
        "the app drew no frames while the steps played"
    )
    silent = parse("No process found for: a\n", "a")
    assert silent.frames is None and silent.janky is None and "reported no frame statistics" in silent.note


def test_the_app_in_front_is_read_from_the_focused_window_or_the_resumed_activity() -> None:
    focus = "  mCurrentFocus=Window{1a2b u0 com.example.lab/com.example.lab.Main}\n"
    assert foreground(focus) == "com.example.lab"
    resumed = "    topResumedActivity=ActivityRecord{3c4d u0 com.android.settings/.Settings t12}\n"
    assert foreground(resumed) == "com.android.settings"
    assert foreground("  mResumedActivity: ActivityRecord{5e6f u0 org.lab/.A t3}\n") == "org.lab"
    assert foreground("nothing here\n") is None
