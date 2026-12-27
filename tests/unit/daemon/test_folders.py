# SPDX-License-Identifier: Apache-2.0
"""What one host sharing the daemon keeps, another host and the Mac's own scopes neither see, play nor delete."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from tests.unit.daemon.test_app import Site, bearer, session, site

from sim_mirror.config.model import SimConfig
from sim_mirror.core.recordings import default_folder
from sim_mirror.daemon.folders import HostFolders, folder_of
from sim_mirror.daemon.tokens import TokenStore
from sim_mirror.scope import Scope
from sim_mirror.testing.fakes import StaticConfig

FILM = "20260929-011530-iphone-17"


def film(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{FILM}.mp4").write_bytes(b"film")
    note = {"id": FILM, "device": "iPhone 17", "started_at": "2026-09-29T01:15:30Z", "files": [{"name": f"{FILM}.mp4"}]}
    (folder / f"{FILM}.json").write_text(json.dumps(note))


async def seen(http: httpx.AsyncClient, scope_id: str, token: str) -> tuple[int, int, int]:
    """How many a page of this scope lists, and what it is answered when it plays the film and deletes it."""
    at = f"/api/v1/scopes/{scope_id}/recordings"
    listed = (await http.get(at, params={"pictures": "true"}, headers=bearer(token))).json()["data"]["recordings"]
    played = await http.get(f"{at}/{FILM}.mp4", headers=bearer(token))
    return len(listed), played.status_code, (await http.delete(f"{at}/{FILM}", headers=bearer(token))).status_code


async def test_each_host_has_its_own_films_and_the_macs_scopes_have_theirs(tmp_path: Path) -> None:
    here: Site = site(tmp_path)
    movies = tmp_path / "Movies"
    here.rig.config.set(recording_folder=str(movies))
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        mail = await here.token(http, "host", "mail:*")
        mine = await session(here, http)
        film(movies)
        assert await seen(http, "notes:42", notes) == await seen(http, "mail:1", mail) == (0, 404, 404)
        assert await seen(http, "tp-1", mine) == (1, 200, 200)
        film(movies / "hosts" / "notes")
        assert await seen(http, "tp-1", mine) == await seen(http, "mail:1", mail) == (0, 404, 404)
        assert await seen(http, "notes:42", notes) == (1, 200, 200)


async def test_a_host_is_shown_the_folder_as_it_is_set(tmp_path: Path) -> None:
    here = site(tmp_path, settings=True)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        view = (await http.get("/api/v1/scopes/notes:42/settings", headers=bearer(notes))).json()["data"]
        assert next(one["value"] for one in view["settings"] if one["path"] == "recording.folder") == ""


def test_only_a_hosts_scopes_have_a_folder_of_their_own_and_no_two_hosts_share_one(tmp_path: Path) -> None:
    tokens = TokenStore(tmp_path)
    folders = HostFolders(StaticConfig(SimConfig.defaults(), recording_folder="/films"), tokens)

    def of(scope_id: str) -> str:
        return str(default_folder(folders.get(Scope.named(scope_id))))

    assert of("notes:42") == "/films", "nobody was given that namespace"
    for namespace in ("notes", "Notes"):
        tokens.create("host", [f"{namespace}:*"])
    assert (of("notes:42"), of("Notes:42"), of("tp-1")) == ("/films/hosts/notes", "/films/hosts/%notes", "/films")
    assert folder_of("My.App_2") == "%my.%app_2"
