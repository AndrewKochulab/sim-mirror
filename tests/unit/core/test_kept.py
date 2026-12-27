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
        "id": "20260930-135000-iphone-17-pro",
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


def test_nothing_outside_the_folder_is_ever_moved_or_removed(tmp_path: Path) -> None:
    folder = tmp_path / "kept"
    folder.mkdir()
    (tmp_path / "secret.json").write_text("{}")
    kept = Kept(folder)
    for name in ("../secret", "*", "", f"{FILM}/../../secret", f"{FILM}*"):
        assert not kept.holds(name) and not kept.put_away(name) and not kept.bring_back(name)
        kept.forget(name)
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
    kept.forget_stale()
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
    assert recordings.shown_at(config, path.stem) == path
    (tmp_path / "20260101-000000-x.raw.mp4").write_bytes(b"raw")
    raw = recordings.shown_at(config, "20260101-000000-x")
    assert raw is not None and raw.name.endswith(".raw.mp4")
    assert await show_in_finder(path, run) and not await show_in_finder(path, run)
    assert asked[0] == ("open", "-R", str(path))
    assert os.path.exists(path)
