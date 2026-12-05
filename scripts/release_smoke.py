# SPDX-License-Identifier: Apache-2.0
"""Install-and-start smoke check of a SimMirror release, as a person installing it today would get it.

A release can break after it shipped: a dependency it allows publishes a version that breaks it, and every fresh
install resolves to that version while the release's own CI, run against its lock file, stayed green. This script
runs a SimMirror -- by default the command after ``--``, such as ``uvx --refresh sim-mirror@latest`` -- in a home of its
own, on a free port, and checks what any install needs, without a device:

1. ``version`` answers;
2. ``serve --detach`` starts the daemon, and its ``/healthz`` answers 200 as SimMirror, at the version installed;
3. ``doctor --json --no-tap`` prints a report that parses, whatever it finds on the machine;
4. ``mcp`` answers an MCP client's ``initialize`` and lists the agent tools, ``sim_device`` among them.

Each step prints ``ok`` or ``FAIL`` with why; any failure exits 1 and prints the end of the daemon's log. The daemon it
started is stopped at the end, by its pid. Nothing outside its own temporary folders is read or written, so it never
touches a SimMirror already running on the machine.

    python scripts/release_smoke.py -- uvx --refresh sim-mirror@latest
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

#: How long the daemon may take to answer its health check after it was started: a first ``uvx`` run installs.
HEALTH_WAIT_S = 120.0
#: How long each command may run.
COMMAND_TIMEOUT_S = 600.0
#: The lines of the daemon's log printed after a failure.
LOG_TAIL = 60
#: The tool every install offers.
REQUIRED_TOOL = "sim_device"


class SmokeFailed(Exception):
    """A step did not do what every install must."""


@dataclass
class Smoke:
    """One run: the SimMirror command, the folders and port it runs with, and what each step said."""

    command: list[str]
    root: Path
    port: int
    said: list[str] = field(default_factory=list)
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run
    fetch: Callable[[str], tuple[int, bytes]] | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic

    @property
    def env(self) -> dict[str, str]:
        env = {key: value for key, value in os.environ.items() if not key.startswith("SIM_MIRROR_")}
        env.update(
            SIM_MIRROR_STATE_DIR=str(self.root / "state"),
            SIM_MIRROR_RUN_DIR=str(self.root / "run"),
            SIM_MIRROR_LOG_DIR=str(self.root / "logs"),
            SIM_MIRROR_CLAIMS_DIR=str(self.root / "claims"),
            SIM_MIRROR_CONFIG=str(self.root / "config.toml"),
        )
        return env

    def sim_mirror(self, *args: str, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
        return self.run(
            [*self.command, *args],
            env=self.env,
            cwd=self.root / "project",
            input=input_text,
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT_S,
            check=False,
        )

    def version(self) -> str:
        done = self.sim_mirror("version")
        if done.returncode != 0:
            raise SmokeFailed(f"`version` exited {done.returncode}: {_last(done.stderr or done.stdout)}")
        first = done.stdout.strip().splitlines()[:1]
        if not first or not first[0].startswith("sim-mirror "):
            raise SmokeFailed(f"`version` printed no version: {_last(done.stdout)}")
        return first[0].split()[1]

    def serve(self) -> None:
        done = self.sim_mirror("serve", "--detach", "--port", str(self.port))
        if done.returncode != 0:
            raise SmokeFailed(f"`serve --detach` exited {done.returncode}: {_last(done.stderr or done.stdout)}")

    def health(self, version: str) -> None:
        url = f"http://127.0.0.1:{self.port}/healthz"
        fetch = self.fetch or _fetch
        started = self.clock()
        last = "nothing answered"
        while self.clock() - started < HEALTH_WAIT_S:
            try:
                status, body = fetch(url)
            except OSError as exc:
                last = f"nothing answered ({exc})"
            else:
                if status != 200:
                    raise SmokeFailed(f"/healthz answered HTTP {status}: {_last(body.decode(errors='replace'))}")
                try:
                    data = json.loads(body)["data"]
                except (ValueError, KeyError, TypeError) as exc:
                    raise SmokeFailed(f"/healthz answered what is not SimMirror's: {exc}") from None
                server = str(data.get("server", ""))
                if server != f"sim-mirror/{version}":
                    raise SmokeFailed(f"/healthz says it is {server!r}, not sim-mirror/{version}")
                return
            self.sleep(0.5)
        raise SmokeFailed(f"/healthz did not answer within {HEALTH_WAIT_S:g}s: {last}")

    def doctor(self) -> None:
        done = self.sim_mirror("doctor", "--json", "--no-tap")
        # 0 passed, 1 a failure, 2 a warning: a machine with no simulator fails checks; only a crash is a broken build.
        if done.returncode not in (0, 1, 2):
            raise SmokeFailed(f"`doctor --json` exited {done.returncode}: {_last(done.stderr or done.stdout)}")
        try:
            report = json.loads(done.stdout)
        except ValueError:
            raise SmokeFailed(
                f"`doctor --json` printed what is not JSON: {_last(done.stdout or done.stderr)}"
            ) from None
        if not isinstance(report, dict) or not isinstance(report.get("checks"), list):
            raise SmokeFailed("`doctor --json` printed no checks")

    def mcp(self) -> int:
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "clientInfo": {"name": "release-smoke"},
                    "capabilities": {},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        done = self.sim_mirror("mcp", input_text="".join(json.dumps(message) + "\n" for message in messages))
        answers: dict[int, dict[str, object]] = {}
        for line in done.stdout.splitlines():
            with contextlib.suppress(ValueError):
                message = json.loads(line)
                if isinstance(message, dict) and isinstance(message.get("id"), int):
                    answers[message["id"]] = message
        listed = answers.get(2, {}).get("result")
        tools = listed.get("tools") if isinstance(listed, dict) else None
        if not isinstance(tools, list):
            raise SmokeFailed(f"`mcp` listed no tools: {_last(done.stderr or done.stdout)}")
        names = {tool.get("name") for tool in tools if isinstance(tool, dict)}
        if REQUIRED_TOOL not in names:
            raise SmokeFailed(f"`mcp` lists {len(names)} tools, without {REQUIRED_TOOL}")
        return len(names)

    def stop(self) -> None:
        """Stop the daemon this run started: by asking it, then by its pid where it is still there."""
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            self.sim_mirror("stop", "--daemon", "--force")
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            pid = int(json.loads((self.root / "run" / "daemon.json").read_text())["pid"])
            os.kill(pid, signal.SIGTERM)

    def log_tail(self) -> list[str]:
        lines: list[str] = []
        for log in sorted((self.root / "logs").glob("*.log")):
            with contextlib.suppress(OSError):
                lines += [f"{log.name}: {line}" for line in log.read_text(errors="replace").splitlines()[-LOG_TAIL:]]
        return lines

    def check(self) -> bool:
        """Every step, in order, each said as it ends; whether all passed."""
        (self.root / "project").mkdir(parents=True, exist_ok=True)
        (self.root / "config.toml").write_text(f"[server]\nport = {self.port}\n")
        try:
            version = self.version()
            self.said.append(f"ok   version: sim-mirror {version}")
            self.serve()
            self.said.append("ok   serve --detach")
            self.health(version)
            self.said.append(f"ok   /healthz: sim-mirror/{version} on port {self.port}")
            self.doctor()
            self.said.append("ok   doctor --json --no-tap: a report that parses")
            self.said.append(f"ok   mcp: {self.mcp()} tools, {REQUIRED_TOOL} among them")
        except SmokeFailed as exc:
            self.said.append(f"FAIL {exc}")
            self.said += self.log_tail()
            return False
        except subprocess.TimeoutExpired as exc:
            self.said.append(f"FAIL `{' '.join(map(str, exc.cmd))}` ran past {exc.timeout:g}s")
            self.said += self.log_tail()
            return False
        finally:
            self.stop()
        return True


def _fetch(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=5) as answer:
            return int(answer.status), answer.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read()


def _last(text: str, lines: int = 8) -> str:
    return " | ".join(text.strip().splitlines()[-lines:]) or "(nothing printed)"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[args.index("--") + 1 :] if "--" in args else ["sim-mirror"]
    if not command:
        print("usage: release_smoke.py [-- COMMAND ...]", file=sys.stderr)
        return 2
    # A short folder: the daemon's sockets live under it, and a socket's path has a length limit.
    root = Path(tempfile.mkdtemp(prefix="smrs-", dir="/tmp" if Path("/tmp").is_dir() else None))
    smoke = Smoke(command, root, free_port())
    try:
        passed = smoke.check()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("\n".join(smoke.said))
    print("release smoke: passed" if passed else "release smoke: FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
