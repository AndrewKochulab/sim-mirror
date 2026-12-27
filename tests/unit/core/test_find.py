# SPDX-License-Identifier: Apache-2.0
"""One thing by its whole name and its kind, or a refusal that says why: never a guess."""

from __future__ import annotations

import unicodedata

import pytest

from sim_mirror.core import find
from sim_mirror.flows.driver import Box, FlowThing
from sim_mirror.flows.model import Target


def thing(kind: str, name: str = "", box: Box | None = None, **more: object) -> FlowThing:
    return FlowThing(kind, name, box=box, **more)  # type: ignore[arg-type]


def refused(things: list[FlowThing], target: Target, inside: Target | None = None, **more: bool) -> find.NotFound:
    with pytest.raises(find.NotFound) as caught:
        find.one(things, target, inside, **more)  # type: ignore[arg-type]
    return caught.value


SAVE = thing("button", "Save", (10, 10, 80, 40))
NOTE = [thing("heading", "New note"), thing("field", "Title", value="Milk"), SAVE, thing("button", "Save as…")]


def test_one_thing_is_found_by_its_whole_name_and_its_kind() -> None:
    assert find.one(NOTE, Target("Save", "button")) is SAVE
    assert find.one(NOTE, Target("Save")) is SAVE, "“Save as…” is another name"
    assert find.one(NOTE, Target("New…", "text")).kind == "heading", "a heading is words that are read"
    assert find.one([thing("cell", "Alice")], Target("Alice", "row")).name == "Alice", "one reader's row is a cell"
    assert find.one(NOTE, Target("", "field")).name == "Title", "the only one of its kind needs no name"
    assert find.one([thing("button", "x", id="save-it")], Target("save-it", "id")).name == "x"


def test_none_says_what_was_looked_for() -> None:
    missing = refused(NOTE, Target("save", "button"))
    assert (str(missing), missing.why, missing.alike) == ("there is no button “save”", "none", ())
    assert str(refused(NOTE, Target("Sav"))) == "there is no “Sav”"
    assert str(refused(NOTE, Target("Milk", "field"))) == "there is no field “Milk”", "a field goes by its label"
    assert find.one([thing("field", value="Milk")], Target("Milk", "field")).value == "Milk", "for want of one, by it"
    assert str(refused([], Target("", "dialog"))) == "there is no dialog"


def test_two_that_match_are_refused_and_both_are_named() -> None:
    two = [SAVE, thing("button", "Save", (10, 500, 80, 40))]
    both = refused(two, Target("Save", "button"))
    assert str(both) == "2 things are button “Save”: button “Save” at 50,30, button “Save” at 50,520"
    assert both.why == "several" and both.alike == tuple(two)
    assert find.one(two, Target("Save", "button", nth=2)) is two[1], "unless somebody says which"
    assert str(refused(two, Target("Save", "button", nth=3))) == "there are only 2 of button “Save”"
    assert str(refused([SAVE] * 9, Target("Save"))).endswith(" and 3 more")


def test_what_only_says_the_name_gives_way_to_what_can_be_pressed() -> None:
    row = [thing("text", "Delete"), thing("button", "Delete")]
    assert find.one(row, Target("Delete"), pressed=True) is row[1]
    assert refused(row, Target("Delete")).why == "several"
    assert find.one(row[:1], Target("Delete"), pressed=True) is row[0], "with nothing better the words are pressed"
    label = [thing("text", "Title"), thing("field", "Title")]
    assert find.one(label, Target("Title"), kinds=find.FIELDS) is label[1]


def test_what_something_is_in_front_of_is_left_out() -> None:
    behind = thing("button", "Save", covered="keyboard")
    assert find.one([behind, SAVE], Target("Save")) is SAVE
    under = refused([behind], Target("Save", "button"))
    assert (str(under), under.why, under.alike) == ("button “Save” is covered by keyboard", "covered", (behind,))


ROWS = [
    thing("list", "Notes", (0, 0, 400, 300)),
    thing("row", "", (0, 0, 400, 100)),
    thing("text", "Milk", (10, 40, 80, 20)),
    thing("button", "Delete", (300, 30, 80, 40)),
    thing("row", "", (0, 100, 400, 100)),
    thing("text", "Bread", (10, 140, 80, 20)),
    thing("button", "Delete", (300, 130, 80, 40)),
    thing("button", "Delete", (300, 600, 80, 40)),
]


def test_in_a_row_that_is_known_by_what_stands_in_it() -> None:
    assert find.one(ROWS, Target("Delete", "button"), Target("Bread", "row")) is ROWS[6]
    assert len(find.every(ROWS, Target("Delete"), Target("Notes"))) == 2, "what is outside its edges is not in it"
    assert find.place(ROWS, Target("Bread", "row")) is ROWS[4]
    nowhere = refused(ROWS, Target("Delete"), Target("Eggs", "row"))
    assert (str(nowhere), nowhere.why) == ("there is no row “Eggs” to look in", "no_place")
    absent = refused(ROWS, Target("Share", "button"), Target("Milk", "row"))
    assert str(absent) == "there is no button “Share” in row “Milk”"
    assert refused(ROWS, Target("Delete"), Target("", "row")).why == "several", "two rows, and nothing says which"
    assert find.one(ROWS, Target("Delete"), Target("", "row", nth=2)) is ROWS[6]
    assert find.place([*ROWS, thing("text", "2 left", (100, 140, 80, 20))], Target("", "row", "2 left")) is ROWS[4]


def test_what_is_in_what_is_told_where_a_driver_says_it() -> None:
    tree = [
        thing("dialog", "Rename"),
        thing("group", inside=0),
        thing("button", "OK", inside=1),
        thing("button", "OK"),
        thing("list", "Outer"),
        thing("list", "", inside=4),
        thing("row", "One", inside=5),
        thing("button", "Lost", inside=99),
    ]
    assert find.one(tree, Target("OK"), Target("", "dialog")) is tree[2]
    assert find.place(tree, Target("", "list")) is tree[5], "of one in the other the inner one is meant"
    assert find.every(tree, Target("Lost"), Target("Outer")) == []
    circle = [thing("button", "A", inside=1), thing("group", "B", inside=0), thing("list", "C")]
    assert find.every(circle, Target("A"), Target("C")) == [], "a driver that contradicts itself ends no player"
    assert find.every(circle, Target("A", near="B")) == [circle[0]]


def test_the_one_near_some_words_is_the_one_in_their_row_or_part() -> None:
    assert find.one(ROWS, Target("Delete", "button", near="Milk")) is ROWS[3]
    tree = [
        thing("group"), thing("text", "Milk", inside=0), thing("button", "Delete", inside=0),
        thing("group"), thing("text", "Bread", inside=3), thing("button", "Delete", inside=3),
    ]  # fmt: skip
    assert find.one(tree, Target("Delete", near="Bread")) is tree[5]
    assert str(refused(tree, Target("Delete", near="Eggs"))) == "there is no “Eggs” for it to be near"
    assert refused([*tree, thing("text", "Shop")], Target("Delete", near="Shop")).why == "several", "two as near"


def test_the_window_in_front_is_meant_when_no_name_says_which() -> None:
    two = [thing("dialog", "Settings"), thing("alert", "Sure?"), thing("button", "OK", inside=1)]
    assert find.one(two, Target("", "dialog")) is two[1] and find.one(two, Target("", "beside")) is two[1]
    assert find.one(two, Target("Settings", "beside")) is two[0]
    assert find.one(two, Target("OK"), Target("", "dialog")) is two[2]
    assert refused([SAVE], Target("Save", "beside")).why == "none", "only a window is pressed beside"


@pytest.mark.parametrize("name", ["Зберегти нотатку", "حفظ الملاحظة", "保存备忘录", "Straße öffnen", "Café"])
def test_other_alphabets_and_right_to_left(name: str) -> None:
    drawn = thing("button", unicodedata.normalize("NFD", f" {name.replace(' ', chr(160))}  "))
    assert find.one([drawn, thing("button", name[:-1])], Target(name, "button")) is drawn
    assert find.one([drawn], Target(f"{name[:3]}…", "button")) is drawn


def test_words_are_a_whole_name_or_stand_in_what_is_read() -> None:
    assert find.reads(NOTE, "", "Milk") and not find.reads(NOTE, "", "note")
    read = "3 notes · saved just now"
    assert find.reads([], read, "saved just now") and find.reads([], read, "3 notes…")
    assert not find.reads([], read, "save") and not find.reads([], read, "notes · save"), "never a piece of a word"
    assert find.reads([], "unsaved, saved", "saved") and not find.reads([], read, "")
    part = [thing("main", text="All saved"), thing("text", "Milk", inside=0)]
    assert find.reads(part, "elsewhere", "saved", Target("", "main"))
    assert find.reads(part, "", "Milk", Target("", "main"))
    assert not find.reads(part, "elsewhere", "elsewhere", Target("", "main"))


def test_how_a_message_names_things() -> None:
    assert find.said(Target("Save", "button", "Title", 2), Target("", "dialog")) == (
        "button “Save” near “Title”, number 2 in dialog"
    )
    assert find.said(Target("Sheet", "beside")) == "“Sheet”" and find.said(Target("")) == "anything"
    assert find.named(thing("field", value="Milk")) == "field “Milk”" and find.named(thing("image")) == "image"
    assert find.named(thing("secure", value="hunter2", box=(0, 0, 10, 10))) == "secure at 5,5", "never what is typed"
