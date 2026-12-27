# SPDX-License-Identifier: Apache-2.0
"""The settings table: every setting checked by one rule, refusals said the same way everywhere, and config.toml's
nesting derived from it."""

from __future__ import annotations

from typing import Any

import pytest

from sim_mirror.config import schema, words
from sim_mirror.config.schema import (
    SETTINGS,
    AbsolutePath,
    Choice,
    ConfigurationName,
    Flag,
    LoopbackHost,
    Name,
    Origins,
    Whole,
)


def host_naming(setting: schema.Setting) -> str:
    return f"simulator.{setting.key}"


def test_every_default_is_valid_for_both_profiles_and_keys_and_paths_are_unique() -> None:
    assert len(schema.BY_KEY) == len(SETTINGS) == len(schema.BY_PATH)
    for profile in schema.PROFILES:
        assert schema.errors(schema.defaults(profile)) == []
    assert schema.defaults("standalone")["enabled"] is True and schema.defaults("embedded")["enabled"] is False
    assert schema.defaults("standalone")["build_tools"] is False and schema.defaults("embedded")["build_tools"] is True
    assert schema.defaults("embedded")["stream_fps"] == 30
    assert all(setting.doc.endswith(".") for setting in SETTINGS)


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("enabled", "yes", "simulator.enabled must be true or false"),
        ("agent_cursor", 1, "simulator.agent_cursor must be true or false"),
        ("stream_fps", 4, "simulator.stream_fps must be a whole number between 5 and 60"),
        ("stream_fps", 61, "between 5 and 60"),
        ("stream_fps", 30.0, "between 5 and 60"),
        ("max_booted", True, "simulator.max_booted must be a whole number between 1 and 8"),
        ("cursor_lead_ms", -1, "between 0 and 1000"),
        ("stream_max_width", 5000, "between 320 and 1600"),
        ("device_mode", "everyone", "simulator.device_mode must be one of: per_scope, shared"),
        ("stream_encoding", "vp9", "one of: auto, jpeg, h264"),
        ("viewer_appearance", "sepia", "one of: auto, dark, light"),
        (
            "connector",
            "Not A Name",
            "simulator.connector must be auto or a connector's name, such as native, idb or simctl",
        ),
        ("connector", 3, "must be auto or a connector's name"),
        ("companion_path", "bin/idb_companion", "simulator.companion_path must be an absolute path"),
        ("companion_path", "/a\n/b", "simulator.companion_path must be one line of at most 500 characters"),
        ("developer_dir", 3, "simulator.developer_dir must be one line"),
        ("device_type", "x" * 101, "simulator.device_type must be one line of at most 100 characters"),
        ("runtime", "iOS\x0026", "simulator.runtime must be one line"),
        ("device_name_prefix", "  ", "simulator.device_name_prefix must not be empty"),
        ("build_configuration", " ", "simulator.build_configuration must be a build configuration name"),
        ("build_configuration", "-derivedDataPath", "build configuration name"),
        ("build_configuration", "Debug\n", "build configuration name"),
        ("build_configuration", 7, "build configuration name"),
        ("build_expected_bundle_id", "com.example notes", "simulator.build_expected_bundle_id must be a bundle"),
        ("build_expected_bundle_id", ".example", "must be a bundle identifier, such as com.example.Notes, or empty"),
        ("build_expected_bundle_id", "a" * 256, "must be a bundle identifier"),
        ("build_expected_bundle_id", 7, "must be a bundle identifier"),
        ("test_lock_file", "queue.lock", "simulator.test_lock_file must be an absolute path"),
        ("test_lock_file", "/tmp/a\nb.lock", "simulator.test_lock_file must be one line"),
        ("build_lock_file", "~/build.lock", "simulator.build_lock_file must be an absolute path"),
        ("build_lock_file", 7, "must be one line"),
        ("server_host", "0.0.0.0", "simulator.server_host must be a loopback address: 127.0.0.1"),
        ("server_host", "::1", "simulator.server_host must be a loopback address: 127.0.0.1"),
        ("server_host", "localhost", "simulator.server_host must be a loopback address: 127.0.0.1"),
        ("server_port", 80, "between 1024 and 65535"),
        ("app_merge", "yes", "simulator.app_merge must be true or false"),
        ("app_timeout_ms", 20, "between 50 and 5000"),
        ("app_max_nodes", 50_000, "between 100 and 20000"),
        ("restore_changes", "always", "must be one of: real_devices, all, off"),
        ("demo_status_bar", "on", "must be one of: off, demo"),
        ("real_devices_team_id", "9Q48", "must be a team identifier: ten capital letters and digits"),
        ("real_devices_team_id", 42, "must be a team identifier"),
        ("real_devices_log_buffer_mb", 1, "between 4 and 256"),
        ("allowed_origins", "http://localhost:3000", "must be a list of at most 20 origins"),
        ("allowed_origins", ["localhost:3000"], "origins, such as http://localhost:3000"),
        ("frame_ancestors", ["http://a.test"] * 21, "at most 20 origins"),
        ("frame_ancestors", ['["http://a.test"'], "separate several with commas"),
        ("ocr_mode", "always", "simulator.ocr_mode must be one of: off, fallback, merge"),
        ("ocr_languages", "english", "simulator.ocr_languages must be language codes such as en-US"),
        ("ocr_languages", "en-US; uk-UA", "separated by commas"),
        ("ocr_languages", "en,\nuk", "in at most 100 characters"),
        ("ocr_languages", ["en-US"], "must be language codes"),
        (
            "agent_observe_languages",
            "de, sv",
            "must be codes of languages there are words for, separated by commas: en, de",
        ),
        ("agent_observe_languages", "german", "there are words for"),
        ("agent_observe_languages", "de;fr", "there are words for"),
        ("ocr_min_confidence", 101, "between 0 and 100"),
        ("ocr_timeout_ms", 100, "between 500 and 30000"),
        ("settle_mode", "strict", "one of: perceptual, exact"),
        ("settle_tolerance", 65, "between 0 and 64"),
        ("settle_grid", 4, "between 8 and 64"),
    ],
)
def test_a_bad_value_is_refused_with_what_would_do(key: str, value: Any, message: str) -> None:
    errors = schema.errors({key: value}, naming=host_naming, unknown="unknown simulator keys")
    assert len(errors) == 1 and message in errors[0]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("companion_path", ""),
        ("companion_path", "/opt/homebrew/bin/idb_companion"),
        ("developer_dir", "/Applications/Xcode-26.6.app/Contents/Developer"),
        ("device_type", "iPhone 17 Pro"),
        ("runtime", "iOS 26.5"),
        ("device_mode", "shared"),
        ("stream_encoding", "h264"),
        ("viewer_appearance", "light"),
        ("stream_fps", 60),
        ("cursor_lead_ms", 0),
        ("app_name_unlabeled", False),
        ("app_timeout_ms", 5000),
        ("app_max_nodes", 100),
        ("restore_changes", "all"),
        ("demo_status_bar", "demo"),
        ("real_devices_team_id", "9Q48L5C2K5"),
        ("real_devices_team_id", ""),
        ("real_devices_screen", "usb"),
        ("build_configuration", "Release"),
        ("build_configuration", "Beta-Staging 2"),
        ("build_configuration", "App (Staging); Beta"),
        # Empty is the configuration the scheme builds with, as Xcode runs it.
        ("build_configuration", ""),
        ("build_expected_bundle_id", "com.example.probe-notes.Staging"),
        ("build_expected_bundle_id", ""),
        ("server_host", "127.0.0.1"),
        ("allowed_origins", ("http://localhost:3000", "https://app.example.com", "http://[::1]:8000")),
        ("frame_ancestors", []),
        ("ocr_mode", "merge"),
        ("ocr_languages", ""),
        ("ocr_languages", "en-US, uk-UA,zh-Hans, de"),
        ("agent_observe_languages", ""),
        ("agent_observe_languages", "en, de-AT,zh-Hant-TW, uk"),
        ("ocr_level", "fast"),
        ("settle_mode", "exact"),
        ("settle_tolerance", 0),
    ],
)
def test_a_good_value_is_kept(key: str, value: Any) -> None:
    assert schema.errors({key: value}) == []


def test_unknown_keys_are_named_together_and_refusals_default_to_the_path() -> None:
    assert schema.errors({"enabled": True, "zoom": 2, "engine": "axe"}, unknown="unknown simulator keys") == [
        "unknown simulator keys: engine, zoom"
    ]
    assert schema.errors({"stream_fps": 1}) == ["stream.fps must be a whole number between 5 and 60"]


def test_a_setting_is_found_by_key_or_path_and_names_its_environment_variable() -> None:
    fps = schema.find("stream_fps")
    assert fps is not None and fps is schema.find("stream.fps") and schema.find("nope") is None
    assert fps.env == "SIM_MIRROR_STREAM_FPS"
    companion = schema.BY_KEY["companion_path"]
    assert companion.env == "SIM_MIRROR_CONNECTORS_IDB_COMPANION_PATH"
    assert schema.BY_KEY["enabled"].env == "SIM_MIRROR_ENABLED"
    assert repr(schema.SAME) == "the standalone default"


@pytest.mark.parametrize(
    ("rule", "raw", "value"),
    [
        (Flag(), " TRUE ", True),
        (Flag(), "off", False),
        (Whole(1, 8), " 3 ", 3),
        (Choice(("a", "b")), " a ", "a"),
        (AbsolutePath(), " /x ", "/x"),
        (Name(), " iPhone 17 ", "iPhone 17"),
        (ConfigurationName(), "Release", "Release"),
        (schema.BundleId(), " com.example.Notes ", "com.example.Notes"),
        (Origins(), "http://a.test, ,http://b.test:8080", ("http://a.test", "http://b.test:8080")),
        (Origins(), "", ()),
        # The form `sim-mirror config get` prints a list in is taken too; text that only looks like one is split.
        (Origins(), ' ["http://a.test", " http://b.test:8080", ""] ', ("http://a.test", "http://b.test:8080")),
        (Origins(), "[]", ()),
        (Origins(), '["http://a.test"', ('["http://a.test"',)),
        (Origins(), '{"a": 1}', ('{"a": 1}',)),
        (LoopbackHost(), "::1", "::1"),
        (schema.Languages(), " en-US, uk-UA ", "en-US, uk-UA"),
        (schema.TeamId(), " 9q48l5c2k5 ", "9Q48L5C2K5"),
    ],
)
def test_text_is_parsed_by_the_rule(rule: schema.Rule, raw: str, value: Any) -> None:
    assert rule.parse(raw) == value


def test_text_that_is_not_a_flag_or_a_number_is_refused_with_what_would_do() -> None:
    with pytest.raises(ValueError, match="must be true or false"):
        Flag().parse("maybe")
    with pytest.raises(ValueError, match="must be a whole number between 1 and 8"):
        Whole(1, 8).parse("three")


def test_every_rule_describes_what_it_allows() -> None:
    described = {type(setting.rule).__name__: setting.rule.describe() for setting in SETTINGS}
    assert described["Flag"] == "`true` or `false`"
    assert described["Whole"].startswith("a whole number from")
    assert described["Choice"].startswith("one of `")
    assert described["AbsolutePath"] == "an absolute path, or empty"
    assert described["ConfigurationName"] == "a build configuration name, such as `Debug` or `Release`, or empty"
    assert not ConfigurationName().describe().endswith("empty") and ConfigurationName().errors("c", "") != []
    assert described["BundleId"] == "a bundle identifier, such as `com.example.Notes`, or empty"
    assert "origins" in described["Origins"] and "`127.0.0.1`" in described["LoopbackHost"]
    assert described["ConnectorName"].startswith("`auto`, `native`, `idb`, `simctl`")
    assert schema.errors({"connector": "swift-helper"}) == [] and schema.ConnectorName().parse(" idb ") == "idb"
    assert Name().describe().endswith(", or empty") and not Name(required=True).describe().endswith("empty")
    assert described["Languages"] == "language codes such as `en-US`, separated by commas, or empty"


@pytest.mark.parametrize(
    ("value", "codes"), [("", ()), ("en-US", ("en-US",)), (" en-US ,, uk-UA,", ("en-US", "uk-UA"))]
)
def test_language_codes_are_read_in_their_order_without_empty_ones(value: str, codes: tuple[str, ...]) -> None:
    assert schema.language_codes(value) == codes


def test_flat_values_nest_as_config_toml_does_and_flatten_back() -> None:
    values = {"enabled": False, "stream_fps": 60, "companion_path": "/c", "allowed_origins": ("http://a.test",)}
    document = schema.nested(values)
    assert document == {
        "enabled": False,
        "stream": {"fps": 60},
        "connectors": {"idb": {"companion_path": "/c"}},
        "security": {"allowed_origins": ["http://a.test"]},
    }
    assert schema.flatten(document) == (values, [])


def test_flatten_names_what_is_no_setting_and_skips_what_it_is_told_to() -> None:
    document = {
        "stream": {"fps": 24, "zoom": 2},
        "connectors": {"idb": {"extra": 1}},
        "colour": "red",
        "scopes": {"demo": {"enabled": False}},
        "enabled": {"not": "a table setting"},
    }
    values, unknown = schema.flatten(document, skip=frozenset({"scopes"}))
    assert values == {"stream_fps": 24, "enabled": {"not": "a table setting"}}
    assert unknown == ["stream.zoom", "connectors.idb.extra", "colour"]
    assert schema.flatten({"scopes": {"x": 1}})[1] == ["scopes"]


def test_every_setting_is_in_a_section_the_panel_shows_and_every_section_has_settings() -> None:
    sections = [section.id for section in schema.SECTIONS]
    assert len(set(sections)) == len(sections)
    assert {setting.section for setting in SETTINGS} == set(sections)
    assert schema.BY_PATH["connectors.idb.companion_path"].section == "connectors"
    assert schema.BY_PATH["enabled"].section == ""


@pytest.mark.parametrize(
    ("rule", "spec"),
    [
        (Flag(), {"kind": "flag"}),
        (Whole(5, 60), {"kind": "whole", "low": 5, "high": 60}),
        (Choice(("auto", "jpeg")), {"kind": "choice", "options": ["auto", "jpeg"]}),
        (LoopbackHost(), {"kind": "choice", "options": ["127.0.0.1"]}),
        (Origins(), {"kind": "origins", "max_items": schema.ORIGINS_MAX}),
        (Name(required=True),
         {"kind": "text", "format": "name", "max_length": 100, "required": True, "example": "", "suggestions": None}),
        (schema.ConnectorName(),
         {"kind": "text", "format": "connector", "max_length": 32, "required": True, "example": "auto",
          "suggestions": None}),
        (ConfigurationName(),
         {"kind": "text", "format": "configuration", "max_length": 128, "required": True, "example": "Debug",
          "suggestions": None}),
        (ConfigurationName(required=False),
         {"kind": "text", "format": "configuration", "max_length": 128, "required": False, "example": "Debug",
          "suggestions": None}),
        (schema.BundleId(),
         {"kind": "text", "format": "bundle_id", "max_length": 255, "required": False, "example": "com.example.Notes",
          "suggestions": None}),
        (schema.Languages(),
         {"kind": "text", "format": "languages", "max_length": 100, "required": False, "example": "en-US, uk-UA",
          "suggestions": None}),
        (AbsolutePath(),
         {"kind": "text", "format": "path", "max_length": schema.PATH_MAX, "required": False,
          "example": "/Applications/Xcode.app/Contents/Developer", "suggestions": None}),
        (AbsolutePath(example="/opt/homebrew/bin/idb_companion"),
         {"kind": "text", "format": "path", "max_length": schema.PATH_MAX, "required": False,
          "example": "/opt/homebrew/bin/idb_companion", "suggestions": None}),
    ],
)  # fmt: skip
def test_every_rule_says_what_a_form_may_offer(rule: schema.Rule, spec: dict[str, Any]) -> None:
    assert rule.spec() == spec


def test_each_path_setting_shows_a_path_of_its_own_kind() -> None:
    examples = {
        setting.path: setting.rule.spec()["example"] for setting in SETTINGS if isinstance(setting.rule, AbsolutePath)
    }
    assert examples == {
        "connectors.native.helper_path": "/usr/local/bin/sim-mirror-helper",
        "connectors.idb.companion_path": "/opt/homebrew/bin/idb_companion",
        "device.developer_dir": "/Applications/Xcode.app/Contents/Developer",
        "recording.folder": "/Users/you/Movies/SimMirror",
        "real_devices.developer_dir": "/Applications/Xcode.app/Contents/Developer",
        "real_devices.wda.path": "/Users/you/src/WebDriverAgent",
        "android.sdk_path": "/Users/you/Library/Android/sdk",
        "android.scrcpy.path": "/opt/homebrew/share/scrcpy/scrcpy-server",
        "android.java_home": "/Applications/Android Studio.app/Contents/jbr/Contents/Home",
        "build.lock_file": "/tmp/xcodebuild-build.lock",
        "test.lock_file": "/tmp/xcodebuild-test.lock",
    }


def test_a_text_rules_length_is_the_length_it_enforces() -> None:
    for setting in SETTINGS:
        spec = setting.rule.spec()
        if spec["kind"] != "text":
            continue
        length = spec["max_length"]
        longest = {
            "path": "/" + "a" * (length - 1),
            "languages": "en," * 31 + "zh-Hans",
            "team": "A" * length,
            "color": "#" + "a" * (length - 1),
        }.get(spec["format"], "a" * length)
        assert len(longest) == length
        assert setting.errors(longest) == [], setting.path
        assert setting.errors(longest + "a") != [], setting.path


def test_what_a_page_cannot_change_alone_and_what_only_the_daemon_has_are_decided_here() -> None:
    # A deliberate list: a setting that runs a program, picks an Xcode, allows commands, runs an agent's script in a
    # page or widens who may reach the daemon needs a person at the terminal to change it from a page.
    assert {setting.path for setting in SETTINGS if setting.sensitive} == {
        "connectors.native.helper_path",
        "connectors.idb.companion_path",
        "device.developer_dir",
        "build.tools",
        "agent.web_evaluate",
        "build.lock_file",
        "test.lock_file",
        "recording.folder",
        "real_devices.enabled",
        "real_devices.agents_choose",
        "real_devices.developer_dir",
        "real_devices.team_id",
        "real_devices.wda.enabled",
        "real_devices.wda.path",
        "android.enabled",
        "android.sdk_path",
        "android.phones",
        "android.agents_choose",
        "mac.apps.enabled",
        "mac.apps.agents_choose",
        "mac.apps.accessibility",
        "android.scrcpy.path",
        "android.java_home",
        "server.host",
        "server.port",
        "security.allowed_origins",
        "security.frame_ancestors",
    }
    # The daemon reads these for itself alone, so a scope's table cannot change them.
    assert {setting.path for setting in SETTINGS if setting.reach == "global"} == {
        "server.host", "server.port", "security.allowed_origins", "security.frame_ancestors", "recording.folder",
        "recording.keep",
    }  # fmt: skip
    assert all(setting.reach == "global" for setting in SETTINGS if setting.effect == "restart")


def test_the_cursor_colour_is_a_hex_colour_or_empty() -> None:
    color = next(setting for setting in SETTINGS if setting.path == "agent.cursor_color")
    for good in ("", "#7c5cff", "#7C5CFF"):
        assert color.errors(good) == [], good
    for bad in ("7c5cff", "#7c5cf", "#7c5cfg", "red", "#7c5cff ", 7):
        assert color.errors(bad) != [], bad
    assert color.rule.parse(" #7C5CFF ") == "#7c5cff"
    assert "#RRGGBB" in color.rule.describe()


def test_every_setting_and_no_other_has_plain_words_and_every_value_it_offers_a_name() -> None:
    assert set(words.WORDS) == set(schema.BY_PATH)
    for setting in SETTINGS:
        assert setting.said.strip() == setting.said != "", setting.path
        assert not (setting.said + setting.hint).endswith("."), f"{setting.path}: a few words, not a paragraph"
        # A unit is said after a number, so only a number has one -- or a choice of numbers.
        if setting.unit:
            assert isinstance(setting.rule, Whole) or setting.path == "recording.speed"
        if isinstance(setting.rule, Choice):
            unnamed = [option for option in setting.rule.options if option not in words.VALUES]
            assert all(option.replace(".", "").isdigit() for option in unnamed), (setting.path, unnamed)


def test_the_few_most_people_change_have_their_places_and_the_others_none() -> None:
    placed = {setting.path: setting.common for setting in SETTINGS if setting.common is not None}
    assert sorted(placed, key=lambda path: placed[path] or 0) == list(words.COMMON)
    assert placed["device.type"] == 1 and schema.BY_PATH["server.port"].common is None


def test_a_section_says_its_title_plainly_and_a_small_one_stands_under_another() -> None:
    by_id = {section.id: section for section in schema.SECTIONS}
    assert (by_id["device"].said, by_id["android"].said) == ("Simulators", "Android")
    assert {section.id: section.under for section in schema.SECTIONS if section.under is not None} == {
        "viewer": "",
        "test": "build",
    }
    # A page of its own is never under a page that is not there.
    assert all(by_id[section.under].under is None for section in schema.SECTIONS if section.under is not None)
