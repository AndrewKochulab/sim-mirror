# SPDX-License-Identifier: Apache-2.0
"""Where a screen's tree comes from.

A `TreeReader` answers the screen as a `ScreenTree`. A connector's `ScreenReader` answers an accessibility document
-- idb_companion's, or Xcode 27's UI hierarchy through ``mcpbridge`` read into the same shape -- and `DocumentReader`
reads it, marking each element with the reader that found it.

`MergedReader` puts readers together, reading them all at once: the first reader's tree is kept whole, and a later one
only adds what the first did not already say. Readers describe the same element differently -- idb's ``CheckBox`` is
Xcode's ``Switch``, and Xcode writes the text inside a button again as text -- so an element counts as already said when
an earlier one in the same place says it, whatever its role. A later reader that cannot read the screen does not stop
the snapshot: why is kept as a note, which the snapshot then says.

A later reader wrapped in `NamingReader` also names: an element the first reader found with nothing written on it -- an
icon button, an empty field -- takes the label of what the naming reader found in the same place (`name_unlabeled`).
Only its label changes, so a tap lands where it did.

A later reader that reads in an interface's points (`InterfaceReader`) -- the screen's pixels, whose screenshot is
turned upright first -- is told which way the first reader found the interface turned, once it has: what it finds is
then in the same points as the first reader's tree, however the app is turned.

`FallbackReader` reads a second reader only when the first read nothing -- the screen's pixels, when accessibility
says nothing -- and `compose` puts a device's readers together as its scope's ``perception.ocr`` asks: the trees
merged, then the pixels as a fallback, merged in too, or not at all. `CombinedExtraReaders` is the one slot several
kinds of extra reader share.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any, Literal, Protocol, cast, runtime_checkable

from sim_mirror.config.model import SimConfig
from sim_mirror.connectors.base import ConnectorError, Screen, ScreenReader
from sim_mirror.perception.model import DESTRUCTIVE, NAMED, PIXELS, ElementNode, Frame, Modal, ScreenTree
from sim_mirror.perception.occlusion import KEYBOARD, covers
from sim_mirror.perception.orientation import SIDEWAYS, Interface, Orientation, orientation_of
from sim_mirror.perception.snapshot import CONTAINERS, line_parts, says_anything
from sim_mirror.perception.system_alert import as_drawn

logger = logging.getLogger(__name__)

IDB = "idb"
_PUNCTUATION = re.compile(r"[^\w\s]")
#: How far, in points, an element may reach past the one it is inside and still count as inside it.
SLACK_PT = 2.0
#: How much of their joined area two frames must share for one to name the other: intersection over union.
NAME_OVERLAP = 0.75


class TreeReader(Protocol):
    async def read(self) -> ScreenTree:
        """What is on screen now. Raises when the screen cannot be read."""
        ...


@runtime_checkable
class InterfaceReader(Protocol):
    """A reader that reads the screen in the points of an interface turned whichever way: the screen's pixels."""

    async def read(self) -> ScreenTree:
        """What is on the device's screen now, as it lies there."""
        ...

    async def read_in(self, orientation: Awaitable[Orientation]) -> ScreenTree:
        """What is on screen now, in the points of the interface `orientation` comes to say is turned so -- awaited
        once, when the reader it is read with has found it."""
        ...


def _known(orientation: Orientation) -> asyncio.Future[Orientation]:
    """A way already known, to be awaited as one still to come is."""
    known: asyncio.Future[Orientation] = asyncio.get_running_loop().create_future()
    known.set_result(orientation)
    return known


class ExtraReaders(Protocol):
    """The readers a device's snapshots merge in besides its connector's own, chosen by the scope's settings."""

    def readers(self, udid: str, connector: str, config: SimConfig) -> Sequence[TreeReader]:
        """What else to read this device's screen with now; empty for nothing else."""
        ...

    def forget(self, udid: str) -> None:
        """The device ended: let go of whatever was kept for it."""
        ...

    async def close(self) -> None:
        """Let go of everything."""
        ...


class NamingReader:
    """A reader whose labels also name what earlier readers found unlabeled in the same place."""

    def __init__(self, reader: TreeReader) -> None:
        self.reader = reader

    async def read(self) -> ScreenTree:
        return await self.reader.read()


class NoExtraReaders:
    """Only the connector's own reader."""

    def readers(self, udid: str, connector: str, config: SimConfig) -> Sequence[TreeReader]:
        return ()

    def forget(self, udid: str) -> None:
        return None

    async def close(self) -> None:
        return None


class CombinedExtraReaders:
    """Several kinds of extra readers in the one slot: each one's readers, in the order given."""

    def __init__(self, *parts: ExtraReaders) -> None:
        self._parts = parts

    def readers(self, udid: str, connector: str, config: SimConfig) -> Sequence[TreeReader]:
        return tuple(reader for part in self._parts for reader in part.readers(udid, connector, config))

    def forget(self, udid: str) -> None:
        for part in self._parts:
            part.forget(udid)

    async def close(self) -> None:
        """Let go of every part's readers; one that fails to close does not keep the rest open."""
        for part in self._parts:
            try:
                await part.close()
            except Exception:
                logger.exception("closing screen readers failed")


def _text(value: Any) -> str:
    """A document's value as text; a missing, empty or false one is no text."""
    return str(value) if value else ""


def _frame(raw: Any) -> Frame | None:
    if not isinstance(raw, dict):
        return None
    try:
        return Frame(
            float(raw.get("x") or 0),
            float(raw.get("y") or 0),
            float(raw.get("width") or 0),
            float(raw.get("height") or 0),
        )
    except (TypeError, ValueError):
        return None


def node_from(raw: Mapping[str, Any], source: str) -> ElementNode:
    """One element of a companion's accessibility document."""
    traits, actions = raw.get("traits"), raw.get("custom_actions")
    return ElementNode(
        role=_text(raw.get("type")),
        label=_text(raw.get("label")),
        title=_text(raw.get("title")),
        identifier=_text(raw.get("identifier")),
        value=_text(raw.get("value")),
        frame=_frame(raw.get("frame")),
        traits=tuple(str(trait) for trait in traits) if isinstance(traits, list) else (),
        subrole=_text(raw.get("subrole")),
        disabled=raw.get("enabled") is False,
        children=nodes_from(raw.get("children"), source),
        source=source,
        actions=tuple(str(action) for action in actions if action) if isinstance(actions, list) else (),
        role_description=_text(raw.get("role_description")),
    )


def nodes_from(raw: Any, source: str) -> tuple[ElementNode, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(node_from(node, source) for node in raw if isinstance(node, dict))


def tree_from_document(document: Mapping[str, Any], *, source: str = IDB) -> ScreenTree:
    """A companion's consolidated accessibility document as a tree, with the notes it says of what it left out."""
    raw_modal = document.get("modal")
    modal = None
    if raw_modal:
        name = _text(raw_modal.get("label") or raw_modal.get("type")) if isinstance(raw_modal, dict) else ""
        modal = Modal(name)
    notes = document.get("notes")
    return ScreenTree(
        nodes_from(document.get("elements"), source),
        modal,
        bool(document.get("truncated")),
        notes=tuple(str(note) for note in notes if note) if isinstance(notes, list) else (),
        orientation=orientation_of(document.get("orientation")),
        orientation_guessed=document.get("orientation_guessed") is True,
    )


#: Said of a snapshot whose interface lies on its side when nothing told which side.
SIDE_GUESSED = (
    "accessibility could not tell which side the app lies on, so it is read as {orientation}: if the screen reads "
    "mirrored, sim_device rotate turns the device to the side it is on, and SimMirror then reads it that way"
)


def settled(tree: ScreenTree, turned: Orientation | None) -> ScreenTree:
    """A tree whose orientation was a guess, read the way SimMirror last turned the device when that is one of the two
    ways the guess was between -- the native helper cannot tell left from right on a screen whose accessibility holds
    nothing smaller than the screen, such as a web view's or a home screen's read from its pixels, and takes landscape
    right -- or said to be a guess when the interface lies on its side."""
    if not tree.orientation_guessed:
        return tree
    if turned is not None and (turned in SIDEWAYS) == (tree.orientation in SIDEWAYS):
        return replace(tree, orientation=turned, orientation_guessed=False)
    if tree.orientation in SIDEWAYS:
        return replace(tree, notes=(*tree.notes, SIDE_GUESSED.format(orientation=tree.orientation)))
    return tree


class DocumentReader:
    """The screen as a connector's `ScreenReader` reads it, each element marked with the reader's `name`. Given the
    device's `screen`, a system alert over a turned app is read as it is drawn (`system_alert`)."""

    def __init__(
        self,
        source: ScreenReader,
        name: str = IDB,
        *,
        screen: Screen | None = None,
        turned: Callable[[], Orientation | None] | None = None,
    ) -> None:
        self._source = source
        self.name = name
        self._screen = screen
        #: The way SimMirror last turned the device, which settles a guessed orientation (`settled`).
        self._turned = turned

    async def read(self) -> ScreenTree:
        tree = tree_from_document(await self._source.accessibility(), source=self.name)
        tree = settled(tree, self._turned() if self._turned is not None else None)
        return tree if self._screen is None else as_drawn(tree, self._screen)


def _identity(node: ElementNode) -> tuple[str, str, str, tuple[int, ...] | None]:
    frame = node.frame
    place = None if frame is None else (round(frame.x), round(frame.y), round(frame.width), round(frame.height))
    return node.role, node.label, node.identifier, place


def _words(text: str) -> str:
    """Text as the words it says: case, spacing and punctuation aside -- one reader writes ``What’s`` and another,
    reading pixels, ``What's``."""
    return " ".join(_PUNCTUATION.sub(" ", text.casefold()).split())


def _inside(inner: Frame | None, outer: Frame | None) -> bool:
    """Whether the middle of one frame is within another."""
    if inner is None or outer is None:
        return False
    x, y = inner.x + inner.width / 2, inner.y + inner.height / 2
    return (
        outer.x - SLACK_PT <= x <= outer.x + outer.width + SLACK_PT
        and outer.y - SLACK_PT <= y <= outer.y + outer.height + SLACK_PT
    )


def _said_by(node: ElementNode, earlier: ElementNode) -> bool:
    """Whether an earlier element in the same place already says what this one does. One with no label says nothing
    an earlier element taking up its place with the same value does not: idb's unlabeled checkbox ="0" is an app's
    unlabeled switch ="0"."""
    if not _inside(node.frame, earlier.frame):
        return False
    if node.identifier and node.identifier == earlier.identifier:
        return True
    if not node.label:
        assert node.frame is not None and earlier.frame is not None  # both, or neither would be inside the other
        return node.value in ("", earlier.value) and _overlap(node.frame, earlier.frame) >= NAME_OVERLAP
    return _words(node.label) in _words(earlier.label)


def _area(frame: Frame) -> float:
    return max(frame.width, 0.0) * max(frame.height, 0.0)


def _overlap(one: Frame, other: Frame) -> float:
    """How much of their joined area two frames share, from 0 (apart) to 1 (the same)."""
    width = min(one.x + one.width, other.x + other.width) - max(one.x, other.x)
    height = min(one.y + one.height, other.y + other.height) - max(one.y, other.y)
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / (_area(one) + _area(other) - shared)


def _placed(node: ElementNode) -> bool:
    """Whether an element is somewhere on screen that something could be said of."""
    return node.role not in CONTAINERS and node.frame is not None and _area(node.frame) > 0


def _renamed(node: ElementNode, names: Mapping[int, str]) -> ElementNode:
    children = tuple(_renamed(child, names) for child in node.children)
    label = names.get(id(node), node.label)
    if label == node.label and all(new is old for new, old in zip(children, node.children, strict=True)):
        return node
    return replace(node, label=label, children=children)


def _marked(node: ElementNode, marked: set[int]) -> ElementNode:
    """`node`, with the elements `marked` holds the ids of `DESTRUCTIVE`."""
    children = tuple(_marked(child, marked) for child in node.children)
    traits = (*node.traits, DESTRUCTIVE) if id(node) in marked and DESTRUCTIVE not in node.traits else node.traits
    if traits is node.traits and all(new is old for new, old in zip(children, node.children, strict=True)):
        return node
    return replace(node, traits=traits, children=children)


def name_unlabeled(tree: ScreenTree, found: ScreenTree) -> ScreenTree:
    """`tree`, with what it found unlabeled named by what `found` says in the same place.

    An element is named by the labeled element of `found` whose frame it shares most with -- at least `NAME_OVERLAP` --
    one of the same role first, then the closest; each of `found`'s labels names one element at most,
    and the outermost first, so a button is named before the image inside it. A label an element inside it already
    says names nothing: a cell whose text reads "General" stays as it is. Only labels change.

    A label its app's developer gave (`NAMED`) names an element that already says something too: an icon button
    accessibility calls "gearshape" is "Settings" when the developer said so.
    """
    candidates = [node for node in found.walk() if node.label and node.frame is not None and _area(node.frame) > 0]
    speakers = [node for node in tree.walk() if node.label]
    names: dict[int, str] = {}
    used: set[int] = set()
    for target in tree.walk():
        if not candidates or not _placed(target):
            continue
        assert target.frame is not None
        unlabeled = not target.label and not target.title
        best: tuple[tuple[bool, float, float], int] | None = None
        for index, candidate in enumerate(candidates):
            assert candidate.frame is not None
            overlap = _overlap(target.frame, candidate.frame)
            if index in used or overlap < NAME_OVERLAP or not (unlabeled or NAMED in candidate.traits):
                continue
            rank = (candidate.role == target.role, overlap, -_area(candidate.frame))
            if best is None or rank > best[0]:
                best = (rank, index)
        if best is None:
            continue
        index = best[1]
        used.add(index)
        label = candidates[index].label
        if any(_inside(speaker.frame, target.frame) and _words(label) in _words(speaker.label) for speaker in speakers):
            continue
        names[id(target)] = label
    if not names:
        return tree
    return replace(tree, roots=tuple(_renamed(root, names) for root in tree.roots))


class MergedReader:
    """The first reader's tree, named and added to by what the others found that it did not."""

    def __init__(
        self,
        primary: TreeReader,
        others: Sequence[TreeReader] = (),
        *,
        failures: tuple[type[BaseException], ...] = (ConnectorError,),
    ) -> None:
        self._primary = primary
        self._others = tuple(others)
        self._failures = failures

    async def _attempt(self, reader: TreeReader, turned: Awaitable[Orientation]) -> ScreenTree | str:
        """What a later reader found -- in the interface's points once `turned` says which way it is turned, when it
        reads in those -- or why it could not read the screen."""
        try:
            return await (reader.read_in(turned) if isinstance(reader, InterfaceReader) else reader.read())
        except self._failures as exc:
            logger.debug("a screen reader could not read the screen: %s", exc)
            return str(exc)

    async def _read_all(self) -> tuple[ScreenTree, list[ScreenTree | str]]:
        """Every reader at once, answered in their order; when the first one fails, the others are stopped."""
        turned: asyncio.Future[Orientation] = asyncio.get_running_loop().create_future()
        others = [asyncio.ensure_future(self._attempt(other, turned)) for other in self._others]
        try:
            tree = await self._primary.read()
            turned.set_result(tree.orientation)
            return tree, [await task for task in others]
        except BaseException:
            for task in others:
                task.cancel()
            await asyncio.gather(*others, return_exceptions=True)
            raise

    async def read(self) -> ScreenTree:
        tree, results = await self._read_all()
        named = tree
        for other, found in zip(self._others, results, strict=True):
            if isinstance(other, NamingReader) and isinstance(found, ScreenTree):
                named = name_unlabeled(named, found)
        known = {_identity(node) for node in named.walk()}
        speakers = [node for node in named.walk() if node.role not in CONTAINERS]
        added: list[ElementNode] = []
        marked: set[int] = set()
        notes = list(tree.notes)
        modal = tree.modal
        pixels = tree.pixels
        for found in results:
            if isinstance(found, str):
                notes.append(found)
                continue
            modal = modal or found.modal
            pixels = pixels or found.pixels
            notes.extend(found.notes)
            for node in found.walk():
                if DESTRUCTIVE in node.traits:
                    # Only an app says a button is destructive: what already says that button is marked so.
                    marked.update(id(speaker) for speaker in speakers if _said_by(node, speaker))
                identity = _identity(node)
                if identity in known or node.role in CONTAINERS or not (node.label or node.value or node.identifier):
                    continue
                if any(_said_by(node, speaker) for speaker in speakers):
                    continue
                known.add(identity)
                speakers.append(node)
                added.append(replace(node, children=()))
        if marked:
            named = replace(named, roots=tuple(_marked(root, marked) for root in named.roots))
        if (
            named is tree
            and not added
            and modal == tree.modal
            and pixels == tree.pixels
            and len(notes) == len(tree.notes)
        ):
            return tree
        return replace(named, roots=(*named.roots, *added), modal=modal, notes=tuple(notes), pixels=pixels)


#: Said when accessibility read nothing on a screen and its pixels were read instead.
ACCESSIBILITY_SAID_NOTHING = (
    "accessibility said nothing on this screen, so its pixels were read -- if the app has controls, its accessibility "
    "may have stopped answering, as it can after UI tests: sim_device restart brings it back"
)

#: Said instead on a macOS app, whose window can hold content with no accessibility tree at all.
MAC_ACCESSIBILITY_SAID_NOTHING = (
    "accessibility exposed nothing in this window, so its pixels were read -- web content with no accessibility tree, "
    "such as an embedded browser engine's, is driven only through SimMirrorKit or the debug web bridge"
)


#: Said instead when a page's web content could be read too (`sim_mirror.web`).
ACCESSIBILITY_SAID_NOTHING_WEB = (
    "accessibility said nothing on this screen, so the web content of the app in front was read through its inspector "
    "where it could be, and the screen's pixels for the rest -- if the app has native controls, its accessibility may "
    "have stopped answering, as it can after UI tests: sim_device restart brings it back"
)


#: Said when all accessibility read was the keyboard, and what is behind it was read as it is on a silent screen.
ONLY_THE_KEYBOARD = (
    "accessibility said nothing of the app behind the keyboard, so the screen's pixels were read, and the web content "
    "of the app in front through its inspector where it could be"
)
#: How far above its keys, in points, what is on the keyboard may still be: its suggestions, and the bar with *Done*
#: that a web page's keyboard has.
ABOVE_KEYS_PT = 100.0


def only_the_keyboard(tree: ScreenTree, screen: Screen) -> bool:
    """Whether everything this tree says is on the keyboard: an app that says nothing to accessibility while one writes
    in it. The keyboard is another process's, so it is read when the app is not."""
    shown = Interface(tree.screen or screen, tree.orientation).screen
    keys = next((cover for cover in covers(tree, shown) if cover.kind == KEYBOARD), None)
    if keys is None:
        return False
    top = keys.frame.y - ABOVE_KEYS_PT
    said = (parts for node in tree.walk() if (parts := line_parts(node, shown)) is not None)
    return all(parts.middle[1] >= top for parts in said)


class _Given:
    """A reader that answers what was already read, or raises why it could not be."""

    def __init__(self, found: ScreenTree | BaseException) -> None:
        self._found = found

    async def read(self) -> ScreenTree:
        if isinstance(self._found, BaseException):
            raise self._found
        return self._found


class ThenReader:
    """One reader's tree, then another's read after it and merged in (`MergedReader`): for readers that must not
    read the screen at once -- a page's, which draws on the screen to find itself, before its pixels."""

    def __init__(
        self,
        first: TreeReader,
        then: TreeReader,
        *,
        failures: tuple[type[BaseException], ...] = (ConnectorError,),
    ) -> None:
        self._first = first
        self._then = then
        self._failures = failures

    async def read(self) -> ScreenTree:
        return await self._read(None)

    async def read_in(self, orientation: Awaitable[Orientation]) -> ScreenTree:
        return await self._read(await orientation)

    @staticmethod
    async def _one(reader: TreeReader, orientation: Orientation | None) -> ScreenTree:
        if orientation is not None and isinstance(reader, InterfaceReader):
            return await reader.read_in(_known(orientation))
        return await reader.read()

    async def _read(self, orientation: Orientation | None) -> ScreenTree:
        first = await self._one(self._first, orientation)
        then: ScreenTree | BaseException
        try:
            then = await self._one(self._then, orientation if orientation is not None else first.orientation)
        except self._failures as exc:
            then = exc
        return await MergedReader(_Given(first), (_Given(then),), failures=self._failures).read()


#: `FallbackReader`'s ``on_failure`` when it is its fallback.
_SAME = object()


class FallbackReader:
    """The first reader's tree when it says anything; otherwise the fallback's, with what the first one said.

    A first reader that says only what is on the keyboard is one that says nothing of the app: what is behind the
    keyboard is read from the fallback, and the keyboard kept in front of it (`only_the_keyboard`).

    A first reader that fails falls back too -- to `on_failure` where one is given, and not at all where that is None --
    and why is said. A fallback that fails leaves the first reader's tree with why; both failing says both."""

    def __init__(
        self,
        primary: TreeReader,
        fallback: TreeReader,
        *,
        screen: Screen,
        failures: tuple[type[BaseException], ...] = (ConnectorError,),
        silent: str = ACCESSIBILITY_SAID_NOTHING,
        on_failure: TreeReader | object | None = _SAME,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._on_failure: TreeReader | None = fallback if on_failure is _SAME else cast("TreeReader | None", on_failure)
        self._screen = screen
        self._failures = failures
        self._silent = silent

    async def read(self) -> ScreenTree:
        try:
            tree = await self._primary.read()
        except self._failures as exc:
            if self._on_failure is None:
                raise
            try:
                found = await self._on_failure.read()
            except self._failures as failed:
                raise ConnectorError(f"{exc}; the screen's pixels could not be read either: {failed}") from exc
            return replace(found, notes=(f"accessibility could not be read: {exc}", *found.notes))
        keyboard = only_the_keyboard(tree, self._screen)
        if not keyboard and says_anything(tree, self._screen):
            return tree
        fallback = self._fallback
        try:
            found = await (
                fallback.read_in(_known(tree.orientation)) if isinstance(fallback, InterfaceReader) else fallback.read()
            )
        except self._failures as exc:
            logger.debug("the screen's pixels could not be read: %s", exc)
            return replace(tree, notes=(*tree.notes, str(exc)))
        if keyboard:
            return await self._behind(tree, found)
        return replace(found, modal=tree.modal or found.modal, notes=(*tree.notes, self._silent, *found.notes))

    async def _behind(self, keyboard: ScreenTree, found: ScreenTree) -> ScreenTree:
        """The app read another way, with the keyboard in front of it: a page's elements first, then the keyboard, and
        of the pixels only what neither says -- the letters on the keys are the keyboard's."""
        structured = tuple(root for root in found.roots if root.source != PIXELS)
        pixels = tuple(root for root in found.roots if root.source == PIXELS)
        said = replace(keyboard, roots=(*structured, *keyboard.roots), notes=(*keyboard.notes, ONLY_THE_KEYBOARD))
        return await MergedReader(_Given(said), (_Given(replace(found, roots=pixels)),)).read()


def compose(
    *,
    structured: Sequence[TreeReader],
    pixels: TreeReader | None,
    mode: Literal["off", "fallback", "merge"],
    screen: Screen,
    silent: str = ACCESSIBILITY_SAID_NOTHING,
    web: TreeReader | None = None,
) -> TreeReader | None:
    """How a device's screen is read: its trees -- the connector's first, then any merged in -- and its pixels, as a
    scope's ``perception.ocr`` asks, saying `silent` when its trees read nothing. None when nothing can read it.

    `web` reads the page of the app in front, when its trees read nothing: first, and the pixels after it, adding
    what it did not say. It is not read under ``merge``, whose pixels are read on every snapshot."""
    trees = MergedReader(structured[0], structured[1:]) if structured else None
    if web is not None and mode != "merge":
        fallback: TreeReader = web if pixels is None or mode == "off" else ThenReader(web, pixels)
        if trees is None:
            return fallback
        # Accessibility that fails is not a page's to stand in for: the screen's pixels are, as without one.
        return FallbackReader(
            trees,
            fallback,
            screen=screen,
            silent=ACCESSIBILITY_SAID_NOTHING_WEB,
            on_failure=None if pixels is None or mode == "off" else pixels,
        )
    if pixels is None or mode == "off":
        return trees
    if trees is None:
        return pixels
    if mode == "merge":
        return MergedReader(structured[0], (*structured[1:], pixels))
    return FallbackReader(trees, pixels, screen=screen, silent=silent)
