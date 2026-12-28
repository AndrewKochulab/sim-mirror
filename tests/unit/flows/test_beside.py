# SPDX-License-Identifier: Apache-2.0
"""Files a walkthrough names: read from its folder and from nowhere else, also when the folder changes meanwhile."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sim_mirror.flows import beside
from sim_mirror.flows.beside import files_beside


def folder(root: Path) -> Path:
    """A walkthrough's folder with a picture one folder down, and a private file beside that folder."""
    (root / "mine" / "pictures" / "deep").mkdir(parents=True)
    (root / "mine" / "pictures" / "deep" / "cat.jpg").write_bytes(b"cat")
    (root / "theirs" / "deep").mkdir(parents=True)
    (root / "theirs" / "deep" / "cat.jpg").write_bytes(b"private")
    return root / "mine"


def test_a_file_is_read_from_the_folder_and_only_as_long_as_it_may_be(tmp_path: Path) -> None:
    mine = folder(tmp_path)
    read = files_beside(mine / "a.yaml", most=3)
    assert read("pictures/deep/cat.jpg") == read("pictures/../pictures/deep/cat.jpg") == b"cat"
    (mine / "inside").symlink_to(mine / "pictures")
    assert read("inside/deep/cat.jpg") == b"cat", "a link that stays inside is followed"
    with pytest.raises(OSError, match="longer than 2 bytes"):
        files_beside(mine / "a.yaml", most=2)("pictures/deep/cat.jpg")
    with pytest.raises(OSError, match="too long, that one"):
        files_beside(mine / "a.yaml", most=2, long="too long, that one")("pictures/deep/cat.jpg")


@pytest.mark.parametrize("name", ["../theirs/deep/cat.jpg", "out/deep/cat.jpg", "/etc/hosts", "a\0b", "pictures", "."])
def test_nothing_else_is_read(tmp_path: Path, name: str) -> None:
    mine = folder(tmp_path)
    (mine / "out").symlink_to(tmp_path / "theirs")
    with pytest.raises(OSError):
        files_beside(mine / "a.yaml", most=99)(name)


@pytest.mark.parametrize("turned", ["pictures", "pictures/deep", "pictures/deep/cat.jpg"])
def test_what_becomes_a_link_after_it_was_judged_leads_nowhere(tmp_path: Path, turned: str) -> None:
    mine = folder(tmp_path)
    inner = Path("pictures/deep/cat.jpg")
    os.close(beside._opened(mine, inner))
    (mine / turned).rename(tmp_path / "before")
    (mine / turned).symlink_to(tmp_path / "theirs" / Path(turned).relative_to("pictures"))
    assert (mine / inner).read_bytes() == b"private", "the way through the link is there"
    with pytest.raises(OSError):
        beside._opened(mine, inner)


def test_a_system_that_opens_nothing_from_a_folder_still_follows_no_last_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = folder(tmp_path)
    monkeypatch.setattr(os, "supports_dir_fd", set())
    assert files_beside(mine / "a.yaml", most=3)("pictures/deep/cat.jpg") == b"cat"
    (mine / "cat.jpg").symlink_to(tmp_path / "theirs" / "deep" / "cat.jpg")
    with pytest.raises(OSError):
        beside._opened(mine, Path("cat.jpg"))


def test_the_folder_itself_is_not_followed_when_it_becomes_a_link(tmp_path: Path) -> None:
    mine = folder(tmp_path)
    mine.rename(tmp_path / "before")
    mine.symlink_to(tmp_path / "theirs")
    with pytest.raises(OSError):
        beside._opened(mine, Path("deep/cat.jpg"))
