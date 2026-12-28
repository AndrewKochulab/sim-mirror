# SPDX-License-Identifier: Apache-2.0
"""What a file or a folder has to play, and every fault of all of it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from sim_mirror.flows import gather as gathering
from sim_mirror.flows.gather import gather, secrets_of

PLAIN = "name: {name}\nsteps:\n  - press: Save\n"


def write(folder: Path, name: str, text: str = "") -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text or PLAIN.format(name=path.stem), "utf-8")
    return path


def names(found: gathering.Gathered) -> list[str]:
    return [one.name for one in found.files]


def test_a_folder_is_read_with_those_in_it_and_what_is_hidden_or_a_link_is_left_out(tmp_path: Path) -> None:
    folder = tmp_path / "walkthroughs"
    for name in ("b.yaml", "a.yml", "deep/c.yaml", ".hidden/d.yaml", "node_modules/e.yaml", ".f.yaml", "notes.txt"):
        write(folder, name)
    outside = write(tmp_path, "outside.yaml")
    (folder / "link.yaml").symlink_to(outside)
    (folder / "deep" / "shared").symlink_to(tmp_path)
    (folder / "read-me.txt").symlink_to(outside)
    found = gather(folder)
    assert names(found) == ["a.yml", "b.yaml", "deep/c.yaml"]
    # What is a link is left out, and never without a word.
    assert found.linked == ("link.yaml", "deep/shared")


def test_a_folder_that_cannot_be_read_is_said_and_nothing_is_played(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, "a.yaml")
    write(tmp_path, "locked/b.yaml")
    listed = gathering.os.scandir

    def scandir(path: Any) -> Any:
        if Path(path).name == "locked":
            raise PermissionError(13, "Permission denied", str(path))
        return listed(path)

    monkeypatch.setattr(gathering.os, "scandir", scandir)
    found = gather(tmp_path)
    assert found.files == () and found.why == f"{tmp_path / 'locked'} cannot be read: Permission denied"


def test_a_part_is_not_played_by_itself_and_all_of_it_can_be_named(tmp_path: Path) -> None:
    uses = "parts: {in: {file: ../parts/in.yaml}}\nsteps: [{use: in}]\n"
    write(tmp_path, "flows/add.yaml", f"name: Add\ndata: {{who: Ann}}\n{uses}")
    write(tmp_path, "parts/in.yaml", "name: In\nparts: {out: {file: out.yaml}}\nsteps: [{use: out}]\n")
    write(tmp_path, "parts/out.yaml", "name: Out\nsteps:\n  - type: {into: {field: Name}, text: '{who}'}\n")
    found = gather(tmp_path)
    assert found.parts == ("parts/in.yaml", "parts/out.yaml") and names(found) == ["flows/add.yaml"]
    assert not found.faulty
    # Named, it is read by itself, and what it is not given is its fault.
    assert "who" in str(gather(tmp_path / "parts/out.yaml").faulty[0].faults[0])


def test_one_named_file_is_read_and_its_parts_only_inside_what_is_allowed(tmp_path: Path) -> None:
    part = "name: Add\nparts: {in: {file: ../in.yaml}}\nsteps: [{use: in}]\n"
    path = write(tmp_path, "flows/add.yaml", part)
    write(tmp_path, "in.yaml")
    assert gather(path).faulty[0].name == "add.yaml"
    assert not gather(path, within=tmp_path).faulty


def test_every_file_with_a_fault_is_said_also_beside_tags(tmp_path: Path) -> None:
    write(tmp_path, "a.yaml", "name: A\ntags: [smoke]\nsteps: [{press: Save}]\n")
    write(tmp_path, "b.yaml", "name: B\nsteps: [{pres: Save}]\n")
    write(tmp_path, "c.yaml", "name: C\nparts: {in: {file: ../x.yaml}}\nsteps: [{pres: Save}]\n")
    found = gather(tmp_path, tags=["smoke"])
    assert [one.name for one in found.faulty] == ["b.yaml", "c.yaml"]
    assert "Line 2" in str(found.faulty[0].faults[0])


def test_tags_choose_and_one_that_nobody_has_plays_nothing(tmp_path: Path) -> None:
    write(tmp_path, "a.yaml", "name: A\ntags: [smoke]\nsteps: [{press: Save}]\n")
    write(tmp_path, "b.yaml")
    assert names(gather(tmp_path, tags=["smoke"])) == ["a.yaml"]
    found = gather(tmp_path, tags=["smok"])
    assert not found.files and "smok" in found.why


def test_nothing_there_and_too_much_there_say_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "no walkthrough in" in gather(tmp_path).why
    assert "no file or folder" in gather(tmp_path / "gone.yaml").why
    for name in ("a.yaml", "b.yaml"):
        write(tmp_path, name)
    monkeypatch.setattr(gathering, "FILES_MAX", 1)
    assert "more than 1 files" in gather(tmp_path).why


def test_a_file_that_cannot_be_read_is_a_fault(tmp_path: Path) -> None:
    path = write(tmp_path, "a.yaml")
    link = tmp_path / "b.yaml"
    link.symlink_to(tmp_path / "gone.yaml")
    assert "no file or folder" in gather(link).why
    path.write_bytes(b"x" * (gathering.BYTES_MAX + 1))
    assert "cannot be read" in str(gather(path).faulty[0].faults[0])


def test_the_secrets_of_all_of_it_are_known_by_name(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "a.yaml",
        "name: A\ndata: {one: {secret: ONE}}\nrows:\n  - {name: r, two: {secret: TWO}}\n"
        "parts:\n  in:\n    data: {three: {secret: THREE}}\n    steps:\n"
        "      - type: {into: {field: P}, text: {secret: FOUR}}\nsteps:\n  - use: in\n",
    )
    walkthrough = gather(path).files[0].walkthrough
    assert walkthrough is not None, gather(path).files[0].faults
    assert secrets_of(walkthrough) == {"ONE", "TWO", "THREE", "FOUR"}
