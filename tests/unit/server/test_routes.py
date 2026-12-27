# SPDX-License-Identifier: Apache-2.0
"""The router factories a host mounts: a person's status, start, stop and device routes; the screen socket's order of
admission; and an agent's manifest and calls -- each asking the host who is there first."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request, WebSocket

from sim_mirror.connectors.base import Capability
from sim_mirror.core.recordings import Recordings
from sim_mirror.core.runtime import Runtime
from sim_mirror.protocol import CLOSE_BAD_GATEWAY, CLOSE_FORBIDDEN, CLOSE_RESTARTING, CLOSE_UNAUTHORIZED
from sim_mirror.scope import Scope
from sim_mirror.seams import Admission, Caller, Person, Refused
from sim_mirror.server import recording_routes
from sim_mirror.server.agent_routes import BODY_MAX, create_agent_router
from sim_mirror.server.envelope import NOT_RUNNING
from sim_mirror.server.http_routes import create_http_router
from sim_mirror.server.socket_routes import BAD_TICKET, create_socket_router
from sim_mirror.testing.asgi import HOST, AsgiSocket
from sim_mirror.testing.fakes import BOOTED_UDID, fixture_udid, no_wait
from sim_mirror.testing.recording import FakeRenderer, SimctlRecorder
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools.device import VERSION_LINE

PREFIX = "/api/v1/scopes/{scope_id}"
OWN = "http://127.0.0.1:7466"
#: Two more of the fake Mac's simulators, beside the booted one.
PRO_MAX_UDID = fixture_udid("iPhone 17 Pro Max")
SMALL_UDID = fixture_udid("iPhone 17e")
#: A UDID no device of the fake Mac's has.
UNKNOWN_UDID = "00000000-0000-0000-0000-000000000001"


class Door:
    """A host's authenticator: lets everyone in as the scope they name, until a test sets a refusal."""

    def __init__(self, *, accepts: bool = False) -> None:
        self.refusal: Refused | None = None
        self.accepts = accepts

    def _check(self) -> None:
        if self.refusal is not None:
            raise self.refusal

    async def person(self, request: Request, scope_id: str) -> Person:
        self._check()
        return Person(scope(scope_id))

    async def agent(self, request: Request) -> Caller:
        self._check()
        return Caller(scope(request.headers.get("x-scope", "tp-1")), key="agent-1", title="Codex")

    async def admit_socket(self, websocket: WebSocket, scope_id: str) -> Admission:
        self._check()
        if self.accepts:
            await websocket.accept()
        return Admission(scope(scope_id))


@dataclass
class Served:
    rig: DeviceRig
    runtime: Runtime
    door: Door
    app: FastAPI = field(default_factory=FastAPI)
    running: bool = True

    def __post_init__(self) -> None:
        def source() -> Runtime | None:
            return self.runtime if self.running else None

        self.app.include_router(create_http_router(source, self.door), prefix=PREFIX)
        self.app.include_router(create_socket_router(source, self.door), prefix=PREFIX)
        self.app.include_router(create_agent_router(source, self.door), prefix="/api/v1/agent")

    def http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=f"http://{HOST}")

    def screen(self, ticket: str, *, origin: str | None = None, scope_id: str = "tp-1") -> AsgiSocket:
        headers = [("host", HOST), *([("origin", origin)] if origin else [])]
        return AsgiSocket(self.app, f"/api/v1/scopes/{scope_id}/screen", query=f"ticket={ticket}", headers=headers)

    async def started(self, *, origin: str | None = None) -> str:
        async with self.http() as http:
            answer = await http.post("/api/v1/scopes/tp-1", headers={"origin": origin} if origin else {})
        assert answer.status_code == 200, answer.text
        instance = self.runtime.manager.instance(scope())
        assert instance is not None and instance.task is not None
        await instance.task
        return str(answer.json()["data"]["ticket"])


def served(tmp_path: Path, door: Door | None = None) -> Served:
    rig = DeviceRig(tmp_path)
    runtime = Runtime.build(
        config=rig.config,
        state=rig.state,
        memory=rig.memory,
        policy=rig.policy,
        copy=rig.copy,
        registry=rig.registry,
        claims=rig.claims,
        xcrun=rig.xcrun,
        clock=rig.clock,
        sleep=no_wait,
    )
    return Served(rig, runtime, door or Door())


# -- a person's routes -----------------------------------------------------------------------------------------------


async def test_a_person_sees_the_scopes_status_starts_its_device_and_stops_it(tmp_path: Path) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        status = (await http.get("/api/v1/scopes/tp-1")).json()
        assert status["ok"] is True and status["data"]["enabled"] is True and status["data"]["device"] is None
        assert status["data"]["connector"] == "idb"
        started = (await http.post("/api/v1/scopes/tp-1")).json()["data"]
        assert started["ticket"] and started["device"]["state"] in ("booting", "ready")
        instance = site.runtime.manager.instance(scope())
        assert instance is not None and instance.task is not None
        await instance.task
        stopped = await http.delete("/api/v1/scopes/tp-1", params={"shutdown": "true"})
        assert stopped.json() == {"ok": True, "data": {"stopped": True, "shut_down": True, "kind": "simulator"}}
        assert ("simctl", "shutdown", instance.udid) in site.rig.argv()
        await http.post("/api/v1/scopes/tp-1")
        again = site.runtime.manager.instance(scope())
        assert again is not None and again.task is not None
        await again.task
        let_go = await http.delete("/api/v1/scopes/tp-1")
    assert let_go.json() == {"ok": True, "data": {"stopped": True, "shut_down": False, "kind": "simulator"}}
    assert site.rig.argv().count(("simctl", "shutdown", instance.udid)) == 1


async def test_a_person_picks_a_device_from_this_macs_simulators(tmp_path: Path) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        devices = (await http.get("/api/v1/scopes/tp-1/devices")).json()["data"]["devices"]
        assert BOOTED_UDID in [device["udid"] for device in devices]
        chosen = await http.put("/api/v1/scopes/tp-1/device", json={"udid": BOOTED_UDID})
        assert chosen.json() == {"ok": True, "data": {"udid": BOOTED_UDID}}
        assert (await http.put("/api/v1/scopes/tp-1/device", json={"udid": ""})).status_code == 422


async def test_a_scope_that_cannot_have_a_simulator_is_refused_with_why(tmp_path: Path) -> None:
    site = served(tmp_path)
    site.rig.config.set(enabled=False)
    off = {
        "detail": "The iOS Simulator is off for this project (`sim-mirror config`).",
        "code": "switched_off",
        "about": None,
    }
    async with site.http() as http:
        for answer in (
            await http.post("/api/v1/scopes/tp-1"),
            await http.get("/api/v1/scopes/tp-1/devices"),
            await http.put("/api/v1/scopes/tp-1/device", json={"udid": BOOTED_UDID}),
        ):
            assert (answer.status_code, answer.json()) == (409, off)
        status = (await http.get("/api/v1/scopes/tp-1")).json()["data"]
    assert status["enabled"] is False and status["reason"] == off["detail"]


async def test_a_person_the_host_refuses_or_a_server_without_a_runtime_is_answered_so(tmp_path: Path) -> None:
    site = served(tmp_path)
    site.door.refusal = Refused(404, "there is no such project")
    async with site.http() as http:
        refused = await http.get("/api/v1/scopes/nope")
        assert (refused.status_code, refused.json()) == (404, {"detail": "there is no such project"})
        site.door.refusal = None
        site.running = False
        idle = await http.get("/api/v1/scopes/tp-1")
        assert (idle.status_code, idle.json()) == (503, {"detail": NOT_RUNNING})
        assert (await http.delete("/api/v1/scopes/tp-1", params={"shutdown": "true"})).json() == {
            "ok": True,
            "data": {"stopped": False, "shut_down": False, "kind": None},
        }


# -- the screen socket -----------------------------------------------------------------------------------------------


async def test_a_ticket_opens_the_scopes_screen_once_and_the_relay_says_hello(tmp_path: Path) -> None:
    site = served(tmp_path)
    ticket = await site.started()
    async with site.screen(ticket) as ws:
        assert await ws.accepted()
        hello = await ws.text()
        assert hello["type"] == "hello" and hello["connector"] == "idb"
        await ws.say({"type": "hello", "v": 1, "encodings": ["jpeg"]})
        assert await ws.text() == {"type": "stream", "encoding": "jpeg"}
        status = await ws.text()
        assert status["type"] == "status" and status["state"] == "ready"
    async with site.screen(ticket) as again:
        assert await again.accepted() and await again.text() is None
        assert again.closed == (CLOSE_UNAUTHORIZED, BAD_TICKET)


async def test_a_ticket_minted_for_a_page_opens_the_screen_only_from_that_page(tmp_path: Path) -> None:
    site = served(tmp_path)
    ticket = await site.started(origin=OWN)
    async with site.screen(ticket, origin="http://localhost:7466") as elsewhere:
        assert await elsewhere.accepted() and await elsewhere.text() is None
        assert elsewhere.closed == (CLOSE_UNAUTHORIZED, BAD_TICKET)
    ticket = await site.started(origin=OWN)
    async with site.screen(ticket, origin=OWN) as page:
        assert await page.accepted() and (await page.text())["type"] == "hello"


async def test_a_socket_the_host_refuses_is_closed_before_it_is_accepted(tmp_path: Path) -> None:
    site = served(tmp_path)
    site.door.refusal = Refused(CLOSE_FORBIDDEN, "refused")
    async with site.screen("any") as ws:
        assert await ws.accepted() is False and ws.closed == (CLOSE_FORBIDDEN, "refused")


@pytest.mark.parametrize("accepts", [False, True])
async def test_a_socket_is_accepted_once_whoever_accepts_it_and_then_told_why_it_cannot_stay(
    tmp_path: Path, accepts: bool
) -> None:
    site = served(tmp_path, Door(accepts=accepts))
    async with site.screen("forged") as ws:
        assert await ws.accepted() and await ws.text() is None
        assert ws.closed == (CLOSE_UNAUTHORIZED, BAD_TICKET)
    site.rig.config.set(enabled=False)
    async with site.screen("forged") as off:
        assert await off.accepted() and await off.text() is None
        assert off.closed == (CLOSE_FORBIDDEN, "The iOS Simulator is off for this project (`sim-mirror config`).")
    site.running = False
    async with site.screen("forged") as idle:
        assert await idle.accepted() and await idle.text() is None
        assert idle.closed == (CLOSE_BAD_GATEWAY, NOT_RUNNING)


# -- an agent's routes -----------------------------------------------------------------------------------------------


async def test_an_agent_gets_its_manifest_and_its_calls_answered_as_mcp_results(tmp_path: Path) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        manifest = (await http.get("/api/v1/agent/manifest")).json()
        assert [tool["name"] for tool in manifest["tools"]][:2] == ["sim_device", "sim_snapshot"]
        answer = (await http.post("/api/v1/agent/call", json={"name": "sim_device", "arguments": {}})).json()
    assert answer == {
        "content": [
            {"type": "text", "text": f"No simulator is running here; sim_device boot starts one.\n{VERSION_LINE}"}
        ],
        "isError": False,
    }


async def test_a_call_over_http_asks_for_its_answer_in_fields_beside_its_name(tmp_path: Path) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        body = {"name": "sim_device", "arguments": {}, "fields": True}
        answer = (await http.post("/api/v1/agent/call", json=body)).json()
        odd = (await http.post("/api/v1/agent/call", json={**body, "fields": "yes"})).json()
    # Where no simulator can run the call is refused, in fields as well.
    assert "structuredContent" in answer and "structuredContent" not in odd


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b"\xff\xfe", b"x" * (BODY_MAX + 1)])
async def test_a_call_that_is_not_a_bounded_json_object_is_an_error_result(tmp_path: Path, body: bytes) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        answer: dict[str, Any] = (await http.post("/api/v1/agent/call", content=body)).json()
    assert answer["isError"] is True and answer["content"][0]["text"] == "a call is a JSON object of at most 256 KB"


async def test_an_agent_the_host_refuses_or_a_server_without_a_runtime_is_answered_so(tmp_path: Path) -> None:
    site = served(tmp_path)
    site.door.refusal = Refused(403, "this agent's token is not for that project")
    async with site.http() as http:
        refused = await http.get("/api/v1/agent/manifest")
        assert (refused.status_code, refused.json()) == (403, {"detail": "this agent's token is not for that project"})
        site.door.refusal = None
        site.running = False
        idle = await http.post("/api/v1/agent/call", json={"name": "sim_device"})
    assert (idle.status_code, idle.json()) == (503, {"detail": NOT_RUNNING})
    assert isinstance(scope(), Scope)


async def test_a_person_records_the_device_keeps_it_and_downloads_its_files(tmp_path: Path) -> None:
    site = served(tmp_path)
    folder = tmp_path / "recordings"
    site.runtime.recordings = Recordings(
        FakeRenderer(), tool_recorder=SimctlRecorder(), folder_for=lambda config: folder
    )
    async with site.http() as http:
        refused = await http.post("/api/v1/scopes/tp-1/recording", json={})
        assert refused.status_code == 409 and "not running" in refused.json()["detail"]
        await site.started()
        began = (await http.post("/api/v1/scopes/tp-1/recording", json={"format": "both"})).json()["data"]
        assert began["recording"]["by"] == "person"
        under_way = (await http.get("/api/v1/scopes/tp-1/recordings")).json()["data"]
        assert under_way["recordings"] == [] and under_way["recording"]["by"] == "person"
        twice = await http.post("/api/v1/scopes/tp-1/recording")
        assert twice.status_code == 409 and "already being recorded" in twice.json()["detail"]
        kept = (await http.delete("/api/v1/scopes/tp-1/recording")).json()["data"]["recording"]
        assert [file["format"] for file in kept["files"]] == ["mp4", "gif"]
        again = await http.delete("/api/v1/scopes/tp-1/recording")
        assert again.status_code == 409 and again.json()["detail"] == "nothing is being recorded"
        listed = (await http.get("/api/v1/scopes/tp-1/recordings")).json()["data"]["recordings"]
        assert (await http.get("/api/v1/scopes/tp-1/recordings")).json()["data"]["recording"] is None
        assert [recording["id"] for recording in listed] == [kept["id"]]
        name = kept["files"][0]["name"]
        movie = await http.get(f"/api/v1/scopes/tp-1/recordings/{name}")
        assert movie.status_code == 200 and movie.headers["content-type"] == "video/mp4"
        assert movie.content == (folder / name).read_bytes() and name in movie.headers["content-disposition"]
        gif = await http.get(f"/api/v1/scopes/tp-1/recordings/{kept['files'][1]['name']}")
        assert gif.headers["content-type"] == "image/gif"
        assert (await http.get("/api/v1/scopes/tp-1/recordings/..%2Fconfig.toml")).status_code == 404
        assert (await http.post("/api/v1/scopes/tp-1/recording", json={"format": "avi"})).status_code == 422
        (folder / kept["files"][1]["name"]).unlink()
        gone = await http.get(f"/api/v1/scopes/tp-1/recordings/{kept['files'][1]['name']}")
        assert gone.status_code == 404 and "there is no recording" in gone.json()["detail"]
        site.runtime.recordings = Recordings(
            FakeRenderer(refuse="the helper cannot render"), tool_recorder=SimctlRecorder(), folder_for=lambda c: folder
        )
        await http.post("/api/v1/scopes/tp-1/recording", json={"format": "gif"})
        unrendered = await http.delete("/api/v1/scopes/tp-1/recording")
        said = unrendered.json()["detail"]
        assert unrendered.status_code == 409
        assert said.startswith("the helper cannot render; the raw recording is kept at")
        raw = Path(said.rsplit(" ", 1)[1])
        assert raw.parent == folder and raw.name.endswith(".raw.mp4") and raw.read_bytes() == b"movie"
        listed = (await http.get("/api/v1/scopes/tp-1/recordings")).json()["data"]["recordings"]
        lost = next(recording for recording in listed if not recording["files"])
        assert lost["files"] == [] and lost["notes"] == [f"it could not be rendered: {said}"], "listed, and said where"


async def test_a_person_looks_through_what_was_kept_deletes_one_and_brings_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = served(tmp_path)
    folder = tmp_path / "recordings"
    recordings = Recordings(FakeRenderer(), tool_recorder=SimctlRecorder(), folder_for=lambda config: folder)
    site.runtime.recordings = recordings
    shown: list[Path] = []

    async def finder(path: Path) -> bool:
        shown.append(path)
        return len(shown) == 1

    monkeypatch.setattr(recording_routes, "show_in_finder", finder)
    monkeypatch.setattr(recording_routes.sys, "platform", "darwin")
    at = "/api/v1/scopes/tp-1/recordings"
    async with site.http() as http:
        await site.started()
        await http.post("/api/v1/scopes/tp-1/recording", json={})
        film = (await http.delete("/api/v1/scopes/tp-1/recording")).json()["data"]["recording"]
        head = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x04\xb6\x00\x00\n\x3e"
        picture = f"20200101-000000-{film['id'][16:]}-weekend"
        (folder / f"{picture}.png").write_bytes(head)
        listed = (await http.get(at)).json()["data"]
        assert [one["id"] for one in listed["recordings"]] == [film["id"]], "films alone, as before"
        assert listed["offers"] == ["delete", "copy", "show"]
        both = (await http.get(at, params={"pictures": "true"})).json()["data"]["recordings"]
        assert [(one["kind"], one["device"], one["title"]) for one in both] == [
            ("film", film["device"], None),
            ("picture", film["device"], "Weekend"),
        ]
        served_as = await http.get(f"{at}/{picture}.png")
        assert served_as.headers["content-type"] == "image/png" and served_as.content == head
        assert (await http.get(f"{at}/{film['small']}")).headers["content-type"] == "image/jpeg"

        copied = (await http.post(f"{at}/{film['id']}/copy", json={"preset": "pr"})).json()["data"]["recording"]
        assert copied["files"][1]["name"] == f"{film['id']}.pr.mp4"
        refused = await http.post(f"{at}/{picture}.png/copy")
        assert refused.status_code == 409 and "not there any more" in refused.json()["detail"]

        assert (await http.post(f"{at}/{film['id']}/show")).json()["ok"]
        assert shown == [folder / f"{film['id']}.mp4"]
        unopened = await http.post(f"{at}/{film['id']}/show")
        assert (unopened.status_code, unopened.json()["detail"]) == (409, "the Finder did not open it")

        deleted = await http.delete(f"{at}/{film['id']}")
        assert deleted.json()["data"] == {"id": film["id"], "back_for_s": 10.0}
        assert (await http.get(at)).json()["data"]["recordings"] == []
        # Another page still shows it, and is told that it is not there.
        for asked in (http.delete(f"{at}/{film['id']}"), http.post(f"{at}/{film['id']}/show")):
            gone = await asked
            assert (gone.status_code, gone.json()["detail"]) == (404, "it is not there any more")
        assert (await http.post(f"{at}/{film['id']}/back")).json()["ok"]
        assert [one["id"] for one in (await http.get(at)).json()["data"]["recordings"]] == [film["id"]]
        late = await http.post(f"{at}/{film['id']}/back")
        assert late.status_code == 404 and "that was a while ago" in late.json()["detail"]
    monkeypatch.setattr(recording_routes.sys, "platform", "linux")
    site.runtime.recordings = Recordings(FakeRenderer(missing="no helper"), folder_for=lambda config: folder)
    async with site.http() as http:
        assert (await http.get(at)).json()["data"]["offers"] == ["delete"]


async def test_a_recording_still_being_made_is_not_deleted_halfway(tmp_path: Path) -> None:
    begun, go = asyncio.Event(), asyncio.Event()

    class Slow(FakeRenderer):
        async def render(self, job: Any, config: Any) -> Any:
            if ".pr." in job.mp4.name:
                begun.set()
                await go.wait()
            return await super().render(job, config)

    site = served(tmp_path)
    folder = tmp_path / "recordings"
    site.runtime.recordings = Recordings(Slow(), tool_recorder=SimctlRecorder(), folder_for=lambda config: folder)
    at = "/api/v1/scopes/tp-1/recordings"
    async with site.http() as http:
        await site.started()
        await http.post("/api/v1/scopes/tp-1/recording", json={"also": "pr"})
        stopping = asyncio.create_task(http.delete("/api/v1/scopes/tp-1/recording"))
        await begun.wait()
        [making] = (await http.get(at)).json()["data"]["finishing"]
        early = await http.delete(f"{at}/{making['id']}")
        assert (early.status_code, early.json()["detail"]) == (409, "it is still being made; it is there in a moment")
        go.set()
        film = (await stopping).json()["data"]["recording"]
        assert all((folder / file["name"]).exists() for file in film["files"]) and len(film["files"]) == 2
        assert (await http.delete(f"{at}/{film['id']}")).json()["ok"]


async def test_a_person_is_told_when_a_film_cannot_be_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = served(tmp_path)
    folder = tmp_path / "recordings"
    recorder = SimctlRecorder()
    site.runtime.recordings = Recordings(FakeRenderer(), tool_recorder=recorder, folder_for=lambda config: folder)
    async with site.http() as http:
        await site.started()
        await http.post("/api/v1/scopes/tp-1/recording", json={})
        film = (await http.delete("/api/v1/scopes/tp-1/recording")).json()["data"]["recording"]
        at = f"/api/v1/scopes/tp-1/recordings/{film['id']}"

        def stuck(path: Path, target: Path) -> Path:
            raise PermissionError(1, "Operation not permitted")

        with monkeypatch.context() as locked:
            locked.setattr(Path, "rename", stuck)
            refused = await http.delete(at)
        assert (refused.status_code, refused.json()["detail"]) == (
            409,
            "it could not be deleted: Operation not permitted",
        )
        assert (await http.delete(at)).json()["ok"]
        with monkeypatch.context() as locked:
            locked.setattr(Path, "rename", stuck)
            assert (await http.post(f"{at}/back")).status_code == 409
        assert (await http.post(f"{at}/back")).json()["ok"]


async def test_a_person_records_only_what_they_pressed(tmp_path: Path) -> None:
    site = served(tmp_path)
    renderer = FakeRenderer()
    site.runtime.recordings = Recordings(renderer, tool_recorder=SimctlRecorder(), folder_for=lambda c: tmp_path)
    async with site.http() as http:
        await site.started()
        began = await http.post("/api/v1/scopes/tp-1/recording", json={"around": [0.5, 0.5]})
        assert began.status_code == 200, began.json()
        part = began.json()["data"]["recording"]["part"]
        await http.delete("/api/v1/scopes/tp-1/recording")
        [job] = renderer.jobs
        assert job.crop is not None and job.crop[0] <= 0.5 <= job.crop[0] + job.crop[2]
        assert job.crop[2] * job.crop[3] < 1
        assert tuple(part.values()) == job.crop
        nothing = await http.post("/api/v1/scopes/tp-1/recording", json={"around": [0.001, 0.999]})
        assert nothing.status_code == 409 and "press something else" in nothing.json()["detail"]
        assert (await http.post("/api/v1/scopes/tp-1/recording", json={"around": [2, 0]})).status_code == 422


async def test_a_person_records_for_a_pull_request_with_a_preset_or_a_width(tmp_path: Path) -> None:
    site = served(tmp_path)
    renderer = FakeRenderer()
    site.runtime.recordings = Recordings(renderer, tool_recorder=SimctlRecorder(), folder_for=lambda c: tmp_path)
    async with site.http() as http:
        await site.started()
        for asked in ({"preset": "pr"}, {"width": 600, "quality": "medium", "fps": 60}):
            assert (await http.post("/api/v1/scopes/tp-1/recording", json=asked)).status_code == 200
            await http.delete("/api/v1/scopes/tp-1/recording")
        for wrong in ({"width": 100}, {"quality": "best"}, {"preset": "slack"}, {"also": "slack"}, {"fps": 24}):
            assert (await http.post("/api/v1/scopes/tp-1/recording", json=wrong)).status_code == 422
        assert (await http.post("/api/v1/scopes/tp-1/recording", json={"also": "pr"})).status_code == 200
        kept = (await http.delete("/api/v1/scopes/tp-1/recording")).json()["data"]["recording"]
    pr, own, whole, copy = renderer.jobs
    assert (pr.mp4_width, pr.mp4_quality, pr.codec) == (450, "medium", "h264")
    assert (own.mp4_width, own.mp4_quality, own.mp4_fps, pr.mp4_fps) == (600, "medium", 60, 30)
    assert (whole.mp4_width, copy.mp4_width) == (0, 450) and kept["files"][-1]["name"].endswith(".pr.mp4")


async def no_limit_wait(delay: float) -> None:
    return None


async def test_a_person_names_a_recording_says_how_long_it_runs_and_stops_one_that_stopped_by_itself(
    tmp_path: Path,
) -> None:
    site = served(tmp_path)
    renderer = FakeRenderer()
    site.runtime.recordings = Recordings(
        renderer, tool_recorder=SimctlRecorder(), folder_for=lambda c: tmp_path, sleep=no_limit_wait
    )
    async with site.http() as http:
        await site.started()
        instance = site.runtime.manager.instance(scope())
        assert instance is not None
        for wrong in ({"max_seconds": 4}, {"max_seconds": 3601}, {"label": ""}, {"label": "x" * 65}):
            assert (await http.post("/api/v1/scopes/tp-1/recording", json=wrong)).status_code == 422
        asked = {"max_seconds": 3600, "label": "Firmware update"}
        began = (await http.post("/api/v1/scopes/tp-1/recording", json=asked)).json()["data"]["recording"]
        assert began["max_ms"] == 3_600_000 and began["id"].endswith("-firmware-update")
        run = instance.recording
        assert run is not None and not isinstance(run, str) and run.watchdog is not None
        await run.watchdog
        listed = (await http.get("/api/v1/scopes/tp-1/recordings")).json()["data"]
        assert listed["recording"] is None and isinstance(listed["finishing"], list)
        answer = (await http.delete("/api/v1/scopes/tp-1/recording")).json()["data"]
        assert answer["stopped_by_itself"] and not answer["rendering"] and answer["recording"]["id"] == began["id"]
        again = await http.delete("/api/v1/scopes/tp-1/recording")
        assert again.status_code == 409 and again.json()["detail"] == "nothing is being recorded"


async def test_a_person_can_capture_a_running_scope_without_touching_it(tmp_path: Path) -> None:
    site = served(tmp_path)
    async with site.http() as http:
        route = "/api/v1/scopes/tp-1/capture"
        assert (await http.get(route)).status_code == 409
        await site.started()
        capture = await http.get(route)
        assert capture.status_code == 200, capture.text
        assert capture.json()["data"]["image"].startswith("data:image/jpeg;base64,")
        assert isinstance(capture.json()["data"]["views"], list)


async def test_a_person_changes_how_the_device_looks_as_an_agent_would(tmp_path: Path) -> None:
    site = served(tmp_path)
    route = "/api/v1/scopes/tp-1/device/settings"
    async with site.http() as http:
        idle = await http.post(route, json={"action": "text_size", "size": "large"})
        assert idle.status_code == 409 and "not running" in idle.json()["detail"]
        await site.started()
        changed = await http.post(route, json={"action": "text_size", "size": "extra-large"})
        assert changed.json() == {"ok": True, "data": {"said": "text size extra-large"}}
        instance = site.runtime.manager.instance(scope())
        assert (
            instance is not None and ("simctl", "ui", instance.udid, "content_size", "extra-large") in site.rig.argv()
        )
        unknown = await http.post(route, json={"action": "shake"})
        assert unknown.status_code == 400 and unknown.json()["detail"].startswith("action is one of appearance")
        wrong = await http.post(route, json={"action": "text_size", "size": "huge"})
        assert wrong.status_code == 400 and "text_size takes a size" in wrong.json()["detail"]
        site.rig.xcrun.on("simctl", "ui", rc=1, err="the device is shutting down")
        failed = await http.post(route, json={"action": "contrast", "on": True})
        assert failed.status_code == 502 and "shutting down" in failed.json()["detail"]
        instance.capabilities = instance.capabilities - {Capability.LOCATION}
        placed = await http.post(route, json={"action": "location", "latitude": 50.45, "longitude": 30.52})
        assert placed.status_code == 409 and "cannot change its location here" in placed.json()["detail"]
        assert (await http.post(route, json={"action": ""})).status_code == 422


async def test_a_person_asks_how_touch_stands_and_sets_it_up_only_for_a_real_device(tmp_path: Path) -> None:
    site = served(tmp_path)
    route = "/api/v1/scopes/tp-1/device/touch"
    async with site.http() as http:
        await site.started()
        status = await http.get(route)
        assert status.json() == {
            "ok": True,
            "data": {"state": "not_needed", "message": "", "team": None, "team_from": None, "last_error": None},
        }
        refused = await http.post(route)
        assert refused.status_code == 409 and "for a real device" in refused.json()["detail"]


# -- a tab of its own device -----------------------------------------------------------------------------------------


async def until_closed(ws: AsgiSocket) -> tuple[int, str] | None:
    """Read what the app sends until it closes the socket, and how it closed it."""
    while (await ws.next())["type"] != "websocket.close":
        pass
    return ws.closed


async def test_a_tab_names_a_device_of_the_scope_and_gets_its_screen_beside_the_scopes_own(tmp_path: Path) -> None:
    site = served(tmp_path)
    manager = site.runtime.manager
    manager.directory.memory.choose(scope(), False, BOOTED_UDID)
    await site.started()
    route = "/api/v1/scopes/tp-1"
    pinned = {"udid": PRO_MAX_UDID}
    async with site.http() as http:
        assert (await http.get(route)).json()["data"]["default_udid"] == BOOTED_UDID
        started = (await http.post(route, params=pinned)).json()["data"]
        assert started["device"]["udid"] == PRO_MAX_UDID and started["default_udid"] == BOOTED_UDID
        chosen = manager.instance(scope(), PRO_MAX_UDID)
        assert chosen is not None and chosen.task is not None
        await chosen.task
        default = manager.instance(scope())
        assert default is not None and default.udid == BOOTED_UDID, "the scope's own device stays its own"
        async with site.screen(started["ticket"]) as ws:
            assert await ws.accepted() and (await ws.text())["type"] == "hello"
            await ws.say({"type": "hello", "v": 1, "encodings": ["jpeg"]})
            assert await ws.text() == {"type": "stream", "encoding": "jpeg"}
            assert (await ws.text())["udid"] == PRO_MAX_UDID
        status = (await http.get(route, params=pinned)).json()["data"]
        assert status["device"]["udid"] == PRO_MAX_UDID and status["default_udid"] == BOOTED_UDID
        assert (await http.get(route + "/capture", params=pinned)).status_code == 200
        changed = await http.post(
            route + "/device/settings", params=pinned, json={"action": "text_size", "size": "large"}
        )
        assert changed.status_code == 200 and ("simctl", "ui", PRO_MAX_UDID, "content_size", "large") in site.rig.argv()
        assert (await http.get(route + "/device/touch", params=pinned)).json()["data"]["state"] == "not_needed"
        refused = await http.post(route + "/device/touch", params=pinned)
        assert refused.status_code == 409 and "for a real device" in refused.json()["detail"]
        assert (await http.get(route + "/recordings", params=pinned)).json()["data"]["recording"] is None
        idle = await http.delete(route + "/recording", params=pinned)
        assert idle.status_code == 409 and idle.json()["detail"] == "nothing is being recorded"
        # A device the scope could use, not running yet, is asked about as it stands.
        small = (await http.get(route, params={"udid": SMALL_UDID})).json()["data"]
        assert small["device"] is None and small["default_udid"] == BOOTED_UDID
        stopped = await http.delete(route, params=pinned)
        assert stopped.json()["data"] == {"stopped": True, "shut_down": False, "kind": "simulator"}
        assert manager.instance(scope(), PRO_MAX_UDID) is None and manager.instance(scope()) is default
        busy = await http.post(route + "/recording", params=pinned, json={})
        assert busy.status_code == 409 and "not running" in busy.json()["detail"]


async def test_a_udid_that_is_none_of_the_scopes_devices_is_not_found(tmp_path: Path) -> None:
    site = served(tmp_path)
    route = "/api/v1/scopes/tp-1"
    unknown = {"udid": UNKNOWN_UDID}
    gone = {"detail": "That simulator does not exist on this Mac."}
    async with site.http() as http:
        for answer in (
            await http.get(route, params=unknown),
            await http.post(route, params=unknown),
            await http.delete(route, params=unknown),
            await http.get(route + "/capture", params=unknown),
            await http.post(route + "/device/settings", params=unknown, json={"action": "contrast", "on": True}),
            await http.get(route + "/device/touch", params=unknown),
            await http.post(route + "/recording", params=unknown, json={}),
            await http.get(route + "/recordings", params=unknown),
            await http.get(route, params={"udid": "not-a-device"}),
        ):
            assert (answer.status_code, answer.json()) == (404, gone)
        assert (await http.get(route, params={"udid": ""})).status_code == 422
        assert (await http.get(route, params={"udid": "x" * 65})).status_code == 422
        site.rig.config.set(enabled=False)
        off = await http.get(route, params={"udid": SMALL_UDID})
        assert off.status_code == 409 and "off for this project" in off.json()["detail"]


async def test_a_persons_pick_restarts_the_tabs_that_follow_the_scope_and_leaves_a_tab_on_its_own_device(
    tmp_path: Path,
) -> None:
    site = served(tmp_path)
    manager = site.runtime.manager
    manager.directory.memory.choose(scope(), False, BOOTED_UDID)
    following = await site.started()
    async with site.http() as http:
        pinned = (await http.post("/api/v1/scopes/tp-1", params={"udid": PRO_MAX_UDID})).json()["data"]["ticket"]
        chosen = manager.instance(scope(), PRO_MAX_UDID)
        assert chosen is not None and chosen.task is not None
        await chosen.task
        async with site.screen(following) as tab, site.screen(pinned) as own:
            for ws in (tab, own):
                assert await ws.accepted() and (await ws.text())["type"] == "hello"
            picked = await http.put("/api/v1/scopes/tp-1/device", json={"udid": SMALL_UDID})
            assert picked.json() == {"ok": True, "data": {"udid": SMALL_UDID}}
            assert await until_closed(tab) == (CLOSE_RESTARTING, "the simulator is restarting"), "it comes back"
            assert own.closed is None and chosen.state == "ready", "a tab on a device of its own stays on it"
        assert (await http.get("/api/v1/scopes/tp-1")).json()["data"]["default_udid"] == SMALL_UDID


async def test_the_picker_says_which_of_the_scopes_agents_work_on_each_device(tmp_path: Path) -> None:
    site = served(tmp_path)
    selections = site.runtime.selections
    selections.bind(Caller(scope(), key="agent-1", title="Codex · ticket-123"), BOOTED_UDID)
    selections.bind(Caller(scope(), key="agent-2", title="Claude Code #ab12"), BOOTED_UDID)
    selections.bind(Caller(scope("tp-2"), key="agent-3", title="Elsewhere"), BOOTED_UDID)
    async with site.http() as http:
        devices = (await http.get("/api/v1/scopes/tp-1/devices")).json()["data"]["devices"]
    working = {device["udid"]: device["agents"] for device in devices}
    assert working[BOOTED_UDID] == [
        {"key": "agent-1", "title": "Codex · ticket-123"},
        {"key": "agent-2", "title": "Claude Code #ab12"},
    ], "the scope's own agents only, the first to come first"
    assert working[PRO_MAX_UDID] == []
