# SPDX-License-Identifier: Apache-2.0
"""A walkthrough's file, read: every word it may have, and every fault with the line it is on."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from sim_mirror.flows import schema
from sim_mirror.flows.model import Act, Check, Needs, Part, Row, Secret, Step, Target, WalkthroughFault
from sim_mirror.flows.read import CHARS_MAX, FAULTS_MAX, read_walkthrough

WHOLE = """\
version: 1
id: add-a-note
name: Add a note
why: people lost notes here once
app: com.example.Notes
on: [phone, tablet]
needs:
  state: clean
  permissions: { notifications: allow, camera: refuse }
  language: pt-BR
  region: AT
  place: 48.21, 16.37
  photos: [cat.jpg]
  push: Kim answered
  appearance: dark
  text_size: extra-large
  network: slow
data: { title: Groceries, password: { secret: PASSWORD } }
rows:
  - { name: short, title: Milk }
  - title: Bread
steps:
  - use: sign in
    data: { user: Robin }
  - press: { button: New note }
  - type: { into: { field: Title }, text: "{title}" }
  - press: { button: Save }
    in: { dialog: true }
    see: [Saved, { row: "{title}", is: chosen, count: 1, value: "2" }]
    gone: { button: Save }
    within: 5s
  - see: { text: New, near: Today, nth: 2 }
    if: { dialog: What is new }
  - press: Later
    if: true
    only: phone
    why: only a phone asks
  - relaunch
always: [no-crash, not-blank]
tags: smoke
retry: 2
parts:
  sign in:
    data: [user]
    steps:
      - type: "{user}"
      - type: "{password}"
  settings: { file: parts/settings.yaml }
"""


def said(steps: str, top: str = "") -> str:
    return f"name: A\n{top}steps:\n{steps}\n"


def steps(text: str, **more: object) -> tuple[Step, ...]:
    return read_walkthrough(said(text), **more).steps  # type: ignore[arg-type]


def faults(text: str, **more: object) -> list[str]:
    with pytest.raises(WalkthroughFault) as caught:
        read_walkthrough(text, **more)  # type: ignore[arg-type]
    assert not caught.value.newer
    return [str(fault) for fault in caught.value.faults]


def test_every_word_of_a_file_is_read() -> None:
    found = read_walkthrough(WHOLE)
    assert (found.version, found.id, found.name, found.app) == (1, "add-a-note", "Add a note", "com.example.Notes")
    assert (found.on, found.tags, found.retry) == (("phone", "tablet"), ("smoke",), 2)
    assert found.why == "people lost notes here once"
    assert found.always == ("no-crash", "not-blank")
    assert found.needs == Needs(
        "clean", {"notifications": "allow", "camera": "refuse"}, "pt-BR", "AT", "48.21, 16.37", ("cat.jpg",), "dark",
        "extra-large", "slow", "Kim answered",
    )  # fmt: skip
    assert found.data == {"title": "Groceries", "password": Secret("PASSWORD")}
    assert found.rows == (Row("short", {"title": "Milk"}), Row("", {"title": "Bread"}))
    assert found.parts["sign in"].data == {"user": None}
    assert found.parts["settings"] == Part("settings", file="parts/settings.yaml")
    use, press, write, save, see, maybe, relaunch = found.steps
    assert use == Step(Act("use", words="sign in"), data={"user": "Robin"})
    assert press == Step(Act("press", Target("New note", "button")))
    assert write == Step(Act("type", Target("Title", "field"), words="{title}"))
    assert save == Step(
        Act("press", Target("Save", "button")),
        see=(Check(Target("Saved")), Check(Target("{title}", "row"), "chosen", 1, "2")),
        gone=(Check(Target("Save", "button")),),
        inside=Target("", "dialog"),
        within_ms=5000,
    )
    assert see == Step(see=(Check(Target("New", "text", "Today", 2)),), when=Target("What is new", "dialog"))
    assert maybe == Step(Act("press", Target("Later")), maybe=True, only=("phone",), why="only a phone asks")
    assert relaunch == Step(Act("relaunch"))
    assert [step.line for step in found.steps] == [23, 25, 26, 27, 32, 34, 38]


def test_what_a_file_does_not_say_is_nothing() -> None:
    found = read_walkthrough(said("  - see: Saved"))
    assert (found.version, found.id, found.retry, found.needs, found.rows) == (1, "", 0, Needs(), ())


@pytest.mark.parametrize(
    ("line", "act"),
    [
        ("open: example://notes/1", Act("open", words="example://notes/1")),
        ("hold: Groceries", Act("hold", Target("Groceries"))),
        ("hover: { row: Groceries }", Act("hover", Target("Groceries", "row"))),
        ("scroll_to: { text: The end… }", Act("scroll_to", Target("The end…", "text"))),
        ("press: { button: More, holding: Shift }", Act("press", Target("More", "button"), holding="Shift")),
        ("press: { image: true }", Act("press", Target("", "image"))),
        ('press: { button: "true" }', Act("press", Target("true", "button"))),
        ("type: two words", Act("type", words="two words")),
        ('type: { into: Title, text: "" }', Act("type", Target("Title"), words="")),
        ("type: { secret: PASSWORD }", Act("type", words=Secret("PASSWORD"))),
        ("keys: Enter", Act("keys", keys=("Enter",))),
        ("keys: [Meta+k, Enter]", Act("keys", keys=("Meta+k", "Enter"))),
        ("drag: { from: A, to: { list: Done } }", Act("drag", Target("A"), Target("Done", "list"))),
        ("swipe: back", Act("swipe", words="back")),
        ("swipe: { from: { row: A }, to: left }", Act("swipe", Target("A", "row"), words="left")),
        ("relaunch:", Act("relaunch")),
    ],
)
def test_everything_a_step_can_do(line: str, act: Act) -> None:
    assert steps(f"  - {line}") == (Step(act),)


@pytest.mark.parametrize("kind", schema.KINDS)
def test_every_kind_of_thing(kind: str) -> None:
    assert steps(f"  - see: {{ {kind}: Name }}")[0].see == (Check(Target("Name", kind)),)


@pytest.mark.parametrize("state", schema.STATES)
def test_every_way_a_thing_can_be_is_a_word_and_never_a_flag(state: str) -> None:
    assert steps(f"  - see: {{ switch: Wi-Fi, is: {state} }}")[0].see[0].state == state


@pytest.mark.parametrize(("words", "ms"), [("5s", 5000), ("500ms", 500), ("2m", 120_000), ("1500", 1500)])
def test_how_long_something_may_take(words: str, ms: int) -> None:
    assert steps(f"  - see: A\n    within: {words}")[0].within_ms == ms


def test_yaml_makes_nothing_but_words_of_what_stands_there() -> None:
    # In YAML 1.1 `on` is true, 010 is eight and 1.0 is one.
    found = read_walkthrough(
        "name: 010\non: mac\ndata: { off: 1.0 }\nsteps:\n  - see: No\n  - see: { text: What next? }\n"
    )
    assert (found.name, found.on, found.data) == ("010", ("mac",), {"off": "1.0"})
    assert [step.see[0].target.name for step in found.steps] == ["No", "What next?"]


@pytest.mark.parametrize("name", ["Нотатка", "メモを追加", "أضف ملاحظة", "Προσθήκη", "Añadir 🛒", "नोट जोड़ें"])
def test_other_alphabets(name: str) -> None:
    found = read_walkthrough(f"name: {name}\nsteps:\n  - press: {{ button: {name} }}\n  - see: {name}…\n".encode())
    assert found.name == name
    assert found.steps[0].act == Act("press", Target(name, "button"))


def test_line_ends_and_the_mark_some_editors_write() -> None:
    windows = said("  - see: A\n  - hover2: B").replace("\n", "\r\n")
    assert faults(windows.encode("utf-8-sig")) == ["Line 4: “hover2” is not a step. Try open, press, type or see"]


def test_five_hundred_steps() -> None:
    found = steps("\n".join(f"  - press: {{ button: Row {number} }}\n    see: Row {number}" for number in range(500)))
    assert len(found) == 500
    assert found[499].line == 1000 + 1


def test_a_title_is_a_name() -> None:
    assert read_walkthrough("title: A\nsteps: [see: A]").name == "A"


# -- What only a host understands --------------------------------------------------------------------------------------


def test_a_hosts_keys_are_carried_and_never_judged() -> None:
    text = said("  - reload\n  - see: A\n    clock: { a: [1, { b: true }], c: }\n  - agent: [x]", "who: Robin\n")
    found = read_walkthrough(text, host=["who", "reload", "clock", "agent"])
    assert found.host == {"who": "Robin"}
    assert [step.host for step in found.steps] == [
        {"reload": ""}, {"clock": {"a": ["1", {"b": "true"}], "c": ""}}, {"agent": ["x"]},
    ]  # fmt: skip
    assert faults(text)[0] == "Line 2: " + "“who” is not a word of a walkthrough. Did you mean why?"


def test_a_host_cannot_take_a_word_that_has_a_meaning() -> None:
    with pytest.raises(ValueError, match="cannot keep these words for itself: press, steps"):
        read_walkthrough(said("  - see: A"), host=["who", "steps", "press"])


# -- Faults ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "fault"),
    [
        ("hover2: A", "Line 3: “hover2” is not a step. Try open, press, type or see"),
        ("Save", "Line 3: “Save” is not a step. Try open, press, type or see"),
        ("press:", "Line 3: Say what to press"),
        ("press", "Line 3: Say what to press"),
        ("gone", "Line 3: Say what must be gone"),
        ("see:", "Line 3: Say what must be seen"),
        ("see: []", "Line 3: Say what must be seen"),
        ("", "Line 3: This step is empty"),
        ("why: x", "Line 3: This step does nothing. Say open, press, type or see"),
        ("[a]", "Line 3: A step is written as words with their values, such as “name: value”"),
        ("press: A\n    type: b", "Line 4: A step does one thing: press or type. Make two of it"),
        ("see: A\n    see: B", "Line 4: “see” is said twice"),
        ("press: { buton: Save }", "Line 3: “buton” is not a kind of thing. Did you mean button?"),
        ("press: { button: A, link: B }", "Line 3: A thing has one kind: button or link"),
        ("press: { near: A }", "Line 3: Say what kind of thing it is, such as {button: Save}"),
        ("press: { button: A, nth: 0 }", "Line 3: Which of several is a whole number from 1 to 999"),
        ("press: [A]", "Line 3: What to press is words, not a list"),
        (f"press: {'a' * 301}", "Line 3: What to press is longer than 300 letters"),
        ("press: { button: a, [b]: c }", "Line 3: A word stands before “:”"),
        ("see: { switch: A, is: onn }", "Line 3: “onn” is not a way a thing can be. Did you mean on?"),
        ("see: { row: A, count: many }", "Line 3: How many is a whole number from 0 to 9999"),
        ("type:", "Line 3: Say what to type"),
        ("type: {title}", "Line 3: Put “{title}” in quotes"),
        ("press: {title}", "Line 3: Put “{title}” in quotes"),
        ("type: { into: A }", "Line 3: Say what to type: “text:” is missing"),
        ("type: { into: A, text: b, words: c }", "Line 3: “words” is not a word of type. Try into or text"),
        ("type: { secret: MY PASSWORD }",
         "Line 3: A secret is a name of letters, digits and “_”, "
         "such as {secret: PASSWORD}"),
        ("type: { secret: A, text: b }", "Line 3: “secret” is not a word of type. Try into or text"),
        ("type: { secret: A, x: b }", "Line 3: A secret is its name and nothing else"),
        ("drag: { from: A }", "Line 3: A drag goes from one thing to another: “from:” and “to:”"),
        ("drag: { from: A, to: B, by: c }", "Line 3: “by” is not a word of drag. Try from or to"),
        ("swipe: sideways", "Line 3: “sideways” is not a way to swipe. Try left, right, up, down or back"),
        ("swipe: { from: A }", "Line 3: Say where to swipe: “to:” is left, right, up, down or back"),
        ("swipe: { to: up, at: A }", "Line 3: “at” is not a word of swipe. Try from or to"),
        ("relaunch: now", "Line 3: Nothing stands after “relaunch”"),
        ("see: A\n    within: 5", "Line 4: “5” is 5 milliseconds. Write 5s for seconds"),
        ("see: A\n    within: soon", "Line 4: How long is a number with its unit, such as 5s or 500ms"),
        ("see: A\n    within: 11m", "Line 4: How long is at most 10 minutes"),
        ("see: A\n    data: { a: b }", "Line 4: “data” stands beside “use”: it is what the part is given"),
        ("see: '{title}'", "Line 3: Nothing says what “{title}” is. Put it into “data:”"),
        ("use: sign in", "Line 3: There is no part “sign in”. Parts stand under “parts:”"),
        ("see: a: b", "Line 3: There is a “:” too many. Put the words in quotes"),
        ("see: 'a", "Line 3: A quote is opened here and never closed"),
        ("see: @you", "Line 3: Words that begin with “@” stand in quotes"),
        ('see: "a\\qb"', "Line 3: In double quotes “\\” begins a special sign. Write it twice, or use single quotes"),
        ("see: A\n   within: 5s",
         "Line 4: This could not be read. "
         "Look at the spaces before it, and at brackets and quotes"),
        ("see: &a A", "Line 3: “&” and “*” are not used here. Write the words again, or use a part"),
        ("see: *a", "Line 3: “&” and “*” are not used here. Write the words again, or use a part"),
        ("see: !!python/name:os.system x",
         "Line 3: “tag:yaml.org,2002:python/name:os.system” is not used here. "
         "Every word is text"),
        ("see: a\x07", "Line 3: A sign that cannot be seen stands here. Take it out"),
        ("see: " + "[" * 30, "Line 3: This goes too deep"),
        ("see: A\n---\nname: B", "Line 4: One file is one walkthrough. Put what follows “---” into a file of its own"),
    ],
)  # fmt: skip
def test_a_fault_in_a_step_and_its_line(step: str, fault: str) -> None:
    assert faults(said(f"  - {step}")) == [fault]


@pytest.mark.parametrize(
    ("top", "fault"),
    [
        ("name: B\n", "Line 2: “name” is said twice"),
        ("title: B\n", "Line 2: “name” and “title” are the same. Say it once"),
        ("stepz: B\n", "Line 2: “stepz” is not a word of a walkthrough. Did you mean steps?"),
        ("id: a b\n", "Line 2: “a b” cannot be an id: letters, digits, “-”, “_” and “.”, with no spaces"),
        ("app: a b\n", "Line 2: “a b” is not an app's identifier, such as com.example.Notes"),
        ("on: []\n", "Line 2: Say where it is played"),
        ("retry: 9\n", "Line 2: How often it is tried again is a whole number from 0 to 5"),
        ("always: [no-crash, no-crsh]\n", "Line 2: “no-crsh” is not a rule. Did you mean no-crash?"),
        ("data: [a]\n", "Line 2: Data is written as words with their values, such as “name: value”"),
        ("data: { a b: c }\n", "Line 2: “a b” cannot name a value: use letters, digits, “-” and “_”"),
        ("rows: []\n", "Line 2: There are no rows. Each begins with “- ”, such as “- {title: Groceries}”"),
        ("rows:\n  - { name: a }\n  - { name: a }\n", "Line 4: Two rows are called “a”"),
        ("needs: { sun: 1 }\n",
         "Line 2: “sun” is not something a walkthrough can need. "
         "Try " + ", ".join(list(schema.NEEDS)[:-1]) + " or network"),
        ("needs:\n  permissions: { camera: maybe }\n",
         "Line 3: “maybe” is not an answer to a permission. "
         "Try allow or refuse"),
        ("needs: { language: German }\n", "Line 2: “German” is not a language, such as de or pt-BR"),
        ("needs: { region: at }\n", "Line 2: “at” is not a region, such as AT"),
        ("needs: { place: Vienna }\n",
         "Line 2: “Vienna” is not a place. "
         "Write its latitude and longitude, such as 48.21, 16.37"),
        ('needs: { place: "91, 0" }\n',
         "Line 2: “91, 0” is not a place. "
         "Write its latitude and longitude, such as 48.21, 16.37"),
        ("needs: { appearance: blue }\n", "Line 2: “blue” is not an appearance. Try dark or light"),
        ("needs: { network: fast }\n", "Line 2: “fast” is not a network. Try none or slow"),
        ("parts: { a: { data: { b: c } } }\n", "Line 2: A part has its steps here, or its file: “steps:” or “file:”"),
        ("parts: { a: { file: ../a.yaml, x: y } }\n", "Line 2: “x” is not a word of a part. Try steps, data or file"),
        ("parts: { a: { file: /etc/a.yaml } }\n",
         "Line 2: A part's file is named from this one's folder, "
         "such as parts/sign-in.yaml"),
        ("parts: { a: { file: a.py } }\n",
         "Line 2: A part's file is named from this one's folder, "
         "such as parts/sign-in.yaml"),
        ("parts:\n  a:\n    - use: a\n", "Line 4: The part “a” uses itself, and would never end"),
        ("version: one\n", "Line 2: The version is a whole number, such as 1"),
    ],
)  # fmt: skip
def test_a_fault_above_the_steps_and_its_line(top: str, fault: str) -> None:
    assert faults(said("  - see: A", top)) == [fault]


@pytest.mark.parametrize(
    ("text", "fault"),
    [
        ("", "Line 1: There is nothing in it. Begin with a name and its steps"),
        ("- see: A", "Line 1: Begin with “name:”, then “steps:”"),
        ("steps:\n  - see: A", "Line 1: It has no name. Begin with “name:”"),
        ("name: A", "Line 1: There are no steps. Write them under “steps:”"),
        ("name:\nsteps:\n  - see: A", "Line 1: Say what it is called"),
        ("name: A\nsteps:\n", "Line 2: There are no steps. Each begins with “- ”, such as “- press: Save”"),
        ("name: A\nsteps:\n\t- see: A\n", "Line 3: This begins with a tab. Use spaces"),
        (b"name: A\nsteps:\n  - see: \xff", "Line 3: This is not text in UTF-8"),
        ("#" * 100_001, "Line 1: This is longer than 100,000 letters: too long for a walkthrough"),
    ],
)
def test_a_file_that_is_no_walkthrough(text: str, fault: str) -> None:
    assert faults(text) == [fault]


def test_a_tab_in_the_words_is_no_fault() -> None:
    assert steps("  - see: 'a\tb'")[0].see[0].target.name == "a\tb"


def test_every_fault_is_said_at_once_and_nothing_is_read() -> None:
    assert faults("steps:\n  - pres: A\n  - see: A\n  - press:\n") == [
        "Line 1: It has no name. Begin with “name:”",
        "Line 2: “pres” is not a step. Try open, press, type or see",
        "Line 4: Say what to press",
    ]


def test_parts_that_use_each_other_never_end() -> None:
    text = said("  - use: a", "parts:\n  a:\n    - use: b\n  b:\n    - see: A\n    - use: c\n  c: [use: a]\n")
    assert [fault[:22] for fault in faults(text)] == [
        "Line 4: The part “a” u",
        "Line 7: The part “b” u",
        "Line 8: The part “c” u",
    ]


def test_what_a_part_takes_and_is_given() -> None:
    parts = "parts:\n  hi:\n    data: [who]\n    steps: [type: '{who}']\n"
    parts += "  bye:\n    data: { who: Robin }\n    steps: [type: '{who}']\n"
    read_walkthrough(said("  - use: hi\n    data: { who: Kim }\n  - use: bye", parts))
    assert faults(said("  - use: hi\n  - use: bye\n    data: { when: now }\n  - use: hey", parts)) == [
        "Line 10: Say what “who” is for the part “hi”, under “data:”",
        "Line 11: The part “bye” takes no “when”",
        "Line 13: There is no part “hey”. There is hi or bye",
    ]


def test_every_row_fills_what_the_steps_ask() -> None:
    rows = "rows:\n  - { title: A, size: 1 }\n  - { name: small, title: B }\n"
    assert faults(said("  - see: '{title} {size}'", rows)) == ["Line 4: The row “small” does not say what “size” is"]
    read_walkthrough(said("  - see: '{title} {size}'", rows + "data: { size: 2 }\n"))


def test_what_the_player_gives_fills_words_too() -> None:
    assert steps("  - type: 'note {n}, {team}, {{braces}}'", gives=["team"])
    assert faults(said("  - type: '{team}'")) == ["Line 3: Nothing says what “{team}” is. Put it into “data:”"]


@pytest.mark.parametrize(
    "text", ["version: 2\nname: A\nfly: [1]\n", "name: A\nversion: 7 # new\nsteps:\n  - {{ all new\n"]
)
def test_a_newer_version_is_refused_whole(text: str) -> None:
    with pytest.raises(WalkthroughFault) as caught:
        read_walkthrough(text)
    assert caught.value.newer
    (fault,) = caught.value.faults
    assert fault.line == (1 if text.startswith("version") else 2)
    assert fault.message.endswith("It is not played in part. Update SimMirror first")


def test_the_reader_asks_nothing_of_a_device_or_a_system() -> None:
    """It loads on Linux and on Windows: neither the daemon's inside nor a file lock comes with it."""
    script = (
        "import sys; before = set(sys.modules); import sim_mirror.flows.read, sim_mirror.flows.write\n"
        "print(*sorted(set(sys.modules) - before))"
    )
    done = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, text=True, check=True)
    loaded = done.stdout.split()
    assert "sim_mirror.flows.read" in loaded
    assert not [
        name for name in loaded if name == "fcntl" or name.startswith(("sim_mirror.core", "sim_mirror.connectors"))
    ]


def _long(line: str, head: str, tail: str = "") -> str:
    """A file as long as one may be, of one line with its number in it over and over."""
    lines, size, number = [head], len(head) + len(tail), 0
    while size + len(line) + 6 < CHARS_MAX:
        lines.append(line.replace("%", str(number)))
        size, number = size + len(lines[-1]), number + 1
    return "".join([*lines, tail])


SEE = "name: n\nsteps: [{see: x}]\n"


@pytest.mark.parametrize(
    "text",
    [
        _long("  a%: x\n", f"{SEE}data:\n"),
        _long("b%: x\n", SEE),
        _long("- { name: r%, a: x }\n", "name: n\nsteps: [{see: '{a}'}]\nrows:\n"),
        _long("  p%: [{use: p%0}]\n", f"{SEE}parts:\n"),
        _long("  p%: [{use: p1}, {use: p2}, {use: p%}]\n", f"{SEE}parts:\n"),
        _long("- see: '{h%}'\n", "name: n\nsteps:\n"),
        _long("- use: p\n", "name: n\nparts: { p: { steps: [{see: x}], data: [a, b] } }\nsteps:\n"),
    ],
    ids=["data", "unknown", "rows", "parts", "circles", "unfilled", "not given"],
)
def test_the_longest_file_is_read_soon_whatever_is_in_it(text: str) -> None:
    began = time.monotonic()
    try:
        read_walkthrough(text)
    except WalkthroughFault as fault:
        assert len(fault.faults) <= FAULTS_MAX + 1
    # About half a second here; before, some of these took minutes.
    assert time.monotonic() - began < 10


def test_a_file_with_very_many_faults_is_read_no_further_and_says_so() -> None:
    found = faults(SEE + "".join(f"b{number}: x\n" for number in range(500)))
    assert len(found) == FAULTS_MAX + 1 and found[0].startswith("Line 3: “b0” is not a word of a walkthrough")
    assert found[-1] == f"Line {FAULTS_MAX + 3}: There is more wrong from here on. Mend what is said first"
    assert len(faults("name: n\nsteps:\n" + "\t- see: A\n" * 500)) == FAULTS_MAX


def test_parts_that_lead_back_to_one_another_are_each_said_and_those_beside_them_are_not() -> None:
    parts = """parts:
  a: [{ use: b }]
  b: [{ use: c }, { use: d }]
  c: [{ use: a }]
  d: [{ use: e }]
  e: [{ see: x }]
  f: [{ use: a }, { use: e }]
"""
    assert faults(f"name: n\nsteps: [{{ use: f }}]\n{parts}") == [
        f"Line {line}: The part “{name}” uses itself, and would never end"
        for name, line in (("a", 4), ("b", 5), ("c", 6))
    ]
    row = "".join(f"  p{number}: [{{ use: p{number + 1} }}]\n" for number in range(2000))
    assert (
        len(read_walkthrough(f"name: n\nsteps: [{{ use: p0 }}]\nparts:\n{row}  p2000: [{{ see: x }}]\n").parts) == 2001
    )
    many = "".join(f"  q{number}: [{{ see: x }}]\n" for number in range(60))
    [none] = faults(f"name: n\nsteps: [{{ use: {'z' * 900} }}]\nparts:\n{many}")
    assert len(none) < 600 and "q23" in none and "q24" not in none
