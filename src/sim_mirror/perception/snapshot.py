# SPDX-License-Identifier: Apache-2.0
"""What is on a device's screen, as a few lines an agent can read and act on.

A companion's accessibility document for one screen of Settings is 6 KB of JSON; an agent needs a dozen lines of it.
`build` keeps what can be acted on or says where things are -- buttons, fields, switches, cells, text, headings --
drops the containers that only hold them and anything wholly off screen, and writes one line each:

    iOS 26.5 · Settings · 402x874pt · #a91c
    [heading "Settings"]
    e2 button "General" (201,319)
    e12 search ="Search" (201,822)

A **ref** (``e2``) names an element across snapshots. It stays with the element for as long as the element is on
screen -- the same kind, label and identifier, even after it moved -- so an agent can take a snapshot, scroll, and still
tap ``e2`` where ``e2`` now is. It stays too when one of those changed but the element plainly did not move: in the same
place (`SAME_PLACE_PT`) with the same label or the same identifier, as a segment does when it is selected and its
reader names it anew -- a ref no element kept the same way is given to it. A ref is never given to a different
element later: one in the same place that neither says nor is identified as the same gets a fresh ref. Elements that
look the same -- the same kind, label and identifier -- cannot be told apart by name when one of them is added or
removed, so then each keeps its ref only where it is still in the same place, and the others are given fresh refs: a
ref an agent kept for one of them is refused as not on screen rather than landing on its neighbour.

The point after it is where a tap lands: the middle of the part of the element that is on screen -- and clear of any
bar or keyboard in front of it (`perception.occlusion`). An element wholly under one is still listed, with its ref, and
says what covers it -- ``e9 button "Item 9" (201,843) covered by tab bar`` -- since a tap there lands on the bar: it is
there to scroll into view.

The **digest** (``#a91c``) changes whenever what the screen says changes, and `diff` says how -- unless most of the
screen changed, a scroll say, when the whole screen reads better than a list of everything that moved.

A line cuts a long label to `LABEL_MAX` characters, but an element keeps the whole of it: what a wait looks for
(`Match`, `Snapshot.find`) is matched against everything the element says, so text past the cut is found too -- but a
regex only in its first `REGEX_TEXT_MAX`, so no label is long enough to keep one searching for long.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from sim_mirror.connectors.base import Screen
from sim_mirror.perception.model import DESTRUCTIVE, PIXELS, ElementNode, Frame, ScreenTree
from sim_mirror.perception.occlusion import KEY_ROLE, KEY_TRAIT, Cover, covers, place
from sim_mirror.perception.orientation import PORTRAIT, Interface, Orientation

LABEL_MAX = 60
#: How much of a label or value a wait's regex is searched in. A regex runs on the loop every agent is answered on, and
#: how long a search may take grows with the text: a label can be a text view's whole content.
REGEX_TEXT_MAX = 500
#: How far from an element's point a touch still lands on it, when its reader did not say where its edges are: half
#: the smallest target iOS draws, 44 points across.
TOUCH_REACH = 22.0
#: How far each edge of an element may be from where it was, in points, for it to be in the same place: what keeps its
#: ref when what it says or is identified by changed (`build`).
SAME_PLACE_PT = 1.0

#: Elements that only hold others. Their children are kept; they are not.
CONTAINERS = frozenset(
    {"Application", "Group", "Window", "Other", "ScrollView", "Table", "CollectionView", "Keyboard", "Toolbar",
     "NavigationBar", "TabBar"}
)  # fmt: skip
#: How an element's role reads in a line.
KINDS = {
    "Button": "button", "TextField": "field", "SecureTextField": "secure", "SearchField": "search",
    "Switch": "switch", "Toggle": "switch", "Slider": "slider", "Cell": "cell", "Link": "link", "Tab": "tab",
    "StaticText": "text", "Image": "image", "Heading": "heading", "Stepper": "stepper", "Picker": "picker",
    "SegmentedControl": "segments", "Key": "key",
}  # fmt: skip
#: Kinds that say where things are rather than being acted on: shown, but given no ref.
CONTEXT = frozenset({"heading"})
#: Kinds worth a line even with nothing written on them: an empty field is still a field.
ENTRY = frozenset({"field", "secure", "search"})
#: A diff at least this share of the whole screen's length is replaced by the whole screen.
DIFF_SHARE = 0.75
#: Said when nothing on the screen could be read. The usual cause, measured: after UI tests the device's apps stop
#: answering accessibility (kAXErrorServerNotFound) -- through a reinstall, a relaunch and minutes of waiting -- while
#: the home screen still reads; a restart of the device brings them back.
NOTHING_READ = (
    "nothing on this screen could be read -- the app may still be loading, or the device's apps have stopped "
    "answering accessibility, as they can after UI tests: sim_device restart brings them back; sim_screenshot still "
    "shows the screen"
)
#: Said instead when the screen's pixels were read too, and had no text either.
NOTHING_SEEN = (
    "nothing on this screen could be read, not even text in its pixels -- the app may still be loading, or show only "
    "pictures; sim_screenshot still shows the screen"
)

Key = tuple[str, str, str, int]


def _whole(value: str) -> str:
    """Text as a line would say it, with every run of white space one space -- but never cut."""
    return " ".join(value.split())


def _clean(value: str) -> str:
    text = _whole(value)
    return text if len(text) <= LABEL_MAX else text[: LABEL_MAX - 1] + "…"


#: The ways a wait can look for text (`Match`): a part of it, all of it, or a regular expression searched in it.
MatchHow = Literal["text", "exact", "regex"]


@dataclass(frozen=True)
class Match:
    """What an element must say for a wait to find it: `wanted` somewhere in its label or value (``text``), its whole
    label or value (``exact``), or a regular expression found in either (``regex``) -- with case or without. Matched
    against the whole label, not the cut a line shows, with runs of white space as one space; a regex against its first
    `REGEX_TEXT_MAX` characters."""

    how: MatchHow
    wanted: str
    case: bool = False
    pattern: re.Pattern[str] | None = field(default=None, compare=False)

    @classmethod
    def text(cls, wanted: str) -> Match:
        """A part of a label or value, ignoring case: what a string a wait gives has always meant."""
        return cls("text", wanted)

    def said(self, said: str) -> bool:
        """Whether one thing an element says matches."""
        if self.pattern is not None:
            return self.pattern.search(said[:REGEX_TEXT_MAX]) is not None
        wanted = _whole(self.wanted)
        if not self.case:
            said, wanted = said.casefold(), wanted.casefold()
        return said == wanted if self.how == "exact" else wanted in said

    def describe(self) -> str:
        """How a wait's line names it."""
        if self.how == "regex":
            return f"/{self.wanted}/" + ("" if self.case else "i")
        quoted = f'"{self.wanted}"'
        if self.how == "exact":
            return f"exactly {quoted}" + ("" if self.case else ", ignoring case")
        return quoted + (", with its case" if self.case else "")


@dataclass(frozen=True)
class Element:
    ref: str | None
    kind: str
    label: str
    value: str | None
    x: float
    y: float
    flags: tuple[str, ...] = ()
    #: What is in front of it, so a tap at its point lands there instead: ``tab bar``, ``keyboard``.
    covered: str | None = None
    #: Where it is on screen, for what a touch by point lands on (`Snapshot.at`); never part of its line.
    frame: Frame | None = field(default=None, compare=False)
    #: What its app, or iOS, identifies it by -- an icon's SF Symbol, ``trash`` -- its custom actions where its reader
    #: says them, and whether it is a key of the keyboard: what observe mode reads (`core.refusals`), never in its line.
    identifier: str = field(default="", compare=False)
    actions: tuple[str, ...] = field(default=(), compare=False)
    key: bool = field(default=False, compare=False)
    #: Whether its app styles it destructive (`model.DESTRUCTIVE`), which observe mode refuses whatever it says.
    destructive: bool = field(default=False, compare=False)
    #: Its whole label and value, never cut to `LABEL_MAX`: what a wait matches (`Snapshot.find`). Empty when it was
    #: made without them, and its label and value are matched instead.
    says: tuple[str, ...] = field(default=(), compare=False)

    @property
    def name(self) -> str:
        """Its whole label, never cut as its line's is."""
        return self.says[0] if self.label and self.says else self.label

    @property
    def holding(self) -> str | None:
        """Its whole value, never cut; None when it has none beside its label."""
        return self.says[-1] if self.value is not None and self.says else self.value

    def matches(self, match: Match) -> bool:
        """Whether its whole label or value matches."""
        said = self.says or (self.label, self.value or "")
        return any(match.said(text) for text in said if text)

    def holds(self, x: float, y: float) -> bool:
        """Whether a touch at this point lands on it: inside its frame, or near its point when it has none -- and
        not where a bar or the keyboard covers it."""
        if self.covered is not None:
            return False
        if self.frame is None:
            return abs(x - self.x) <= TOUCH_REACH and abs(y - self.y) <= TOUCH_REACH
        frame = self.frame
        return frame.x <= x <= frame.x + frame.width and frame.y <= y <= frame.y + frame.height

    def line(self, *, with_ref: bool = True) -> str:
        if self.ref is None:
            return f'[{self.kind} "{self.label}"]'
        parts = [
            self.ref if with_ref else "",
            self.kind,
            f'"{self.label}"' if self.label else "",
            f'="{self.value}"' if self.value is not None else "",
            f"({round(self.x)},{round(self.y)})",
            *self.flags,
            f"covered by {self.covered}" if self.covered else "",
        ]
        return " ".join(part for part in parts if part)


@dataclass(frozen=True)
class Snapshot:
    header: str
    elements: tuple[Element, ...]
    digest: str
    #: ref -> what the ref stands for, so the next snapshot can give it back.
    keys: dict[str, Key]
    next_ref: int
    notes: tuple[str, ...] = ()
    #: What the screen's tree says is in front of the rest of it, as a line names each: ``tab bar``, ``keyboard``.
    covers: frozenset[str] = frozenset()
    #: What the header says, apart: the app in front, the interface's size in points and how it lies; and how many
    #: elements were worth a line but not listed, and whether a modal is in front.
    app: str = ""
    size: tuple[int, int] = (0, 0)
    orientation: Orientation = PORTRAIT
    unlisted: int = 0
    modal: bool = False

    def text(self) -> str:
        return "\n".join([self.header, *(element.line() for element in self.elements), *self.notes])

    def element(self, ref: str) -> Element | None:
        return next((element for element in self.elements if element.ref == ref), None)

    def at(self, x: float, y: float) -> list[Element]:
        """Every element a touch at this point lands on, the smallest first."""
        found = [element for element in self.elements if element.ref is not None and element.holds(x, y)]
        return sorted(found, key=lambda element: element.frame.width * element.frame.height if element.frame else 0)

    def find(self, wanted: str | Match) -> Element | None:
        """The first element whose whole label or value matches -- for text, contains it, ignoring case."""
        match = Match.text(wanted) if isinstance(wanted, str) else wanted
        return next((element for element in self.elements if element.matches(match)), None)


def _kind(node: ElementNode) -> str:
    kind = KINDS.get(node.role) or _whole(node.role).lower() or "element"
    if kind == "field" and ("SearchField" in node.traits or node.subrole == "AXSearchField"):
        return "search"
    return kind


def visible_middle(frame: Frame | None, screen: Screen) -> tuple[float, float] | None:
    """The middle of the part of a frame that is on screen, or None when none of it is."""
    if frame is None:
        return None
    left, top = max(frame.x, 0.0), max(frame.y, 0.0)
    right = min(frame.x + frame.width, float(screen.width_pt))
    bottom = min(frame.y + frame.height, float(screen.height_pt))
    if right <= left or bottom <= top:
        return None
    return (left + right) / 2, (top + bottom) / 2


def _flags(node: ElementNode) -> tuple[str, ...]:
    found = [("selected", "Selected" in node.traits), ("editing", "IsEditing" in node.traits),
             ("disabled", node.disabled)]  # fmt: skip
    return tuple(name for name, on in found if on)


@dataclass(frozen=True)
class LineParts:
    """What an element's line would say, before it is given a ref."""

    kind: str
    label: str
    value: str | None
    middle: tuple[float, float]
    #: What covers it, when all of it is under a bar or the keyboard.
    covered: str | None = None
    #: Its whole label and value, uncut: what a wait matches, never part of its line.
    says: tuple[str, ...] = field(default=(), compare=False)


def line_parts(node: ElementNode, screen: Screen, found: Sequence[Cover] = ()) -> LineParts | None:
    """What a line for this element would say, or None when it is worth none: a container, wholly off screen, or an
    element that says nothing. Its point keeps clear of what `found` says covers the screen."""
    if node.role in CONTAINERS:
        return None
    middle = visible_middle(node.frame, screen)
    if middle is None:
        return None
    kind = _kind(node)
    label = _clean(node.label or node.title)
    value = _clean(node.value) if node.value.strip() else None
    value = None if value == label else value
    if not label and value is None and kind not in ENTRY:
        return None
    says = tuple(text for text in (_whole(node.label or node.title), _whole(node.value)) if text)
    if node.covered:
        return LineParts(kind, label, value, middle, _whole(node.covered), says)
    placed = place(node, screen, found) if found else None
    if placed is not None:
        return LineParts(kind, label, value, placed.middle, placed.covered_by, says)
    return LineParts(kind, label, value, middle, says=says)


def element_of(node: ElementNode, x: float, y: float) -> Element | None:
    """What a device answered is at the point (x, y) of the interface, read as a snapshot reads an element but given no
    ref -- even when it says nothing, since its identifier may. None for a container, which only holds what a touch
    lands on: the app's name says nothing of what a tap in it does."""
    if node.role in CONTAINERS:
        return None
    label = _clean(node.label or node.title)
    value = _clean(node.value) if node.value.strip() else None
    says = tuple(text for text in (_whole(node.label or node.title), _whole(node.value)) if text)
    typed = KEY_TRAIT in node.traits or node.role == KEY_ROLE
    named = (node.frame, node.identifier, node.actions, typed, DESTRUCTIVE in node.traits, says)
    return Element(None, _kind(node), label, None if value == label else value, x, y, _flags(node), None, *named)


def says_anything(tree: ScreenTree, screen: Screen) -> bool:
    """Whether a snapshot of this tree would have a line: whether its reader read anything on the screen."""
    screen = Interface(tree.screen or screen, tree.orientation).screen
    return any(line_parts(node, screen) is not None for node in tree.walk())


def from_pixels(listed: int) -> str:
    """Said when lines were read from the screen's pixels."""
    lines = "line was" if listed == 1 else "lines were"
    return f"{listed} {lines} read from the screen's pixels: text may be misread, and a ref taps its middle"


def _same_place(was: Element, now: Element) -> bool:
    """Whether an element is where one was: each edge within `SAME_PLACE_PT` -- or its point, when either has no
    frame."""
    if was.frame is None or now.frame is None:
        return abs(was.x - now.x) <= SAME_PLACE_PT and abs(was.y - now.y) <= SAME_PLACE_PT
    a, b = was.frame, now.frame
    edges = ((a.x, b.x), (a.y, b.y), (a.x + a.width, b.x + b.width), (a.y + a.height, b.y + b.height))
    return all(abs(before - after) <= SAME_PLACE_PT for before, after in edges)


def _stayed(was: Element, now: Element) -> bool:
    """Whether an element is plainly one that was: in the same place, saying the same label or identified the same way
    -- a label or an identifier that says something. Its kind may have changed."""
    named = (was.label and was.label == now.label) or (was.identifier and was.identifier == now.identifier)
    return bool(named) and _same_place(was, now)


def _refs(
    listed: Sequence[tuple[Element, Key | None]], occurrences: dict[tuple[str, str, str], int], previous: Snapshot
) -> list[str | None]:
    """The refs `previous` gave that each element keeps, None where it keeps none. An element keeps the ref of what it
    is -- its kind, label, identifier and which of its look-alikes it is -- except where the number of its look-alikes
    changed: then only while it is in the same place. Those settled, an element left without one takes a ref nothing
    kept from an element it plainly is (`_stayed`), so it never takes a ref another keeps by what it is."""
    given = {key: ref for ref, key in previous.keys.items()}
    was = {element.ref: element for element in previous.elements if element.ref is not None}
    before = Counter(key[:3] for key in previous.keys.values())
    # Look-alikes whose number changed: which is which is unknown, so none keeps a ref by name alone.
    unsure = {identity for identity, count in occurrences.items() if identity in before and before[identity] != count}
    refs: list[str | None] = []
    for element, key in listed:
        ref = given.get(key) if key is not None else None
        if ref is not None and key is not None and key[:3] in unsure:
            earlier = was.get(ref)
            ref = ref if earlier is not None and _same_place(earlier, element) else None
        refs.append(ref)
    kept = {ref for ref in refs if ref is not None}
    for index, (element, key) in enumerate(listed):
        if key is None or refs[index] is not None:
            continue
        ref = next((ref for ref, earlier in was.items() if ref not in kept and _stayed(earlier, element)), None)
        if ref is not None:
            refs[index] = ref
            kept.add(ref)
    return refs


def build(
    tree: ScreenTree, *, device: str, screen: Screen, max_elements: int, previous: Snapshot | None = None
) -> Snapshot:
    """A snapshot of one screen's tree, keeping the refs `previous` gave. `screen` is the device's, unless the tree
    says the screenshot it read showed it otherwise; the snapshot is of the interface, turned as the tree says."""
    interface = Interface(tree.screen or screen, tree.orientation)
    screen = interface.screen
    app = next((_clean(node.label) for node in tree.walk() if node.role == "Application"), "")
    occurrences: dict[tuple[str, str, str], int] = {}
    #: Each element to list, without its ref yet, and what it is -- None for context, which takes no ref.
    listed: list[tuple[Element, Key | None]] = []
    #: Context lines already listed: a navigation bar's title and the large title below it are one heading.
    said: set[tuple[str, str]] = set()
    worth_a_line = 0
    pixel_lines = 0
    found = covers(tree, screen)
    for node in tree.walk():
        parts = line_parts(node, screen, found)
        if parts is None:
            continue
        kind, label, value, middle = parts.kind, parts.label, parts.value, parts.middle
        if kind in CONTEXT:
            if (kind, label) in said:
                continue
            said.add((kind, label))
        worth_a_line += 1
        if len(listed) >= max_elements:
            continue
        key: Key | None = None
        covered = None
        if kind not in CONTEXT:
            covered = parts.covered
            identity = (kind, label, node.identifier)
            occurrence = occurrences.get(identity, 0)
            occurrences[identity] = occurrence + 1
            key = (*identity, occurrence)
        typed = KEY_TRAIT in node.traits or node.role == KEY_ROLE
        named = (node.frame, node.identifier, node.actions, typed, DESTRUCTIVE in node.traits, parts.says)
        element = Element(None, kind, label, value, middle[0], middle[1], _flags(node), covered, *named)
        listed.append((element, key))
        if node.source == PIXELS:
            pixel_lines += 1
    kept = _refs(listed, occurrences, previous) if previous is not None else [None] * len(listed)
    next_ref = previous.next_ref if previous else 1
    elements: list[Element] = []
    keys: dict[str, Key] = {}
    for (element, key), ref in zip(listed, kept, strict=True):
        if key is not None:
            if ref is None:
                ref, next_ref = f"e{next_ref}", next_ref + 1
            keys[ref] = key
            element = replace(element, ref=ref)
        elements.append(element)
    digest = hashlib.blake2b("\n".join(e.line(with_ref=False) for e in elements).encode(), digest_size=8).hexdigest()
    notes: list[str] = []
    if worth_a_line > len(elements):
        notes.append(f"… {worth_a_line - len(elements)} more not shown")
    if tree.modal is not None:
        name = _clean(tree.modal.name)
        notes.append(f"a modal is in front{': ' + name if name else ''}")
    if tree.truncated:
        notes.append("the companion cut this tree short")
    notes.extend(tree.notes)
    if pixel_lines:
        notes.append(from_pixels(pixel_lines))
    if not worth_a_line:
        notes.append(NOTHING_SEEN if tree.pixels else NOTHING_READ)
    size = " ".join(part for part in (f"{screen.width_pt}x{screen.height_pt}pt", interface.words()) if part)
    header = " · ".join(part for part in (device, app, size, f"#{digest[:4]}") if part)
    return Snapshot(
        header=header,
        elements=tuple(elements),
        digest=digest,
        keys=keys,
        next_ref=next_ref,
        notes=tuple(notes),
        covers=frozenset(cover.kind for cover in found),
        app=app,
        size=(screen.width_pt, screen.height_pt),
        orientation=tree.orientation,
        unlisted=worth_a_line - len(elements),
        modal=tree.modal is not None,
    )


def diff(previous: Snapshot, current: Snapshot) -> str:
    """What changed between two snapshots -- or the whole new one, when most of the screen changed."""
    if previous.digest == current.digest:
        return f"no change · #{current.digest[:4]}"
    before = {element.ref: element for element in previous.elements if element.ref}
    after = {element.ref: element for element in current.elements if element.ref}
    context_before = [element.line() for element in previous.elements if not element.ref]
    context_after = [element.line() for element in current.elements if not element.ref]
    lines = [f"#{previous.digest[:4]} → #{current.digest[:4]}"]
    lines += [f"+ {line}" for line in context_after if line not in context_before]
    lines += [f"- {line}" for line in context_before if line not in context_after]
    lines += [f"+ {element.line()}" for ref, element in after.items() if ref not in before]
    lines += [
        f"~ {element.line()}"
        for ref, element in after.items()
        if ref in before and element.line() != before[ref].line()
    ]
    lines += [f"- {element.line()}" for ref, element in before.items() if ref not in after]
    lines += list(current.notes)
    changes, whole = "\n".join(lines), current.text()
    return whole if len(changes) >= DIFF_SHARE * len(whole) else changes
