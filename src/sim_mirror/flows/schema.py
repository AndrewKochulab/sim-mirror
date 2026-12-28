# SPDX-License-Identifier: Apache-2.0
"""The words a walkthrough's file may use, and the JSON schema an editor checks it with.

`read` judges a file with these same tables, so the two cannot say different things about a word. The schema is written
to ``protocol/flows/v1/walkthrough.schema.json`` by ``python -m sim_mirror.flows.schema`` (`make generate`).

A schema sees a file's shape, not its sense: that a part exists, that ``{title}`` is filled by something, that a name is
not said twice. Only `read` finds those, so a file an editor is content with can still have a fault.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

#: The version of the format this reads. A file that says a newer one is refused whole.
VERSION = 1

ID = re.compile(r"\A[^\W_][\w.-]{0,119}\Z")
NAME_MAX = 300
TEXT_MAX = 10_000
RETRY_MAX = 5
#: The seeds a run may have.
SEEDS = (0, 2**31 - 1)
#: A name in the data, or of a value the player gives: ``title`` in ``{title}``.
VALUE_NAME = re.compile(r"\A[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
SECRET_NAME = re.compile(r"\A[A-Za-z][A-Za-z0-9_]{0,63}\Z")
#: How long: ``500ms``, ``5s``, ``2m``, or a number of milliseconds.
DURATION = re.compile(r"\A(\d{1,7})(ms|s|m)?\Z")
WITHIN_MS = (1, 600_000)

#: Every kind of thing a step may name, with what it is. ``field`` and ``textbox`` are the same.
KINDS: Mapping[str, str] = {
    "button": "a button",
    "field": "something one writes in",
    "textbox": "the same as field",
    "text": "words that are read",
    "id": "a thing by its accessibility identifier",
    "link": "a link",
    "switch": "a switch",
    "checkbox": "a box to tick",
    "radio": "one of several choices",
    "tab": "a tab",
    "option": "a row of a picker",
    "menuitem": "a menu's entry",
    "menuitemcheckbox": "a menu's entry that can be on",
    "menuitemradio": "a menu's entry, one of several",
    "listitem": "a row of a list",
    "treeitem": "a row of a tree",
    "row": "a row of a table",
    "cell": "a cell of a table",
    "heading": "a heading",
    "image": "a picture",
    "slider": "a slider",
    "combobox": "a picker",
    "dialog": "a dialog or a sheet",
    "alert": "an alert",
    "menu": "a menu",
    "list": "a list",
    "tree": "a tree",
    "table": "a table",
    "group": "things that belong together",
    "region": "a part of the screen with a name",
    "main": "the main part of the screen",
    "navigation": "the bar one gets about with",
    "toolbar": "a toolbar",
    "tabpanel": "what a tab shows",
    "beside": "outside this small window, which puts it away",
}

#: What a step does to one thing.
ON_ONE: Mapping[str, str] = {
    "press": "presses it once",
    "hold": "holds a finger on it, for its menu",
    "hover": "points at it and presses nothing",
    "scroll_to": "scrolls until it is seen",
}
#: What a step does with words.
WITH_WORDS: Mapping[str, str] = {
    "open": "goes to a page or a link, as a link does",
    "use": "plays the part of this name",
}
#: Everything a step may do, with what it is.
ACTS: Mapping[str, str] = {
    **ON_ONE,
    **WITH_WORDS,
    "type": "writes words, into a field or where the keyboard is",
    "keys": "presses keys, one after another: Enter, Meta+k",
    "drag": "drags from the middle of one thing to the middle of another",
    "swipe": "swipes left, right, up or down, or back from the left edge",
    "relaunch": "closes the app and starts it again",
}
CHECKS: Mapping[str, str] = {
    "see": "waits until it is there",
    "gone": "waits until it is not there",
}
#: What may stand beside what a step does.
BESIDE: Mapping[str, str] = {
    "in": "where it is: a dialog, a row, a part of the screen",
    "within": "how long what must be seen may take: 5s, 500ms",
    "if": "true: only when its own thing is there. Or what must be there",
    "only": "the places it is played on",
    "why": "why it is so, for whoever reads the file",
    "data": "what the part it uses is given",
}
TOP: Mapping[str, str] = {
    "version": f"The format's version: {VERSION}, which is also what a file without it is",
    "id": "What it is known by for ever, also when its name changes",
    "name": "What it is called, in a sentence",
    "title": "The same as name",
    "app": "The app it is played in: a bundle identifier, or an Android package",
    "on": "The places it is played on",
    "needs": "How the device must be before the first step. It is put back afterwards",
    "data": "Words by name: {title} in a step is filled from here",
    "rows": "Sets of data. It is played once with each",
    "steps": "What is done, and what must be seen",
    "always": "What is true after every step",
    "tags": "Words to choose it by",
    "retry": f"How often it is tried again after it failed, up to {RETRY_MAX}. A pass after that is flaky",
    "parts": "Steps with a name, for use",
    "why": "Why it is there, for whoever reads the file",
}
STATES = ("on", "off", "chosen", "held", "free")
DIRECTIONS = ("left", "right", "up", "down", "back")
RULES: Mapping[str, str] = {
    "no-crash": "the app did not crash",
    "no-error-in-log": "its log has no new error",
    "no-layout-fault": "nothing is cut off, covered or too small to press",
    "not-blank": "the screen shows something",
    "not-stuck": "the screen still answers",
}
PERMISSION = ("allow", "refuse")
APPEARANCE = ("dark", "light")
NETWORK = ("none", "slow")
#: Every condition ``needs`` may name.
NEEDS: Mapping[str, str] = {
    "state": "clean, as just installed; keep, as it is; or the name of a state that was kept",
    "permissions": "What the app may use: allow or refuse, for each",
    "language": "The language the app speaks, such as de or pt-BR",
    "region": "The region the app writes dates and numbers for, such as AT",
    "place": "Where it is: latitude, longitude",
    "photos": "Pictures in its library, as files from this one's folder",
    "push": "What a push message to the app says as it starts, or a .json file from this one's folder with all of it",
    "appearance": "dark or light",
    "text_size": "The device's text size, such as extra-large",
    "network": "none or slow",
}
#: What may be asked for and is not done, since nobody has shown a way to do it that works, with why.
UNPROVED: Mapping[str, str] = {
    "network": "no way to cut or slow the network of one device is proved to work, so it is not judged",
}
#: Words that must stand in a file whoever reads it: a host cannot take them for itself.
OURS = frozenset({"version", "id", "name", "title", "steps", "parts", *ACTS, *CHECKS, "in", "within", "if"})

SCHEMA_ID = "https://raw.githubusercontent.com/AndrewKochulab/sim-mirror/main/protocol/flows/v1/walkthrough.schema.json"
_WRITTEN = Path("protocol/flows/v1/walkthrough.schema.json")


def _ref(name: str) -> dict[str, Any]:
    return {"$ref": f"#/$defs/{name}"}


def _one_or_more(of: Mapping[str, Any]) -> dict[str, Any]:
    return {"oneOf": [dict(of), {"type": "array", "items": dict(of), "minItems": 1}]}


def _object(properties: Mapping[str, Any], required: Collection[str] = (), **more: Any) -> dict[str, Any]:
    found: dict[str, Any] = {"type": "object", "properties": dict(properties), "additionalProperties": False}
    return {**found, **({"required": sorted(required)} if required else {}), **more}


def _said(shape: Mapping[str, Any], what: str) -> dict[str, Any]:
    return {**shape, "description": what}


def _definitions(carried: Mapping[str, Any]) -> dict[str, Any]:
    # An editor reads `10` as a number and `true` as a flag where the file means the words: both are taken.
    word = {"type": ["string", "number", "boolean"]}
    near = {"near": _said(word, "Words it stands beside"), "nth": {"type": "integer", "minimum": 1}}
    check = {"is": {"enum": [*STATES, True, False]}, "count": {"type": "integer", "minimum": 0}, "value": word}
    kinds = {kind: _said(word, f"{what[0].upper()}{what[1:]}. true for the only one") for kind, what in KINDS.items()}

    def thing(more: Mapping[str, Any]) -> dict[str, Any]:
        # Exactly one kind, beside whatever else may be said of it.
        return {"oneOf": [word, _object({**kinds, **near, **more}, oneOf=[{"required": [kind]} for kind in KINDS])]}

    acts: dict[str, Any] = {
        **{verb: _ref("Pressed" if verb == "press" else "Thing") for verb in ON_ONE},
        **{verb: word for verb in WITH_WORDS},
        "type": {
            "oneOf": [
                _ref("Words"),
                _object({"into": _ref("Thing"), "text": _ref("Words")}, ("text",)),
            ]
        },
        "keys": _one_or_more(word),
        "drag": _object({"from": _ref("Thing"), "to": _ref("Thing")}, ("from", "to")),
        "swipe": {
            "oneOf": [
                {"enum": list(DIRECTIONS)},
                _object({"from": _ref("Thing"), "to": {"enum": list(DIRECTIONS)}}, ("from", "to")),
            ]
        },
        "relaunch": {"type": "null"},
    }
    beside: dict[str, Any] = {
        "in": _ref("Thing"),
        "within": {"type": ["string", "integer"], "pattern": r"^\d{1,7}(ms|s|m)?$"},
        "if": _ref("Thing"),
        "only": _one_or_more({"type": "string"}),
        "why": word,
        "data": _ref("Data"),
    }
    step = _object(
        {
            **{verb: _said(acts[verb], what) for verb, what in ACTS.items()},
            **{verb: _said(_one_or_more(_ref("Checked")), what) for verb, what in CHECKS.items()},
            **{key: _said(beside[key], what) for key, what in BESIDE.items()},
            **carried,
        },
        anyOf=[{"required": [verb]} for verb in (*ACTS, *CHECKS, *carried)],
    )
    return {
        "Thing": _said(thing({}), "One thing on the screen, by its whole name and its kind. “New…” begins so"),
        "Pressed": thing({"holding": _said(word, "A key held meanwhile, or right for the other mouse button")}),
        "Checked": thing(check),
        "Words": {"oneOf": [word, _object({"secret": {"type": "string"}}, ("secret",))]},
        "Data": {"type": "object", "additionalProperties": _ref("Words")},
        "Step": {"oneOf": [{"enum": ["relaunch", *carried]}, step]},
        "Steps": {"type": "array", "items": _ref("Step"), "minItems": 1},
        "Part": {
            "oneOf": [
                _ref("Steps"),
                _object({"steps": _ref("Steps"), "data": {"type": "object"}}, ("steps",)),
                _object({"file": {"type": "string"}}, ("file",)),
            ]
        },
        "Needs": _object(
            {
                **{key: _said(word, what) for key, what in NEEDS.items()},
                "permissions": _said(
                    {"type": "object", "additionalProperties": {"enum": list(PERMISSION)}}, NEEDS["permissions"]
                ),
                "photos": _said(_one_or_more({"type": "string"}), NEEDS["photos"]),
                "appearance": {"enum": list(APPEARANCE)},
                "network": {"enum": list(NETWORK)},
            }
        ),
    }


def document(host: Collection[str] = ()) -> dict[str, Any]:
    """The JSON schema of a walkthrough's file; with `host`, one that also takes the keys a host keeps for itself."""
    carried = {key: {"description": "The host's own. SimMirror carries it and does not judge it"} for key in host}
    word = {"type": ["string", "number", "boolean"]}
    shapes: dict[str, Any] = {
        "version": {"type": "integer", "minimum": 1, "maximum": VERSION},
        "id": {"type": "string", "maxLength": 120},
        "name": word,
        "title": word,
        "app": {"type": "string"},
        "on": _one_or_more({"type": "string"}),
        "needs": _ref("Needs"),
        "data": _ref("Data"),
        "rows": {"type": "array", "items": _ref("Data"), "minItems": 1},
        "steps": _ref("Steps"),
        "always": _one_or_more({"enum": list(RULES)}),
        "tags": _one_or_more(word),
        "retry": {"type": "integer", "minimum": 0, "maximum": RETRY_MAX},
        "parts": {"type": "object", "additionalProperties": _ref("Part")},
        "why": word,
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "Walkthrough",
        "description": "A walkthrough: a file with steps and what must be seen, played with no AI.",
        **_object(
            {**{key: _said(shapes[key], what) for key, what in TOP.items()}, **carried},
            ("steps",),
            oneOf=[{"required": ["name"]}, {"required": ["title"]}],
        ),
        "$defs": _definitions(carried),
    }


def text() -> str:
    """The schema as its file holds it."""
    return json.dumps(document(), indent=2, ensure_ascii=False) + "\n"


def main(root: Path | None = None) -> int:
    path = (root or Path.cwd()) / _WRITTEN
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text(), encoding="utf-8")
    print(f"wrote {_WRITTEN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
