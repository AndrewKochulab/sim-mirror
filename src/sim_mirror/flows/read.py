# SPDX-License-Identifier: Apache-2.0
"""A walkthrough's file, read: its text in, a `Walkthrough` out -- or every fault in it, each with its line.

A file with any fault is not played, not even up to the fault: half a walkthrough tests something nobody wrote. A file
made for a newer version of the format is refused whole, before anything else in it is looked at.

YAML is read as text only. In YAML 1.1 the word ``on`` is the value true and ``010`` is eight; here a word is what
stands there, and `schema` says which of them is a number. Anchors, tags and several documents in one file are refused:
a walkthrough says what it does where it does it.

What only a host understands stands under keys the host names (`host`): at the top, as a step of its own, or beside a
step. They are carried as they are and never judged.

This is the only module that imports yaml.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from difflib import get_close_matches
from typing import TypeVar

import yaml

from sim_mirror.flows import schema
from sim_mirror.flows.model import (
    Act,
    Carried,
    Check,
    Fault,
    Needs,
    Part,
    Row,
    Secret,
    Step,
    Target,
    Walkthrough,
    WalkthroughFault,
    Words,
)

#: A walkthrough is written by hand: a file longer than this is something else.
CHARS_MAX = 100_000
#: How deep a file nests. A step in a part is six deep; a host's own keys may go further.
DEPTH_MAX = 24
#: The most faults said of one file. A file with more is something else, and is read no further.
FAULTS_MAX = 100
#: How many words that are not known a nearest one is looked for, and how many of the known ones are named.
NEAR_MAX, NAMED_MAX = 20, 24
#: Values the player gives every walkthrough: ``{n}`` is the number of this play, for a name nobody used before.
GIVEN = frozenset({"n"})

#: The steps named to somebody whose word is not one: what nearly every walkthrough is made of.
MOST_USED = "open, press, type or see"

#: ``{title}`` in words. Two brackets are a bracket: ``{{title}}`` stays as it is.
PLACEHOLDER = re.compile(r"(?<!\{)\{([A-Za-z][A-Za-z0-9_-]*)\}(?!\})")
_LANGUAGE = re.compile(r"\A[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")
_REGION = re.compile(r"\A[A-Z]{2}\Z")
_PLACE = re.compile(r"\A(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\Z")
_BUNDLE_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,254}\Z")
_INDENTED_BY_TAB = re.compile(r"[ ]*\t")

T = TypeVar("T")


class Letters(yaml.BaseLoader):  # type: ignore[misc]  # PyYAML has no types
    """Every scalar stays the text it is, and what makes YAML more than a list of words is refused with its line."""

    depth = 0
    _in_words = False

    def scan_plain(self) -> yaml.Token:
        self._in_words = True
        try:
            return super().scan_plain()
        finally:
            self._in_words = False

    def peek(self, index: int = 0) -> str:
        """The letter ahead. Within words a question mark is a letter like any other, as YAML 1.2 has it: PyYAML ends
        ``{heading: What next?}`` at it. Only the look ahead is changed; the words keep their question mark."""
        letter = str(super().peek(index))
        return "x" if self._in_words and letter == "?" else letter

    def compose_node(self, parent: yaml.Node | None, index: object) -> yaml.Node | None:
        event = self.peek_event()
        line = event.start_mark.line + 1
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
            raise WalkthroughFault(
                (Fault(line, "“&” and “*” are not used here. Write the words again, or use a part"),)
            )
        if getattr(event, "tag", None) is not None:
            raise WalkthroughFault((Fault(line, f"“{event.tag}” is not used here. Every word is text"),))
        if self.depth >= DEPTH_MAX:
            raise WalkthroughFault((Fault(line, "This goes too deep"),))
        self.depth += 1
        node: yaml.Node | None = super().compose_node(parent, index)
        self.depth -= 1
        return node


def line_of(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


def _yaml_fault(error: yaml.YAMLError, text: str) -> Fault:
    """What YAML's own complaint means to somebody who wrote a list of steps."""
    if isinstance(error, yaml.reader.ReaderError):
        return Fault(text.count("\n", 0, error.position) + 1, "A sign that cannot be seen stands here. Take it out")
    assert isinstance(error, yaml.MarkedYAMLError)
    problem = error.problem or ""
    quoted = "quoted" in (error.context or "") and "escape" not in problem
    opened = error.context_mark if quoted else None
    mark = opened or error.problem_mark
    line = (mark.line if mark else 0) + 1
    if opened:
        return Fault(line, "A quote is opened here and never closed")
    if "mapping values are not allowed" in problem:
        return Fault(line, "There is a “:” too many. Put the words in quotes")
    begins = re.search(r"found character '(.+?)' that cannot start", problem)
    if begins:
        return Fault(line, f"Words that begin with “{begins[1]}” stand in quotes")
    if "escape" in problem:
        return Fault(line, "In double quotes “\\” begins a special sign. Write it twice, or use single quotes")
    if "single document" in (error.context or ""):
        return Fault(line, "One file is one walkthrough. Put what follows “---” into a file of its own")
    return Fault(line, "This could not be read. Look at the spaces before it, and at brackets and quotes")


def compose(text: str) -> yaml.MappingNode:
    """A file's nodes, with where each stands in the text. Raises `WalkthroughFault` for what is not even a list of
    words with their values."""
    if len(text) > CHARS_MAX:
        raise WalkthroughFault((Fault(1, f"This is longer than {CHARS_MAX:,} letters: too long for a walkthrough"),))
    tabs = [number for number, line in enumerate(re.split(r"\r\n?|\n", text), 1) if _INDENTED_BY_TAB.match(line)]
    if tabs:
        raise WalkthroughFault(tuple(Fault(line, "This begins with a tab. Use spaces") for line in tabs[:FAULTS_MAX]))
    try:
        node = Letters(text).get_single_node()
    except yaml.YAMLError as error:
        raise WalkthroughFault((_yaml_fault(error, text),)) from error
    if node is None:
        raise WalkthroughFault((Fault(1, "There is nothing in it. Begin with a name and its steps"),))
    if not isinstance(node, yaml.MappingNode):
        raise WalkthroughFault((Fault(line_of(node), "Begin with “name:”, then “steps:”"),))
    return node


class _Enough(Exception):
    """So much is wrong with a file that the rest is not read."""


def one_of(words: Iterable[str]) -> str:
    """``open, press or type`` -- the first of them, where there are very many."""
    *most, last = list(words)[:NAMED_MAX]
    return f"{', '.join(most)} or {last}" if most else last


def _text(node: yaml.Node) -> str | None:
    return str(node.value) if isinstance(node, yaml.ScalarNode) else None


def _plain_true(node: yaml.Node) -> bool:
    """``true`` as a flag, not the word in quotes."""
    return isinstance(node, yaml.ScalarNode) and node.style is None and node.value == "true"


def _carried(node: yaml.Node) -> Carried:
    if isinstance(node, yaml.MappingNode):
        return {str(_text(key) or ""): _carried(value) for key, value in node.value}
    if isinstance(node, yaml.SequenceNode):
        return [_carried(item) for item in node.value]
    return str(node.value)


def places(words: Words | None) -> Iterator[str]:
    """The names words are filled from: ``title`` for ``{title}``."""
    if isinstance(words, str):
        yield from PLACEHOLDER.findall(words)


class _Reader:
    """One reading of one file. Each part of it is read as far as it can be, so that all faults are said at once."""

    def __init__(self, host: Collection[str], gives: Collection[str]) -> None:
        self.host = frozenset(host)
        self.gives = GIVEN | frozenset(gives)
        self.faults: list[Fault] = []
        self._near = NEAR_MAX

    # -- Small things ------------------------------------------------------------------------------------------------

    def fault(self, at: yaml.Node | int, message: str) -> None:
        line = at if isinstance(at, int) else line_of(at)
        if len(self.faults) >= FAULTS_MAX:
            self.faults.append(Fault(line, "There is more wrong from here on. Mend what is said first"))
            raise _Enough
        self.faults.append(Fault(line, message))

    def unknown(self, at: yaml.Node, word: str, what: str, known: Collection[str]) -> None:
        """A word that is not one of those known: the nearest of them when it looks like a slip, else all."""
        self._near -= 1
        near = get_close_matches(word, known, n=1) if self._near >= 0 and len(word) <= schema.NAME_MAX else []
        self.fault(at, f"“{word}” is not {what}. " + (f"Did you mean {near[0]}?" if near else f"Try {one_of(known)}"))

    def no_step(self, at: yaml.Node, word: str) -> None:
        self.fault(at, f"“{word}” is not a step. Try {MOST_USED}")

    def pairs(self, node: yaml.Node, what: str) -> list[tuple[str, yaml.Node, yaml.Node]]:
        """A mapping's words with their values, each word once."""
        if not isinstance(node, yaml.MappingNode):
            self.fault(node, f"{what} is written as words with their values, such as “name: value”")
            return []
        found: list[tuple[str, yaml.Node, yaml.Node]] = []
        said: set[str] = set()
        for key, value in node.value:
            word = _text(key)
            if word is None or not word:
                self.fault(key, "A word stands before “:”")
            elif word in said:
                self.fault(key, f"“{word}” is said twice")
            else:
                said.add(word)
                found.append((word, key, value))
        return found

    def word(self, node: yaml.Node, what: str, *, limit: int = schema.NAME_MAX) -> str:
        """Words that must be there."""
        text = _text(node)
        if text is None:
            if isinstance(node, yaml.MappingNode) and node.flow_style and len(node.value) == 1:
                key, value = node.value[0]
                if _text(value) == "" and _text(key):
                    self.fault(node, f"Put “{{{_text(key)}}}” in quotes")
                    return ""
            self.fault(node, f"{what} is words, not a list")
            return ""
        if not text.strip():
            self.fault(node, f"Say {what[0].lower()}{what[1:]}")
        elif len(text) > limit:
            self.fault(node, f"{what} is longer than {limit:,} letters")
        return text

    def each(self, node: yaml.Node, read: Callable[[yaml.Node], T | None], what: str) -> tuple[T, ...]:
        """One value, or a list of them."""
        items = node.value if isinstance(node, yaml.SequenceNode) else [node]
        if not items:
            self.fault(node, f"Say {what}")
        return tuple(found for item in items if (found := read(item)) is not None)

    def words_of(self, node: yaml.Node, what: str) -> tuple[str, ...]:
        return tuple(word for word in self.each(node, lambda item: self.word(item, what), what.lower()) if word)

    def choice(self, node: yaml.Node, options: Collection[str], what: str) -> str:
        text = _text(node) or ""
        if text not in options:
            self.unknown(node, text, what, options)
            return ""
        return text

    def whole(self, node: yaml.Node, low: int, high: int, what: str) -> int | None:
        text = _text(node) or ""
        if text.isascii() and text.isdigit() and len(text) < 10 and low <= int(text) <= high:
            return int(text)
        self.fault(node, f"{what} is a whole number from {low} to {high}")
        return None

    def said(self, node: yaml.Node, what: str) -> Words:
        """Words to write, or a secret by its name."""
        if isinstance(node, yaml.MappingNode) and any(_text(key) == "secret" for key, _ in node.value):
            pairs = self.pairs(node, what)
            if len(pairs) > 1:
                self.fault(node, "A secret is its name and nothing else")
            name = next(_text(value) or "" for word, _, value in pairs if word == "secret")
            if not schema.SECRET_NAME.match(name):
                self.fault(node, "A secret is a name of letters, digits and “_”, such as {secret: PASSWORD}")
            return Secret(name)
        text = _text(node)
        # A space is something to type, and nothing at all is what clears a field.
        return text if text is not None and not text.strip() else self.word(node, what, limit=schema.TEXT_MAX)

    def words_to_type(self, node: yaml.Node) -> Words:
        if _text(node) == "":
            self.fault(node, "Say what to type")
        return self.said(node, "What to type")

    def duration(self, node: yaml.Node) -> int | None:
        match = schema.DURATION.match(_text(node) or "")
        if not match:
            self.fault(node, "How long is a number with its unit, such as 5s or 500ms")
            return None
        number, unit = int(match[1]), match[2]
        if unit is None and number < 100:
            self.fault(node, f"“{number}” is {number} milliseconds. Write {number}s for seconds")
            return None
        found = number * {"s": 1000, "m": 60_000}.get(unit or "ms", 1)
        low, high = schema.WITHIN_MS
        if not low <= found <= high:
            self.fault(node, f"How long is at most {high // 60_000} minutes")
            return None
        return found

    # -- Things on the screen ----------------------------------------------------------------------------------------

    def thing(self, node: yaml.Node, what: str) -> Target | None:
        found = self._thing(node, what, {})
        return found[0] if found else None

    def _thing(
        self, node: yaml.Node, what: str, more: Mapping[str, Callable[[yaml.Node], object]]
    ) -> tuple[Target, dict[str, object]] | None:
        """A thing by its name, or by its kind and name, with what else may be said of it here (`more`)."""
        if not isinstance(node, yaml.MappingNode):
            name = self.word(node, what)
            return (Target(name), {}) if name.strip() else None
        kind: str | None = None
        name, near, nth, extra = "", "", None, dict[str, object]()
        slip = [pair for pair in node.value if _text(pair[1]) == "" and _text(pair[0]) not in schema.KINDS]
        if len(node.value) == 1 and slip:
            self.word(node, what)
            return None
        for word, key, value in self.pairs(node, what):
            if word in more:
                extra[word] = more[word](value)
            elif word == "near":
                near = self.word(value, "Words it stands beside")
            elif word == "nth":
                nth = self.whole(value, 1, 999, "Which of several")
            elif word not in schema.KINDS:
                self.unknown(key, word, "a kind of thing", [*schema.KINDS, "near", "nth", *more])
                kind = kind or ""
            elif kind:
                self.fault(key, f"A thing has one kind: {kind} or {word}")
            else:
                kind = word
                name = "" if _plain_true(value) else self.word(value, f"The name of the {word}")
        if kind is None:
            self.fault(node, "Say what kind of thing it is, such as {button: Save}")
        return (Target(name, kind, near, nth), extra) if kind else None

    def check(self, node: yaml.Node) -> Check | None:
        found = self._thing(
            node,
            "What must be seen",
            {
                "is": lambda value: self.choice(value, schema.STATES, "a way a thing can be"),
                "count": lambda value: self.whole(value, 0, 9999, "How many"),
                "value": lambda value: _text(value) if _text(value) is not None else self.word(value, "What it holds"),
            },
        )
        if found is None:
            return None
        target, extra = found
        count, value = extra.get("count"), extra.get("value")
        return Check(
            target,
            str(extra.get("is", "")),
            count if isinstance(count, int) else None,
            value if isinstance(value, str) else None,
        )

    # -- Steps -------------------------------------------------------------------------------------------------------

    def act(self, verb: str, node: yaml.Node) -> Act | None:
        if verb in schema.ON_ONE:
            what = "What to scroll to" if verb == "scroll_to" else f"What to {verb}"
            more = {"holding": lambda value: self.word(value, "The key held")} if verb == "press" else {}
            found = self._thing(node, what, more)
            return Act(verb, found[0], holding=str(found[1].get("holding", ""))) if found else None
        if verb in schema.WITH_WORDS:
            words = self.word(node, "Where to go" if verb == "open" else "Which part to use", limit=schema.TEXT_MAX)
            return Act(verb, words=words)
        read = {"type": self._type, "keys": self._keys, "drag": self._drag, "swipe": self._swipe}
        if verb in read:
            return read[verb](node)
        if _text(node) != "":
            self.fault(node, f"Nothing stands after “{verb}”")
        return Act(verb)

    def _type(self, node: yaml.Node) -> Act | None:
        words = {_text(key) for key, _ in node.value} if isinstance(node, yaml.MappingNode) else set()
        if not words & {"into", "text"}:
            return Act("type", words=self.words_to_type(node))
        into, text = None, None
        for word, key, value in self.pairs(node, "What to type"):
            if word == "into":
                into = self.thing(value, "The field to type into")
            elif word == "text":
                text = self.said(value, "What to type")
            else:
                self.unknown(key, word, "a word of type", ("into", "text"))
        if text is None:
            self.fault(node, "Say what to type: “text:” is missing")
        # Empty words are words: they clear the field.
        return Act("type", into, words=text or "")

    def _keys(self, node: yaml.Node) -> Act:
        return Act("keys", keys=self.words_of(node, "Which keys to press"))

    def _drag(self, node: yaml.Node) -> Act | None:
        ends: dict[str, Target | None] = {}
        for word, key, value in self.pairs(node, "A drag"):
            if word in ("from", "to"):
                ends[word] = self.thing(value, "What to drag" if word == "from" else "Where to drag it")
            else:
                self.unknown(key, word, "a word of drag", ("from", "to"))
        if isinstance(node, yaml.MappingNode) and len(ends) < 2:
            self.fault(node, "A drag goes from one thing to another: “from:” and “to:”")
        return Act("drag", ends.get("from"), ends.get("to"))

    def _swipe(self, node: yaml.Node) -> Act:
        where = "a way to swipe"
        if not isinstance(node, yaml.MappingNode):
            return Act("swipe", words=self.choice(node, schema.DIRECTIONS, where))
        begins, to = None, ""
        for word, key, value in self.pairs(node, "A swipe"):
            if word == "from":
                begins = self.thing(value, "What to swipe")
            elif word == "to":
                to = self.choice(value, schema.DIRECTIONS, where)
            else:
                self.unknown(key, word, "a word of swipe", ("from", "to"))
        if not any(_text(key) == "to" for key, _ in node.value):
            self.fault(node, f"Say where to swipe: “to:” is {one_of(schema.DIRECTIONS)}")
        return Act("swipe", begins, words=to)

    def step(self, node: yaml.Node) -> Step | None:
        line = line_of(node)
        if isinstance(node, yaml.ScalarNode):
            word = str(node.value)
            if word in self.host:
                return Step(host={word: ""}, line=line)
            if word == "relaunch":
                return Step(Act(word), line=line)
            if word in schema.ACTS or word in schema.CHECKS:
                self.fault(node, f"Say what to {word}" if word != "gone" else "Say what must be gone")
            elif word:
                self.no_step(node, word)
            else:
                self.fault(node, "This step is empty")
            return None
        act: Act | None = None
        does = ""
        checks: dict[str, tuple[Check, ...]] = {}
        beside: dict[str, yaml.Node] = {}
        host: dict[str, Carried] = {}
        for word, key, value in self.pairs(node, "A step"):
            if word in self.host:
                host[word] = _carried(value)
            elif word in schema.ACTS:
                if does:
                    self.fault(key, f"A step does one thing: {does} or {word}. Make two of it")
                    continue
                does, act = word, self.act(word, value)
            elif word in schema.CHECKS:
                checks[word] = self.each(
                    value, self.check, "what must be seen" if word == "see" else "what must be gone"
                )
            elif word in schema.BESIDE:
                beside[word] = value
            else:
                self.no_step(key, word)
                does = does or word
        if not (does or checks or host) and isinstance(node, yaml.MappingNode):
            self.fault(node, f"This step does nothing. Say {MOST_USED}")
        return self._with_beside(Step(act, checks.get("see", ()), checks.get("gone", ()), host=host, line=line), beside)

    def _with_beside(self, step: Step, beside: Mapping[str, yaml.Node]) -> Step:
        found: dict[str, object] = {}
        for word, value in beside.items():
            if word == "in":
                found["inside"] = self.thing(value, "Where it is")
            elif word == "within":
                found["within_ms"] = self.duration(value)
            elif word == "if":
                if _plain_true(value):
                    found["maybe"] = True
                else:
                    found["when"] = self.thing(value, "What must be there")
            elif word == "only":
                found["only"] = self.words_of(value, "Where it is played")
            elif word == "why":
                found["why"] = self.word(value, "Why it is so", limit=schema.TEXT_MAX)
            else:
                if step.act is None or step.act.verb != "use":
                    self.fault(value, "“data” stands beside “use”: it is what the part is given")
                found["data"] = self.data(value)
        values = {**step.__dict__, **found}
        return Step(**values)

    def steps(self, node: yaml.Node) -> tuple[Step, ...]:
        if not isinstance(node, yaml.SequenceNode) or not node.value:
            self.fault(node, "There are no steps. Each begins with “- ”, such as “- press: Save”")
            return ()
        return tuple(step for item in node.value if (step := self.step(item)) is not None)

    # -- The rest of the file ---------------------------------------------------------------------------------------

    def data(self, node: yaml.Node, *, skip: str = "") -> dict[str, Words]:
        found: dict[str, Words] = {}
        for word, key, value in self.pairs(node, "Data"):
            if word == skip:
                continue
            if not schema.VALUE_NAME.match(word):
                self.fault(key, f"“{word}” cannot name a value: use letters, digits, “-” and “_”")
            found[word] = self.said(value, f"What {word} is")
        return found

    def rows(self, node: yaml.Node) -> tuple[Row, ...]:
        if not isinstance(node, yaml.SequenceNode) or not node.value:
            self.fault(node, "There are no rows. Each begins with “- ”, such as “- {title: Groceries}”")
            return ()
        found: list[Row] = []
        names: set[str] = set()
        for item in node.value:
            name = ""
            for word, _, value in self.pairs(item, "A row") if isinstance(item, yaml.MappingNode) else ():
                if word == "name":
                    name = self.word(value, "The row's name")
            if name and name in names:
                self.fault(item, f"Two rows are called “{name}”")
            names.add(name)
            found.append(Row(name, self.data(item, skip="name")))
        return tuple(found)

    def part(self, name: str, node: yaml.Node) -> Part:
        if isinstance(node, yaml.SequenceNode):
            return Part(name, self.steps(node))
        steps: tuple[Step, ...] | None = None
        data: dict[str, Words | None] = {}
        file = ""
        for word, key, value in self.pairs(node, "A part"):
            if word == "steps":
                steps = self.steps(value)
            elif word == "file":
                file = self.word(value, "The part's file")
                if file and not self._beside(file):
                    self.fault(value, "A part's file is named from this one's folder, such as parts/sign-in.yaml")
            elif word == "data":
                if isinstance(value, yaml.SequenceNode):
                    # A list of names: all of them must be given.
                    data = dict.fromkeys(self.words_of(value, "What the part takes"))
                else:
                    data = dict(self.data(value))
            else:
                self.unknown(key, word, "a word of a part", ("steps", "data", "file"))
        if isinstance(node, yaml.MappingNode) and (steps is None) == (not file):
            self.fault(node, "A part has its steps here, or its file: “steps:” or “file:”")
        return Part(name, steps or (), data, file)

    @staticmethod
    def _beside(file: str) -> bool:
        return file.endswith((".yaml", ".yml")) and not re.match(r"[/\\~]|[A-Za-z]:", file) and "\\" not in file

    def needs(self, node: yaml.Node) -> Needs:
        found: dict[str, object] = {}
        for word, key, value in self.pairs(node, "What it needs"):
            if word not in schema.NEEDS:
                self.unknown(key, word, "something a walkthrough can need", schema.NEEDS)
            elif word == "permissions":
                found[word] = {
                    name: self.choice(one, schema.PERMISSION, "an answer to a permission")
                    for name, _, one in self.pairs(value, "What the app may use")
                }
            elif word == "photos":
                found[word] = self.words_of(value, "Which pictures")
            elif word == "appearance":
                found[word] = self.choice(value, schema.APPEARANCE, "an appearance")
            elif word == "network":
                found[word] = self.choice(value, schema.NETWORK, "a network")
            else:
                found[word] = self._condition(word, value)
        return Needs(**found)  # type: ignore[arg-type]

    def _condition(self, word: str, node: yaml.Node) -> str:
        text = self.word(node, schema.NEEDS[word].split(",")[0].split(":")[0])
        shapes = {
            "language": (_LANGUAGE, "a language, such as de or pt-BR"),
            "region": (_REGION, "a region, such as AT"),
        }
        if text and word in shapes and not shapes[word][0].match(text):
            self.fault(node, f"“{text}” is not {shapes[word][1]}")
        if text and word == "place":
            match = _PLACE.match(text)
            if not match or abs(float(match[1])) > 90 or abs(float(match[2])) > 180:
                self.fault(node, f"“{text}” is not a place. Write its latitude and longitude, such as 48.21, 16.37")
        return text

    def walkthrough(self, node: yaml.MappingNode) -> Walkthrough:
        found: dict[str, object] = {}
        host: dict[str, Carried] = {}
        steps = False
        for word, key, value in self.pairs(node, "A walkthrough"):
            if word in self.host:
                host[word] = _carried(value)
            elif word in ("name", "title"):
                if "name" in found:
                    self.fault(key, "“name” and “title” are the same. Say it once")
                found["name"] = self.word(value, "What it is called")
            elif word == "id":
                found[word] = self._id(value)
            elif word == "steps":
                steps, found[word] = True, self.steps(value)
            elif word == "app":
                app = found[word] = self.word(value, "Which app")
                if app and not _BUNDLE_ID.match(app):
                    self.fault(value, f"“{app}” is not an app's identifier, such as com.example.Notes")
            elif word == "why":
                found[word] = self.word(value, "Why it is there", limit=schema.TEXT_MAX)
            elif word in ("on", "tags"):
                found[word] = self.words_of(value, "Where it is played" if word == "on" else "Its tags")
            elif word == "always":
                rules = self.each(value, lambda one: self.choice(one, schema.RULES, "a rule") or None, "which rules")
                found[word] = rules
            elif word == "retry":
                found[word] = self.whole(value, 0, schema.RETRY_MAX, "How often it is tried again") or 0
            elif word == "parts":
                found[word] = {name: self.part(name, part) for name, _, part in self.pairs(value, "Parts")}
            elif word in ("needs", "data", "rows"):
                read: dict[str, Callable[[yaml.Node], object]] = {
                    "needs": self.needs, "data": self.data, "rows": self.rows,
                }  # fmt: skip
                found[word] = read[word](value)
            elif word != "version":
                self.unknown(key, word, "a word of a walkthrough", schema.TOP)
        if "name" not in found:
            self.fault(1, "It has no name. Begin with “name:”")
            found["name"] = ""
        if not steps:
            self.fault(node, "There are no steps. Write them under “steps:”")
            found["steps"] = ()
        walkthrough = Walkthrough(host=host, **found)  # type: ignore[arg-type]
        self.sense(walkthrough, node)
        return walkthrough

    def _id(self, node: yaml.Node) -> str:
        text = self.word(node, "Its id")
        if text and not schema.ID.match(text):
            self.fault(node, f"“{text}” cannot be an id: letters, digits, “-”, “_” and “.”, with no spaces")
        return text

    # -- What only the whole file shows ------------------------------------------------------------------------------

    def sense(self, walkthrough: Walkthrough, node: yaml.MappingNode) -> None:
        """That each part used is there and never uses itself, and that every ``{name}`` is filled by something."""
        rows = walkthrough.rows
        by_row = {name for row in rows for name in row.data}
        filled = self.gives | set(walkthrough.data) | by_row
        used = self._filled(walkthrough.steps, filled, {})
        for part in walkthrough.parts.values():
            used |= self._filled(part.steps, filled, part.data)
        asked = (used & by_row) - set(walkthrough.data) - self.gives
        places_of_rows = [line_of(item) for key, value in node.value if _text(key) == "rows" for item in value.value]
        for number, (row, line) in enumerate(zip(rows, places_of_rows, strict=True), 1):
            for name in sorted(asked - set(row.data)):
                self.fault(line, f"The row “{row.name or number}” does not say what “{name}” is")
        self._parts(walkthrough)

    def _filled(self, steps: Iterable[Step], filled: Collection[str], given: Collection[str]) -> set[str]:
        """The names these steps are filled from besides those they are `given`, each that nothing fills said with its
        line."""
        used: set[str] = set()
        for step in steps:
            for name in words_in(step):
                if name in given:
                    continue
                if name not in filled and name not in used:
                    self.fault(step.line, f"Nothing says what “{{{name}}}” is. Put it into “data:”")
                used.add(name)
        return used

    def _parts(self, walkthrough: Walkthrough) -> None:
        parts = walkthrough.parts
        must = {name: [asked for asked, usual in part.data.items() if usual is None] for name, part in parts.items()}
        for step in (*walkthrough.steps, *(step for part in parts.values() for step in part.steps)):
            name = _uses(step)
            if name is None:
                continue
            if name not in parts:
                if parts:
                    self.fault(step.line, f"There is no part “{_short(name)}”. There is {one_of(parts)}")
                else:
                    self.fault(step.line, f"There is no part “{_short(name)}”. Parts stand under “parts:”")
            elif not parts[name].file:
                takes = parts[name].data
                for given in step.data:
                    if given not in takes:
                        self.fault(step.line, f"The part “{name}” takes no “{given}”")
                for asked in must[name]:
                    if asked not in step.data:
                        self.fault(step.line, f"Say what “{asked}” is for the part “{name}”, under “data:”")
        circle = _circles({name: [use for step in part.steps if (use := _uses(step))] for name, part in parts.items()})
        for name, part in parts.items():
            for step in part.steps:
                if circle.get(_uses(step) or "") == circle[name]:
                    self.fault(step.line, f"The part “{name}” uses itself, and would never end")


def _uses(step: Step) -> str | None:
    return str(step.act.words) if step.act is not None and step.act.verb == "use" and step.act.words else None


def _short(name: str) -> str:
    return name if len(name) <= schema.NAME_MAX else f"{name[: schema.NAME_MAX]}…"


def _circles(uses: Mapping[str, Sequence[str]]) -> dict[str, int]:
    """Each part's circle, as a number: parts that lead back to one another have the same one, and a part in no circle
    has one of its own. A part that uses one of its own circle -- itself, too -- would never end. Looked for in one
    walk over them all (Tarjan's), and not by calling itself: a file can have thousands of parts in a row."""
    found: dict[str, int] = {}
    seen: dict[str, int] = {}
    lowest: dict[str, int] = {}
    open_: list[str] = []
    for start in uses:
        if start in seen:
            continue
        walk = [(start, iter(uses[start]))]
        seen[start] = lowest[start] = len(seen)
        open_.append(start)
        while walk:
            name, ahead = walk[-1]
            after = next((use for use in ahead if use in uses and use not in found), None)
            if after is None:
                walk.pop()
                if walk:
                    lowest[walk[-1][0]] = min(lowest[walk[-1][0]], lowest[name])
                if lowest[name] == seen[name]:
                    while name not in found:
                        found[open_.pop()] = seen[name]
            elif after in seen:
                lowest[name] = min(lowest[name], seen[after])
            else:
                seen[after] = lowest[after] = len(seen)
                open_.append(after)
                walk.append((after, iter(uses[after])))
    return found


def words_in(step: Step) -> Iterator[str]:
    """Every name a step's words are filled from, in the order they stand."""
    act = step.act
    things = [act.target, act.to] if act is not None else []
    things += [step.inside, step.when, *(check.target for check in (*step.see, *step.gone))]
    for thing in things:
        if thing is not None:
            yield from places(thing.name)
            yield from places(thing.near)
    if act is not None and act.verb != "use":
        yield from places(act.words)
    for check in (*step.see, *step.gone):
        yield from places(check.value)
    for value in step.data.values():
        yield from places(value)


def _newer(version: int, line: int) -> WalkthroughFault:
    message = (
        f"This was made for version {version} of the format, and this SimMirror reads version {schema.VERSION}. "
        "It is not played in part. Update SimMirror first"
    )
    return WalkthroughFault((Fault(line, message),), newer=True)


def _refuse_newer(text: str) -> None:
    found = re.search(r"^version:[ \t]*(\d{1,9})\b", text, re.MULTILINE)
    if found and int(found[1]) > schema.VERSION:
        raise _newer(int(found[1]), text.count("\n", 0, found.start()) + 1)


def _version(node: yaml.MappingNode) -> None:
    """Refuse a file of a newer version before anything else in it is read."""
    for key, value in node.value:
        if _text(key) != "version":
            continue
        text = _text(value) or ""
        if not (text.isascii() and text.isdigit() and 0 < len(text) < 10 and int(text) > 0):
            raise WalkthroughFault((Fault(line_of(value), f"The version is a whole number, such as {schema.VERSION}"),))
        if int(text) > schema.VERSION:
            raise _newer(int(text), line_of(value))


def decoded(file: str | bytes) -> str:
    """A file's letters, without the mark some editors put before them."""
    if isinstance(file, str):
        return file.removeprefix("\ufeff")
    try:
        return file.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        line = file.count(b"\n", 0, error.start) + 1
        raise WalkthroughFault((Fault(line, "This is not text in UTF-8"),)) from error


def read_walkthrough(text: str | bytes, *, host: Collection[str] = (), gives: Collection[str] = ()) -> Walkthrough:
    """Read a walkthrough's file. Raises `WalkthroughFault` with every fault in it, each with its line.

    `host` names the keys that are the host's own, at the top of the file and in its steps: carried, never judged.
    `gives` names the values the player will fill in besides the file's own data and ``{n}``.
    """
    ours = sorted(set(host) & schema.OURS)
    if ours:
        raise ValueError(f"a host cannot keep these words for itself: {', '.join(ours)}")
    letters = decoded(text)
    try:
        node = compose(letters)
    except WalkthroughFault as fault:
        # What a newer version may write need not be readable here at all.
        _refuse_newer(letters)
        raise fault
    _version(node)
    reader = _Reader(host, gives)
    walkthrough: Walkthrough | None = None
    with suppress(_Enough):
        walkthrough = reader.walkthrough(node)
    if walkthrough is None or reader.faults:
        raise WalkthroughFault(tuple(sorted(set(reader.faults))))
    return walkthrough
