# SPDX-License-Identifier: Apache-2.0
"""The release smoke check: each step's pass and the failures it exists to catch -- a daemon answering 500, a doctor
that crashes, an MCP server without its tools -- with commands played by a fake, never a real SimMirror."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import release_smoke
from release_smoke import Smoke

VERSION = "9.1.0"
TOOLS = {"jsonrpc": "2.0", "id": 2, "result": {"tools": [{"name": "sim_device"}, {"name": "sim_act"}]}}


class Machine:
    """Plays SimMirror's commands, and its daemon's health check."""

    def __init__(self, **answers: tuple[int, str]) -> None:
        self.answers = {
            "version": (0, f"sim-mirror {VERSION}\nprotocol 1\n"),
            "serve": (0, "started"),
            "doctor": (2, json.dumps({"checks": [{"status": "warn"}]})),
            "mcp": (0, "not json\n" + json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}) + "\n" + json.dumps(TOOLS)),
            "stop": (0, ""),
            **answers,
        }
        self.ran: list[list[str]] = []
        self.health: list[Any] = [OSError("refused"), (200, json.dumps({"data": {"server": f"sim-mirror/{VERSION}"}}))]

    def run(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.ran.append(argv)
        assert kwargs["env"]["SIM_MIRROR_STATE_DIR"].endswith("state")
        answer = self.answers[argv[1]]
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(argv, answer[0], answer[1], "")

    def fetch(self, url: str) -> tuple[int, bytes]:
        answer = self.health.pop(0) if len(self.health) > 1 else self.health[0]
        if isinstance(answer, Exception):
            raise answer
        return answer[0], answer[1].encode()


def smoke(tmp_path: Path, machine: Machine) -> Smoke:
    ticks = iter(range(0, 10_000))
    return Smoke(
        ["sim-mirror"], tmp_path, 7999, run=machine.run, fetch=machine.fetch, sleep=lambda s: None,
        clock=lambda: float(next(ticks)),
    )  # fmt: skip


def test_an_install_that_starts_answers_and_lists_its_tools_passes(tmp_path: Path) -> None:
    machine = Machine()
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "daemon.json").write_text(json.dumps({"pid": 2**22 + 12345}))
    run = smoke(tmp_path, machine)
    assert run.check() is True
    assert run.said == [
        f"ok   version: sim-mirror {VERSION}",
        "ok   serve --detach",
        f"ok   /healthz: sim-mirror/{VERSION} on port 7999",
        "ok   doctor --json --no-tap: a report that parses",
        "ok   mcp: 2 tools, sim_device among them",
    ]
    assert [argv[1] for argv in machine.ran] == ["version", "serve", "doctor", "mcp", "stop"]


@pytest.mark.parametrize(
    ("answers", "health", "said"),
    [
        ({"version": (1, "")}, None, "FAIL `version` exited 1: (nothing printed)"),
        ({"version": (0, "hello")}, None, "FAIL `version` printed no version: hello"),
        ({"serve": (1, "port in use")}, None, "FAIL `serve --detach` exited 1: port in use"),
        ({}, [(500, "Internal Server Error")], "FAIL /healthz answered HTTP 500: Internal Server Error"),
        ({}, [(200, "<html>")], "FAIL /healthz answered what is not SimMirror's"),
        ({}, [(200, json.dumps({"data": {"server": "sim-mirror/1.0"}}))], "FAIL /healthz says it is 'sim-mirror/1.0'"),
        ({}, [OSError("refused")], "FAIL /healthz did not answer within 120s: nothing answered (refused)"),
        ({"doctor": (-11, "")}, None, "FAIL `doctor --json` exited -11"),
        ({"doctor": (0, "Traceback")}, None, "FAIL `doctor --json` printed what is not JSON: Traceback"),
        ({"doctor": (0, "[]")}, None, "FAIL `doctor --json` printed no checks"),
        ({"mcp": (1, "")}, None, "FAIL `mcp` listed no tools: (nothing printed)"),
        ({"mcp": (0, json.dumps({**TOOLS, "result": {"tools": [{"name": "x"}]}}))}, None, "FAIL `mcp` lists 1 tools"),
        (
            {"doctor": subprocess.TimeoutExpired(["sim-mirror", "doctor"], 600)},
            None,
            "FAIL `sim-mirror doctor` ran past 600s",
        ),
    ],
)
def test_each_break_fails_loudly_with_the_daemons_log(
    tmp_path: Path, answers: dict[str, Any], health: list[Any] | None, said: str
) -> None:
    machine = Machine(**answers)
    if health is not None:
        machine.health = health
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "daemon.log").write_text("starting\nTraceback: boom\n")
    run = smoke(tmp_path, machine)
    assert run.check() is False
    failure = next(line for line in run.said if line.startswith("FAIL"))
    assert failure.startswith(said)
    assert run.said[-1] == "daemon.log: Traceback: boom"
    assert machine.ran[-1][1] == "stop"


def test_main_runs_the_command_after_the_dashes_in_a_home_of_its_own(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[list[str]] = []

    def check(self: Smoke) -> bool:
        seen.append(self.command)
        assert self.root.is_dir() and self.port > 0
        self.said.append("ok   all")
        return seen[-1] != ["broken"]

    monkeypatch.setattr(Smoke, "check", check)
    assert release_smoke.main(["--", "uvx", "sim-mirror@latest"]) == 0
    assert release_smoke.main(["--", "broken"]) == 1
    assert release_smoke.main([]) == 0
    assert release_smoke.main(["--"]) == 2
    assert seen == [["uvx", "sim-mirror@latest"], ["broken"], ["sim-mirror"]]
    out = capsys.readouterr().out
    assert "release smoke: passed" in out and "release smoke: FAILED" in out


def test_the_real_fetch_reads_a_status_and_an_error_status(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import urllib.error

    class Answer(io.BytesIO):
        status = 200

    def ok(url: str, timeout: float) -> Answer:
        return Answer(b"{}")

    monkeypatch.setattr(release_smoke.urllib.request, "urlopen", ok)
    assert release_smoke._fetch("http://x") == (200, b"{}")

    def fail(url: str, timeout: float) -> Answer:
        raise urllib.error.HTTPError(url, 500, "boom", {}, io.BytesIO(b"err"))  # type: ignore[arg-type]

    monkeypatch.setattr(release_smoke.urllib.request, "urlopen", fail)
    assert release_smoke._fetch("http://x") == (500, b"err")
    assert release_smoke.free_port() > 0
