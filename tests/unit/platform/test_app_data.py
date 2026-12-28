# SPDX-License-Identifier: Apache-2.0
"""What an app wrote, set aside on the simulator's disk and put back whole, wherever it was ended in between."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sim_mirror.platform import app_data
from sim_mirror.platform.app_data import FRESH, Shelf

APP = "com.example.notes"
OWNER = ".com.apple.mobile_container_manager.metadata.plist"


def tree(folder: Path) -> dict[str, str]:
    """Everything in a folder: what each file holds, and where each link leads."""
    return {
        str(one.relative_to(folder)): f"-> {os.readlink(one)}" if one.is_symlink() else one.read_text()
        for one in sorted(folder.rglob("*"))
        if one.is_symlink() or one.is_file()
    }


class App:
    """An app's folder with something of every kind in it, and a file beside it that no link may lead to."""

    def __init__(self, root: Path) -> None:
        self.data = root / "data"
        self.home = self.data / "Containers" / "Data" / "Application" / "A1"
        (self.home / "Documents").mkdir(parents=True)
        (self.home / "Library" / "Preferences").mkdir(parents=True)
        self.others = root / "others.txt"
        self.others.write_text("not the app's")
        (self.home / OWNER).write_text("whose it is")
        (self.home / "Documents" / "Заметка 📝.txt").write_text("Milk")
        (self.home / "Library" / "Preferences" / f"{APP}.plist").write_text("dark")
        (self.home / ".hidden").write_text("h")
        (self.home / "link").symlink_to(self.others)
        (self.home / "folder link").symlink_to(root)
        self.had = tree(self.home)

    def shelf(self) -> Shelf:
        return Shelf(self.data, APP, "data", self.home, fresh=FRESH)

    def writes(self, name: str = "Documents/new.txt", text: str = "from the walkthrough") -> None:
        (self.home / name).parent.mkdir(parents=True, exist_ok=True)
        (self.home / name).write_text(text)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return App(tmp_path)


def test_a_clean_app_has_nothing_of_its_own_and_gets_all_of_it_back(app: App) -> None:
    app.shelf().set_aside()
    assert tree(app.home) == {OWNER: "whose it is"}, "whose folder it is stays"
    assert all((app.home / name).is_dir() for name in FRESH)
    app.writes()
    app.writes(f"Library/Preferences/{APP}.plist", "light")
    (app.home / "Documents" / "out").symlink_to(app.others.parent)
    app.shelf().put_back()
    assert tree(app.home) == app.had and app.others.read_text() == "not the app's", "no link was followed"
    assert not app.shelf().aside.exists()
    app.shelf().put_back()
    assert tree(app.home) == app.had, "a second time there is nothing to put back, and nothing is deleted"


def test_what_is_set_aside_is_never_covered_by_a_second_time(app: App) -> None:
    app.shelf().set_aside()
    app.writes()
    with pytest.raises(FileExistsError):
        app.shelf().set_aside()
    app.shelf().put_back()
    assert tree(app.home) == app.had


def test_what_somebody_wrote_since_a_program_was_killed_is_kept_beside(app: App) -> None:
    app.shelf().set_aside()
    app.writes(text="a person's own")
    app.shelf().put_back(late=True)
    assert tree(app.home) == app.had
    [when] = (app.shelf().shelf / "found").iterdir()
    assert (when / "Documents" / "new.txt").read_text() == "a person's own"
    # Killed before all was aside, and the app opened since: what stands in the way is kept as well.
    app.shelf().set_aside()
    app.shelf().away.unlink()
    app.writes(text="another")
    app.shelf().put_back(late=True)
    assert tree(app.home) == app.had and len(list((app.shelf().shelf / "found").iterdir())) == 2


class Killed(BaseException):
    pass


@pytest.mark.parametrize("name", ["rename", "touch", "unlink", "rmtree", "mkdir", "rmdir"])
def test_ended_at_any_step_it_is_put_back_whole_by_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    owner = {"rename": os, "rmtree": app_data.shutil}.get(name, Path)
    real = getattr(owner, name)
    at = 0
    while True:
        app, steps = App(tmp_path / str(at)), iter(range(1000))

        def ended(*args: object, at: int = at, steps: object = steps, **more: object) -> object:
            if next(steps) == at:  # type: ignore[call-overload]
                raise Killed
            return real(*args, **more)

        done = False
        with monkeypatch.context() as patched:
            patched.setattr(owner, name, ended)
            try:
                app.shelf().set_aside()
                app.writes()
                app.shelf().put_back()
                done = True
            except Killed:
                pass
        app.shelf().put_back(late=True)
        found = tree(app.home)
        assert found == app.had, f"ended at {name} number {at}"
        if done:
            break
        at += 1
    assert at > 0, "it was ended at least once"


def test_a_state_is_kept_under_a_name_given_and_kept_anew(app: App) -> None:
    shelf = app.shelf()
    assert shelf.kept() == []
    shelf.keep("signed in")
    app.writes()
    shelf.keep("with a note")
    assert shelf.kept() == ["signed in", "with a note"]
    with_note = tree(app.home)
    shelf.set_aside("signed in")
    assert tree(app.home) == app.had and all((app.home / name).is_dir() for name in FRESH)
    app.writes("Documents/other.txt")
    shelf.put_back()
    assert tree(app.home) == with_note
    shelf.set_aside("signed in")
    assert tree(app.home) == app.had, "what was written with a state does not change the state"
    shelf.put_back()
    (app.home / ".hidden").write_text("changed")
    shelf.keep("signed in")
    assert shelf.kept() == ["signed in", "with a note"]
    shelf.set_aside("signed in")
    assert (app.home / ".hidden").read_text() == "changed"


def test_only_a_folder_of_an_app_of_the_simulator_is_ever_emptied(app: App, tmp_path: Path) -> None:
    for home in (tmp_path, app.data, app.data / "Containers", tmp_path / "data" / "Containers" / ".." / "Library"):
        with pytest.raises(ValueError, match="not a folder of an app"):
            Shelf(app.data, APP, "data", home)
    away = app.data / "Containers" / "Data" / "link"
    away.symlink_to(tmp_path)
    with pytest.raises(ValueError, match="not a folder of an app"):
        Shelf(app.data, APP, "data", away)
    for name in ("..", "a/b", "", ".hidden"):
        with pytest.raises(ValueError, match="not an app's folder"):
            Shelf(app.data, name, "data", app.home)
        with pytest.raises(ValueError, match="not an app's folder"):
            Shelf(app.data, APP, name, app.home)
