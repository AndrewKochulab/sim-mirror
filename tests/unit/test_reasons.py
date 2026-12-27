# SPDX-License-Identifier: Apache-2.0
"""A reason keeps its name wherever the sentence goes, and only there."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sim_mirror.connectors.base import ConnectorUnavailable, one_finger_only
from sim_mirror.core.android_devices import STATE_DETAILS
from sim_mirror.host_copy import HostCopy
from sim_mirror.protocol import REASON_CODES, ReasonCode
from sim_mirror.reasons import Reason, about, about_of, because, code_of, joined, reason_heard


def test_a_reason_is_its_sentence_and_keeps_its_name_through_an_exception() -> None:
    reason = Reason("Unlock it.", "locked", about(device="Phone B"))
    assert reason == "Unlock it." and json.dumps(reason) == '"Unlock it."' and {reason: 1}["Unlock it."] == 1
    raised = str(ConnectorUnavailable(reason))
    assert (code_of(raised), about_of(raised)) == ("locked", about(device="Phone B"))
    assert code_of(f"{reason}") == "locked", "written alone it is itself"
    assert code_of(f"No: {reason}") is None and about_of("plain") is None and code_of(None) is None


def test_a_sentence_built_of_others_is_the_first_of_them_that_has_a_name() -> None:
    locked, off = Reason("a", "locked"), Reason("b", "switched_off", about(count=2))
    assert code_of(because("a b", None, "x", off, locked)) == "switched_off"
    assert about_of(because("a b", off)) == about(count=2)
    assert code_of(because("a b", "x", None)) is None
    assert (joined(["x", locked, off]), code_of(joined(["x", locked, off]))) == ("x a b", "locked")
    assert joined([]) == ""


@pytest.mark.parametrize(
    ("said", "code"),
    [
        ("macOS has not let sim-mirror-helper use the Camera", "camera_denied"),
        ("Timed out while enabling automation mode.", "ui_automation_off"),
        ("UI Automation is not enabled", "ui_automation_off"),
        ("Testing failed: the developer is not trusted", "trust_developer"),
        ("The device is locked", "locked"),
        ("something else", None),
    ],
)
def test_what_another_program_says_is_known_by_its_words(said: str, code: ReasonCode | None) -> None:
    assert reason_heard(said) == code


def test_what_a_host_copy_says_has_its_name_and_a_hosts_own_words_have_none() -> None:
    copy = HostCopy()
    named: dict[str, ReasonCode | None] = {
        copy.off(): "switched_off",
        copy.helper_mismatch("/h", "3.13", "3.14"): "helper_version",
        copy.input_path_dropped("indigo"): "presses_lost",
        copy.too_many_booted(2, 2): "too_many",
        copy.claimed("SimMirror", 7): "in_use",
        copy.claimed_of_kind("SimMirror", 7, "physical"): "in_use",
        copy.device_in_use_elsewhere(): "in_use",
        copy.in_use_elsewhere_of_kind("android"): "in_use",
        copy.no_such_device("physical"): "unplugged",
        copy.not_connected("Phone B"): "unplugged",
        copy.not_usable("Phone B", Reason("Developer Mode off", "developer_mode_off")): "developer_mode_off",
        copy.not_usable_after("Phone B", Reason("Not paired", "untrusted"), "it ended"): "untrusted",
        copy.not_usable("Phone B", None): None,
        copy.wda_ended("the developer is not trusted", "/log", "U"): "trust_developer",
        copy.device_unchosen([]): "unchosen",
        copy.device_unchosen(["iPhone Air A1"], more=2): "unchosen",
        one_finger_only("idb"): "one_finger",
        STATE_DETAILS["unauthorized"]: "allow_debugging",
    }
    assert {text: code_of(text) for text in named} == named
    assert (about_of(copy.too_many_booted(2, 2)) or {})["count"] == 2

    class Host(HostCopy):
        def off(self) -> str:
            return "Switched off by your team."

    assert code_of(Host().off()) is None


def test_what_a_real_or_an_android_device_cannot_do_is_named_by_what_a_person_can_put_right() -> None:
    copy = HostCopy()
    ended = copy.wda_ended("the developer is not trusted", "/log", "U")
    assert code_of(copy.iphone_limits(cable="it may not use the Camera", wda=ended)) == "camera_denied"
    assert code_of(copy.iphone_limits(wda=ended)) == "trust_developer"
    assert code_of(copy.iphone_limits(touch=True)) == "wireless"
    assert code_of(copy.iphone_limits(cable="it went away", touch=True)) is None
    assert code_of(copy.iphone_limits(live=True)) is None and copy.iphone_limits(live=True, touch=True) is None
    assert code_of(copy.android_limits(scrcpy="no Java", locked=True)) == "locked"
    assert code_of(copy.android_limits(scrcpy="no Java")) is None and copy.android_limits() is None


def test_each_reason_a_viewer_knows_is_explained_to_people() -> None:
    page = (Path(__file__).parents[2] / "docs" / "what-the-viewer-says.md").read_text()
    assert [code for code in REASON_CODES if f"| `{code}` |" not in page] == []


def test_every_name_is_one_word_a_program_can_read() -> None:
    assert all(code.isidentifier() and code == code.lower() for code in REASON_CODES)
