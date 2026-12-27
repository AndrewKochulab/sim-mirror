# SPDX-License-Identifier: Apache-2.0
"""The JSON schema an editor checks a walkthrough with: it is the file that is kept, and it agrees with the reader."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from sim_mirror.flows import schema
from sim_mirror.flows.model import WalkthroughFault
from sim_mirror.flows.read import read_walkthrough

ROOT = Path(__file__).resolve().parents[3]


def said(text: str, host: tuple[str, ...] = ()) -> bool:
    """Whether an editor is content with a file. An editor reads YAML as YAML 1.2 does: `on` is a word there."""
    values = yaml.compose(text, Loader=yaml.BaseLoader)

    def value(node: yaml.Node) -> object:
        if isinstance(node, yaml.MappingNode):
            return {key.value: value(item) for key, item in node.value}
        if isinstance(node, yaml.SequenceNode):
            return [value(item) for item in node.value]
        if node.style is None and node.value in ("true", "false", ""):
            return {"true": True, "false": False, "": None}[node.value]
        return int(node.value) if node.style is None and node.value.isdecimal() else node.value

    return bool(Draft202012Validator(schema.document(host)).is_valid(value(values)))


def test_the_file_that_is_kept_is_what_the_tables_say() -> None:
    kept = ROOT / "protocol/flows/v1/walkthrough.schema.json"
    assert kept.read_text(encoding="utf-8") == schema.text(), "run `make generate`"
    Draft202012Validator.check_schema(schema.document(("who",)))


def test_it_is_written_where_it_is_kept(tmp_path: Path) -> None:
    assert schema.main(tmp_path) == 0
    assert (tmp_path / "protocol/flows/v1/walkthrough.schema.json").read_text(encoding="utf-8") == schema.text()


@pytest.mark.parametrize(
    "step",
    [
        "press: Save",
        "press: { button: Save, near: A, nth: 2, holding: Shift }",
        "see: [A, { row: 1, is: on, count: 0, value: x }]\n    gone: { dialog: true }\n    within: 5s",
        "type: { into: { field: A }, text: { secret: B } }",
        "keys: [Enter, Tab]",
        "drag: { from: A, to: { list: B } }",
        "swipe: back",
        "swipe: { from: A, to: up }",
        "relaunch",
        "relaunch:",
        "press: A\n    in: { dialog: B }\n    if: true\n    only: [phone]\n    why: so",
        "press: A\n    if: { dialog: B }\n    within: 1500",
    ],
)
def test_it_is_content_with_what_the_reader_reads(step: str) -> None:
    text = f"name: A\nsteps:\n  - {step}\n"
    read_walkthrough(text)
    assert said(text)


@pytest.mark.parametrize(
    "step",
    [
        "hover2: A", "press:", "why: x", "within: 5s", "press: { button: A, link: B }", "press: { near: A }",
        "see: { switch: A, is: onn }", "see: A\n    within: soon", "swipe: sideways", "drag: { from: A }",
        "type: { into: A }",
    ],
)  # fmt: skip
def test_it_finds_what_the_reader_finds(step: str) -> None:
    text = f"name: A\nsteps:\n  - {step}\n"
    with pytest.raises(WalkthroughFault):
        read_walkthrough(text)
    assert not said(text)


def test_a_host_adds_its_own_words() -> None:
    text = "name: A\nwho: Robin\nsteps:\n  - reload\n  - clock: { a: 1 }\n"
    assert not said(text)
    assert said(text, ("who", "reload", "clock"))
