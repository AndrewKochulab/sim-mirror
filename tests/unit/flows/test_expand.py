# SPDX-License-Identifier: Apache-2.0
"""Parts in files of their own, a play for each row of data, and choosing by tags."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from sim_mirror.flows import expand
from sim_mirror.flows.driver import FlowThing
from sim_mirror.flows.expand import (
    FlowPlay,
    expand_walkthrough,
    read_beside,
    tagged_walkthroughs,
    walkthrough_plays,
)
from sim_mirror.flows.model import Secret, Walkthrough, WalkthroughFault
from sim_mirror.flows.player import FlowPlayer, FlowResult
from sim_mirror.flows.read import read_walkthrough
from sim_mirror.testing.flows import FakeDriver

SIGN_IN = """\
name: Sign in
app: com.example.Accounts
tags: [accounts]
rows: [{ email: a@example.com }, { email: b@example.com }]
data: { greeting: Hello }
steps:
  - type: { into: Email, text: "{email}" }
  - type: { into: Password, text: { secret: PASSWORD } }
  - press: Sign in
    see: "{greeting}"
"""
MAIN = """\
name: Add a note
app: com.example.Notes
parts:
  sign in: { file: parts/sign-in.yaml }
steps:
  - use: sign in
    data: { email: anna@example.com }
"""


def whole(text: str, files: Mapping[str, str | bytes] = {}, **more: list[str]) -> Walkthrough:
    def read(name: str) -> str | bytes:
        if name not in files:
            raise FileNotFoundError(2, "No such file or directory")
        return files[name]

    return expand_walkthrough(read_walkthrough(text, **more), read, **more)


def faults(text: str, files: Mapping[str, str | bytes] = {}, **more: list[str]) -> list[str]:
    with pytest.raises(WalkthroughFault) as caught:
        whole(text, files, **more)
    return str(caught.value).splitlines()


def screen() -> FakeDriver:
    things = [FlowThing("field", "Email"), FlowThing("field", "Password"), FlowThing("button", "Sign in")]
    return FakeDriver({"in": things, "notes": [FlowThing("text", "Hello")]}, {"press Sign in": "notes"})


async def played(play: FlowPlay, app: FakeDriver) -> FlowResult:
    player = FlowPlayer(app, clock=app.clock, sleep=app.sleep, number=lambda: "7", secrets={"PASSWORD": "pw"}.get)
    return await player.run(play.walkthrough, row=play.row)


# -- parts -------------------------------------------------------------------------------------------------------------


async def test_a_part_in_a_file_of_its_own_is_played_with_the_data_its_step_gives() -> None:
    found = whole(MAIN, {"parts/sign-in.yaml": SIGN_IN})
    assert (found.name, found.app, found.rows, found.tags) == ("Add a note", "com.example.Notes", (), ())
    assert found.parts["sign in"].data == {"greeting": "Hello"} and found.parts["sign in"].file == "parts/sign-in.yaml"
    app = screen()
    (play,) = walkthrough_plays(found)
    result = await played(play, app)
    assert result.outcome == "passed", result.why
    assert app.did[0] == "type anna@example.com into Email" and app.did[-1] == "press Sign in"
    assert [(step.number, step.line) for step in result.steps] == [("1.1", 7), ("1.2", 8), ("1.3", 9), ("1", 6)]


def test_a_walkthrough_with_no_files_is_as_it_was_and_reads_nothing() -> None:
    text = "name: x\nparts: { save: { steps: [{ press: Save }] }, away: { file: a.yaml } }\nsteps: [{ use: save }]"
    assert whole(text) == read_walkthrough(text), "a part no step uses is not read"
    unused = "parts: { save: { steps: [{ use: away, data: { a: b } }] }, away: { file: a.yaml } }"
    assert whole(f"name: x\n{unused}\nsteps: [{{ see: Notes }}]").parts["away"].steps == ()


def test_putting_the_parts_in_twice_is_the_same_as_once() -> None:
    files = {
        "sub/a.yaml": "name: A\nparts: { b: { file: b.yaml }, c: { steps: [{ press: C }] } }\n"
        "steps: [{ use: b }, { use: c }]",
        "sub/b.yaml": "name: B\nsteps: [{ press: B }]",
    }
    once = whole("name: x\nparts: { a: { file: sub/a.yaml } }\nsteps: [{ use: a }]", files)
    assert expand_walkthrough(once, lambda name: pytest.fail(f"{name} is read again")) == once


def test_what_stands_beside_the_file_goes_before_what_the_file_says() -> None:
    text = MAIN.replace("sign-in.yaml }", "sign-in.yaml, data: { greeting: Welcome, email: x@example.com } }")
    part = whole(text, {"parts/sign-in.yaml": SIGN_IN}).parts["sign in"]
    assert part.data == {"greeting": "Welcome", "email": "x@example.com"}
    must = MAIN.replace("sign-in.yaml }", "sign-in.yaml, data: [greeting] }")
    assert faults(must, {"parts/sign-in.yaml": SIGN_IN}) == [
        "Line 6: Say what “greeting” is for the part “sign in”, under “data:”"
    ]


def test_parts_of_parts_keep_apart_what_only_shares_a_name_and_each_file_is_read_once() -> None:
    files = {
        "parts/a.yaml": "name: A\nparts: { save: { steps: [{ press: Save A }] }, deep: { file: deep/c.yaml } }\n"
        "steps: [{ use: save }, { use: deep }]",
        "b.yaml": "name: B\nparts: { save: { steps: [{ press: Save B }] }, deep: { file: parts/deep/c.yaml } }\n"
        "steps: [{ use: save }, { use: deep }]",
        "parts/deep/c.yaml": "name: C\nsteps: [{ press: '{what}' }]",
    }
    asked: list[str] = []

    def read(name: str) -> str:
        asked.append(name)
        return files[name]

    text = """\
name: Main
data: { what: Deep }
parts:
  a: { file: parts/a.yaml }
  b: { file: ./b.yaml }
  save: { steps: [{ press: Save }] }
  save (b.yaml): { steps: [{ press: Other }] }
steps: [{ use: a }, { use: b }, { use: save }, { use: save (b.yaml) }]
"""
    found = expand_walkthrough(read_walkthrough(text), read)
    assert asked == ["parts/a.yaml", "b.yaml", "parts/deep/c.yaml"]
    pressed = {
        name: step.act.target.name
        for name, part in found.parts.items()
        if (step := part.steps[0]).act is not None and step.act.target is not None
    }
    assert pressed == {
        "save": "Save",
        "save (b.yaml)": "Other",
        "save (parts/a.yaml)": "Save A",
        "save (b.yaml) 2": "Save B",
        "deep (parts/a.yaml)": "{what}",
        "deep (b.yaml)": "{what}",
    }
    assert [step.act.words for step in found.parts["b"].steps if step.act] == ["save (b.yaml) 2", "deep (b.yaml)"]
    assert found.parts["save (parts/a.yaml)"].file == "parts/a.yaml", "where its lines are"


def test_every_fault_of_every_file_is_said_with_its_file_and_line() -> None:
    text = """\
name: Main
parts: { a: { file: a.yaml }, b: { file: b.yaml }, c: { file: c.yaml }, d: { file: d.yaml }, again: { file: a.yaml } }
steps:
  - use: a
  - use: b
  - use: c
  - use: d
  - use: again
"""
    files = {"a.yaml": "name: A\nsteps:\n  - pres: Save\n  - jump: high", "c.yaml": b"name: \xff", "d.yaml": ""}
    told = faults(text, files)
    assert told[0] == "Line 5: The part's file b.yaml cannot be read: no such file or directory"
    assert [line.split(":")[0] for line in told[1:]] == [
        "a.yaml, line 3",
        "a.yaml, line 4",
        "c.yaml, line 1",
        "d.yaml, line 1",
    ]


def test_a_part_of_a_newer_version_is_refused_as_that() -> None:
    with pytest.raises(WalkthroughFault) as caught:
        whole(MAIN, {"parts/sign-in.yaml": "version: 99\nname: x"})
    assert caught.value.newer and str(caught.value).startswith("parts/sign-in.yaml, line 1: ")


def test_a_name_nothing_fills_is_a_fault_where_the_part_is_used() -> None:
    files = {"parts/sign-in.yaml": SIGN_IN}
    bare = MAIN.replace("    data: { email: anna@example.com }\n", "")
    said = "Line 6: Nothing says what “{email}” is, which its part asks for. Say it under “data:”"
    assert faults(bare, files) == [said], "the file's own rows are not played, so they fill nothing"
    assert whole(bare + "data: { email: x@example.com }", files).parts
    assert whole(bare, files, gives=["email"]).parts
    wrong = MAIN.replace("{ email: anna@example.com }", "{ email: x, emial: y }")
    assert faults(wrong, files) == ["Line 6: The part “sign in” takes no “emial”"]


def test_a_name_asked_for_deep_in_a_part_reaches_the_step_that_could_say_it() -> None:
    files = {
        "a.yaml": "name: A\nparts: { b: { file: b.yaml } }\nsteps:\n  - use: b\n    data: { one: '{two}', off: x }",
        "b.yaml": "name: B\nparts: { c: { steps: [{ press: '{three}' }] } }\nsteps: [{ press: '{one}' }, { use: c }]",
    }
    text = "name: x\nparts: { a: { file: a.yaml } }\nsteps:\n  - use: a\n    data: { three: Save }"
    assert faults(text, files) == [
        "Line 4: Nothing says what “{two}” is, which its part asks for. Say it under “data:”",
        "a.yaml, line 4: The part “b (a.yaml)” takes no “off”",
    ]


def test_each_row_says_what_a_part_asks_for() -> None:
    bare = MAIN.replace("    data: { email: anna@example.com }\n", "")
    text = bare + "rows:\n  - { email: a@example.com }\n  - { name: Nobody, other: x }\n  - { other: y }\n"
    said = "does not say what “email” is, which this part asks for"
    assert faults(text, {"parts/sign-in.yaml": SIGN_IN}) == [
        f"Line 6: The row “{row}” {said}" for row in ("3", "Nobody")
    ]


def test_a_file_that_leads_back_to_itself_is_refused() -> None:
    files = {
        "a.yaml": "name: A\nparts: { b: { file: b.yaml } }\nsteps: [{ use: b }]",
        "b.yaml": "name: B\nparts: { a: { file: ./a.yaml }, c: { steps: [{ press: Save }] } }\n"
        "steps:\n  - use: c\n  - use: a",
    }
    told = faults("name: x\nparts: { a: { file: a.yaml } }\nsteps: [{ use: a }]", files)
    assert told == [
        "a.yaml, line 3: The part “b (a.yaml)” leads back to itself, and would never end",
        "b.yaml, line 5: The part “a (b.yaml)” leads back to itself, and would never end",
    ]


def test_parts_stand_in_so_many_files_and_no_more(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(expand, "FILES_MAX", 5)

    def endless(name: str) -> str:
        return "name: x\nparts: { on: { file: deeper/x.yaml } }\nsteps: [{ use: on }]"

    text = "name: x\nparts: { on: { file: x.yaml } }\nsteps: [{ use: on }]"
    with pytest.raises(WalkthroughFault, match="line 3: Its parts stand in more than 5 files"):
        expand_walkthrough(read_walkthrough(text), endless)


def test_a_part_leaves_so_many_names_open_and_no_more() -> None:
    steps = "".join(f"  - press: '{{a{number}}}'\n" for number in range(expand.ASKS_MAX + 1))
    text = "name: x\nparts: { a: { file: a.yaml } }\nsteps: [{ use: a }]"
    assert faults(text, {"a.yaml": f"name: A\nsteps:\n{steps}"}) == [
        "a.yaml, line 3: The part “a” leaves more than 100 names to whoever uses it"
    ]


def test_the_files_of_the_parts_are_so_long_together_and_no_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(expand, "LETTERS_MAX", 2 * len(SIGN_IN) - 1)
    parts = "parts: { a: { file: a.yaml }, b: { file: b.yaml } }"
    text = f"name: x\ndata: {{ email: y }}\n{parts}\nsteps: [{{ use: a }}, {{ use: b }}]"
    assert faults(text, {"a.yaml": SIGN_IN, "b.yaml": SIGN_IN}) == [
        f"Line 4: The files of its parts have more than {2 * len(SIGN_IN) - 1} letters together"
    ]


def test_a_host_word_and_a_secret_in_a_part_are_carried() -> None:
    files = {"a.yaml": "name: A\nenv: mine\ndata: { word: { secret: PASSWORD } }\nsteps: [{ reload: hard }]"}
    text = "name: x\nparts: { a: { file: a.yaml } }\nsteps: [{ use: a }]"
    part = whole(text, files, host=["env", "reload"]).parts["a"]
    assert part.steps[0].host == {"reload": "hard"} and part.data == {"word": Secret("PASSWORD")}


# -- the files themselves ----------------------------------------------------------------------------------------------


def test_a_part_is_read_from_the_folder_and_from_nowhere_else(tmp_path: Path) -> None:
    folder = tmp_path / "walkthroughs"
    (folder / "notes").mkdir(parents=True)
    main = folder / "notes" / "add.yaml"
    (folder / "sign-in.yaml").write_text(SIGN_IN)
    (tmp_path / "outside.yaml").write_text(SIGN_IN)
    (folder / "notes" / "link.yaml").symlink_to(tmp_path / "outside.yaml")
    (folder / "notes" / "round.yaml").symlink_to(folder / "notes" / "round.yaml")
    (folder / "notes" / "folder.yaml").mkdir()
    (folder / "notes" / "long.yaml").write_bytes(b"#" * (expand.BYTES_MAX + 1))
    os.mkfifo(folder / "notes" / "pipe.yaml")
    assert read_beside(main, within=folder)("../sign-in.yaml") == SIGN_IN.encode()
    with pytest.raises(PermissionError, match="outside the folder"):
        read_beside(main)("../sign-in.yaml")
    wide = read_beside(main, within=folder)
    for name, why in {
        "link.yaml": "outside the folder",
        "../../outside.yaml": "outside the folder",
        "pipe.yaml": "not a file",
        "long.yaml": "longer than",
        "a\0b.yaml": "no file can be there",
    }.items():
        with pytest.raises(OSError, match=why):
            wide(name)
    for name in ("round.yaml", "folder.yaml", "none.yaml"):
        with pytest.raises(OSError):
            wide(name)
    text = "name: x\nparts: { a: { file: ../../outside.yaml } }\nsteps: [{ use: a }]"
    with pytest.raises(WalkthroughFault) as caught:
        expand_walkthrough(read_walkthrough(text), wide)
    said = (
        "Line 3: The part's file ../../outside.yaml cannot be read: it is outside the folder walkthroughs are read from"
    )
    assert str(caught.value) == said


@pytest.mark.allow_subprocess
def test_it_needs_no_device_and_nothing_of_one() -> None:
    ours = "[name for name in sys.modules if name.startswith('sim_mirror.c') or name == 'fcntl']"
    code = f"import sys, sim_mirror.flows.expand; print({ours})"
    assert (
        subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"
    )


# -- rows --------------------------------------------------------------------------------------------------------------

ROWS = (
    MAIN.replace("anna@example.com", "'{who}'")
    + "rows: [{ name: Anna, who: n }, { who: b }, { name: Row 2, who: c }]\n"
)


async def test_a_row_that_fails_names_its_row_and_the_others_are_played() -> None:
    plays = walkthrough_plays(whole(ROWS, {"parts/sign-in.yaml": SIGN_IN}))
    assert [play.name for play in plays] == ["Add a note · Anna", "Add a note · Row 2 2", "Add a note · Row 2"]
    results = []
    for play in plays:
        app = screen()
        if play.row and play.row.data["who"] == "b":
            app.leads = {}
        results.append(await played(play, app))
    assert [(one.row, one.outcome) for one in results] == [
        ("Anna", "passed"), ("Row 2 2", "failed"), ("Row 2", "passed"),
    ]  # fmt: skip
    assert "Hello" in results[1].why


def test_a_walkthrough_without_rows_is_played_once() -> None:
    found = read_walkthrough("name: Look\nsteps: [{ see: Notes }]")
    assert walkthrough_plays(found) == (FlowPlay(found),) and walkthrough_plays(found)[0].name == "Look"


async def test_parts_and_rows_give_the_same_steps_each_time() -> None:
    async def once() -> list[tuple[str, str, str, str]]:
        plays = walkthrough_plays(whole(ROWS, {"parts/sign-in.yaml": SIGN_IN}))
        results = [(play.name, await played(play, screen())) for play in plays]
        return [(name, step.number, step.said, step.state) for name, result in results for step in result.steps]

    first = await once()
    assert len(first) == 12 and first == await once() == await once()
    assert whole(ROWS, {"parts/sign-in.yaml": SIGN_IN}) == whole(ROWS, {"parts/sign-in.yaml": SIGN_IN})


# -- tags --------------------------------------------------------------------------------------------------------------


def test_tags_choose_and_one_that_matches_nothing_is_said() -> None:
    def tagged(tags: str) -> Walkthrough:
        return read_walkthrough(f"name: x\ntags: [{tags}]\nsteps: [{{ see: Notes }}]")

    found = {"a": tagged("smoke, notes"), "b": tagged("notes"), "c": tagged("smoke"), "d": tagged("slow")}
    assert list(tagged_walkthroughs(found, [])) == ["a", "b", "c", "d"]
    assert list(tagged_walkthroughs(found, ["smoke"])) == ["a", "c"]
    assert list(tagged_walkthroughs(found, ["slow", "notes"])) == ["a", "b", "d"]
    with pytest.raises(ValueError, match=r"No walkthrough has the tag “smok”. There is smoke, notes or slow"):
        tagged_walkthroughs(found, ["smoke", "smok"])
    plain = {"a": read_walkthrough("name: x\nsteps: [{ see: Notes }]")}
    with pytest.raises(ValueError, match=r"has the tag “one” or “two”. None of them has a tag"):
        tagged_walkthroughs(plain, ["one", "two", "one"])
