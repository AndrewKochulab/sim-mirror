# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror mcp``: SimMirror's tools over stdio for an MCP client, for this project (`mcp.launcher`)."""

from __future__ import annotations

import argparse
import dataclasses
import socket
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sim_mirror._version import __version__
from sim_mirror.cli.context import CliContext
from sim_mirror.config.schema import BY_KEY
from sim_mirror.daemon.lifecycle import LOOPBACK
from sim_mirror.mcp import launcher
from sim_mirror.platform import process
from sim_mirror.storage.app_support import LOG_DIR_ENV, RUN_DIR_ENV

#: The variable that moves the daemon's port (`server.port`).
PORT_ENV = BY_KEY["server_port"].env


def register(commands: Any) -> None:
    command = commands.add_parser("mcp", help="serve the agent tools over stdio, for an MCP client")
    command.add_argument("--scope", help="the scope to drive, instead of this folder's project")
    command.add_argument(
        "--root", action="append", default=[], help="a folder builds and installs may reach; repeatable (default: here)"
    )
    command.add_argument(
        "--label",
        help="name this session for viewers and other agents, such as a ticket (default: SIM_MIRROR_AGENT_LABEL)",
    )
    command.add_argument(
        "--fields",
        action="store_true",
        help="answer every call in fields too (structuredContent), for a client that is a script rather than an agent",
    )
    command.set_defaults(handler=run)


def run(args: argparse.Namespace, ctx: CliContext) -> int:
    roots = [Path(root).expanduser().resolve() for root in args.root] or [ctx.cwd.resolve()]
    side = beside(ctx)
    use = side or ctx
    try:
        return launcher.run(
            ctx.scope(args.scope),
            roots,
            client=use.client(),
            start_daemon=use.start_daemon,
            # A daemon beside another is never replaced: other sessions' versions are what it runs beside.
            retire_daemon=None if side is not None else ctx.retire_daemon,
            env=ctx.env,
            stdin=ctx.stdin,
            stdout=ctx.stdout,
            opener=ctx.opener,
            run_dir=use.state.run_dir(),
            locate_daemon=use.daemon_url,
            label=args.label,
            fields=args.fields,
        )
    finally:
        if side is not None:
            with launcher.starting(side.state.run_dir()):
                launcher.retire_if_unused(side.client(), side.retire_daemon)


def beside(ctx: CliContext) -> CliContext | None:
    """Where this version's daemon runs when the usual one may not serve it, and may not be replaced: the same state,
    settings and device claims, with run and log folders of its own (`launcher.SIDE_FOLDER`) and another port -- the
    one a daemon already there listens on, else a free one. None when the usual daemon does, or nothing runs there."""
    with launcher.starting(ctx.state.run_dir()):
        why = launcher.needs_side(ctx.client())
    if why is None:
        return None
    run_dir = ctx.state.run_dir() / launcher.SIDE_FOLDER
    env = {
        **ctx.env,
        RUN_DIR_ENV: str(run_dir),
        LOG_DIR_ENV: str(ctx.state.log_dir() / launcher.SIDE_FOLDER),
        PORT_ENV: str(_free_port()),
    }
    ctx.complain(f"sim-mirror mcp: {why}; this session uses SimMirror {__version__}'s own daemon beside it")

    async def spawn(argv: Sequence[str], log_path: Path) -> Any:
        return await process.spawn(argv, log_path, env=env)

    return dataclasses.replace(ctx, env=env, spawn=spawn if ctx.spawn is process.spawn else ctx.spawn)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        return int(probe.getsockname()[1])
