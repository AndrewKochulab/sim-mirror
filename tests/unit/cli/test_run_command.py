# SPDX-License-Identifier: Apache-2.0
"""`sim-mirror run` as a build server runs it: the command, the daemon's routes and a device, with no viewer and no
agent -- and each thing it can end with."""

from __future__ import annotations

import asyncio
import io
import json
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request
from tests.unit.cli.test_cli import Terminal
from tests.unit.flows.test_runs import WRONG, Runs, add

from sim_mirror.build.junit import read_results
from sim_mirror.cli import run_command
from sim_mirror.flows import runs as running
from sim_mirror.flows.gather import Gathered
from sim_mirror.server import flow_routes
from sim_mirror.server.flow_routes import create_flow_router
from sim_mirror.testing.daemon import Daemon, Response
from sim_mirror.testing.rig import scope

RUNS = run_command.RUNS


class Served(Daemon):
    """The daemon's routes for runs, answered by the real ones over a device that is not real."""

    def __init__(self, bench: Runs, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__()
        self.loop, self.token = loop, "admin"
        self.app = FastAPI()
        self.before: Callable[[str, str], None] = lambda method, path: None

        def admin(request: Request) -> None:
            if request.headers.get("x-admin") != self.token:
                raise HTTPException(401, "not the admin")

        router = create_flow_router(lambda: bench.runtime, admin, lambda name: scope())
        self.app.include_router(router, prefix=RUNS)

    async def ask(self, method: str, url: str, body: Any = None, *, token: str = "admin") -> httpx.Response:
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", timeout=60) as http:
            return await http.request(method, url, content=body, headers={"x-admin": token})

    def __call__(self, request: urllib.request.Request, timeout: float) -> Response:
        where = request.full_url.split("7466", 1)[1]
        if not where.startswith(RUNS):
            return super().__call__(request, timeout)
        method = request.get_method()
        self.requests.append((method, where, json.loads(request.data) if request.data else None))  # type: ignore[arg-type]
        self.before(method, where)
        asked = asyncio.run_coroutine_threadsafe(self.ask(method, where, request.data), self.loop)
        answer = asked.result(60)
        if answer.status_code != 200:
            raise urllib.error.HTTPError(where, answer.status_code, "no", {}, io.BytesIO(answer.content))  # type: ignore[arg-type]
        return Response(answer.content)


class Server:
    """A build server: a checkout with walkthroughs, and a terminal in it."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        async def forever(*_: object) -> None:
            await asyncio.Event().wait()

        # The clock of the tests runs ahead with each wait: nobody would ever ask in time.
        monkeypatch.setattr(running.FlowRuns, "_watch", forever)
        monkeypatch.setattr(flow_routes, "LOOK_S", 0.001)
        self.bench = Runs(root)
        self.daemon = Served(self.bench, asyncio.get_running_loop())
        self.terminal = Terminal(root, daemon=self.daemon)
        self.write = self.bench.write

    async def run(self, *arguments: str) -> int:
        return await asyncio.to_thread(self.terminal, "run", *arguments)

    @property
    def out(self) -> str:
        return self.terminal.out.getvalue()

    @property
    def err(self) -> str:
        return self.terminal.err.getvalue()


async def test_a_folder_that_passes_ends_with_0_and_leaves_its_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    server.write("a.yaml", add("a"))
    server.write("b.yaml", add("b", "Bread"))
    assert await server.run("walkthroughs", "--results", "out", "--tag", "smoke", "--retry", "1", "--seed", "3") == 0
    lines = server.out.splitlines()
    assert lines[:2] == ["On iPhone 17 Pro", "Add a"] and lines[2].endswith(" s") and "Passed. 3 steps" in server.out
    folder = server.terminal.cwd / "out"
    assert lines[-2:] == ["2 passed", f"Results: {folder}"]
    assert len(read_results([folder / "junit.xml"])) == 2 and len(list((folder / "films").iterdir())) == 2
    assert json.loads((folder / "result.json").read_text("utf-8"))["seed"] == 3


async def test_each_other_way_it_can_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(tmp_path, monkeypatch)
    server.write("good.yaml", add("a"))
    server.write("wrong.yaml", WRONG)
    server.write("bad/bad.yaml", "name: B\nsteps: [{pres: x}]\n")
    assert await server.run("walkthroughs/wrong.yaml", "--no-film") == 1
    assert "Failed: step 1" in server.out and "1 failed" in server.out
    asked = len(server.daemon.requests)
    assert await server.run("walkthroughs") == 2
    assert "bad/bad.yaml, line 2" in server.err and "Nothing was played" in server.err
    assert await server.run("gone.yaml") == 2 and "no file or folder" in server.err
    # What is wrong with a file is told without a daemon.
    assert len(server.daemon.requests) == asked
    assert await server.run("walkthroughs/good.yaml", "--tag", "other", "--json") == 4
    assert json.loads(server.out[server.out.index("{\n") :])["exit_code"] == 4
    assert await server.run("walkthroughs/good.yaml", "--no-film", "--device", "iPhone 1") == 3
    assert "there is no device iPhone 1" in server.out
    server.bench.app.pressed = lambda name: server.bench.instance.touched(server.bench.rig.clock())
    server.bench.app.writing = None
    assert await server.run("walkthroughs/good.yaml", "--no-film") == 4 and "a person touched" in server.out


async def test_what_never_began_leaves_no_earlier_pass_in_the_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    path = server.write("a.yaml", add("a"))
    asked = ("walkthroughs", "--results", "out", "--no-film")
    folder = server.terminal.cwd / "out"

    def left() -> tuple[int, int]:
        suite = ElementTree.parse(folder / "junit.xml").getroot()
        return json.loads((folder / "result.json").read_text("utf-8"))["exit_code"], int(suite.attrib["errors"])

    assert await server.run(*asked) == 0 and left() == (0, 0)
    path.write_text("name: B\nsteps: [{pres: x}]\n", "utf-8")
    assert await server.run(*asked) == 2 and left() == (2, 1)
    path.write_text(add("a"), "utf-8")
    for more, code in (
        (("--tag", "other"), 4),
        (("--scope", "not a scope!"), 4),
    ):
        assert await server.run(*asked) == 0 and left() == (0, 0)
        assert await server.run(*asked, *more) == code and left() == (code, 1)
    assert await server.run(*asked) == 0
    server.bench.rig.config.set(agent_observe=True)
    assert await server.run(*asked) == 4 and left() == (4, 1)
    assert await server.run("gone.yaml", *asked[1:]) == 2 and left() == (2, 1)
    (tmp_path / "a-file").write_text("")
    assert await server.run("gone.yaml", "--results", str(tmp_path / "a-file")) == 2
    assert "the results could not be written" in server.err


async def test_as_json_only_the_result_is_on_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(tmp_path, monkeypatch)
    path = server.write("a.yaml", add("a"))
    assert await server.run(str(path), "--json", "--no-film") == 0, server.err
    found = json.loads(server.out)
    assert found["counts"]["passed"] == 1 and Path(found["folder"]).is_dir() and "Passed. 3 steps" in server.err


async def test_a_secret_comes_from_its_own_variable_and_nothing_else_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    text = add("s").replace('see: {text: "Milk"}', "see: {button: New note}")
    path = server.write("s.yaml", text.replace('text: "Milk"', "text: {secret: WORD}"))
    server.terminal.env.update({"WORD": "not this one", "WALKTHROUGH_SECRET_OTHER": "nor this"})
    assert await server.run(str(path), "--no-film") == 4
    assert "WALKTHROUGH_SECRET_WORD does not say it" in server.err
    server.bench.app.writing = None
    server.terminal.env["WALKTHROUGH_SECRET_WORD"] = "swordfish-77"
    assert await server.run(str(path), "--no-film") == 0
    begun = [body["secrets"] for method, _, body in server.daemon.requests if method == "POST" and "secrets" in body]
    assert begun == [{}, {"WORD": "swordfish-77"}] and "swordfish" not in server.out + server.err


async def test_observe_mode_and_a_daemon_that_is_not_there_are_not_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", add("a")))
    server.bench.rig.config.set(agent_observe=True)
    assert await server.run(path, "--no-film") == 4 and "--confirm" in server.err
    assert await server.run(path, "--no-film", "--confirm") == 0
    assert await server.run(path, "--scope", "not a scope!") == 4


async def test_ctrl_c_ends_the_run_and_waits_until_the_device_is_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", WRONG.replace("1s", "10m")))
    pressed: list[str] = []

    def before(method: str, where: str) -> None:
        if method == "GET" and not pressed:
            pressed.append(where)
            raise KeyboardInterrupt

    server.daemon.before = before
    assert await server.run(path, "--no-film") == 4
    assert "stopping" in server.err and "1 not judged" in server.out
    assert [method for method, where, _ in server.daemon.requests if where.startswith(RUNS)][:3] == [
        "POST",
        "GET",
        "DELETE",
    ]
    assert server.bench.instance.driver is None


async def test_ctrl_c_while_the_run_begins_ends_it_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", WRONG.replace("1s", "10m")))

    class Pressed(ThreadPoolExecutor):
        """Ctrl-C comes while the question that begins the run is on its way."""

        def submit(self, *given: Any, **more: Any) -> Any:
            asked, waited = super().submit(*given, **more), iter((KeyboardInterrupt,))
            answer = asked.result

            def result() -> Any:
                for pressed in waited:
                    raise pressed
                return answer()

            return SimpleNamespace(result=result)

    monkeypatch.setattr(run_command, "ThreadPoolExecutor", Pressed)
    assert await server.run(path, "--no-film") == 4 and "stopping" in server.err
    assert [method for method, where, _ in server.daemon.requests if where.startswith(RUNS)][:2] == ["POST", "DELETE"]
    assert server.bench.instance.driver is None


async def test_results_that_were_lost_are_said_and_never_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", add("a")))

    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("sim_mirror.flows.results.write_atomic", full)
    assert await server.run(path, "--no-film") == 4 and "No space left" in server.err


async def test_the_routes_are_the_admin_s_alone_and_say_what_is_wrong_without_repeating_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(tmp_path, monkeypatch)
    path, ask = str(server.write("a.yaml", add("a"))), server.daemon.ask
    good = {"scope": "notes", "path": path}
    for method, where in (("POST", RUNS), ("GET", f"{RUNS}/w1"), ("DELETE", f"{RUNS}/w1")):
        assert (await ask(method, where, json.dumps(good), token="someone")).status_code == 401
    assert (await ask("GET", f"{RUNS}/w1")).status_code == 404
    for body in ("no json", "[]", "x" * (flow_routes.BODY_MAX + 1)):
        assert (await ask("POST", RUNS, body)).status_code == 400
    wrong: list[dict[str, Any]] = [
        {"path": ""}, {"path": "a.yaml"}, {"path": 3}, {"within": "here"}, {"results": "a\0"}, {"tags": "smoke"},
        {"tags": [1]}, {"seed": True}, {"seed": -1}, {"retry": 99}, {"film": "no"}, {"secrets": ["swordfish"]},
        {"secrets": {"WORD": 77}}, {"device": 1}, {"open_links": True},
    ]  # fmt: skip
    for one in wrong:
        answer = await ask("POST", RUNS, json.dumps({**good, **one}))
        [name] = one
        assert answer.status_code == 400 and answer.json()["detail"].startswith(f"{name} must be"), one
        assert "swordfish" not in answer.text and "77" not in answer.text
    (tmp_path / "file").write_text("")
    answer = await ask("POST", RUNS, json.dumps({**good, "results": str(tmp_path / "file" / "results")}))
    assert answer.status_code == 409 and "cannot be written" in answer.text


async def test_a_daemon_that_finds_a_fault_the_command_did_not_see_is_believed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The file was changed between the two looks.
    server = Server(tmp_path, monkeypatch)
    path = server.write("a.yaml", "name: B\nsteps: [{pres: x}]\n")
    monkeypatch.setattr(run_command, "gather", lambda *_, **__: Gathered(path.parent))
    assert await server.run(str(path)) == 2 and "nothing was played" in server.out


async def test_a_yes_to_links_names_their_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", add("a")))
    assert await server.run(path, "--no-film", "--open-links", "Notes:", "--open-links", "tel") == 0
    [run] = server.bench.runtime.walkthroughs.of(scope())
    assert run.order.open_links == {"notes", "tel"}
    with pytest.raises(SystemExit):
        server.terminal("run", path, "--open-links", "tel:1")
    assert "kinds of links" in capsys.readouterr().err


async def test_a_daemon_that_goes_away_meanwhile_is_not_judged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    server = Server(tmp_path, monkeypatch)
    path = str(server.write("a.yaml", WRONG.replace("1s", "10m")))

    def before(method: str, where: str) -> None:
        if method == "GET" and where.startswith(RUNS):
            raise urllib.error.URLError("refused")

    server.daemon.before = before
    assert await server.run(path, "--no-film", "--results", "out") == 4 and "sim-mirror: " in server.err
    # The run still writes there, so the command leaves what it finds: no pass.
    assert int(ElementTree.parse(server.terminal.cwd / "out/junit.xml").getroot().attrib["errors"]) == 1
    await server.bench.runtime.walkthroughs.shutdown()


@pytest.mark.parametrize("wrong", [("--retry", "9"), ("--retry", "x"), ("--seed", "-1")])
def test_numbers_out_of_bounds_are_refused(tmp_path: Path, wrong: tuple[str, str], capsys: Any) -> None:
    with pytest.raises(SystemExit):
        Terminal(tmp_path)("run", "a.yaml", *wrong)
    assert "a whole number from" in capsys.readouterr().err
