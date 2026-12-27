# SPDX-License-Identifier: Apache-2.0
"""What a recordings folder holds: films and pictures in one list, a file that went from the disk, deleting with a way
back, and a small copy made later."""

from __future__ import annotations

import asyncio
import json
import os
import struct
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.config.model import SimConfig
from sim_mirror.core import kept as kept_module
from sim_mirror.core.kept import AWAY, STALE_S, Kept
from sim_mirror.core.recordings import BACK_FOR_S, LATE_S, CaptureRate, RecordingOptions, RecordingRefused, Recordings
from sim_mirror.platform.macos import show_in_finder
from sim_mirror.testing.recording import FakeRenderer, SimctlRecorder
from sim_mirror.testing.rig import DeviceRig, scope

TP1 = scope("tp-1")
FILM = "20260929-011530-iphone-17-pro-share-a-list"


def png(folder: Path, name: str, width: int = 1206, height: int = 2622) -> Path:
    """A picture as a screenshot keeps it: as much of it as is read."""
    folder.mkdir(exist_ok=True)
    path = folder / name
    head = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height)
    path.write_bytes(head + b"\x08\x06")
    return path


def film(folder: Path, identifier: str = FILM, *kinds: str, **said: Any) -> Path:
    """A film as an older SimMirror kept it: its files, and a note that says less than one written today."""
    folder.mkdir(exist_ok=True)
    files = []
    for kind in kinds or ("mp4",):
        (folder / f"{identifier}.{kind}").write_bytes(b"film")
        where = str(folder / f"{identifier}.{kind}")
        name, shape = f"{identifier}.{kind}", {"bytes": 4, "width": 1206, "height": 2622}
        files.append({"name": name, "path": where, "format": kind.split(".")[-1], **shape})
    note = {
        "id": identifier,
        "device": "iPhone 17 Pro",
        "started_at": f"{identifier[:4]}-{identifier[4:6]}-{identifier[6:8]}T01:15:30Z",
        "duration_ms": 42_000,
        "files": files,
        "notes": [],
        "capture": None,
        **said,
    }
    (folder / f"{identifier}.json").write_text(json.dumps(note))
    return folder / f"{identifier}.json"


def over(folder: Path, renderer: FakeRenderer | None = None, **kwargs: Any) -> tuple[Recordings, SimConfig]:
    recordings = Recordings(renderer or FakeRenderer(), folder_for=lambda config: folder, **kwargs)
    return recordings, SimConfig.defaults()


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_films_and_pictures_are_one_list_newest_first_and_films_alone_as_before(tmp_path: Path) -> None:
    film(tmp_path)
    film(tmp_path, "20261001-090000-iphone-17-pro", "mp4", "gif", by="Builder", title="Adding an item")
    png(tmp_path, "20260930-135000-iphone-17-pro-weekend-dark.png")
    recordings, config = over(tmp_path)
    every = recordings.with_pictures(config, ["iPhone 17"])
    assert [(one["kind"], one["id"][:8]) for one in every] == [
        ("film", "20261001"),
        ("picture", "20260930"),
        ("film", "20260929"),
    ]
    assert [one["by"] for one in every] == ["Builder", None, None]
    assert [one["title"] for one in every] == ["Adding an item", "Weekend dark", None]
    assert [one["id"][:8] for one in recordings.listing(config)] == ["20261001", "20260929"]


def test_a_picture_is_known_by_its_name_and_its_first_bytes(tmp_path: Path) -> None:
    png(tmp_path, "20260930-135000-iphone-17-pro.png", 300, 200)
    png(tmp_path, "20260930-135001-someones-phone.png")
    (tmp_path / "20260930-135002-iphone-17-pro.png").write_bytes(b"not a picture at all, whatever its name says")
    png(tmp_path, "20269930-135003-iphone-17-pro.png")
    png(tmp_path, "holiday.png")
    second, first = Kept(tmp_path).pictures(["iPhone 17", "iPhone 17 Pro"])
    taken = datetime(2026, 9, 30, 13, 50).astimezone(timezone.utc)
    assert first == {
        "id": "20260930-135000-iphone-17-pro.png",
        "kind": "picture",
        "device": "iPhone 17 Pro",
        "started_at": f"{taken:%Y-%m-%dT%H:%M:%SZ}",
        "duration_ms": 0,
        "files": [
            {
                "name": "20260930-135000-iphone-17-pro.png",
                "path": str(tmp_path / "20260930-135000-iphone-17-pro.png"),
                "format": "png",
                "bytes": 26,
                "width": 300,
                "height": 200,
            }
        ],
        "notes": [],
        "capture": None,
        "title": None,
        "by": None,
        "small": "20260930-135000-iphone-17-pro.png",
    }
    assert (second["device"], second["title"]) == ("someones phone", None)


def test_a_note_of_an_older_simmirror_is_told_what_it_does_not_say(tmp_path: Path) -> None:
    rate = {"fps": 30, "pictures": 9, "busiest_fps": 5, "longest_gap_ms": 90}
    film(tmp_path, capture=rate)
    [kept] = Kept(tmp_path).films()
    assert kept["kind"] == "film" and kept["small"] is None and kept["by"] is None and kept["title"] is None
    assert kept["capture"] == {**rate, "stutters": False}


def test_a_picture_gone_from_the_disk_is_not_listed_and_a_films_file_is_not_served(tmp_path: Path) -> None:
    picture = png(tmp_path, "20260930-135000-iphone-17-pro.png")
    film(tmp_path)
    recordings, config = over(tmp_path)
    assert recordings.file(config, picture.name) == picture
    picture.unlink()
    (tmp_path / f"{FILM}.mp4").unlink()
    assert [one["id"] for one in recordings.with_pictures(config, [])] == [FILM]
    assert recordings.file(config, picture.name) is None and recordings.file(config, f"{FILM}.mp4") is None
    assert recordings.shown_at(config, FILM) is None and recordings.holds(config, FILM)
    # Nothing at all is there before anything was kept.
    empty, config = over(tmp_path / "none")
    assert empty.with_pictures(config, []) == [] and not empty.holds(config, FILM)


async def test_what_was_deleted_can_be_brought_back_for_a_while_and_then_is_gone(tmp_path: Path) -> None:
    waits: list[float] = []
    go = asyncio.Event()

    async def sleep(delay: float) -> None:
        waits.append(delay)
        await go.wait()

    film(tmp_path, FILM, "mp4", "pr.mp4")
    (tmp_path / f"{FILM}.small.jpg").write_bytes(b"small")
    png(tmp_path, "20260930-135000-iphone-17-pro.png")
    before = names(tmp_path)
    recordings, config = over(tmp_path, sleep=sleep)
    assert recordings.delete(config, FILM)
    await asyncio.sleep(0)
    assert waits == [BACK_FOR_S + LATE_S]
    assert [one["kind"] for one in recordings.with_pictures(config, [])] == ["picture"]
    assert recordings.file(config, f"{FILM}.mp4") is None and not recordings.holds(config, FILM)
    # The other page that shows it finds nothing to delete.
    assert not recordings.delete(config, FILM)
    assert recordings.bring_back(config, FILM)
    assert names(tmp_path) == before
    assert not recordings.bring_back(config, FILM), "there is nothing to bring back twice"
    assert recordings.delete(config, FILM)
    go.set()
    await asyncio.sleep(0.01)
    assert names(tmp_path) == ["20260930-135000-iphone-17-pro.png"]
    assert not recordings.bring_back(config, FILM)


def test_a_note_that_says_too_little_or_is_a_copy_takes_nothing_from_the_list(tmp_path: Path) -> None:
    film(tmp_path)
    old = "20250101-000000-iphone-air"
    note = {"id": old, "device": None, "started_at": "2025-01-01T00:00:00Z", "files": [{"name": f"{old}.mp4"}]}
    (tmp_path / f"{old}.json").write_text(json.dumps(note))
    # Copied by hand in the Finder, and one that names another film's file as its own.
    (tmp_path / f"{FILM} copy.json").write_text((tmp_path / f"{FILM}.json").read_text())
    thief = "20250202-000000-x"
    (tmp_path / f"{thief}.json").write_text(json.dumps({**note, "id": thief, "files": [{"name": f"{FILM}.mp4"}]}))
    (tmp_path / "20250303-000000-x.json").write_text(json.dumps({**note, "id": 7}))
    kept = Kept(tmp_path)
    newest, oldest = kept.all()
    assert (newest["id"], oldest["id"], oldest["device"], oldest["duration_ms"]) == (FILM, old, "iphone air", 0)
    where = str(tmp_path / f"{old}.mp4")
    said = {"name": f"{old}.mp4", "path": where, "format": "mp4", "bytes": 0, "width": 0, "height": 0}
    assert oldest["files"] == [said]
    assert kept.prune(2) == [] and kept.prune(1) == [old]
    assert (tmp_path / f"{FILM}.mp4").exists()


async def test_a_film_and_a_picture_of_one_second_are_two_and_go_one_by_one(tmp_path: Path) -> None:
    go = asyncio.Event()

    async def sleep(delay: float) -> None:
        await go.wait()

    film(tmp_path)
    picture = png(tmp_path, f"{FILM}.png")
    before = names(tmp_path)
    recordings, config = over(tmp_path, sleep=sleep)
    assert {one["id"] for one in recordings.with_pictures(config, [])} == {FILM, picture.name}
    assert recordings.delete(config, FILM) and recordings.delete(config, picture.name)
    # Each comes back alone.
    assert recordings.bring_back(config, FILM)
    assert not picture.exists() and (tmp_path / f"{FILM}.mp4").exists()
    assert recordings.bring_back(config, picture.name) and names(tmp_path) == before
    assert recordings.delete(config, picture.name)
    await asyncio.sleep(0)
    go.set()
    await asyncio.sleep(0.01)
    assert names(tmp_path) == [f"{FILM}.json", f"{FILM}.mp4"]
    png(tmp_path, f"{FILM}.png")
    assert Kept(tmp_path).prune(0) == [FILM]
    assert names(tmp_path) == [picture.name], "the oldest film goes by itself, and takes no picture along"


def test_a_picture_gets_a_name_nothing_else_of_its_second_has(tmp_path: Path) -> None:
    now = datetime(2026, 9, 30, 11, 50, tzinfo=timezone.utc)
    recordings, config = over(tmp_path, wall=lambda: now)
    stem = f"{now.astimezone():%Y%m%d-%H%M%S}-iphone-17-pro"
    film(tmp_path, stem)
    with (
        recordings.picture(config, "iPhone 17 Pro", "") as first,
        recordings.picture(config, "iPhone 17 Pro", "") as next,
    ):
        assert (first.name, next.name) == (f"{stem}-2.png", f"{stem}-3.png"), "also before either is written"
        first.write_bytes(b"")
    with recordings.picture(config, "iPhone 17 Pro", "") as third:
        assert third.name == f"{stem}-3.png"


async def test_a_persons_own_files_beside_a_film_stay_whatever_their_names(tmp_path: Path) -> None:
    film(tmp_path)
    (tmp_path / f"{FILM}.small.jpg").write_bytes(b"small")
    theirs = [f"{FILM}.final cut.mp4", f"{FILM}.mov", f"{FILM}.gif"]
    for name in theirs:
        (tmp_path / name).write_bytes(b"theirs")
    (tmp_path / f"{FILM}.d").mkdir()
    recordings, config = over(tmp_path, sleep=lambda delay: asyncio.sleep(0))
    before = names(tmp_path)
    recordings.delete(config, FILM)
    assert [name for name in names(tmp_path) if not name.startswith(".")] == sorted([f"{FILM}.d", *theirs])
    assert recordings.bring_back(config, FILM) and names(tmp_path) == before
    assert Kept(tmp_path).prune(0) == [FILM]
    assert names(tmp_path) == sorted([f"{FILM}.d", *theirs])


async def test_a_film_is_deleted_whole_or_not_at_all(tmp_path: Path, monkeypatch: Any) -> None:
    film(tmp_path, FILM, "gif", "mp4")
    before = names(tmp_path)
    recordings, config = over(tmp_path)
    real, stuck = Path.rename, [f"{FILM}.mp4"]

    def rename(path: Path, target: Path) -> Path:
        if any(name in path.name for name in stuck):
            raise PermissionError(1, "Operation not permitted")
        return real(path, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(RecordingRefused, match="could not be deleted: Operation not permitted"):
        recordings.delete(config, FILM)
    assert names(tmp_path) == before and recordings.listing(config)
    stuck.clear()
    assert recordings.delete(config, FILM)
    away = names(tmp_path)
    stuck.append(f"{FILM}.mp4")
    with pytest.raises(RecordingRefused, match="could not be brought back"):
        recordings.bring_back(config, FILM)
    assert names(tmp_path) == away
    stuck.clear()
    assert recordings.bring_back(config, FILM) and names(tmp_path) == before


def test_an_old_film_with_a_file_that_cannot_be_removed_is_listed_until_it_can(
    tmp_path: Path, monkeypatch: Any
) -> None:
    film(tmp_path)
    kept, real = Kept(tmp_path), Path.unlink

    def unlink(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(1, "Operation not permitted", str(path))

    monkeypatch.setattr(Path, "unlink", unlink)
    assert kept.prune(0) == [] and [one["id"] for one in kept.films()] == [FILM]
    monkeypatch.setattr(Path, "unlink", real)
    assert kept.prune(0) == [FILM] and names(tmp_path) == []


async def test_what_was_brought_back_and_deleted_again_has_its_whole_while(tmp_path: Path) -> None:
    film(tmp_path)
    first, second = asyncio.Event(), asyncio.Event()

    async def one(delay: float) -> None:
        await first.wait()

    async def other(delay: float) -> None:
        await second.wait()

    # Two processes with one folder: a daemon, and a host of its own.
    here, config = over(tmp_path, sleep=one)
    there, _ = over(tmp_path, sleep=other)
    here.delete(config, FILM)
    await asyncio.sleep(0)
    assert there.bring_back(config, FILM) and there.delete(config, FILM)
    first.set()
    await asyncio.sleep(0.01)
    assert there.bring_back(config, FILM)
    second.set()


def test_a_link_that_leads_out_of_the_folder_is_neither_listed_nor_served_nor_followed(tmp_path: Path) -> None:
    outside = png(tmp_path / "outside", "secret.png")
    folder = tmp_path / "kept"
    film(folder, FILM, "mp4")
    linked = "20260930-135000-iphone-17-pro.png"
    (folder / linked).symlink_to(outside)
    (folder / f"{FILM}.mp4").unlink()
    (folder / f"{FILM}.mp4").symlink_to(outside)
    kept = Kept(folder)
    assert kept.pictures() == [] and kept.file(linked) is None and kept.file(f"{FILM}.mp4") is None
    assert kept.prune(0) == [FILM]
    assert names(folder) == [linked] and outside.exists(), "the link goes, and not what it leads to"


def test_nothing_outside_the_folder_is_ever_moved_or_removed(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    folder.mkdir()
    (tmp_path / "secret.json").write_text("{}")
    kept = Kept(folder)
    for name in ("../secret", "*", "", f"{FILM}/../../secret", f"{FILM}*"):
        assert not kept.holds(name) and not kept.put_away(name) and not kept.bring_back(name)
        kept.forget(name, "00000000")
        assert kept.film(name) is None
    recordings, config = over(folder)
    assert recordings.shown_at(config, "../secret") is None
    assert (tmp_path / "secret.json").exists()


def test_what_a_process_that_ended_had_put_away_goes_with_the_next(tmp_path: Path, monkeypatch: Any) -> None:
    film(tmp_path)
    kept = Kept(tmp_path)
    assert kept.put_away(FILM)
    kept.forget_stale()
    assert all(name.endswith(AWAY) for name in names(tmp_path)) and len(names(tmp_path)) == 2
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + STALE_S + 5)
    # Looking at the list is enough.
    recordings, config = over(tmp_path)
    assert recordings.with_pictures(config, []) == []
    assert names(tmp_path) == []


def test_the_oldest_films_go_and_pictures_stay(tmp_path: Path) -> None:
    film(tmp_path)
    film(tmp_path, "20261001-090000-iphone-17-pro")
    png(tmp_path, "20200101-000000-iphone-17-pro.png")
    (tmp_path / f"{FILM}.small.jpg").write_bytes(b"small")
    assert Kept(tmp_path).prune(1) == [FILM]
    assert names(tmp_path) == [
        "20200101-000000-iphone-17-pro.png",
        "20261001-090000-iphone-17-pro.json",
        "20261001-090000-iphone-17-pro.mp4",
    ]


async def test_a_small_copy_is_made_of_a_kept_film_once(tmp_path: Path) -> None:
    film(tmp_path, FILM, "gif", "mp4", capture={"fps": 60, "pictures": 9, "busiest_fps": 58, "longest_gap_ms": 90})
    renderer = FakeRenderer()
    recordings, config = over(tmp_path, renderer)
    assert await recordings.can_copy(config)
    made = await recordings.copy(config, FILM, "pr")
    [job] = renderer.jobs
    assert (job.input.name, job.input_kind, job.touches, job.speed) == (f"{FILM}.mp4", "movie", (), 1.0)
    assert (job.mp4_width, job.mp4_quality, job.mp4_fps, job.codec) == (450, "medium", 60, "h264")
    assert [file["name"] for file in made["files"]] == [f"{FILM}.gif", f"{FILM}.mp4", f"{FILM}.pr.mp4"]
    assert recordings.listing(config) == [made]
    assert await recordings.copy(config, FILM, "pr") == made and len(renderer.jobs) == 1


class Held(FakeRenderer):
    """Renders when it is let."""

    def __init__(self) -> None:
        super().__init__()
        self.begun, self.go = asyncio.Event(), asyncio.Event()

    async def render(self, job: Any, config: SimConfig) -> Any:
        self.begun.set()
        await self.go.wait()
        return await super().render(job, config)


async def test_a_film_deleted_while_its_copy_is_made_stays_deleted_and_comes_back_whole(tmp_path: Path) -> None:
    film(tmp_path)
    before, renderer = names(tmp_path), Held()
    recordings, config = over(tmp_path, renderer, sleep=lambda delay: asyncio.Event().wait())
    copying = asyncio.create_task(recordings.copy(config, FILM, "pr"))
    await renderer.begun.wait()
    recordings.delete(config, FILM)
    renderer.go.set()
    with pytest.raises(RecordingRefused, match="not there any more"):
        await copying
    assert recordings.listing(config) == []
    assert recordings.bring_back(config, FILM) and names(tmp_path) == before
    # Brought back before the copy was ready, it gets it.
    renderer.begun.clear()
    renderer.go.clear()
    copying = asyncio.create_task(recordings.copy(config, FILM, "pr"))
    await renderer.begun.wait()
    recordings.delete(config, FILM)
    recordings.bring_back(config, FILM)
    renderer.go.set()
    assert [file["name"] for file in (await copying)["files"]] == [f"{FILM}.mp4", f"{FILM}.pr.mp4"]


async def test_two_pages_that_ask_for_the_copy_get_one_and_one_that_goes_does_not_stop_it(tmp_path: Path) -> None:
    film(tmp_path)
    renderer = Held()
    recordings, config = over(tmp_path, renderer)
    gone, stays = (asyncio.create_task(recordings.copy(config, FILM, "pr")) for _ in range(2))
    await renderer.begun.wait()
    gone.cancel()
    renderer.go.set()
    made = await stays
    assert len(renderer.jobs) == 1 and recordings.listing(config) == [made]


async def test_a_copy_whose_note_cannot_be_written_leaves_no_file_behind(tmp_path: Path, monkeypatch: Any) -> None:
    film(tmp_path)
    before = names(tmp_path)
    recordings, config = over(tmp_path)

    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(kept_module, "write_atomic", full)
    with pytest.raises(RecordingRefused, match="the copy could not be kept: No space left on device"):
        await recordings.copy(config, FILM, "pr")
    assert names(tmp_path) == before


async def test_a_copy_that_cannot_be_made_says_why_and_leaves_the_film(tmp_path: Path) -> None:
    class Full(FakeRenderer):
        async def render(self, job: Any, config: SimConfig) -> Any:
            job.mp4.write_bytes(b"half")
            raise OSError(28, "No space left on device")

    film(tmp_path, FILM, "gif")
    recordings, config = over(tmp_path, FakeRenderer(missing="no helper"))
    assert not await recordings.can_copy(config)
    with pytest.raises(RecordingRefused, match="was not kept as one"):
        await recordings.copy(config, FILM, "pr")
    with pytest.raises(RecordingRefused, match="not there any more"):
        await recordings.copy(config, "20200101-000000-x", "pr")
    film(tmp_path)
    before = names(tmp_path)
    full, config = over(tmp_path, Full())
    with pytest.raises(RecordingRefused, match="could not be kept: No space left on device"):
        await full.copy(config, FILM, "pr")
    assert names(tmp_path) == before


async def test_a_film_says_who_made_it_what_it_was_called_and_shows_how_it_began(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    instance = await rig.up()
    config = rig.config.get(TP1)
    now, folder = [0.0], tmp_path / "r"
    recordings = Recordings(
        FakeRenderer(source=CaptureRate(6, 3, 0.4)),
        tool_recorder=SimctlRecorder(),
        folder_for=lambda config: folder,
        clock=lambda: now[0],
    )
    options = RecordingOptions.from_config(config, label="  Share a list ")
    await recordings.start(instance, config, rig.manager.control(instance), by="Builder", options=options)
    now[0] = 5.0
    kept = (await recordings.stop(instance))["recording"]
    assert (kept["kind"], kept["by"], kept["title"]) == ("film", "Builder", "Share a list")
    assert kept["capture"] is not None and kept["capture"]["stutters"]
    assert kept["small"] == f"{kept['id']}.small.jpg"
    assert recordings.file(config, kept["small"]) is not None
    assert recordings.listing(config) == [kept]


async def test_a_film_is_kept_without_a_small_picture_where_the_screen_gives_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = DeviceRig(tmp_path)
    instance = await rig.up()
    config = rig.config.get(TP1)
    assert instance.session is not None

    async def none(**kwargs: Any) -> Any:
        raise RuntimeError("the screen is off")

    monkeypatch.setattr(instance.session.screen, "screenshot", none)
    recordings = Recordings(FakeRenderer(), tool_recorder=SimctlRecorder(), folder_for=lambda config: tmp_path / "r")
    options = RecordingOptions.from_config(config)
    await recordings.start(instance, config, rig.manager.control(instance), by="Ann", options=options)
    kept = (await recordings.stop(instance))["recording"]
    assert kept["small"] is None and len(kept["files"]) == 1


async def test_the_finder_shows_a_file_and_says_when_it_did_not(tmp_path: Path) -> None:
    asked: list[Any] = []

    async def run(argv: Any) -> tuple[int, str]:
        asked.append(argv)
        return (len(asked) - 1, "")

    path = png(tmp_path, "20260930-135000-iphone-17-pro.png")
    recordings, config = over(tmp_path)
    assert recordings.shown_at(config, path.name) == path
    film(tmp_path, "20260101-000000-x", files=[])
    (tmp_path / "20260101-000000-x.raw.mp4").write_bytes(b"raw")
    raw = recordings.shown_at(config, "20260101-000000-x")
    assert raw is not None and raw.name.endswith(".raw.mp4")
    assert await show_in_finder(path, run) and not await show_in_finder(path, run)
    assert asked[0] == ("open", "-R", str(path))
    assert os.path.exists(path)
