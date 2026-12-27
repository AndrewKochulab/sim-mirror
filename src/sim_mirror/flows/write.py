# SPDX-License-Identifier: Apache-2.0
"""A walkthrough, written: a new file, or the old one with only what changed in it.

People keep these files beside their code and read each change of them. So writing one back leaves everything alone that
still says the same: comments, blank lines, the order of the words, quotes and line ends. A walkthrough nothing changed
in is the same file, byte for byte. A comment that stands right above a step, or on its line, belongs to that step: it
moves with it, and goes with it when the step is taken out.

What is written is read again before it is given out, and is refused when it does not say what it should.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from difflib import SequenceMatcher
from math import log2
from typing import TypeGuard

import yaml

from sim_mirror.flows import read, schema
from sim_mirror.flows.model import Act, Carried, Check, Needs, Part, Row, Secret, Step, Target, Walkthrough, Words

LINE_MAX = 110
ID_LENGTH = 60

_BREAK = re.compile(r"\r\n?|\n")
_COMMENT_LINE = re.compile(r"[ \t]*#")


class SecretFound(ValueError):
    """A walkthrough holds something that looks like a secret. It is never written: a file is kept for ever."""


# -- What a value looks like in a file ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Word:
    """Something written on one line, as it is written."""

    text: str


@dataclass(frozen=True)
class _List:
    items: tuple[_Shape, ...]
    #: One of it is written without a list: ``see: Saved``.
    alone: bool = True
    #: Each stands on a line of its own, however short.
    tall: bool = False


@dataclass(frozen=True)
class _Map:
    entries: tuple[tuple[str, _Shape], ...]
    #: ``file``, ``step``, ``part``, or empty for plain words with their values.
    kind: str = ""

    def by_role(self) -> dict[str, tuple[str, _Shape]]:
        return {_role(self.kind, key): (key, shape) for key, shape in self.entries}


_Shape = _Word | _List | _Map


def _role(kind: str, key: str) -> str:
    """What a word stands for, where two words can stand in the same place: ``press`` and ``hold`` are both what a step
    does, so a step that changes from one to the other keeps its line and its comment."""
    if kind == "step" and key in schema.ACTS:
        return "does"
    return "name" if kind == "file" and key == "title" else key


#: What may stand in a file without quotes and is only ever those words, for any reader of YAML.
_PLAIN = re.compile(
    r"(?:[^\W\d_]|(?=\d+ [^\W\d_])\d)(?:[^\x00-\x20\x7f-\xa0\ufeff:#,\[\]{}?&*!|>'\"%@`\\]| (?! |\Z))*\Z"
)
_MEANS_MORE = frozenset({"true", "false", "yes", "no", "on", "off", "y", "n", "null"})
_ESCAPES = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _escaped(letter: str) -> str:
    if letter in _ESCAPES:
        return _ESCAPES[letter]
    if letter == " " or letter.isprintable():
        return letter
    return f"\\U{ord(letter):08x}" if ord(letter) > 0xFFFF else f"\\u{ord(letter):04x}"


def _quoted(text: str) -> str:
    if _PLAIN.match(text) and text.isprintable() and text.lower() not in _MEANS_MORE:
        return text
    return '"' + "".join(map(_escaped, text)) + '"'


def _said(words: Words) -> _Word:
    return _flow([("secret", words.name)]) if isinstance(words, Secret) else _Word(_quoted(words))


def _said_all(words: Iterable[str]) -> _List:
    return _List(tuple(_Word(_quoted(word)) for word in words))


def _flow(pairs: Iterable[tuple[str, str]]) -> _Word:
    inner = ", ".join(f"{key}: {value}".rstrip() for key, value in pairs)
    return _Word(f"{{ {inner} }}" if inner else "{}")


def _given(entries: Iterable[tuple[str, _Shape | None]], kind: str = "") -> _Map:
    """A mapping of what is there: nothing is written for what a walkthrough does not say."""
    return _Map(tuple((key, shape) for key, shape in entries if shape is not None), kind)


def _thing(target: Target, more: Sequence[tuple[str, str]] = ()) -> _Word:
    if not (target.kind or target.near or target.nth or more):
        return _Word(_quoted(target.name))
    if not target.kind:
        raise ValueError(f"say what kind of thing “{target.name}” is: without its kind, only its name can be written")
    return _flow(
        [
            (target.kind, _quoted(target.name) if target.name else "true"),
            *([("near", _quoted(target.near))] if target.near else []),
            *([("nth", str(target.nth))] if target.nth else []),
            *more,
        ]
    )


def _checks(checks: Sequence[Check]) -> _List | None:
    def one(check: Check) -> _Word:
        more = [("is", check.state)] if check.state else []
        more += [("count", str(check.count))] if check.count is not None else []
        more += [("value", _quoted(check.value))] if check.value is not None else []
        return _thing(check.target, more)

    return _List(tuple(map(one, checks))) if checks else None


def _act(act: Act) -> _Shape:
    verb, thing = act.verb, _thing(act.target).text if act.target else ""
    if verb == "type":
        said = _said(act.words)
        return _flow([("into", thing), ("text", said.text)]) if thing else said
    if verb == "keys":
        return _said_all(act.keys)
    if verb == "drag":
        return _flow([("from", thing), ("to", _thing(act.to).text if act.to else '""')])
    if verb == "swipe" and thing:
        return _flow([("from", thing), ("to", str(act.words))])
    if verb == "relaunch":
        return _Word("")
    if act.target:
        return _thing(act.target, [("holding", _quoted(act.holding))] if act.holding else [])
    return _said(act.words)


def _duration(ms: int) -> str:
    if ms % 60_000 == 0:
        return f"{ms // 60_000}m"
    return f"{ms // 1000}s" if ms % 1000 == 0 else f"{ms}ms"


def _data(data: Mapping[str, Words]) -> _Map | None:
    return _given((name, _said(words)) for name, words in data.items()) if data else None


def _host(carried: Carried) -> _Shape:
    if isinstance(carried, str):
        # The host reads its own keys, and `true` in quotes may be something else to it.
        return _Word(carried if carried in ("", "true", "false") or carried.isdecimal() else _quoted(carried))
    if isinstance(carried, list):
        return _List(tuple(map(_host, carried)), alone=False)
    return _Map(tuple((key, _host(value)) for key, value in carried.items()))


def _hosts(host: Mapping[str, Carried]) -> list[tuple[str, _Shape | None]]:
    return [(key, _host(value)) for key, value in host.items()]


def _step(step: Step) -> _Map:
    when = _Word("true") if step.maybe else _thing(step.when) if step.when else None
    return _given(
        [
            *([(step.act.verb, _act(step.act))] if step.act else []),
            *_hosts(step.host),
            ("in", _thing(step.inside) if step.inside else None),
            ("see", _checks(step.see)),
            ("gone", _checks(step.gone)),
            ("within", _Word(_duration(step.within_ms)) if step.within_ms else None),
            ("if", when),
            ("only", _said_all(step.only) if step.only else None),
            ("data", _data(step.data)),
            ("why", _Word(_quoted(step.why)) if step.why else None),
        ],
        "step",
    )


def _steps(steps: Sequence[Step]) -> _List:
    return _List(tuple(map(_step, steps)), alone=False, tall=True)


def _part(part: Part) -> _Map:
    must = [name for name, words in part.data.items() if words is None]
    usual = {name: words for name, words in part.data.items() if words is not None}
    takes = _List(_said_all(must).items, alone=False) if must else _data(usual)
    return _given(
        [
            ("file", _Word(_quoted(part.file)) if part.file else None),
            ("data", takes),
            ("steps", _steps(part.steps) if part.steps else None),
        ],
        "part",
    )


def _needs(needs: Needs) -> _Map | None:
    found: list[tuple[str, _Shape | None]] = []
    for name in schema.NEEDS:
        value = getattr(needs, name)
        if isinstance(value, Mapping):
            found.append((name, _data(value)))
        elif isinstance(value, tuple):
            found.append((name, _said_all(value) if value else None))
        else:
            found.append((name, _Word(_quoted(value)) if value else None))
    shape = _given(found)
    return shape if shape.entries else None


def _row(row: Row) -> _Map:
    name = [("name", _Word(_quoted(row.name)))] if row.name else []
    return _Map((*name, *((key, _said(words)) for key, words in row.data.items())))


def _file(walkthrough: Walkthrough) -> _Map:
    """The whole of it, in the order a new file has. What is not said is not written, the version neither: a file
    without one is of the first."""
    said = walkthrough
    parts = _Map(tuple((name, _part(part)) for name, part in said.parts.items()), "parts")
    return _given(
        [
            ("name", _Word(_quoted(said.name))),
            ("id", _Word(_quoted(said.id)) if said.id else None),
            ("app", _Word(_quoted(said.app)) if said.app else None),
            ("on", _said_all(said.on) if said.on else None),
            ("tags", _said_all(said.tags) if said.tags else None),
            ("why", _Word(_quoted(said.why)) if said.why else None),
            *_hosts(said.host),
            ("needs", _needs(said.needs)),
            ("data", _data(said.data)),
            ("rows", _List(tuple(map(_row, said.rows)), alone=False, tall=True) if said.rows else None),
            ("steps", _steps(said.steps)),
            ("always", _said_all(said.always) if said.always else None),
            ("retry", _Word(str(said.retry)) if said.retry else None),
            ("parts", parts if said.parts else None),
        ],
        "file",
    )


# -- Shapes as lines ---------------------------------------------------------------------------------------------------


def _settled(shape: _Shape) -> _Shape:
    """A part that is only its steps is written as their list."""
    if isinstance(shape, _Map) and shape.kind == "part" and [key for key, _ in shape.entries] == ["steps"]:
        return shape.entries[0][1]
    return shape


def _inline(shape: _Shape) -> str | None:
    """A shape on one line, or None for one that has lines of its own."""
    if isinstance(shape, _Word):
        return shape.text
    if isinstance(shape, _List):
        inner = [_inline(item) for item in shape.items]
        if shape.tall or None in inner:
            return None
        return inner[0] if shape.alone and len(inner) == 1 else f"[{', '.join(map(str, inner))}]"
    pairs = [(_quoted(key), _inline(value)) for key, value in shape.entries]
    if shape.kind not in ("", "part") or any(value is None for _, value in pairs):
        return None
    return _flow((key, str(value)) for key, value in pairs).text


def _entry(key: str, shape: _Shape, indent: int) -> list[str]:
    """``key: value`` on one line where it fits, else the key with its lines under it."""
    shape = _settled(shape)
    head, short = f"{' ' * indent}{_quoted(key) if key not in schema.TOP else key}:", _inline(shape)
    if short is not None and (isinstance(shape, _Word) or len(head) + len(short) < LINE_MAX):
        return [f"{head} {short}".rstrip()]
    return [head, *_lines(shape, indent + 2)]


def _lines(shape: _Shape, indent: int) -> list[str]:
    if isinstance(shape, _Map):
        return [line for key, value in shape.entries for line in _entry(key, value, indent)]
    assert isinstance(shape, _List)
    return [line for item in shape.items for line in _item(item, indent)]


def _bare(shape: _Shape) -> TypeGuard[_Map]:
    """A step that is one word: ``- relaunch``."""
    return isinstance(shape, _Map) and shape.kind == "step" and [value for _, value in shape.entries] == [_Word("")]


def _item(shape: _Shape, indent: int) -> list[str]:
    """One of a list, behind its dash."""
    dash = f"{' ' * indent}- "
    if _bare(shape):
        return [dash + shape.entries[0][0]]
    if not isinstance(shape, _Map) or shape.kind != "step":
        short = _inline(shape)
        if short is not None and (isinstance(shape, _Word) or len(dash) + len(short) < LINE_MAX):
            return [dash + short]
    lines = _lines(shape, indent + 2)
    return [dash + lines[0][indent + 2 :], *lines[1:]]


# -- The old file, with what changed -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Piece:
    """One word with its value, or one of a list, and the lines that go with it."""

    #: The comments right above it, whole lines.
    lead: str
    #: From its first letter to the end of its last line.
    body: str
    #: Blank lines, and comments set off by one, before what follows.
    gap: str = ""


class _Patch:
    """The old file's text. Each method gives the text a part of it becomes; nothing is changed in place."""

    def __init__(self, text: str) -> None:
        self.text = text
        found = _BREAK.search(text)
        self.eol = found[0] if found else "\n"
        self.dashes: list[int] = []
        self.comments: list[tuple[int, str]] = []
        end = 0
        for token in yaml.scan(text, Loader=read.Letters):
            begins = token.start_mark.index
            self.comments += [(end + one.start(), one[0]) for one in re.finditer(r"#[^\r\n]*", text[end:begins])]
            end = max(end, token.end_mark.index)
            if isinstance(token, yaml.BlockEntryToken):
                self.dashes.append(begins)

    # -- Where things are ---------------------------------------------------------------------------------------------

    def end(self, node: yaml.Node) -> int:
        """Where a value's last letter is. YAML itself says where the next one begins."""
        if not isinstance(node, yaml.ScalarNode) and not node.flow_style and node.value:
            last = node.value[-1]
            return self.end(last[1] if isinstance(last, tuple) else last)
        begins, end = node.start_mark.index, node.end_mark.index
        return begins + len(self.text[begins:end].rstrip()) if end > begins else int(begins)

    def line_begins(self, at: int) -> int:
        return max(self.text.rfind("\n", 0, at), self.text.rfind("\r", 0, at)) + 1

    def line_ends(self, at: int) -> int:
        found = _BREAK.search(self.text, at)
        return found.end() if found else len(self.text)

    def lead(self, begins: int, floor: int) -> int:
        """Where the comments right above a line begin."""
        found = self.line_begins(begins)
        while found > floor:
            above = self.line_begins(found - (2 if self.text[found - 2 : found] == "\r\n" else 1))
            if above < floor or not _COMMENT_LINE.match(self.text, above):
                break
            found = above
        return found

    # -- What becomes of them -----------------------------------------------------------------------------------------

    def written(self, lines: Sequence[str]) -> str:
        return "".join(line + self.eol for line in lines)

    def inner(self, node: yaml.Node, old: _Shape, new: _Shape, floor: int) -> tuple[int, int, str] | None:
        """A block's new text and the part of the old text it takes the place of; None when it has to be written anew.
        `floor` is where its lines may begin, for the comments above the first."""
        if isinstance(node, yaml.SequenceNode):
            old, new = _settled(old), _settled(new)
        begins: list[int]
        if isinstance(node, yaml.ScalarNode) or node.flow_style or not node.value:
            return None
        if isinstance(node, yaml.MappingNode) and isinstance(old, _Map) and isinstance(new, _Map):
            begins, ends = [key.start_mark.index for key, _ in node.value], [self.end(value) for _, value in node.value]
        elif isinstance(node, yaml.SequenceNode) and isinstance(old, _List) and isinstance(new, _List):
            begins = [self.dashes[bisect_left(self.dashes, item.start_mark.index) - 1] for item in node.value]
            ends = [self.end(item) for item in node.value]
        else:
            return None
        behind = begins[0] - self.line_begins(begins[0])
        # The first word of a step stands behind its dash, not on a line of its own.
        shares_line = bool(self.text[begins[0] - behind : begins[0]].strip())
        leads, floors = [], [floor, *(self.line_ends(end) for end in ends)]
        for number, one in enumerate(begins):
            leads.append(one if number == 0 and shares_line else self.lead(one, floors[number]))
        pieces = [
            _Piece(self.text[lead : self.line_begins(one)] if lead < one else "", self.text[one:after], "")
            for lead, one, after in zip(leads, begins, floors[1:], strict=True)
        ]
        pieces = [
            replace(piece, gap=self.text[after:lead])
            for piece, after, lead in zip(pieces, floors[1:], [*leads[1:], floors[-1]], strict=True)
        ]
        if isinstance(node, yaml.MappingNode) and isinstance(old, _Map) and isinstance(new, _Map):
            pieces = self.words(node, old, new, pieces, behind)
        elif isinstance(old, _List) and isinstance(new, _List):
            pieces = self.items(node, old, new, pieces, behind)
        if pieces and not pieces[-1].gap.strip():
            pieces[-1] = replace(pieces[-1], gap="")  # A blank line stands between two things.
        pad = " " * behind
        text = "".join(
            piece.body + piece.lead + piece.gap
            if number == 0 and shares_line
            else piece.lead + pad + piece.body + piece.gap
            for number, piece in enumerate(pieces)
        )
        return leads[0], floors[-1], text

    def words(self, node: yaml.MappingNode, old: _Map, new: _Map, pieces: list[_Piece], indent: int) -> list[_Piece]:
        """A mapping's pieces: each word in its old place, a new one behind the word it follows in a new file."""
        was, now = old.by_role(), new.by_role()
        there = [_role(new.kind, str(key.value)) for key, _ in node.value]
        found: list[tuple[str, _Piece]] = []
        for role, (key, value), piece in zip(there, node.value, pieces, strict=True):
            if was.get(role) == now.get(role):
                found.append((role, piece))
            elif role in now:
                found.append((role, replace(piece, body=self.changed(key, value, was.get(role), now[role]))))
            elif found:
                found[-1] = (found[-1][0], _closed_up(found[-1][1], piece))
        before = ""
        for role, (word, shape) in now.items():
            if role not in there and was.get(role) != now[role]:
                at = next((at + 1 for at, (other, _) in enumerate(found) if other == before), 0)
                body = self.written(_entry(word, shape, indent))[indent:]
                gap = ""
                if at:
                    gap, found[at - 1] = found[at - 1][1].gap, (before, replace(found[at - 1][1], gap=""))
                found.insert(at, (role, _Piece("", body, gap)))
            if any(role == other for other, _ in found):
                before = role
        return [piece for _, piece in found]

    def changed(self, key: yaml.Node, value: yaml.Node, was: tuple[str, _Shape] | None, now: tuple[str, _Shape]) -> str:
        """A word whose value changed: its comments stay, and so does every line in it that still says the same."""
        begins, ends = key.start_mark.index, self.line_ends(self.end(value))
        colon = self.text.index(":", key.end_mark.index) + 1
        word, shape = now
        renamed = was is not None and was[0] != word
        head = (word if renamed else self.text[begins : key.end_mark.index]) + self.text[key.end_mark.index : colon]
        inner = self.inner(value, was[1], shape, self.line_ends(colon)) if was is not None else None
        if inner:
            begin, end, text = inner
            return head + self.text[colon:begin] + text + self.text[end:ends]
        indent = key.start_mark.column
        lines = _entry(word, shape, indent)
        lines[0] = head + lines[0].split(":", 1)[1]
        return self.anew(lines, colon, value, indent)

    def anew(self, lines: list[str], begins: int, value: yaml.Node, indent: int) -> str:
        """New lines in the place of a value, with the comments that stood in it: the one on its line stays there, and
        what stood between its lines comes after them."""
        end = self.end(value)
        spread = _BREAK.search(self.text, begins, end)
        own_lines = spread is not None and self.text[begins : spread.start()].strip()[:1] in ("", "#")
        first = begins if own_lines else end
        tail = self.text[first : self.line_ends(first)]
        kept = [words for at, words in self.comments if first + len(tail) <= at < end or begins <= at < first]
        lines[0] += _BREAK.sub("", tail).rstrip() if "#" in tail else ""
        return self.written([*lines, *(" " * indent + words for words in kept)])

    def items(self, node: yaml.Node, old: _List, new: _List, pieces: list[_Piece], indent: int) -> list[_Piece]:
        """A list's pieces: what is still in it keeps its text, wherever it moved to."""
        found: list[_Piece] = []
        loose = ""
        pairs = list(_paired(old.items, new.items))
        left = {at for at, to in pairs if to is None and at is not None}
        for at, to in pairs:
            if to is None:
                assert at is not None
                if found:
                    found[-1] = _closed_up(found[-1], pieces[at])
                elif "#" in pieces[at].gap:
                    loose += pieces[at].gap
                continue
            shape = new.items[to]
            if at is None:
                moved = next((one for one in sorted(left) if old.items[one] == shape), None)
                gap = ""
                if found:
                    gap, found[-1] = found[-1].gap, replace(found[-1], gap="")
                if moved is None:
                    found.append(_Piece("", self.written(_item(shape, indent))[indent:], gap))
                else:
                    left.discard(moved)
                    found.append(replace(pieces[moved], gap=gap))
            elif old.items[at] == shape:
                found.append(pieces[at])
            else:
                found.append(replace(pieces[at], body=self.changed_item(node.value[at], old.items[at], shape, indent)))
        return [replace(found[0], lead=loose + found[0].lead), *found[1:]] if found else []

    def changed_item(self, node: yaml.Node, old: _Shape, new: _Shape, indent: int) -> str:
        dash = self.dashes[bisect_left(self.dashes, node.start_mark.index) - 1]
        inner = self.inner(node, old, new, self.line_ends(dash)) if not _bare(new) else None
        if inner:
            begin, end, text = inner
            return self.text[dash:begin] + text + self.text[end : self.line_ends(self.end(node))]
        lines = _item(new, indent)
        lines[0] = lines[0][indent:]
        return self.anew(lines, node.start_mark.index, node, indent + 2)


def _closed_up(piece: _Piece, gone: _Piece) -> _Piece:
    """A piece whose neighbour below is taken out: what was set off from that one stays, one blank line of two."""
    return replace(piece, gap=piece.gap + gone.gap if "#" in gone.gap else piece.gap or gone.gap)


def _alike(old: _Shape, new: _Shape) -> int:
    """How much of the one is still in the other."""
    if isinstance(old, _Map) and isinstance(new, _Map):
        was, now = old.by_role(), new.by_role()
        return sum(4 if was[role] == now[role] else 1 for role in was if role in now)
    return 0


def _paired(old: Sequence[_Shape], new: Sequence[_Shape]) -> Iterator[tuple[int | None, int | None]]:
    """Which of the new ones is which of the old: (old, new), with None for one that is only on one side."""
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
    rest = [at for what, at, end, _, _ in blocks if what != "equal" for at in range(at, end)]
    moved: set[int] = set()
    arrived: set[int] = set()
    for what, _, _, to, to_end in blocks:
        for one in range(to, to_end) if what != "equal" else ():
            came = next((at for at in rest if at not in moved and old[at] == new[one]), None)
            if came is not None:
                moved.add(came)
                arrived.add(one)
    for what, at, at_end, to, to_end in blocks:
        if what == "equal":
            yield from zip(range(at, at_end), range(to, to_end), strict=True)
            continue
        # What moved is taken out here and put in there; the others are looked at beside what took their place.
        here = [one for one in range(at, at_end) if one not in moved]
        there = [one for one in range(to, to_end) if one not in arrived]
        yield from ((one, None) for one in range(at, at_end) if one in moved)
        pairs = {new_one: old_one for old_one, new_one in _matched(old, new, here, there) if new_one is not None}
        yield from ((one, None) for one in here if one not in pairs.values())
        yield from ((pairs.get(one), one) for one in range(to, to_end))


def _matched(
    old: Sequence[_Shape], new: Sequence[_Shape], olds: Sequence[int], news: Sequence[int]
) -> Iterator[tuple[int | None, int | None]]:
    """The pairing, in order, that keeps the most of what is there."""
    rows, columns = len(olds) + 1, len(news) + 1
    best = [[0] * columns for _ in range(rows)]
    for row in range(rows - 2, -1, -1):
        for column in range(columns - 2, -1, -1):
            pair = 1 + 2 * _alike(old[olds[row]], new[news[column]]) + best[row + 1][column + 1]
            best[row][column] = max(pair, best[row + 1][column], best[row][column + 1])
    row = column = 0
    while row < rows - 1 or column < columns - 1:
        if row < rows - 1 and best[row][column] == best[row + 1][column]:
            yield olds[row], None
            row += 1
        elif column < columns - 1 and best[row][column] == best[row][column + 1]:
            yield None, news[column]
            column += 1
        else:
            yield olds[row], news[column]
            row, column = row + 1, column + 1


# -- Secrets -----------------------------------------------------------------------------------------------------------

#: How keys that services give out begin.
_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:gh[pousr]_|github_pat_|glpat-|xox[abeoprs]-|sk-|sk_live_|rk_live_|AKIA|ASIA"
    r"|AIza|npm_|pypi-|eyJ)[\w.-]{12,}|\bBearer [\w.-]{12,}|://[^/\s:@{}]*:[^/\s@{}]+@",
    re.ASCII,
)
#: What a field or a value is called that holds a secret.
_SECRET_WORD = re.compile(
    r"\b(?:password|passwort|passcode|passphrase|secret|token|pin|api ?key|private ?key)\b", re.IGNORECASE
)
_BETWEEN_WORDS = re.compile(r"[\W_]+|(?<=[a-z0-9])(?=[A-Z])")
_RANDOM = re.compile(r"[A-Za-z0-9]{20,}")


def _drawn_at_random(words: str) -> bool:
    """Letters and digits nobody would think of: long, of every sort, and hardly one of them twice."""
    for run in _RANDOM.findall(words):
        spread = -sum(count / len(run) * log2(count / len(run)) for count in Counter(run).values())
        digits = sum(letter.isdigit() for letter in run)
        if spread > 3.5 and digits > 2 and digits < len(run) and run != run.lower() and run != run.upper():
            return True
    return False


def _secrets(walkthrough: Walkthrough) -> Iterator[str]:
    """What in a walkthrough looks like a secret, said without the secret."""
    steps = [("a step", step) for step in walkthrough.steps]
    steps += [(f"the part “{name}”", step) for name, part in walkthrough.parts.items() for step in part.steps]
    given = [walkthrough.data, *(row.data for row in walkthrough.rows), *(step.data for _, step in steps)]
    given += [{k: v for k, v in part.data.items() if v is not None} for part in walkthrough.parts.values()]
    for data in given:
        for name, words in data.items():
            if isinstance(words, str) and (_is_secret(words) or (_holds_secret(name) and _literal(words))):
                yield f"“{name}” in the data"
    for where, step in steps:
        act = step.act
        if act is not None and isinstance(act.words, str):
            into = act.target.name if act.verb == "type" and act.target else ""
            if _is_secret(act.words) or (_holds_secret(into) and _literal(act.words)):
                yield f"what is typed into “{into}”" if into else f"what {where} writes or opens"
        names = [thing.name for thing in (act.target, act.to) if thing] if act else []
        for check in (*step.see, *step.gone):
            names += [check.target.name, check.value or ""]
        if any(_KEY.search(name) for name in names):
            yield f"what {where} looks for"


def _is_secret(words: str) -> bool:
    return bool(_KEY.search(words)) or _drawn_at_random(words)


def _holds_secret(name: str) -> bool:
    """``accessToken``, ``Your PIN`` and ``client_secret``, and not ``Shopping``."""
    return bool(_SECRET_WORD.search(_BETWEEN_WORDS.sub(" ", name)))


def _literal(words: str) -> bool:
    """Words that stand there themselves, and are not filled in from somewhere."""
    return bool(read.PLACEHOLDER.sub("", words).strip())


# -- The way in --------------------------------------------------------------------------------------------------------


def new_id(name: str, taken: Collection[str] = ()) -> str:
    """What a walkthrough is known by for ever, made from its first name, in whatever alphabet it is written."""
    plain = re.sub(r"[\W_]+", "-", name.lower()).strip("-")[:ID_LENGTH].strip("-") or "walkthrough"
    found, number = plain, 2
    while found in taken:
        found, number = f"{plain}-{number}", number + 1
    return found


def _with_id(walkthrough: Walkthrough, before: Walkthrough | None) -> Walkthrough:
    """The walkthrough with its id, which is made once. One that had none is known by the name it had."""
    if before is None or not before.id:
        return walkthrough if walkthrough.id else replace(walkthrough, id=new_id((before or walkthrough).name))
    if walkthrough.id and walkthrough.id != before.id:
        raise ValueError(f"the id “{before.id}” is for ever: a walkthrough with another id is another file")
    return replace(walkthrough, id=before.id)


def write_walkthrough(
    walkthrough: Walkthrough, old: bytes | None = None, *, host: Collection[str] = (), gives: Collection[str] = ()
) -> bytes:
    """The file that says this walkthrough: `old` with what changed, or a new one.

    `host` and `gives` are those of `read_walkthrough`. An empty id is made from the name. Raises `SecretFound` for
    something that looks like a secret, `WalkthroughFault` when what is to be written could not be played or `old`
    cannot be read, and ValueError when a file cannot say it.
    """
    found = next(_secrets(walkthrough), None)
    if found:
        raise SecretFound(f"This looks like a secret: {found}. Write its name, {{secret: NAME}}, and it is asked for")
    before = read.read_walkthrough(old, host=host, gives=gives) if old is not None else None
    if old is not None and before is not None and replace(walkthrough, id=walkthrough.id or before.id) == before:
        return old
    walkthrough = _with_id(walkthrough, before)
    if old is None or before is None:
        written = "\n".join(_lines(_file(walkthrough), 0)) + "\n"
        mark = b""
    else:
        written, mark = _patched(old, before, walkthrough)
    if read.read_walkthrough(written, host=host, gives=gives) != walkthrough:
        raise ValueError(f"a file cannot say this: {_differs(written, walkthrough, host, gives)}")
    return mark + written.encode("utf-8")


def _patched(old: bytes, before: Walkthrough, after: Walkthrough) -> tuple[str, bytes]:
    text = read.decoded(old)
    whole = text.endswith(("\n", "\r"))
    patch = _Patch(text if whole else text + (_BREAK.search(text) or ["\n"])[0])
    node = read.compose(patch.text)
    first = node.start_mark.index
    inner = patch.inner(node, _file(before), _file(after), patch.line_begins(first))
    if inner is None:  # The whole file stands in brackets.
        written = patch.anew(_lines(_file(after), 0), first, node, 0)
        return patch.text[:first] + written, old[: old.startswith(b"\xef\xbb\xbf") and 3]
    begin, end, new = inner
    written = patch.text[:begin] + new + patch.text[end:]
    if not whole:
        written = written.removesuffix(patch.eol)
    return written, b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b""


def _differs(written: str, walkthrough: Walkthrough, host: Collection[str], gives: Collection[str]) -> str:
    """Which of a walkthrough's values came back as something else."""
    again = read.read_walkthrough(written, host=host, gives=gives)
    return ", ".join(one.name for one in fields(again) if getattr(again, one.name) != getattr(walkthrough, one.name))
