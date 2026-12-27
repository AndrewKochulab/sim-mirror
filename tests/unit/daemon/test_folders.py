# SPDX-License-Identifier: Apache-2.0
"""What one host sharing the daemon keeps, another host and the Mac's own scopes neither see, play nor delete; and what
becomes of it when the host goes, and of the films made before each host had a folder of its own."""

from __future__ import annotations

import io
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from PIL import Image
from tests.unit.daemon.test_app import Site, bearer, session, site

from sim_mirror.config.model import SimConfig
from sim_mirror.core.host_folders import host_folder, kept_for_others
from sim_mirror.core.recordings import default_folder
from sim_mirror.daemon.folders import HostFolders, hand_over
from sim_mirror.daemon.tokens import APART_FILE, TokenRecord, TokenStore
from sim_mirror.scope import Scope
from sim_mirror.testing.fakes import StaticConfig

FILM = "20260929-011530-iphone-17"
OLDER = "20260901-101500-iphone-17"


def film(folder: Path, identifier: str = FILM, **said: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{identifier}.mp4").write_bytes(b"film")
    day = f"{identifier[:4]}-{identifier[4:6]}-{identifier[6:8]}T01:15:30Z"
    note = {
        "id": identifier,
        "device": "iPhone 17",
        "started_at": day,
        "files": [{"name": f"{identifier}.mp4", "path": f"/where/it/was/{identifier}.mp4", "format": "mp4"}],
        **said,
    }
    (folder / f"{identifier}.json").write_text(json.dumps(note))


def with_movies(tmp_path: Path) -> tuple[Site, Path]:
    here, movies = site(tmp_path), tmp_path / "Movies"
    here.rig.config.set(recording_folder=str(movies))
    return here, movies


def host_of(here: Site, namespace: str) -> TokenRecord:
    host = here.daemon.tokens.host_of(f"{namespace}:1")
    assert host is not None
    return host


def folder_of(here: Site, movies: Path, namespace: str) -> Path:
    return movies / host_folder(namespace, host_of(here, namespace).id)


#: When this SimMirror was put in the place of an older one: between the two films.
UPDATED = datetime(2026, 9, 15, tzinfo=timezone.utc).timestamp()


def written_by_an_older_one(tokens: TokenStore) -> None:
    """A released SimMirror writes the tokens and leaves out what it does not know."""
    document = json.loads(tokens.path.read_text())
    for entry in document["tokens"]:
        del entry["shared"]
    tokens.path.write_text(json.dumps(document))


def updated(here: Site) -> None:
    """The tokens as a released SimMirror wrote them, which knew nothing of a host's folder; then this one starts."""
    tokens = here.daemon.tokens
    written_by_an_older_one(tokens)
    (tokens.path.parent / APART_FILE).unlink()
    TokenStore(tokens.path.parent, clock=lambda: UPDATED).set_apart()


async def listed(http: httpx.AsyncClient, scope_id: str, token: str) -> list[str]:
    at = f"/api/v1/scopes/{scope_id}/recordings"
    answer = await http.get(at, params={"pictures": "true"}, headers=bearer(token))
    return [one["id"] for one in answer.json()["data"]["recordings"]]


async def seen(http: httpx.AsyncClient, scope_id: str, token: str) -> tuple[int, int, int]:
    """How many a page of this scope lists, and what it is answered when it plays the film and deletes it."""
    at = f"/api/v1/scopes/{scope_id}/recordings"
    played = await http.get(f"{at}/{FILM}.mp4", headers=bearer(token))
    found = len(await listed(http, scope_id, token))
    return found, played.status_code, (await http.delete(f"{at}/{FILM}", headers=bearer(token))).status_code


async def framed(http: httpx.AsyncClient, scope_id: str, token: str) -> str:
    """The session of a page a host opens for its scope."""
    url = (await http.post(f"/api/v1/scopes/{scope_id}/embed-tickets", headers=bearer(token))).json()["data"]["url"]
    spent = await http.post("/api/v1/auth/exchange", json={"code": url.split("=", 1)[1]})
    return str(spent.json()["data"]["token"])


async def revoke(here: Site, http: httpx.AsyncClient, namespace: str) -> None:
    gone = await http.delete(f"/api/v1/admin/tokens/{host_of(here, namespace).id}", headers=here.admin)
    assert gone.json()["data"]["revoked"]


# -- each has its own -------------------------------------------------------------------------------------------------


async def test_each_host_has_its_own_films_and_the_macs_scopes_have_theirs(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        mail = await here.token(http, "host", "mail:*")
        mine = await session(here, http)
        film(movies)
        assert await seen(http, "notes:42", notes) == await seen(http, "mail:1", mail) == (0, 404, 404)
        assert await seen(http, "tp-1", mine) == (1, 200, 200)
        film(folder_of(here, movies, "notes"))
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
    made = {name: tokens.create("host", [f"{name}:*"])[0].id for name in ("notes", "Notes")}
    assert of("notes:42") == f"/films/hosts/notes-{made['notes']}"
    assert of("Notes:42") == f"/films/hosts/Notes-{made['Notes']}"
    assert of("tp-1") == "/films"


async def test_every_folder_made_for_a_host_is_its_owners_alone(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    here.daemon.tokens.create("host", ["notes:*"])
    runtime = here.daemon.runtime
    made = runtime.recordings.folder(runtime.config.get(Scope.named("notes:1")))
    assert made == folder_of(here, movies, "notes")
    assert [stat.S_IMODE(one.stat().st_mode) for one in (movies, movies / "hosts", made)] == [0o700] * 3


# -- a host that is no more -------------------------------------------------------------------------------------------


async def test_a_page_a_host_opened_ends_with_the_host(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        page = await framed(http, "notes:42", notes)
        waiting = (await http.post("/api/v1/scopes/notes:42/embed-tickets", headers=bearer(notes))).json()["data"]
        film(movies)
        for scope in (Scope.named("tp-1"), Scope("notes:42", "notes", "notes:42")):
            await here.daemon.runtime.manager.ensure(scope)
        await revoke(here, http, "notes")
        at = "/api/v1/scopes/notes:42/recordings"
        for answer in (
            await http.get(at, headers=bearer(page)),
            await http.get(f"{at}/{FILM}.mp4", headers=bearer(page)),
            await http.delete(f"{at}/{FILM}", headers=bearer(page)),
            await http.post("/api/v1/auth/exchange", json={"code": waiting["url"].split("=", 1)[1]}),
        ):
            assert answer.status_code == 401
        assert (movies / f"{FILM}.mp4").exists()
        served = [scope for one in here.daemon.runtime.manager.instances() for scope in one.scopes]
        assert served == ["tp-1"], "the host's screens closed with it, and nobody else's"
        await here.token(http, "host", "notes:*")
        assert (await http.get(at, headers=bearer(page))).status_code == 401, "nor is it the next host's page"


async def test_nobody_is_given_the_macs_films_while_it_cannot_be_told_who_a_scope_belongs_to(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        page = await framed(http, "notes:42", await here.token(http, "host", "notes:*"))
        mine = await session(here, http)
        film(movies)
        here.daemon.tokens.path.write_text("{broken")
        at = "/api/v1/scopes/notes:42/recordings"
        for token in (page, here.daemon.tokens.admin_token()):
            refused = await http.get(at, headers=bearer(token))
            assert refused.status_code == 503 and "cannot be read" in refused.json()["detail"]
        unknown = here.daemon.runtime.config.get(Scope.named("notes:42"))
        assert default_folder(unknown) == movies / "hosts" / "notes-t00000000"
        assert await seen(http, "tp-1", mine) == (1, 200, 200), "the Mac's own go on"


async def test_what_a_revoked_host_kept_is_the_macs_to_see_and_never_the_next_hosts(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        await here.token(http, "host", "notes:*")
        left = folder_of(here, movies, "notes")
        film(left)
        film(movies, OLDER)
        (movies / "hosts" / "a-link").symlink_to(tmp_path)
        mine = await session(here, http)
        assert await listed(http, "tp-1", mine) == [OLDER]
        await revoke(here, http, "notes")
        assert await listed(http, "tp-1", mine) == [FILM, OLDER]
        assert await seen(http, "notes:42", await here.token(http, "host", "notes:*")) == (0, 404, 404)
        assert await seen(http, "tp-1", mine) == (2, 200, 200)
        assert not (left / f"{FILM}.mp4").exists()
        back = await http.post(f"/api/v1/scopes/tp-1/recordings/{FILM}/back", headers=bearer(mine))
        assert back.status_code == 200 and (left / f"{FILM}.mp4").exists()


async def test_two_films_of_one_id_are_listed_once_and_the_macs_own_is_the_one_played(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        film(movies)
        film(movies / "hosts" / "gone-t0a1b2c3d")
        (movies / "hosts" / "gone-t0a1b2c3d" / f"{FILM}.mp4").write_bytes(b"another")
        mine = await session(here, http)
        at = f"/api/v1/scopes/tp-1/recordings/{FILM}"
        assert await listed(http, "tp-1", mine) == [FILM]
        assert (await http.get(f"{at}.mp4", headers=bearer(mine))).content == b"film"
        await http.delete(at, headers=bearer(mine))
        assert (await http.get(f"{at}.mp4", headers=bearer(mine))).content == b"another"


# -- films from before ------------------------------------------------------------------------------------------------


async def test_after_an_update_a_host_still_sees_the_films_there_were_and_a_new_host_does_not(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        agent = bearer(await here.token(http, "agent", "notes:42"))
        updated(here)
        mail = await here.token(http, "host", "mail:*")
        film(movies, OLDER)
        film(movies)
        film(folder_of(here, movies, "notes"), "20261001-080000-iphone-17")
        mine = await session(here, http)

        assert await listed(http, "notes:42", notes) == ["20261001-080000-iphone-17", OLDER]
        assert await listed(http, "mail:1", mail) == []
        assert await listed(http, "tp-1", mine) == [FILM, OLDER]
        at = "/api/v1/scopes/notes:42/recordings"
        assert (await http.get(f"{at}/{OLDER}.mp4", headers=bearer(notes))).content == b"film"
        assert (await http.get(f"{at}/{FILM}.mp4", headers=bearer(notes))).status_code == 404, (
            "a film the Mac made since"
        )
        assert (
            await http.get(f"/api/v1/scopes/mail:1/recordings/{OLDER}.mp4", headers=bearer(mail))
        ).status_code == 404
        told = await http.post(
            "/api/v1/agent/call", headers=agent, json={"name": "sim_record", "arguments": {"action": "list"}}
        )
        assert OLDER in told.text and FILM not in told.text

        # It may be another's: seen as it was, and changed only where everything is the person's own.
        for refused in (
            await http.delete(f"{at}/{OLDER}", headers=bearer(notes)),
            await http.post(f"{at}/{OLDER}/copy", headers=bearer(notes)),
        ):
            assert refused.status_code == 409 and "before each application had a folder" in refused.json()["detail"]
        assert (await http.delete(f"/api/v1/scopes/tp-1/recordings/{OLDER}", headers=bearer(mine))).status_code == 200
        assert (await http.delete(f"{at}/{OLDER}", headers=bearer(notes))).status_code == 404


def test_when_hosts_were_set_apart_is_noted_once_and_who_was_there_by_then_stays_known(tmp_path: Path) -> None:
    here, _ = with_movies(tmp_path)
    tokens = here.daemon.tokens
    tokens.set_apart()
    assert not tokens.path.exists(), "nobody shares this daemon"
    tokens.create("host", ["notes:*"])
    updated(here)
    tokens.create("host", ["mail:*"])
    tokens.set_apart()
    assert tokens.apart_since == UPDATED
    assert (host_of(here, "notes").shared, host_of(here, "mail").shared) == ("then", "no")
    assert "shared" not in host_of(here, "notes").public()


async def test_a_new_host_never_sees_the_macs_films_whatever_becomes_of_the_note(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    tokens = here.daemon.tokens
    note = tokens.path.parent / APART_FILE
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        updated(here)
        mail = await here.token(http, "host", "mail:*")
        film(movies, OLDER)
        film(movies, kind="film")
        still_to_come = str(datetime(2999, 1, 1, tzinfo=timezone.utc).timestamp())
        for said in (still_to_come, "nan", "inf", "1" + "0" * 400, "x", "", "-1"):
            note.write_text(said)
            assert await listed(http, "notes:42", notes) == await listed(http, "mail:1", mail) == [], said
        # An older SimMirror wrote the tokens once more: who was there by then is not known any longer.
        note.write_text(str(UPDATED))
        assert await listed(http, "notes:42", notes) == [OLDER]
        written_by_an_older_one(tokens)
        tokens.set_apart()
        assert await listed(http, "notes:42", notes) == await listed(http, "mail:1", mail) == []
        # A person says it, and it holds whatever the clock said: the films an older one made, and none since.
        note.write_text("0")
        assert tokens.show_shared(host_of(here, "notes").id) is not None
        assert await listed(http, "notes:42", notes) == [OLDER]
        assert (await http.get(f"/api/v1/scopes/notes:42/recordings/{OLDER}.mp4", headers=bearer(notes))).is_success
        assert await listed(http, "mail:1", mail) == []


async def test_a_token_renewed_leaves_its_host_all_it_has(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        before = await here.token(http, "host", "notes:*")
        updated(here)
        film(movies, OLDER)
        film(folder_of(here, movies, "notes"))
        page = await framed(http, "notes:42", before)
        host = host_of(here, "notes")
        renewed = here.daemon.tokens.renew(host.id)
        assert renewed is not None and renewed[0].id == host.id and renewed[0].scopes == host.scopes
        assert (await http.get("/api/v1/host", headers=bearer(before))).status_code == 401
        assert await listed(http, "notes:42", renewed[1]) == await listed(http, "notes:42", page) == [FILM, OLDER]
    assert here.daemon.tokens.renew("t0") is None and here.daemon.tokens.show_shared("t0") is None


async def test_a_new_host_is_given_what_an_earlier_one_kept_and_the_sight_of_the_films_from_before(
    tmp_path: Path,
) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        await here.token(http, "host", "notes:*")
        updated(here)
        film(movies, OLDER)
        left, earlier = folder_of(here, movies, "notes"), host_of(here, "notes").id
        film(left)
        (left / "report").mkdir()
        await revoke(here, http, "notes")
        token = await here.token(http, "host", "notes:*")
        own = folder_of(here, movies, "notes")
        (own / "report").mkdir(parents=True)
        assert hand_over(movies, earlier, host_of(here, "notes")) == 2
        assert await listed(http, "notes:42", token) == [FILM]
        assert left.is_dir(), "what the new one has under the same name stays its own, and the other stays here"
        (left / "report").rmdir()
        assert hand_over(movies, earlier, host_of(here, "notes")) == 0 and not left.exists()
        # An id no host here ever had has left nothing to give.
        assert hand_over(movies, "t99999999", host_of(here, "notes")) == 0
        here.daemon.tokens.show_shared(host_of(here, "notes").id)
        assert await listed(http, "notes:42", token) == [FILM, OLDER]


async def test_the_macs_own_limit_removes_no_more_of_the_older_films_than_it_did(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    here.rig.config.set(recording_folder=str(movies), recording_keep=2)
    here.daemon.tokens.create("host", ["notes:*"])
    runtime = here.daemon.runtime
    for day in range(1, 3):
        film(movies, f"2026090{day}-101500-iphone-17")
    for day in range(1, 5):
        film(folder_of(here, movies, "notes"), f"2026100{day}-101500-iphone-17")
    host = runtime.config.get(Scope.named("notes:1"))
    assert runtime.recordings.prune(host) == ["20261002-101500-iphone-17", "20261001-101500-iphone-17"]
    assert runtime.recordings.prune(runtime.config.get(Scope.named("tp-1"))) == [], "a host's do not count here"


async def test_a_film_moved_by_hand_says_where_it_is_now(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        film(folder_of(here, movies, "notes"))
        answer = await http.get("/api/v1/scopes/notes:42/recordings", headers=bearer(notes))
        assert Path(answer.json()["data"]["recordings"][0]["files"][0]["path"]).is_file()


# -- agents -----------------------------------------------------------------------------------------------------------


async def test_no_agent_names_a_file_in_another_hosts_folder(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    drawn = io.BytesIO()
    Image.new("RGB", (4, 8), (200, 30, 30)).save(drawn, "PNG")
    async with here.http() as http:
        await here.token(http, "host", "notes:*")
        await here.token(http, "host", "mail:*")
        other, own = folder_of(here, movies, "notes"), folder_of(here, movies, "mail")
        for folder in (other, own):
            folder.mkdir(parents=True)
            (folder / "bank.png").write_bytes(drawn.getvalue())

        async def tried(scope_id: str, picture: Path, *named: Path | str) -> list[bool]:
            """Whether an agent that says it works in `named` compares with a picture, and saves over it."""
            token = await here.token(http, "agent", scope_id)
            headers = {**bearer(token), "X-SimMirror-Roots": ",".join(quote(str(one), safe="") for one in named)}
            await http.post(f"/api/v1/scopes/{scope_id}/device", headers=here.admin, json={})
            answers = []
            for name, arguments in (
                ("sim_compare", {"reference": str(picture), "image": str(picture)}),
                ("sim_screenshot", {"save_to": str(picture), "return_image": False}),
            ):
                call = {"name": name, "arguments": arguments}
                answer = await http.post("/api/v1/agent/call", headers=headers, json=call)
                answers.append("must be inside" not in answer.text)
            return answers

        (movies / "macs.png").write_bytes(drawn.getvalue())
        # Whatever folders it says it works in, and in whatever order.
        for named in ([other], [own, other], ["/", own, other], [movies], ["/"]):
            assert await tried("mail:1", other / "bank.png", *named) == [False, False], named
            assert await tried("mail:1", movies / "macs.png", *named) == [False, False], named
            assert await tried("tp-1", other / "bank.png", *named) == [False, False], named
            assert await tried("mail:1", own / "bank.png", *named) == [True, True], named
        assert (other / "bank.png").read_bytes() == (movies / "macs.png").read_bytes() == drawn.getvalue()
        assert await tried("tp-1", movies / "macs.png", movies) == [True, True]


async def test_an_agent_of_a_host_from_before_still_compares_with_a_picture_of_that_time(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    drawn = io.BytesIO()
    Image.new("RGB", (4, 8), (200, 30, 30)).save(drawn, "PNG")
    async with here.http() as http:
        await here.token(http, "host", "notes:*")
        updated(here)
        await here.token(http, "host", "mail:*")
        other = movies / "hosts" / "gone-t0a1b2c3d"
        other.mkdir(parents=True)
        for folder, name, when in ((movies, "home", -1), (movies, "since", 1), (other, "theirs", -1)):
            (folder / f"{name}.png").write_bytes(drawn.getvalue())
            os.utime(folder / f"{name}.png", (UPDATED + when, UPDATED + when))
        (movies / "home.txt").write_text("not a picture")
        os.utime(movies / "home.txt", (UPDATED - 1, UPDATED - 1))

        async def refused(scope_id: str, name: str, **arguments: object) -> bool:
            headers = bearer(await here.token(http, "agent", scope_id))
            answer = await http.post("/api/v1/agent/call", headers=headers, json={"name": name, "arguments": arguments})
            return "must be inside" in answer.text

        await http.post("/api/v1/scopes/notes:42/device", headers=here.admin, json={})
        home = str(movies / "home")
        assert not await refused("notes:42", "sim_compare", reference=home, image=f"{home}.png")
        assert await refused("mail:1", "sim_compare", reference=home, image=f"{home}.png")
        for path in (movies / "since.png", movies / "home.txt", movies / "none.png", other / "theirs.png"):
            assert await refused("notes:42", "sim_compare", reference=str(path), image=str(path)), path
        assert await refused("notes:42", "sim_compare", reference=home, save_baseline=True, overwrite=True)
        assert await refused("notes:42", "sim_screenshot", save_to=f"{home}.png")
        assert (movies / "home.png").read_bytes() == drawn.getvalue()


def test_what_is_kept_for_others_is_known_wherever_it_is_and_however_it_is_written() -> None:
    own, macs = Path("/films/hosts/mail-t0a1b2c3d"), Path("/films")
    for one in (own, macs):
        assert kept_for_others(Path("/films/HOSTS/Notes-T0A1B2C3D/a.png"), one)
        assert kept_for_others(Path("/older/hosts/mail-t0a1b2c3d/a.png"), one)
        assert not kept_for_others(Path("/work/hosts/mail/a.png"), one)
    assert kept_for_others(Path("/Films/a.png"), own) and not kept_for_others(Path("/Films/a.png"), macs)
    assert not kept_for_others(Path("/Films/hosts/mail-t0a1b2c3d/a.png"), own)


# -- access taken away while something goes on ------------------------------------------------------------------------


async def test_a_start_that_ends_after_its_host_gets_no_ticket_and_leaves_no_device_up(tmp_path: Path) -> None:
    here, _ = with_movies(tmp_path)
    manager = here.daemon.runtime.manager
    async with here.http() as http:
        page = bearer(await framed(http, "notes:42", await here.token(http, "host", "notes:*")))
        ensure = manager.ensure

        async def slowly(*asked: Any) -> Any:
            instance = await ensure(*asked)
            await revoke(here, http, "notes")
            await ensure(*asked)
            return instance

        manager.ensure = slowly  # type: ignore[method-assign]
        answer = await http.post("/api/v1/scopes/notes:42", headers=page)
        assert answer.status_code == 401 and "ticket" not in answer.text
        assert [scope for one in manager.instances() for scope in one.scopes] == []
        # One that was up is somebody's: it stays.
        manager.ensure = ensure  # type: ignore[method-assign]
        page = bearer(await framed(http, "notes:42", await here.token(http, "host", "notes:*")))
        await ensure(Scope("notes:42", "notes", "notes:42"))

        async def lapsing(*asked: Any) -> Any:
            here.rig.clock.now += 13 * 3600
            return await ensure(*asked)

        manager.ensure = lapsing  # type: ignore[method-assign]
        assert (await http.post("/api/v1/scopes/notes:42", headers=page)).status_code == 401
        assert [scope for one in manager.instances() for scope in one.scopes] == ["notes:42"]


async def test_what_a_host_made_is_good_for_nothing_of_the_macs_while_the_host_cannot_be_told(tmp_path: Path) -> None:
    here, movies = with_movies(tmp_path)
    async with here.http() as http:
        await here.token(http, "host", "notes:*")
        _, viewer = here.daemon.tokens.create("viewer", ["notes:42"], host=host_of(here, "notes"))
        film(movies)
        assert await listed(http, "notes:42", viewer) == []
        document = json.loads(here.daemon.tokens.path.read_text())
        document["tokens"][0]["scopes"] = None
        here.daemon.tokens.path.write_text(json.dumps(document))
        at = "/api/v1/scopes/notes:42/recordings"
        assert (await http.get(at, headers=bearer(viewer))).status_code == 403


async def test_the_daemon_says_how_many_pages_of_a_host_go_on_when_its_token_is_renewed(tmp_path: Path) -> None:
    here, _ = with_movies(tmp_path)
    async with here.http() as http:
        notes = await here.token(http, "host", "notes:*")
        await framed(http, "notes:42", notes)
        await framed(http, "notes:43", notes)
        await session(here, http)
        at = f"/api/v1/admin/tokens/{host_of(here, 'notes').id}/pages"
        assert (await http.get(at, headers=here.admin)).json()["data"] == {"pages": 2}
        assert (await http.get(at, headers=bearer(notes))).status_code == 403
        here.rig.clock.now += 13 * 3600
        assert (await http.get(at, headers=here.admin)).json()["data"] == {"pages": 0}
