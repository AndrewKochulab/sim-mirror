# SPDX-License-Identifier: Apache-2.0
"""Every setting SimMirror has, once: its key, where it lives in config.toml, its default, its rule and what it does.

Everything else about configuration is derived from this table rather than written again: the flat values a host
embedding SimMirror keeps (`defaults`, `errors`), the nested `config.toml` a standalone install reads (`flatten`,
`nested`), the ``SIM_MIRROR_*`` environment variables (`Setting.env`), `sim-mirror config`, the viewer's settings panel
(`Section`, `Rule.spec`, and when a change takes effect, for whom, and whether a page may make it alone), and the
generated reference in `docs/reference/configuration.md`.

Each value is checked on its own, so a value its rule refuses reads as its default (`SimConfig.from_flat`) instead of
breaking the rest, and the refusal reads the same wherever it is reported.

Two profiles differ only in defaults: ``standalone`` -- the `sim-mirror` daemon, on, build tools off -- and
``embedded`` -- a host application, off until the host turns it on, build tools available where the host allows
commands.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from sim_mirror.config import observe_languages, words
from sim_mirror.validation import XCODE_NAME_MAX, is_xcode_name

Profile = Literal["standalone", "embedded"]
PROFILES: tuple[Profile, ...] = ("standalone", "embedded")
#: When a change takes effect: at once, on a screen's next connection, on the device next brought up, or when the
#: daemon restarts.
Effect = Literal["live", "next_connection", "next_device", "restart"]
#: Whom a setting is for: each scope, which may have its own value, or the whole daemon, which reads only its own.
Reach = Literal["scope", "global"]

PATH_MAX = 500
NAME_MAX = 100
ORIGINS_MAX = 20
CONNECTOR_NAME_MAX = 32
LANGUAGES_MAX = 100
#: What observe mode keeps an agent's touch off by default (`core.refusals`): labels that delete, reset, sign out,
#: unlink, save, send, pay for or confirm something. Commas separate them; a person's own list replaces this one.
#: The icons' names are SF Symbols' -- an icon-only button is often labeled, or identified, by its symbol.
OBSERVE_WORDS = (
    "delete, remove, erase, reset, restore, log out, log off, sign out, unlink, unpair, disconnect, forget, "
    "deactivate, save, apply, submit, send, confirm, purchase, buy, pay, subscribe, unsubscribe, transfer, trash, "
    "xmark bin, minus circle"
)
#: The longest `agent.observe_words` may be.
WORDS_MAX = 1000
ENV_PREFIX = "SIM_MIRROR_"
#: What `server.host` may be: the address the command line reaches the daemon on (`daemon.lifecycle.LOOPBACK`).
LOOPBACK_HOSTS = ("127.0.0.1",)

_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})
_CONNECTOR_NAME = re.compile(rf"\A[a-z][a-z0-9_-]{{0,{CONNECTOR_NAME_MAX - 1}}}\Z")
#: A BCP 47 language code as Vision takes one: a language, then any script or region -- ``en``, ``en-US``, ``zh-Hans``.
_LANGUAGE = re.compile(r"\A[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")
TEAM_ID_LENGTH = 10
BUNDLE_ID_MAX = 255
#: An app's id: an iOS bundle identifier, or an Android package name, which may hold an underscore.
_BUNDLE_ID = re.compile(rf"\A[A-Za-z0-9][A-Za-z0-9._-]{{0,{BUNDLE_ID_MAX - 1}}}\Z")
_TEAM_ID = re.compile(r"\A[A-Z0-9]{10}\Z")
_ORIGIN = re.compile(r"\Ahttps?://(?:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*|\[[0-9A-Fa-f:]+\])(?::\d{1,5})?\Z")


def _text(format_: str, max_length: int, *, required: bool, example: str) -> dict[str, Any]:
    return {
        "kind": "text",
        "format": format_,
        "max_length": max_length,
        "required": required,
        "example": example,
        "suggestions": None,
    }


def _one_line(value: Any, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and not any(ch in value for ch in "\n\r\x00")


class Rule(Protocol):
    """What a setting's value must be."""

    def errors(self, name: str, value: Any) -> list[str]:
        """What is wrong with `value`, said with the setting's `name`; empty when nothing is."""
        ...

    def parse(self, raw: str) -> Any:
        """The value text stands for -- from an environment variable or the command line. Raises ValueError."""
        ...

    def describe(self) -> str:
        """The values the rule allows, for the reference."""
        ...

    def spec(self) -> dict[str, Any]:
        """The values the rule allows, as a form needs them: the protocol's ``RuleSpec``, told apart by ``kind``."""
        ...


@dataclass(frozen=True)
class Flag:
    def errors(self, name: str, value: Any) -> list[str]:
        return [] if isinstance(value, bool) else [f"{name} must be true or false"]

    def parse(self, raw: str) -> bool:
        text = raw.strip().lower()
        if text in _TRUE or text in _FALSE:
            return text in _TRUE
        raise ValueError("must be true or false")

    def describe(self) -> str:
        return "`true` or `false`"

    def spec(self) -> dict[str, Any]:
        return {"kind": "flag"}


@dataclass(frozen=True)
class Whole:
    low: int
    high: int

    def errors(self, name: str, value: Any) -> list[str]:
        whole = isinstance(value, int) and not isinstance(value, bool)
        if whole and self.low <= value <= self.high:
            return []
        return [f"{name} must be a whole number between {self.low} and {self.high}"]

    def parse(self, raw: str) -> int:
        try:
            return int(raw.strip())
        except ValueError:
            raise ValueError(f"must be a whole number between {self.low} and {self.high}") from None

    def describe(self) -> str:
        return f"a whole number from {self.low} to {self.high}"

    def spec(self) -> dict[str, Any]:
        return {"kind": "whole", "low": self.low, "high": self.high}


@dataclass(frozen=True)
class Choice:
    options: tuple[str, ...]

    def errors(self, name: str, value: Any) -> list[str]:
        if isinstance(value, str) and value in self.options:
            return []
        return [f"{name} must be one of: {', '.join(self.options)}"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "one of " + ", ".join(f"`{option}`" for option in self.options)

    def spec(self) -> dict[str, Any]:
        return {"kind": "choice", "options": list(self.options)}


@dataclass(frozen=True)
class ConnectorName:
    """``auto``, or the name of a connector: a built-in one, or one an installed package registers."""

    def errors(self, name: str, value: Any) -> list[str]:
        if isinstance(value, str) and (value == "auto" or _CONNECTOR_NAME.match(value)):
            return []
        return [f"{name} must be auto or a connector's name, such as native, idb or simctl"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "`auto`, `native`, `idb`, `simctl`, `mcpbridge`, or an installed connector's name"

    def spec(self) -> dict[str, Any]:
        return _text("connector", CONNECTOR_NAME_MAX, required=True, example="auto")


@dataclass(frozen=True)
class AbsolutePath:
    #: A path of the kind the setting takes, shown in an empty field.
    example: str = "/Applications/Xcode.app/Contents/Developer"

    def errors(self, name: str, value: Any) -> list[str]:
        if not _one_line(value, PATH_MAX):
            return [f"{name} must be one line of at most {PATH_MAX} characters"]
        return [] if not value or value.startswith("/") else [f"{name} must be an absolute path"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "an absolute path, or empty"

    def spec(self) -> dict[str, Any]:
        return _text("path", PATH_MAX, required=False, example=self.example)


@dataclass(frozen=True)
class Name:
    required: bool = False

    def errors(self, name: str, value: Any) -> list[str]:
        if not _one_line(value, NAME_MAX):
            return [f"{name} must be one line of at most {NAME_MAX} characters"]
        return [f"{name} must not be empty"] if self.required and not value.strip() else []

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return f"text of at most {NAME_MAX} characters" + ("" if self.required else ", or empty")

    def spec(self) -> dict[str, Any]:
        return _text("name", NAME_MAX, required=self.required, example="")


_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


@dataclass(frozen=True)
class Color:
    """A colour as ``#RRGGBB``, or empty for the default."""

    def errors(self, name: str, value: Any) -> list[str]:
        if not isinstance(value, str) or (value and not _COLOR.fullmatch(value)):
            return [f"{name} must be a colour as #RRGGBB, such as #7c5cff, or empty"]
        return []

    def parse(self, raw: str) -> str:
        return raw.strip().lower()

    def describe(self) -> str:
        return "a colour as `#RRGGBB`, or empty"

    def spec(self) -> dict[str, Any]:
        return _text("color", 7, required=False, example="#7c5cff")


@dataclass(frozen=True)
class TeamId:
    """An Apple development team's identifier: ten capital letters and digits, as the developer account shows it."""

    def errors(self, name: str, value: Any) -> list[str]:
        if not isinstance(value, str) or (value and not _TEAM_ID.match(value)):
            return [f"{name} must be a team identifier: ten capital letters and digits, such as 9Q48L5C2K5"]
        return []

    def parse(self, raw: str) -> str:
        return raw.strip().upper()

    def describe(self) -> str:
        return "a team identifier of ten capital letters and digits, or empty"

    def spec(self) -> dict[str, Any]:
        return _text("team", TEAM_ID_LENGTH, required=False, example="9Q48L5C2K5")


@dataclass(frozen=True)
class ConfigurationName:
    required: bool = True

    def errors(self, name: str, value: Any) -> list[str]:
        if is_xcode_name(value) or (value == "" and not self.required):
            return []
        return [f"{name} must be a build configuration name as Xcode shows it, such as Debug or Release"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "a build configuration name, such as `Debug` or `Release`" + ("" if self.required else ", or empty")

    def spec(self) -> dict[str, Any]:
        return _text("configuration", XCODE_NAME_MAX, required=self.required, example="Debug")


@dataclass(frozen=True)
class BundleId:
    """An app's bundle identifier, as its build settings name it: ``com.example.Notes``. Empty for none."""

    def errors(self, name: str, value: Any) -> list[str]:
        if isinstance(value, str) and (not value or _BUNDLE_ID.match(value)):
            return []
        return [f"{name} must be a bundle identifier, such as com.example.Notes, or empty"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "a bundle identifier, such as `com.example.Notes`, or empty"

    def spec(self) -> dict[str, Any]:
        return _text("bundle_id", BUNDLE_ID_MAX, required=False, example="com.example.Notes")


@dataclass(frozen=True)
class Origins:
    def errors(self, name: str, value: Any) -> list[str]:
        valid = (
            isinstance(value, (list, tuple))
            and len(value) <= ORIGINS_MAX
            and all(isinstance(origin, str) and _ORIGIN.match(origin) for origin in value)
        )
        refusal = (
            f"{name} must be a list of at most {ORIGINS_MAX} origins, such as http://localhost:3000;"
            " separate several with commas"
        )
        return [] if valid else [refusal]

    def parse(self, raw: str) -> tuple[str, ...]:
        """Origins separated by commas, or the JSON list `sim-mirror config get` prints."""
        parts: Sequence[object] = raw.split(",")
        if raw.strip().startswith("["):
            with suppress(ValueError):  # JSON text that starts with "[" is a list, or not JSON at all
                parts = json.loads(raw)
        return tuple(text for text in (str(part).strip() for part in parts) if text)

    def describe(self) -> str:
        return f"a list of up to {ORIGINS_MAX} origins, such as `http://localhost:3000`"

    def spec(self) -> dict[str, Any]:
        return {"kind": "origins", "max_items": ORIGINS_MAX}


def language_codes(value: str) -> tuple[str, ...]:
    """The language codes a `Languages` value names, in its order."""
    return tuple(code for code in (part.strip() for part in value.split(",")) if code)


@dataclass(frozen=True)
class Languages:
    """Language codes, most likely first, separated by commas: ``en-US, uk-UA``. Empty for whichever is detected."""

    def errors(self, name: str, value: Any) -> list[str]:
        if _one_line(value, LANGUAGES_MAX) and all(_LANGUAGE.match(code) for code in language_codes(value)):
            return []
        return [
            f"{name} must be language codes such as en-US, separated by commas, in at most {LANGUAGES_MAX} characters"
        ]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "language codes such as `en-US`, separated by commas, or empty"

    def spec(self) -> dict[str, Any]:
        return _text("languages", LANGUAGES_MAX, required=False, example="en-US, uk-UA")


@dataclass(frozen=True)
class Words:
    """Words and phrases separated by commas, on one line: ``delete, sign out, löschen``."""

    def errors(self, name: str, value: Any) -> list[str]:
        if _one_line(value, WORDS_MAX):
            return []
        return [f"{name} must be words separated by commas, on one line of at most {WORDS_MAX} characters"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return f"words and phrases separated by commas, in at most {WORDS_MAX} characters"

    def spec(self) -> dict[str, Any]:
        return _text("words", WORDS_MAX, required=False, example="delete, sign out")


@dataclass(frozen=True)
class WordLanguages:
    """Codes of languages observe mode has words for (`observe_languages`), separated by commas: ``de, fr``."""

    def errors(self, name: str, value: Any) -> list[str]:
        if (
            _one_line(value, LANGUAGES_MAX)
            and all(_LANGUAGE.match(code) for code in language_codes(value))
            and all(observe_languages.base(code) in observe_languages.KNOWN for code in language_codes(value))
        ):
            return []
        known = f"en, {observe_languages.LANGUAGES}"
        return [f"{name} must be codes of languages there are words for, separated by commas: {known}"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return (
            f"codes of languages there are words for, separated by commas -- {observe_languages.LANGUAGES} -- or empty"
        )

    def spec(self) -> dict[str, Any]:
        return _text("languages", LANGUAGES_MAX, required=False, example="de, fr")


@dataclass(frozen=True)
class LoopbackHost:
    def errors(self, name: str, value: Any) -> list[str]:
        return [] if value in LOOPBACK_HOSTS else [f"{name} must be a loopback address: {', '.join(LOOPBACK_HOSTS)}"]

    def parse(self, raw: str) -> str:
        return raw.strip()

    def describe(self) -> str:
        return "a loopback address: " + ", ".join(f"`{host}`" for host in LOOPBACK_HOSTS)

    def spec(self) -> dict[str, Any]:
        return {"kind": "choice", "options": list(LOOPBACK_HOSTS)}


class _Same:
    def __repr__(self) -> str:
        return "the standalone default"


SAME: Any = _Same()


@dataclass(frozen=True)
class Setting:
    #: The flat key: a `SimConfig` attribute, and the key a host keeps the value under.
    key: str
    #: Where the value lives in config.toml: ``stream.fps``, or ``enabled`` at the top.
    path: str
    default: Any
    rule: Rule
    doc: str
    #: The default a host embedding SimMirror starts from, when it is not the standalone one.
    embedded_default: Any = SAME
    #: When a change takes effect.
    effect: Effect = "live"
    #: Whether a scope may have its own value, or only the whole daemon's counts.
    reach: Reach = "scope"
    #: Whether it decides what SimMirror runs or who may reach it -- a program, an Xcode, commands, origins, the port --
    #: so that a page may not change it without a person confirming at the terminal.
    sensitive: bool = False

    @property
    def said(self) -> str:
        """What it is in plain words, which its value completes or answers (`config.words`)."""
        return words.WORDS[self.path].said

    @property
    def hint(self) -> str:
        """What helps to choose its value, in a few words, or empty."""
        return words.WORDS[self.path].hint

    @property
    def unit(self) -> str:
        """What a number counts, written after it, or empty."""
        return words.WORDS[self.path].unit

    @property
    def common(self) -> int | None:
        """Its place among the few most people change, the first being 1; None for every other."""
        return words.COMMON.index(self.path) + 1 if self.path in words.COMMON else None

    @property
    def section(self) -> str:
        """The top-level table it lives in -- one tab of the settings panel -- or empty at the top."""
        return self.path.split(".", 1)[0] if "." in self.path else ""

    def default_for(self, profile: Profile) -> Any:
        return self.default if profile == "standalone" or self.embedded_default is SAME else self.embedded_default

    @property
    def env(self) -> str:
        """The environment variable that overrides it: ``SIM_MIRROR_`` and its path, upper-cased, with underscores."""
        return ENV_PREFIX + self.path.upper().replace(".", "_")

    def errors(self, value: Any, *, name: str | None = None) -> list[str]:
        return self.rule.errors(name or self.path, value)


SETTINGS: tuple[Setting, ...] = (
    Setting("enabled", "enabled", True, Flag(),
            "Whether devices are booted and connectors started at all. Turning it off stops them.",
            embedded_default=False),
    Setting("connector", "connectors.preferred", "auto", ConnectorName(),
            "Which connector drives devices. `auto` uses the native helper, the fastest, falls back to idb when the "
            "helper cannot reach the device and idb_companion is installed, and to simctl, which can only show the "
            "screen. `mcpbridge` shows the screen and reads it through Xcode 27, without touching it, and is used "
            "only when named."),
    Setting("native_helper_path", "connectors.native.helper_path", "",
            AbsolutePath(example="/usr/local/bin/sim-mirror-helper"),
            "The native helper to run. Empty: the one shipped with SimMirror, else the one `sim-mirror helper build` "
            "built.",
            effect="next_device", sensitive=True),
    Setting("native_hid_transport", "connectors.native.hid_transport", "auto", Choice(("auto", "dtuhid", "indigo")),
            "How the native helper sends touches, buttons and keys. A booted simulator takes touches only the way the "
            "first one reached it, so `auto` sends the way the app a person sees it in does, and their clicks keep "
            "working: SimulatorKit's Indigo messages, as Simulator.app sends, with an Xcode that has Simulator.app, "
            "and dtuhid, the input service simulators run with CoreSimulator 1155.4 or later, with one that has "
            "Device Hub instead -- each falling back to the other. Once dtuhid has reached a simulator since it "
            "booted, `auto` sends through dtuhid, which it then always takes. `dtuhid` or `indigo` uses only that "
            "one; `indigo` on a simulator dtuhid has reached refuses input, since its touches may be dropped.",
            effect="next_device"),
    Setting("native_startup_timeout", "connectors.native.startup_timeout", 15, Whole(3, 120),
            "How many seconds the native helper has to reach a device and open its screen before SimMirror gives up "
            "on it, and `auto` falls back to idb.",
            effect="next_device"),
    Setting("native_idle_key_frames", "connectors.native.idle_key_frames", True, Flag(),
            "Whether the native helper's H.264 stream sends a key frame every second while the screen is still, so a "
            "viewer that joins then sees the screen at once rather than when something next moves.",
            effect="next_device"),
    Setting("companion_path", "connectors.idb.companion_path", "",
            AbsolutePath(example="/opt/homebrew/bin/idb_companion"),
            "The idb_companion to run. Empty: the one on PATH, else where Homebrew installs it.",
            effect="next_device", sensitive=True),
    Setting("mcpbridge_merge", "connectors.mcpbridge.merge", False, Flag(),
            "Whether an agent's snapshots also read the screen through Xcode 27's UI hierarchy (mcpbridge) when "
            "another connector drives the device, adding what accessibility leaves out: a web page's text and links, "
            "a widget's text, the status bar. Each snapshot takes 0.2 to 0.9 seconds longer. Needs Xcode 27, and "
            "Xcode's approval (`sim-mirror xcode approve`)."),
    Setting("app_merge", "connectors.app.merge", True, Flag(),
            "Whether an agent's snapshots also read the view hierarchy an app shares through SimMirror's debug SDK, "
            "when a debug build with it runs in front: what accessibility leaves out is added -- a tappable card, a "
            "custom control -- and what it found without a label is named. Nothing changes while no app shares one."),
    Setting("app_name_unlabeled", "connectors.app.name_unlabeled", True, Flag(),
            "Whether the app's hierarchy also names what accessibility found without a label -- an icon button, an "
            "empty field -- and what the app's developer named with `.simMirror`, rather than only adding what "
            "accessibility missed. A named element keeps its place, so a tap lands where it did."),
    Setting("app_timeout_ms", "connectors.app.timeout_ms", 500, Whole(50, 5000),
            "How long a snapshot waits for the app to answer with its hierarchy, in milliseconds, before going on "
            "without it. An app that reads SwiftUI's debug data answers in about 150 ms; allow 1000 for it."),
    Setting("app_max_nodes", "connectors.app.max_nodes", 3000, Whole(100, 20000),
            "The most views an app's hierarchy is read for. A larger one is cut short, and the snapshot says so."),
    Setting("developer_dir", "device.developer_dir", "", AbsolutePath(),
            "The Xcode to use, as its Contents/Developer folder. Empty: the one `xcode-select` names.",
            sensitive=True),
    Setting("device_type", "device.type", "", Name(),
            "The device type to create, such as iPhone 17 Pro. Empty: the newest iPhone the runtime offers.",
            effect="next_device"),
    Setting("runtime", "device.runtime", "", Name(),
            "The runtime to create devices with, such as iOS 26.5. Empty: the newest iOS runtime installed.",
            effect="next_device"),
    Setting("device_mode", "device.mode", "per_scope", Choice(("per_scope", "shared")),
            "`per_scope` gives every scope a device of its own, so agents never tap on each other's apps; `shared` "
            "gives a whole group one device.",
            effect="next_device"),
    Setting("device_name_prefix", "device.name_prefix", "SimMirror", Name(required=True),
            "How devices SimMirror creates are named in Xcode's device list: the prefix, then the scope.",
            effect="next_device"),
    Setting("max_booted", "device.max_booted", 2, Whole(1, 8),
            "How many devices are kept booted at once. Each takes 2-3 GB of memory.",
            effect="next_device"),
    Setting("idle_minutes", "device.idle_minutes", 15, Whole(5, 240),
            "A device nobody watches, no agent holds and nothing builds on is stopped after this many minutes."),
    Setting("agent_idle_minutes", "device.agent_idle_minutes", 30, Whole(5, 240),
            "An agent holds its device from its first tool call for as long as calls keep coming; one that has made "
            "none for this many minutes lets it go, and the device is then stopped as idle like any other. Its next "
            "call holds it again."),
    Setting("shutdown_on_idle", "device.shutdown_on_idle", True, Flag(),
            "Whether stopping an idle device also shuts it down, when SimMirror booted or created it."),
    Setting("device_typing", "device.typing", "auto", Choice(("auto", "keys", "paste")),
            "How text reaches the device. `auto` types it as key presses when every character is on a US keyboard "
            "and the Mac's keyboard layout is US or ABC, and pastes it otherwise; `keys` types whatever has keys, "
            "for a US-shaped layout SimMirror does not know; `paste` always pastes, keeping every character exact -- "
            "iOS 26 asks to Allow Paste, and iOS 27 refuses the paste.",
            effect="next_connection"),
    Setting("restore_changes", "device.restore_changes", "real_devices", Choice(("real_devices", "all", "off")),
            "What SimMirror changed about a device's look and place -- light or dark, text size, contrast, reduce "
            "motion, the status bar, a simulated location, which way it is turned -- is put back when the device is "
            "let go: on a real device, an iPhone, iPad or Android phone (`real_devices`), on every device (`all`), "
            "or never (`off`)."),
    Setting("device_selection", "device.selection", "agent", Choice(("agent", "scope")),
            "Who a device is chosen for. `agent`: each agent connection works on a device of its own -- the one it "
            "chose with `sim_device choose`, else the one its first call was given -- so one agent switching never "
            "moves another, and the scope's own device, which its viewer shows, changes only when the agent is the "
            "only one working or asks with `default: true`. `scope`: every agent of a scope shares its one device, "
            "and a choose moves them all."),
    Setting("agent_default", "device.agent_default", "scope", Choice(("scope", "free")),
            "The device an agent that has chosen none is given, under `device.selection = \"agent\"`. `scope`: the "
            "scope's own device, with a note first when another agent already works on it. `free`: while another "
            "agent works on the scope's device, a simulator or emulator nobody uses -- each one booted takes 2-3 GB "
            "of memory -- else the scope's device."),
    Setting("device_unchosen", "device.unchosen", "make", Choice(("make", "ask")),
            "What a call that needs a device does while nobody has chosen one. `make`: the scope is given one, a new "
            "simulator or an emulator there is, and it is started. `ask`: nothing is made or started; the call is "
            "refused and names the devices to choose from. A device chosen or used before is remembered and needs no "
            "new choice."),
    Setting("device_exclusive", "device.exclusive", "all", Choice(("real_devices", "all", "off")),
            "Whether one agent at a time drives a device: another agent's call that would change it -- a tap, an app "
            "launched, a build, a recording, `sim_device choose` -- is refused while the agent that last changed it "
            "has acted within 2 minutes, or while another live agent works on it, unless that call says "
            "`steal: true`; after 2 quiet minutes it passes over by itself. On every device (`all`), on a real "
            "device only, an iPhone, iPad or Android phone (`real_devices`), or never (`off`). Where it is not "
            "refused, an agent is told first that another works on the device."),
    Setting("demo_status_bar", "device.status_bar", "off", Choice(("off", "demo")),
            "`demo` gives every device a demo status bar -- 9:41, full signal, a full battery -- while SimMirror "
            "drives it, and gives it back its own after. A real device shows 9:41 by itself while its screen is "
            "mirrored over a cable.",
            effect="next_device"),
    Setting("real_devices", "real_devices.enabled", True, Flag(),
            "Whether the iPhones and iPads connected to this Mac are offered beside simulators. A person picks one, "
            "or an agent does while `real_devices.agents_choose` lets it.",
            embedded_default=False,
            sensitive=True),
    Setting("real_devices_agents_choose", "real_devices.agents_choose", True, Flag(),
            "Whether an agent may switch its project to a connected iPhone or iPad itself (`sim_device choose`). Off, "
            "only a person picks one, in the viewer or with `sim-mirror devices choose`; an agent may still choose a "
            "simulator.",
            embedded_default=False,
            sensitive=True),
    Setting("real_devices_developer_dir", "real_devices.developer_dir", "", AbsolutePath(),
            "The Xcode a real device is reached, built for and set up with, as its Contents/Developer folder. Empty: "
            "`device.developer_dir`'s. A device on iOS 27 needs Xcode 27.",
            effect="next_device",
            sensitive=True),
    Setting("real_devices_screen", "real_devices.screen", "auto", Choice(("auto", "usb", "wda", "screenshot")),
            "Where a real device's screen comes from. `auto` takes the live picture over its cable, else "
            "WebDriverAgent's when it runs, else a screenshot a second; the others use only that one.",
            effect="next_device"),
    Setting("real_devices_capture_timeout", "real_devices.capture_timeout", 15, Whole(3, 60),
            "How long a device's cable has to show its screen, in seconds. The first time, a device takes about six "
            "to switch its cable over.",
            effect="next_device"),
    Setting("real_devices_log_buffer_mb", "real_devices.log_buffer_mb", 32, Whole(4, 256),
            "How much of a cabled device's log is kept for `sim_app logs`, in megabytes. A busy device writes a "
            "megabyte in seconds.",
            effect="next_device"),
    Setting("real_devices_team_id", "real_devices.team_id", "", TeamId(),
            "The Apple development team that signs WebDriverAgent, and builds for a real device of a project that "
            "names no team. A project's own team comes first; empty, and with no project team, the one team this "
            "Mac's certificates sign for. `sim-mirror wda teams` lists them.",
            sensitive=True),
    Setting("wda_enabled", "real_devices.wda.enabled", True, Flag(),
            "Whether WebDriverAgent is used to touch, type on and read a real device. A person sets it up once -- "
            "Set up touch in the viewer, or `sim-mirror wda setup` -- which builds it with the team and installs it "
            "on the device; after that a new Xcode or another device is set up by itself. Off, a real device is view "
            "only.",
            embedded_default=False,
            sensitive=True),
    Setting("wda_path", "real_devices.wda.path", "", AbsolutePath(example="/Users/you/src/WebDriverAgent"),
            "A WebDriverAgent checkout to build instead of the release SimMirror fetches and checks.",
            sensitive=True),
    Setting("wda_startup_timeout", "real_devices.wda.startup_timeout", 180, Whole(30, 600),
            "How long WebDriverAgent has to start on a device, in seconds; the first start builds it."),
    Setting("wda_keep_running", "real_devices.wda.keep_running", False, Flag(),
            "Whether WebDriverAgent keeps running on a device after SimMirror lets the device go, so it answers at "
            "once next time."),
    Setting("wda_source_timeout_ms", "real_devices.wda.source_timeout_ms", 5000, Whole(1000, 60000),
            "How long a snapshot waits for WebDriverAgent to build a screen's element tree, in milliseconds, before it "
            "reads the screen's pixels instead. WebDriverAgent goes on building it, and answers nothing else until "
            "it is done, so until then snapshots read the pixels at once.",
            effect="next_device"),
    Setting("wda_source_max_children", "real_devices.wda.source_max_children", 200, Whole(20, 10000),
            "How many children of each element WebDriverAgent reads into a screen's element tree: the rows of a long "
            "list, each read whole -- those scrolled off screen too. A list past it is listed only to there, and the "
            "snapshot says so; more takes longer to read.",
            effect="next_device"),
    Setting("mac_apps", "mac.apps.enabled", True, Flag(),
            "Offer macOS apps as targets, each confined to one application process.",
            embedded_default=False, sensitive=True),
    Setting("mac_agents_choose", "mac.apps.agents_choose", True, Flag(),
            "Allow agents to choose a macOS application target.", embedded_default=False, sensitive=True),
    Setting("mac_accessibility", "mac.apps.accessibility", True, Flag(),
            "Allow process-scoped accessibility for apps without SimMirrorKit.", sensitive=True, effect="next_device"),
    Setting("mac_keys_to_process", "mac.apps.keys_to_process", False, Flag(),
            "Allow verified keyboard delivery to the target process; global keyboard events are never used.",
            effect="next_device"),
    Setting("mac_overlay", "mac.apps.overlay", True, Flag(),
            "Draw the agent over a macOS app it drives, on this Mac: its pointer, each click and what it is doing, "
            "in a window of the helper's own laid over the app's window -- click-through, never focused, and never "
            "in a screenshot or recording of the app. It follows the window as it moves, and goes when the agent "
            "does. Off, only viewers draw the agent. Needs `agent.cursor` too.",
            effect="next_device"),
    Setting("android", "android.enabled", True, Flag(),
            "Whether Android emulators on this Mac, and the Android phones adb reaches, are offered beside "
            "simulators. An emulator is started and shut down as a simulator is; a phone is picked by a person, or "
            "by an agent while `android.agents_choose` lets it.",
            embedded_default=False,
            sensitive=True),
    Setting("android_sdk_path", "android.sdk_path", "", AbsolutePath(example="/Users/you/Library/Android/sdk"),
            "The Android SDK adb and the emulator are run from. Empty: `$ANDROID_HOME`, else `$ANDROID_SDK_ROOT`, "
            "else Android Studio's, `~/Library/Android/sdk`.",
            effect="next_device",
            sensitive=True),
    Setting("android_phones", "android.phones", True, Flag(),
            "Whether the Android phones adb reaches -- by cable, or over Wi-Fi once paired -- are offered beside "
            "emulators. A phone is never started or shut down by SimMirror, and what it changes there is put back.",
            embedded_default=False,
            effect="next_device",
            sensitive=True),
    Setting("android_agents_choose", "android.agents_choose", True, Flag(),
            "Whether an agent may switch its project to an Android phone itself (`sim_device choose`). Off, only a "
            "person picks one, in the viewer or with `sim-mirror devices choose`; an agent may still choose an "
            "emulator.",
            embedded_default=False,
            sensitive=True),
    Setting("android_emulator_window", "android.emulator.window", False, Flag(),
            "Whether an emulator SimMirror starts shows its own window too. Off, it runs headless and is seen only "
            "in SimMirror's viewer.",
            effect="next_device"),
    Setting("android_emulator_gpu", "android.emulator.gpu", "auto", Choice(("auto", "host", "swiftshader_indirect")),
            "How an emulator SimMirror starts draws: as the emulator chooses (`auto`), on the Mac's GPU (`host`), "
            "or in software (`swiftshader_indirect`), slower but sure.",
            effect="next_device"),
    Setting("android_emulator_cold_boot", "android.emulator.cold_boot", False, Flag(),
            "Whether an emulator SimMirror starts boots from cold, rather than resuming where its quick-boot snapshot "
            "left it.",
            effect="next_device"),
    Setting("android_boot_timeout", "android.emulator.boot_timeout", 240, Whole(30, 900),
            "How long an emulator has to boot, in seconds. A first boot of a new AVD takes about a minute.",
            effect="next_device"),
    Setting("scrcpy", "android.scrcpy.enabled", True, Flag(),
            "Whether scrcpy's server streams an Android device's screen as live H.264 and takes its touches, keys and "
            "text. A person sets it up once -- Set up touch in the viewer, or `sim-mirror android setup` -- which "
            "fetches the release SimMirror pins and checks it. Off, or before that, adb alone shows a screenshot a "
            "few times a second and taps slowly.",
            effect="next_connection"),
    Setting("scrcpy_path", "android.scrcpy.path", "", AbsolutePath(example="/opt/homebrew/share/scrcpy/scrcpy-server"),
            "A scrcpy server to use instead of the one SimMirror fetches: it must be a release SimMirror knows, "
            "which is checked by its hash.",
            effect="next_connection",
            sensitive=True),
    Setting("android_java_home", "android.java_home", "",
            AbsolutePath(example="/Applications/Android Studio.app/Contents/jbr/Contents/Home"),
            "The JDK Gradle builds an Android app with. Empty: `$JAVA_HOME`, else Android Studio's own, else the "
            "Mac's.",
            sensitive=True),
    Setting("stream_encoding", "stream.encoding", "auto", Choice(("auto", "jpeg", "h264")),
            "How the screen is streamed. `auto` is H.264 where the viewer can decode it and JPEG where it cannot.",
            effect="next_connection"),
    Setting("stream_fps", "stream.fps", 30, Whole(5, 60), "Frames per second the screen is streamed at."),
    Setting("stream_quality", "stream.quality", 75, Whole(30, 100), "JPEG quality, in percent."),
    Setting("stream_max_width", "stream.max_width", 900, Whole(320, 1600),
            "The widest a streamed frame is, in pixels."),
    Setting("viewer_appearance", "viewer.appearance", "auto", Choice(("auto", "dark", "light")),
            "Whether the viewer is drawn dark or light. `auto` is as the system is, and changes with it. A colour that "
            "a page sets around the viewer (`--sim-mirror-surface` and the others) wins over both."),
    Setting("agent_tools", "agent.tools", True, Flag(), "Whether agents are offered the simulator's MCP tools."),
    Setting("agent_cursor", "agent.cursor", True, Flag(),
            "Whether viewers draw the agent's pointer, touches and trails."),
    Setting("cursor_color", "agent.cursor_color", "", Color(),
            "The colour of the agent's pointer, its label and the rings its taps leave, as `#RRGGBB` -- a host's own "
            "primary colour, say. Empty: a viewer's accent (`--sim-mirror-cursor`, else `--sim-mirror-accent`), and "
            "over a macOS app the Mac's accent colour. The label's text is white or near-black, whichever reads "
            "better on it."),
    Setting("cursor_park_after_s", "agent.cursor_park_after_s", 30, Whole(5, 3600),
            "How long after the agent's last tool call or gesture its pointer moves out of the way, to the screen's "
            "corner, labelled Idle. Never while a call runs, a build or a test included. Before that it stays where "
            "the agent last acted, saying Thinking… once the agent has been quiet a few seconds. Agents commonly "
            "think for 5 to 15 seconds between actions; a real break is far longer."),
    Setting("cursor_lead_ms", "agent.cursor_lead_ms", 250, Whole(0, 1000),
            "How long the agent's pointer takes to reach a point before the touch lands, so a person watching sees "
            "where it goes first. Only while someone watches."),
    Setting("cursor_linger_s", "agent.cursor_linger_s", 60, Whole(0, 3600),
            "How long the agent's pointer stays on a viewer's screen, resting where the agent last acted, after the "
            "agent's last tool call -- and for as long as one runs, a build or a test included. `0` lets it go once "
            "each gesture is drawn. It is drawn by the viewer, over the screen: never in a screenshot or recording "
            "of the device."),
    Setting("screenshot_width", "agent.screenshot_width", 400, Whole(160, 1200),
            "How wide a screenshot an agent gets back, in pixels."),
    Setting("snapshot_max_elements", "agent.snapshot_max_elements", 120, Whole(20, 400),
            "The most elements an agent's snapshot of the screen lists."),
    Setting("agent_observe", "agent.observe", False, Flag(),
            "Observe mode, for walking through an app on an account that is not the agent's to change: a tap, a long "
            "press or typing into an element whose label or identifier has one of `agent.observe_words` or "
            "`agent.observe_languages`' words, a sideways swipe on a list row, a drag that ends on such an element, "
            "and `submit` or return on a screen with a button that has one, are refused unless the `sim_act` call "
            "says `confirm: true`. A guard rail against a slip, not a lock: an agent can confirm."),
    Setting("agent_observe_words", "agent.observe_words", OBSERVE_WORDS, Words(),
            "What observe mode keeps agents off: words and phrases, separated by commas, matched as whole words in an "
            "element's label and its identifier, ignoring case -- `save` is not \"Saved\", `log out` is \"Logout\" "
            "too, and `trash` is the identifier `trashButton` and the icon `trash.fill`. English and SF Symbols' "
            "names: `agent.observe_languages` adds other languages' words."),
    Setting("agent_observe_languages", "agent.observe_languages", observe_languages.LANGUAGES, WordLanguages(),
            "The languages besides English whose words observe mode also keeps agents off -- German \"Löschen\", "
            "French \"Supprimer\", Japanese \"削除\" -- matched as `agent.observe_words` are. Every language there "
            "are words for, by default: an app's language is not always its device's. Empty for none."),
    Setting("web_evaluate", "agent.web_evaluate", False, Flag(),
            "Whether `sim_web eval` may run an agent's own JavaScript in an inspectable web view of the device. The "
            "script runs with the page's own rights -- it can read what the page can, and change it -- so it is off "
            "until a person turns it on; under `agent.observe` each call must also say `confirm: true`. SimMirror's "
            "own reads of a page (`sim_web dom`, `style`, `text`, `box`, `console`) need no setting.",
            sensitive=True),
    Setting("ocr_mode", "perception.ocr", "fallback", Choice(("off", "fallback", "merge")),
            "When an agent's snapshot reads the text in the screen's pixels, with macOS's Vision. `fallback` reads it "
            "when the accessibility tree says nothing -- an app still loading, a game, a canvas -- and lets a device "
            "whose connector cannot read the tree, such as simctl, be read at all; `merge` also adds the text the "
            "tree leaves out, on every snapshot, which takes 0.3 to 1 second more each; `off` never reads pixels. "
            "The first read compiles a small Swift helper with the scope's Xcode, once."),
    Setting("web_content", "perception.web", True, Flag(),
            "Whether a snapshot whose accessibility says nothing reads the web content of the app in front through "
            "its web inspector -- WebKit's on a simulator, DevTools on Android -- before the screen's pixels: a hybrid "
            "app's page then reads as its controls and text, with refs that tap them. Only a debug build's web view "
            "marked inspectable has a page to read; a square is drawn on the page for a moment the first time, to find "
            "it on the screen. Not read under `perception.ocr = merge`."),
    Setting("ocr_level", "perception.ocr_level", "accurate", Choice(("accurate", "fast")),
            "How carefully text is read from pixels: `accurate` reads small and stylised text better, `fast` takes a "
            "fraction of the time."),
    Setting("ocr_languages", "perception.ocr_languages", "", Languages(),
            "The languages text is read in, most likely first, as codes such as en-US or uk-UA separated by commas. "
            "Empty: whichever the text looks like."),
    Setting("ocr_correction", "perception.ocr_correction", True, Flag(),
            "Whether words read from pixels are corrected against a dictionary. Turn it off for codes, numbers and "
            "names that are not words."),
    Setting("ocr_min_confidence", "perception.ocr_min_confidence", 30, Whole(0, 100),
            "How sure, in percent, the reading must be of a line of text for a snapshot to list it."),
    Setting("ocr_timeout_ms", "perception.ocr_timeout_ms", 5000, Whole(500, 30000),
            "The longest one reading of the screen's pixels may take, in milliseconds. Compiling the helper the first "
            "time has a longer limit of its own."),
    Setting("ocr_overlay", "perception.ocr_overlay", False, Flag(),
            "Whether viewers outline the text read from the screen's pixels, and say what a box reads when it is "
            "pointed at. It is drawn over the screen: never in a screenshot or recording of the device."),
    Setting("settle_mode", "perception.settle", "perceptual", Choice(("perceptual", "exact")),
            "How a settle wait tells that the screen has stopped moving. `perceptual` compares a coarse grid of the "
            "screen's brightness, and stops watching small places that never stop moving -- a spinner, a pulsing "
            "dot, a caret; `exact` waits until not one byte of a screenshot changes, as SimMirror 1.0 did."),
    Setting("settle_tolerance", "perception.settle_tolerance", 2, Whole(0, 64),
            "How many cells of that grid, besides those found never to stop moving, may still change while the "
            "screen counts as settled."),
    Setting("settle_grid", "perception.settle_grid", 32, Whole(8, 64),
            "How many cells across that grid is: more sees smaller changes, fewer lets more motion pass. At 32, a "
            "cell of a phone's screen is about 12 points square."),
    Setting("build_tools", "build.tools", False, Flag(),
            "Whether agents are offered `sim_build_run` and `sim_test`. They run xcodebuild, so a host also has to "
            "allow commands.",
            embedded_default=True,
            sensitive=True),
    Setting("build_configuration", "build.configuration", "", ConfigurationName(required=False),
            "The build configuration used when a call names none. Empty: the one the scheme builds with in Xcode -- "
            "its Run action's for `sim_build_run`, its Test action's for `sim_test` -- and Debug for a scheme that "
            "has no file to say."),
    Setting("build_expected_bundle_id", "build.expected_bundle_id", "", BundleId(),
            "The bundle id of the app `sim_build_run` should install. A build of another -- a configuration with a "
            "bundle id of its own -- is not installed, and the answer names both. A `sim_test` run whose tests run "
            "in another app is not started, since xcodebuild would install it. Empty: any."),
    Setting("build_stamp_source", "build.stamp_source", False, Flag(),
            "Whether `sim_build_run` installs on a simulator a copy of the app with the commit it was built from in "
            "its Info.plist -- `SIM_MIRROR_SOURCE_SHA`, and `SIM_MIRROR_SOURCE_DIRTY` -- signed again as Xcode signs "
            "a simulator's app, so `sim_app info` can say whether the app on the device is the code in the folder. "
            "The project and the app in DerivedData are left as they are. Never on a real device."),
    Setting("build_derived_data", "build.derived_data", "scope", Choice(("scope", "checkout")),
            "Where a build keeps what it compiles -- its DerivedData. `scope`: one folder for the scope, which every "
            "checkout of its project builds into, one build at a time. `checkout`: a folder for each checkout -- each "
            "git worktree -- beside the scope's, named after it, so builds of different checkouts run side by side "
            "and none undoes what another compiled; each is gigabytes, with every Swift package resolved and built "
            "again, and one whose checkout is gone is deleted at the next build. Builds for the same device still "
            "run one at a time."),
    Setting("build_timeout_minutes", "build.timeout_minutes", 20, Whole(1, 60),
            "A build or test run longer than this is stopped."),
    Setting("build_test_diagnostics", "build.test_diagnostics", False, Flag(),
            "Whether a test run with a failure also collects the simulator's diagnostics into its result bundle, as "
            "Xcode does by default. That can keep the run going for up to ten more minutes before the agent hears "
            "which tests failed, which the result bundle already says."),
    Setting("build_lock_file", "build.lock_file", "", AbsolutePath(example="/tmp/xcodebuild-build.lock"),
            "A file every `sim_build_run` build holds an exclusive lock on while its build tool runs -- not its "
            "install and launch -- so builds on this Mac run one at a time: a build that finds it held waits its turn, "
            "and its call says so and who holds it until it starts. Another tool shares the queue by locking the same "
            "file with flock(2) (`LOCK_EX`), never lockf or fcntl's record locks; its holder writes "
            "`<file>.holder`, JSON with its `pid`, `tool`, `label` and `since`, for whoever waits. The file and its "
            "folder are made when missing, and never deleted. Name the same file as `test.lock_file` to queue builds "
            "and test runs together. Empty: no queue.",
            sensitive=True),
    Setting("test_lock_file", "test.lock_file", "", AbsolutePath(example="/tmp/xcodebuild-test.lock"),
            "A file every `sim_test` run holds an exclusive lock on for as long as its tests run, so heavy test runs "
            "on this Mac -- SimMirror's and other tools' -- go one at a time rather than all timing out together: a "
            "run that finds it held waits its turn, and its call says so and who holds it until it starts. Another "
            "tool shares the queue by locking the same file with flock(2) (`LOCK_EX`), never lockf or fcntl's record "
            "locks, and its holder writes `<file>.holder` -- JSON with its `pid`, `tool`, `label` and `since` -- for "
            "whoever waits. The file and its folder are made when missing, and never deleted. Empty: no queue.",
            sensitive=True),
    Setting("recording_folder", "recording.folder", "", AbsolutePath(example="/Users/you/Movies/SimMirror"),
            "Where recordings are kept, private to you. Empty: SimMirror in your Movies folder.",
            reach="global", sensitive=True),
    Setting("recording_format", "recording.format", "mp4", Choice(("mp4", "gif", "both")),
            "What a recording is kept as when it is not said: an MP4 video, an animated GIF -- which a README or a "
            "pull request shows inline -- or both."),
    Setting("recording_codec", "recording.codec", "h264", Choice(("h264", "hevc")),
            "The MP4's codec: H.264 plays everywhere, HEVC is half the size."),
    Setting("recording_mp4_width", "recording.mp4_width", 0, Whole(0, 2400),
            "How wide an MP4 is, in pixels; never wider than the screen. 0 keeps the screen's own width. 450 is "
            "plenty for a pull request, and a fraction of the size."),
    Setting("recording_mp4_quality", "recording.mp4_quality", "high", Choice(("low", "medium", "high")),
            "How many bits an MP4 may spend on each pixel every second, so a smaller one is smaller in proportion: "
            "`high` 4 -- up to 12.6 Mbps for an iPhone's full 1206x2622 -- `medium` 1, `low` 0.3. A still screen "
            "costs less. A phone's text stays legible at `low` 450 wide, about 1.5 MB a minute."),
    Setting("recording_fps", "recording.fps", "30", Choice(("30", "60", "120")),
            "Frames a second in an MP4. A real device or an Android device is streamed at least this fast while it "
            "is recorded, and at its screen's own width, as far as its connection can; what the screen sent is "
            "said when the recording stops. 60 or 120 keeps a short animation smooth."),
    Setting("recording_do_not_disturb", "recording.do_not_disturb", False, Flag(),
            "Whether an Android device is put in Do Not Disturb while it is recorded, so other apps' notifications "
            "stay out of the recording, and given its own mode back after. An iPhone or a simulator cannot be told: "
            "turn on a Focus on the phone."),
    Setting("recording_max_seconds", "recording.max_seconds", 300, Whole(5, 3600),
            "A recording longer than this is stopped and kept; a call may give its own, up to an hour."),
    Setting("recording_touches", "recording.touches", True, Flag(),
            "Whether a recording shows where each touch landed and each swipe went, the agent's and a person's."),
    Setting("recording_speed", "recording.speed", "1", Choice(("1", "1.5", "2", "4")),
            "How much faster than it happened a recording plays: a demo sped up is shorter and smaller."),
    Setting("recording_gif_fps", "recording.gif_fps", 12, Whole(5, 30),
            "Frames a second in a GIF: fewer is smaller, more is smoother."),
    Setting("recording_gif_width", "recording.gif_width", 600, Whole(240, 1200),
            "How wide a GIF is, in pixels. GitHub keeps an image up to 10 MB inline; 600 wide at 12 frames a second "
            "is about 1 MB for every 10 seconds of a busy screen."),
    Setting("recording_status_bar", "recording.status_bar", True, Flag(),
            "Whether a recording shows the demo status bar -- 9:41, full signal and battery -- where the device can "
            "take one. A real device mirrored over a cable shows it by itself."),
    Setting("recording_keep", "recording.keep", 50, Whole(1, 1000),
            "How many recordings are kept; the oldest go first.",
            reach="global"),
    Setting("server_host", "server.host", "127.0.0.1", LoopbackHost(),
            "The address the daemon listens on: only 127.0.0.1 in this version, where the command line reaches it.",
            effect="restart", reach="global", sensitive=True),
    Setting("server_port", "server.port", 7466, Whole(1024, 65535), "The port the daemon listens on.",
            effect="restart", reach="global", sensitive=True),
    Setting("allowed_origins", "security.allowed_origins", (), Origins(),
            "Web origins, besides the daemon's own, that may call its API and open screen sockets.",
            reach="global", sensitive=True),
    Setting("frame_ancestors", "security.frame_ancestors", (), Origins(),
            "Origins, besides the daemon's own, allowed to show the viewer in an iframe.",
            reach="global", sensitive=True),
)  # fmt: skip


@dataclass(frozen=True)
class Section:
    """A top-level table of config.toml, as the settings panel shows it: one page."""

    id: str
    title: str
    doc: str
    #: Its title in plain words, where that is not `title`.
    plain: str = ""
    #: The section whose page shows its settings, for one with too few for a page of its own.
    under: str | None = None

    @property
    def said(self) -> str:
        return self.plain or self.title


SECTIONS: tuple[Section, ...] = (
    Section("", "General", "Whether devices are brought up at all."),
    Section(
        "connectors",
        "Connectors",
        "What reaches a device: the native helper or idb for full control, simctl to show it, mcpbridge to read it "
        "with Xcode 27, and the view hierarchy an app's debug build shares.",
        plain="How it connects",
    ),
    Section(
        "device",
        "Device",
        "Which Xcode, device type and runtime, and how devices are shared and put away.",
        plain="Simulators",
    ),
    Section(
        "real_devices",
        "Real devices",
        "The iPhones and iPads connected to this Mac: where their screen comes from, and WebDriverAgent, which "
        "touches and reads them.",
        plain="iPhone and iPad",
    ),
    Section(
        "android",
        "Android",
        "Android emulators on this Mac and the phones adb reaches: the SDK, how an emulator starts, and scrcpy, "
        "which streams and touches them.",
    ),
    Section("mac", "macOS apps", "One app at a time, without taking the pointer or keyboard focus.", plain="Mac apps"),
    Section("stream", "Stream", "How the screen is sent to a viewer.", plain="Picture"),
    Section("viewer", "Viewer", "How the viewer itself is drawn.", under=""),
    Section("agent", "Agents", "What agents are offered, and what a person watching them sees."),
    Section(
        "perception",
        "Screen reading",
        "How agents read a screen whose accessibility says nothing, and how they tell it has stopped moving.",
        plain="Reading the screen",
    ),
    Section("build", "Build", "Building and testing apps from an agent.", plain="Build and test"),
    Section(
        "test",
        "Test",
        "Test runs from an agent, and the queue they wait in with other tools on this Mac.",
        under="build",
    ),
    Section(
        "recording",
        "Recording",
        "Recording a device's screen as an MP4 or a GIF, from the viewer or an agent, with its touches drawn in.",
        plain="Recordings",
    ),
    Section("server", "Server", "Where the daemon listens. A change takes effect when it restarts."),
    Section("security", "Security", "Which other web pages may call the daemon or show its viewer."),
)

BY_KEY: Mapping[str, Setting] = {setting.key: setting for setting in SETTINGS}
BY_PATH: Mapping[str, Setting] = {setting.path: setting for setting in SETTINGS}


def find(name: str) -> Setting | None:
    """A setting by its flat key or its config.toml path."""
    return BY_KEY.get(name) or BY_PATH.get(name)


def defaults(profile: Profile = "standalone") -> dict[str, Any]:
    """Every setting's default for a profile, by flat key."""
    return {setting.key: setting.default_for(profile) for setting in SETTINGS}


def path_name(setting: Setting) -> str:
    return setting.path


def errors(
    values: Mapping[str, Any],
    *,
    naming: Callable[[Setting], str] = path_name,
    unknown: str = "unknown settings",
) -> list[str]:
    """Everything wrong with flat values: keys that are no setting, then each value its rule refuses."""
    found: list[str] = []
    strangers = sorted(set(values) - set(BY_KEY))
    if strangers:
        found.append(f"{unknown}: {', '.join(strangers)}")
    for setting in SETTINGS:
        if setting.key in values:
            found.extend(setting.errors(values[setting.key], name=naming(setting)))
    return found


def nested(values: Mapping[str, Any]) -> dict[str, Any]:
    """Flat values as config.toml nests them."""
    document: dict[str, Any] = {}
    for key, value in values.items():
        *tables, leaf = BY_KEY[key].path.split(".")
        node = document
        for table in tables:
            node = node.setdefault(table, {})
        node[leaf] = list(value) if isinstance(value, tuple) else value
    return document


def flatten(document: Mapping[str, Any], *, skip: frozenset[str] = frozenset()) -> tuple[dict[str, Any], list[str]]:
    """A config.toml document's values by flat key, and the paths in it that are no setting.

    Top-level tables named in `skip` are left out: they are read separately (the per-scope overrides).
    """
    values: dict[str, Any] = {}
    unknown: list[str] = []

    def walk(node: Mapping[str, Any], prefix: str) -> None:
        for name, value in node.items():
            path = f"{prefix}{name}"
            setting = BY_PATH.get(path)
            if not prefix and name in skip:
                continue
            if setting is not None:
                values[setting.key] = tuple(value) if isinstance(value, list) else value
            elif isinstance(value, Mapping) and any(known.startswith(f"{path}.") for known in BY_PATH):
                walk(value, f"{path}.")
            else:
                unknown.append(path)

    walk(document, "")
    return values, unknown
