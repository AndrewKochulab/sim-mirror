# SPDX-License-Identifier: Apache-2.0
"""A walkthrough, written: a new file reads well, and an old one keeps every line nobody changed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from sim_mirror.flows.model import (
    Act,
    Check,
    Needs,
    Part,
    Row,
    Secret,
    Step,
    Target,
    Walkthrough,
    WalkthroughFault,
)
from sim_mirror.flows.read import read_walkthrough
from sim_mirror.flows.write import SecretFound, new_id, write_walkthrough

OLD = """\
# Robin wrote this.

name: "Add a note"   # said in the store too
id: add-a-note
on: [ phone,tablet ]

data:
  title:   Groceries

steps:
  # The list first
  - open: example://notes
    see: Notes            # it takes a while
  - press: { button: New note }

  # Now the words
  - type: { into: { field: Title }, text: '{title}' }
  # Slow on an old phone
  - press: {button: Save}
    see:
      # the small line at the bottom
      - Saved
      - { row: "{title}" }  # and in the list
    within: 5000

# What is always true
always: [no-crash]
"""


def press(name: str) -> Step:
    return Step(Act("press", Target(name, "button")))


def seen(*names: str) -> tuple[Check, ...]:
    return tuple(Check(Target(name)) for name in names)


def changed(change: Callable[[Walkthrough], Walkthrough], old: str = OLD) -> str:
    """The old file after a change, which reads as what was asked for."""
    wanted = change(read_walkthrough(old))
    written = write_walkthrough(wanted, old.encode()).decode()
    assert read_walkthrough(written) == wanted
    return written


def lines_changed(written: str, old: str = OLD) -> tuple[list[str], list[str]]:
    """The lines that went and the lines that came."""
    was, now = old.splitlines(), written.splitlines()
    return [line for line in was if line not in now], [line for line in now if line not in was]


def with_step(at: int, change: Callable[[Step], Step]) -> Callable[[Walkthrough], Walkthrough]:
    def one(found: Walkthrough) -> Walkthrough:
        return replace(found, steps=(*found.steps[:at], change(found.steps[at]), *found.steps[at + 1 :]))

    return one


# -- A new file --------------------------------------------------------------------------------------------------------


def test_a_new_file_is_what_a_person_would_write() -> None:
    walkthrough = Walkthrough(
        "Add a note",
        (
            Step(Act("use", words="sign in"), data={"user": "Robin"}),
            press("New note"),
            Step(Act("type", Target("Title", "field"), words="{title}")),
            Step(
                Act("press", Target("Save", "button")),
                see=seen("Saved", "{title}"),
                gone=(Check(Target("Save", "button")),),
                inside=Target("", "dialog"),
                within_ms=5000,
                only=("phone",),
                why="it is slow: very",
            ),
            Step(Act("relaunch")),
            Step(Act("type", words=Secret("PASSWORD")), when=Target("Password", "field")),
            Step(see=(Check(Target("Wi-Fi", "switch", "Home", 2), "on", 1, "no"),), maybe=True),
        ),
        app="com.example.Notes",
        needs=Needs("clean", {"notifications": "allow"}, push="Kim: 1 answer"),
        data={"title": "Groceries"},
        rows=(Row("", {"title": "Milk"}), Row("long", {"title": "Bread"})),
        always=("no-crash",),
        retry=1,
        parts={"sign in": Part("sign in", (Step(Act("type", words="{user}")),), {"user": None})},
    )
    assert (
        write_walkthrough(walkthrough).decode()
        == """\
name: Add a note
id: add-a-note
app: com.example.Notes
needs: { state: clean, permissions: { notifications: allow }, push: "Kim: 1 answer" }
data: { title: Groceries }
rows:
  - { title: Milk }
  - { name: long, title: Bread }
steps:
  - use: sign in
    data: { user: Robin }
  - press: { button: New note }
  - type: { into: { field: Title }, text: "{title}" }
  - press: { button: Save }
    in: { dialog: true }
    see: [Saved, "{title}"]
    gone: { button: Save }
    within: 5s
    only: phone
    why: "it is slow: very"
  - relaunch
  - type: { secret: PASSWORD }
    if: { field: Password }
  - see: { switch: Wi-Fi, near: Home, nth: 2, is: on, count: 1, value: "no" }
    if: true
always: no-crash
retry: 1
parts:
  sign in:
    data: [user]
    steps:
      - type: "{user}"
"""
    )


@pytest.mark.parametrize(
    "act",
    [
        Act("open", words="example://notes/1?a=b#c"),
        Act("hold", Target("Groceries")),
        Act("press", Target("More", "button"), holding="right"),
        Act("type", Target("Title"), words=""),
        Act("keys", keys=("Meta+k", "Enter")),
        Act("drag", Target("A", "row"), Target("Done", "list")),
        Act("swipe", words="back"),
        Act("swipe", Target("A"), words="left"),
        Act("scroll_to", Target("The end…")),
    ],
)
def test_everything_a_step_can_do_comes_back(act: Act) -> None:
    walkthrough = Walkthrough("A", (Step(act, within_ms=1500), Step(act, within_ms=120_000)), id="a")
    assert read_walkthrough(write_walkthrough(walkthrough)) == walkthrough


@pytest.mark.parametrize(
    "words",
    [
        "yes", "No", "on", "~", "null", "010", "1.0", "-", "- a", "a: b", "a:", "a #b", "#a", "{n}",
        "{{n}}", "[a]", "a, b", " a ", "a\nb", "a\tb", 'say "hi"', "it's", "C:\\notes", "@you",
        "&a", "*a", "!a", "%a", "`a`", "?", "what?", "|", ">", "\u00a0", "a\u2028b", "\ufeffa",
        "a\x7fb", "\x85", "e\u0301", "👩‍👩‍👧", "メモ: を", "أضف", "=", "<<", "---", "2026-12-24",
        "\r\n",
    ],
)  # fmt: skip
def test_any_words_come_back_as_they_are(words: str) -> None:
    named = words if words.strip() else f"a{words}b"
    step = Step(Act("type", Target(named, "field"), words=words), see=(Check(Target(named, "cell"), value=words),))
    walkthrough = Walkthrough(f"The {named}", (step,), id="a", data={"a": words})
    assert read_walkthrough(write_walkthrough(walkthrough)) == walkthrough


def test_a_hosts_own_words_come_back() -> None:
    host = {"who": "Robin", "clock": {"a": ["1", {"b": "true"}], "c": ""}, "none": []}
    walkthrough = Walkthrough(
        "A", (Step(host={"reload": ""}), Step(host={"clock": "x"}, see=seen("A"))), "a", host=host
    )
    keys = ["who", "clock", "reload", "none"]
    written = write_walkthrough(walkthrough, host=keys)
    assert b"\n  - reload\n" in written
    found = read_walkthrough(written, host=keys)
    assert found.steps == walkthrough.steps
    assert found.host == walkthrough.host


# -- An old file -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "old", [OLD, OLD.replace("\n", "\r\n"), OLD.rstrip("\n"), "\ufeff" + OLD, OLD + "\n\n# The end"]
)
def test_a_file_nothing_changed_in_is_the_same_file(old: str) -> None:
    assert write_walkthrough(read_walkthrough(old), old.encode()) == old.encode()


def test_a_step_that_changed_leaves_every_other_line() -> None:
    written = changed(with_step(1, lambda step: press("New")))
    assert lines_changed(written) == (["  - press: { button: New note }"], ["  - press: { button: New }"])


def test_a_word_inside_a_step_keeps_its_comment() -> None:
    written = changed(with_step(0, lambda step: replace(step, see=seen("All notes"))))
    assert "    see: All notes            # it takes a while\n" in written


def test_what_a_step_does_can_change_on_its_line() -> None:
    written = changed(with_step(3, lambda step: replace(step, act=Act("hold", Target("Save", "button")))))
    assert lines_changed(written)[1] == ["  - hold: { button: Save }"]
    assert "  # Slow on an old phone\n  - hold:" in written


def test_one_more_thing_to_see() -> None:
    written = changed(with_step(3, lambda step: replace(step, see=(*step.see, *seen("1 note")))))
    assert lines_changed(written) == ([], ["      - 1 note"])
    assert '      - { row: "{title}" }  # and in the list\n      - 1 note\n    within: 5000\n' in written


def test_one_thing_less_to_see_takes_its_comment_with_it() -> None:
    written = changed(with_step(3, lambda step: replace(step, see=step.see[1:])))
    assert lines_changed(written) == (["      # the small line at the bottom", "      - Saved"], [])


def test_what_a_step_no_longer_says_is_gone_and_what_is_new_stands_in_its_place() -> None:
    written = changed(with_step(0, lambda step: replace(step, see=(), only=("phone",), inside=Target("Home"))))
    assert "  - open: example://notes\n    in: Home\n    only: phone\n  - press" in written


def test_a_new_step_stands_between_its_neighbours() -> None:
    written = changed(lambda found: replace(found, steps=(*found.steps[:2], press("Add"), *found.steps[2:])))
    assert lines_changed(written) == ([], ["  - press: { button: Add }"])
    assert "  - press: { button: New note }\n  - press: { button: Add }\n\n  # Now the words\n" in written


def test_the_first_and_the_last_step_can_be_new() -> None:
    written = changed(lambda found: replace(found, steps=(press("Start"), *found.steps, press("End"))))
    assert "steps:\n  - press: { button: Start }\n  # The list first\n  - open:" in written
    assert "    within: 5000\n  - press: { button: End }\n\n# What is always true\n" in written


def test_a_step_that_moves_takes_its_comments_along() -> None:
    written = changed(lambda found: replace(found, steps=(found.steps[3], *found.steps[:3])))
    assert sorted(written.splitlines()) == sorted(OLD.splitlines())
    assert "steps:\n  # Slow on an old phone\n  - press: {button: Save}\n" in written


def test_a_step_that_goes_leaves_what_is_set_off_from_it() -> None:
    written = changed(lambda found: replace(found, steps=found.steps[1:]))
    assert "steps:\n  - press: { button: New note }\n\n  # Now the words\n" in written
    old = "name: A\nid: a\nsteps:\n  - see: A\n\n  # A thought\n\n  - see: B\n  - see: C\n\n  - see: D\n"
    assert changed(lambda found: replace(found, steps=(found.steps[1], found.steps[3])), old) == (
        "name: A\nid: a\nsteps:\n\n  # A thought\n\n  - see: B\n\n  - see: D\n"
    )


def test_what_was_set_off_from_the_last_step_stays_when_it_goes() -> None:
    old = "name: A\nid: a\nsteps:\n  - see: A\n\n  # A thought\n\n  - see: B\n"
    written = changed(lambda found: replace(found, steps=found.steps[:1]), old)
    assert written == "name: A\nid: a\nsteps:\n  - see: A\n\n  # A thought\n\n"


def test_a_step_that_was_one_word_or_stood_in_brackets_is_written_anew_with_its_comment() -> None:
    old = "name: A\nid: a\nsteps:\n  - relaunch  # twice\n  - { press: Save, within: 5s }  # slow\n"
    written = changed(with_step(0, lambda step: replace(step, see=seen("Notes"))), old)
    assert "  - relaunch:  # twice\n    see: Notes\n" in written
    written = changed(with_step(1, lambda step: replace(step, within_ms=9000)), old)
    assert "  - press: Save  # slow\n    within: 9s\n" in written
    written = changed(with_step(1, lambda step: Step(Act("relaunch"))), old)
    assert written.endswith("  - relaunch  # twice\n  - relaunch  # slow\n")


def test_one_word_of_a_list_that_changed_keeps_its_place_and_comment() -> None:
    old = "name: A\nid: a\non:\n  - phone  # first\n  - tablet\nsteps:\n  - see: A\n"
    written = changed(lambda found: replace(found, on=("mac", "tablet")), old)
    assert "on:\n  - mac  # first\n  - tablet\nsteps:" in written


def test_a_row_too_long_for_one_line_has_lines_of_its_own() -> None:
    long = "a fairly long sentence that somebody types into the field of a note"
    walkthrough = Walkthrough("A", (press("A"),), "a", rows=(Row("", {"title": long, "words": long}),))
    written = write_walkthrough(walkthrough)
    assert f"rows:\n  - title: {long}\n    words: {long}\n".encode() in written
    assert read_walkthrough(written) == walkthrough


def test_the_top_of_the_file() -> None:
    written = changed(lambda found: replace(found, name="Write a note", tags=("smoke",), on=(), retry=2, always=()))
    assert written.startswith(
        "# Robin wrote this.\n\nname: Write a note   # said in the store too\nid: add-a-note\ntags: smoke\n\ndata:\n"
    )
    assert written.endswith("    within: 5000\nretry: 2\n")


def test_data_and_needs_word_by_word() -> None:
    old = "name: A\nid: a\ndata:\n  # who\n  user: Robin   # a friend\n  size: 1\n"
    old += "needs:\n  state: clean # new\nsteps:\n  - see: A\n"
    written = changed(
        lambda found: replace(
            found, data={"user": "Kim", "size": "1", "to": "x"}, needs=Needs("clean", {"camera": "allow"})
        ),
        old,
    )
    assert "  # who\n  user: Kim   # a friend\n  size: 1\n  to: x\n" in written
    assert "  state: clean # new\n  permissions: { camera: allow }\n" in written


def test_a_part_that_begins_to_take_something() -> None:
    old = "name: A\nid: a\nsteps:\n  - use: hi\nparts:\n  hi:  # said often\n    # hello\n    - press: Hi\n"
    more = Part("hi", (Step(Act("press", Target("Hi"))), Step(Act("type", words="{who}"))), {"who": "Kim"})
    written = changed(lambda found: replace(found, parts={"hi": more}), old)
    assert "  hi:  # said often\n    data: { who: Kim }\n    steps:\n      - press: Hi\n" in written
    assert "# hello" in written
    steps = changed(
        lambda found: replace(found, parts={"hi": Part("hi", (*found.parts["hi"].steps, press("Bye")))}), old
    )
    assert steps == old + "    - press: { button: Bye }\n"


def test_comments_inside_a_value_that_is_written_anew_stay() -> None:
    old = "name: A\nid: a\nsteps:\n  - see: [A,  # one\n      # two\n      B]  # three\n    within: 5s\n"
    written = changed(with_step(0, lambda step: replace(step, see=seen("A", "C"))), old)
    assert written == "name: A\nid: a\nsteps:\n  - see: [A, C]  # three\n    # one\n    # two\n    within: 5s\n"


def test_a_file_in_brackets() -> None:
    old = "# A\n{ name: A, id: a, steps: [{ see: A }] } # b\n"
    written = changed(lambda found: replace(found, name="B"), old)
    assert written.startswith("# A\nname: B")
    assert written.endswith("steps:\n  - see: A\n")
    assert "# b" in written


def test_line_ends_the_last_line_and_the_mark_stay() -> None:
    old = "\ufeff" + OLD.replace("\n", "\r\n").rstrip()
    wanted = replace(read_walkthrough(old), steps=(press("A"), *read_walkthrough(old).steps), always=("not-blank",))
    written = write_walkthrough(wanted, old.encode()).decode()
    assert written.startswith("\ufeff#")
    assert "\n" not in written.replace("\r\n", "")
    assert written.endswith("always: not-blank")


def test_five_hundred_steps_and_one_change() -> None:
    old = "name: A\nid: a\nsteps:\n" + "".join(f"  - press: {{ button: Row {n} }}  # {n}\n" for n in range(500))
    written = changed(with_step(250, lambda step: press("Another")), old)
    assert lines_changed(written, old)[1] == ["  - press: { button: Another }  # 250"]


# -- The id ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "made"),
    [
        ("Add a note!", "add-a-note"), ("  Größe & Maß ", "größe-maß"), ("Нова нотатка", "нова-нотатка"),
        ("🛒", "walkthrough"), ("メモを追加", "メモを追加"), ("a" * 200, "a" * 60),
    ],
)  # fmt: skip
def test_an_id_is_made_from_the_name(name: str, made: str) -> None:
    assert new_id(name) == made
    assert read_walkthrough(write_walkthrough(Walkthrough(name, (press("A"),)))).id == made


def test_an_id_that_is_taken_gets_a_number() -> None:
    assert new_id("Add", taken={"add", "add-2"}) == "add-3"


def test_the_id_never_changes_with_the_name() -> None:
    found = read_walkthrough(OLD)
    assert read_walkthrough(write_walkthrough(replace(found, name="Other", id=""), OLD.encode())).id == "add-a-note"
    with pytest.raises(ValueError, match="the id “add-a-note” is for ever"):
        write_walkthrough(replace(found, id="other"), OLD.encode())


def test_a_file_without_an_id_is_known_by_the_name_it_had() -> None:
    old = b"name: Old name\nsteps:\n  - see: A\n"
    found = read_walkthrough(old)
    assert write_walkthrough(found, old) == old
    written = write_walkthrough(replace(found, name="New name"), old)
    assert written == b"name: New name\nid: old-name\nsteps:\n  - see: A\n"


# -- What is never written ---------------------------------------------------------------------------------------------

# Put together here, so that nothing in this file looks like a key to whoever searches it.
KEYS = [
    "gh" + "p_" + "a1B2" * 9,
    "sk" + "-" + "abc123" * 5,
    "AK" + "IA" + "ABCDEFGH12345678",
    "ey" + "J" + "hbGciOiJIUzI1NiJ9.e30.abc",
    "-----BEGIN " + "RSA PRIVATE KEY-----",
    "Bearer " + "abcdef0123456789",
    "https://robin:" + "hunter2@example.com",
    "q7Rf2" + "LmX9vTz4KpW8sBn",
]


@pytest.mark.parametrize("key", KEYS)
def test_what_looks_like_a_secret_is_refused_wherever_it_stands(key: str) -> None:
    plain = (press("A"),)
    for walkthrough in (
        Walkthrough("A", (Step(Act("type", words=key)),)),
        Walkthrough("A", plain, data={"a": key}),
        Walkthrough("A", plain, rows=(Row("", {"a": key}),)),
        Walkthrough("A", plain, parts={"p": Part("p", (Step(Act("open", words=key)),))}),
    ):
        with pytest.raises(SecretFound) as caught:
            write_walkthrough(walkthrough)
        assert key not in str(caught.value)


def test_a_key_in_what_a_step_looks_for_is_refused_too() -> None:
    for step in (press(KEYS[0]), Step(see=seen(KEYS[0])), Step(gone=(Check(Target("A", "field"), value=KEYS[0]),))):
        with pytest.raises(SecretFound, match="what a step looks for"):
            write_walkthrough(Walkthrough("A", (step,)))


@pytest.mark.parametrize("name", ["Password", "Your PIN", "API key", "accessToken", "Passwort", "client_secret"])
def test_words_for_a_field_that_holds_a_secret_are_refused(name: str) -> None:
    field = Target(name, "field")
    with pytest.raises(SecretFound, match="Write its name"):
        write_walkthrough(Walkthrough("A", (Step(Act("type", field, words="hunter2")),)))
    kept = (Step(Act("type", field, words=Secret("PASSWORD"))), Step(Act("type", field, words="{word}")))
    write_walkthrough(Walkthrough("A", kept, data={"word": Secret("WORD")}))


@pytest.mark.parametrize("name", ["Shopping", "Pinned", "Spinner", "Tokens left"])
def test_a_name_that_only_looks_like_one_is_fine(name: str) -> None:
    write_walkthrough(Walkthrough("A", (Step(Act("type", Target(name, "field"), words="milk")),)))


def test_long_words_are_no_secret() -> None:
    words = [
        "123e4567-e89b-12d3-a456-426614174000",
        "Donaudampfschifffahrtsgesellschaft",
        "SettingsRowAccountTitleLabel2",
    ]
    write_walkthrough(Walkthrough("A", tuple(Step(Act("type", words=word)) for word in words)))


def test_what_could_not_be_played_is_not_written() -> None:
    with pytest.raises(WalkthroughFault, match="Line 1: Say what it is called"):
        write_walkthrough(Walkthrough("", (press("A"),), id="a"))
    with pytest.raises(WalkthroughFault, match="There is no part “b”"):
        write_walkthrough(Walkthrough("A", (Step(Act("use", words="b")),)))
    with pytest.raises(ValueError, match="a file cannot say this: steps"):
        write_walkthrough(Walkthrough("A", (Step(Act("press", Target("A")), when=Target("B"), maybe=True),)))


def test_only_a_name_can_stand_without_its_kind() -> None:
    with pytest.raises(ValueError, match="say what kind of thing “A” is"):
        write_walkthrough(Walkthrough("A", (Step(Act("press", Target("A", near="B"))),)))


def test_a_file_that_cannot_be_read_is_not_written_over() -> None:
    with pytest.raises(WalkthroughFault, match="Line 3: “tap” is not a step"):
        write_walkthrough(read_walkthrough(OLD), b"name: A\nsteps:\n  - tap: A\n")
