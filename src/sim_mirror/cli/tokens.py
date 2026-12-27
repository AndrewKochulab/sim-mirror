# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror token``: make, renew, list and revoke the daemon's scoped tokens.

The command reads the token file directly -- it runs as the person who installed SimMirror -- and the daemon reads it
on every request, so a revoked token stops working at once. A new token is printed once, on stdout, and never again.

``token renew`` puts a new token in the place of one: the client stays who it was, with its id, what was recorded for it
and the tokens it made. A token made anew is somebody else, also under the same name.

A ``host`` token is for an application sharing the daemon: ``--scope 'notes:*'`` gives it the scopes whose ids start
``notes:``, and ``--root`` the folders its agents may reach. Revoking it revokes every token it made.
What it recorded stays, and ``token recordings`` gives it to another host.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from sim_mirror.cli.context import CliContext
from sim_mirror.core.host_folders import host_folder, host_named
from sim_mirror.core.recordings import default_folder
from sim_mirror.daemon.app import SERVER_SCOPE
from sim_mirror.daemon.folders import hand_over, kept_by
from sim_mirror.daemon.tokens import KINDS, TokenRecord
from sim_mirror.mcp.launcher import DaemonUnavailable

#: What stands for the recordings of when all hosts had one folder.
SHARED = "shared"


def register(commands: Any) -> None:
    command = commands.add_parser("token", help="make, renew, list or revoke the daemon's scoped tokens")
    actions = command.add_subparsers(dest="action", metavar="ACTION", required=True)
    making = actions.add_parser("create", help="make a token; it is printed only this once")
    making.add_argument("--kind", choices=KINDS, required=True)
    making.add_argument(
        "--scope",
        action="append",
        required=True,
        help="a scope id, a namespace such as notes:*, or * for all; repeatable",
    )
    making.add_argument("--label", default="", help="what the token is for")
    making.add_argument(
        "--root", action="append", default=[], help="a folder an agent or host token may reach; repeatable"
    )
    actions.add_parser("list", help="list the scoped tokens")
    renewing = actions.add_parser("renew", help="replace a token with a new one; its client keeps all it has")
    renewing.add_argument("id")
    giving = actions.add_parser("recordings", help="give a host recordings that are not its own yet")
    giving.add_argument("id", help="the host's id")
    giving.add_argument(
        "--from",
        dest="source",
        required=True,
        metavar="ID",
        help=f"the id of a revoked host, for what it kept; or {SHARED}, to see those of when all hosts had one folder",
    )
    giving.add_argument("--yes", action="store_true", help="also when the two hosts have different namespaces")
    revoking = actions.add_parser("revoke", help="stop accepting a token")
    revoking.add_argument("id")
    command.set_defaults(handler=run)


def run(args: argparse.Namespace, ctx: CliContext) -> int:
    actions = {"create": create, "renew": renew, "list": show, "recordings": give_recordings, "revoke": revoke}
    return actions[args.action](args, ctx)


def create(args: argparse.Namespace, ctx: CliContext) -> int:
    roots = [str(Path(root).expanduser().resolve()) for root in args.root]
    record, token = ctx.tokens().create(args.kind, args.scope, label=args.label, roots=roots)
    ctx.say(token)
    ctx.complain(f"made {record.kind} token {record.id} for {', '.join(record.scopes)}; it is shown only this once")
    for name, earlier in left_by_earlier(record, folder_of(ctx)):
        ctx.complain(
            f"an earlier host of {name} left recordings, which this one does not see; if it is the same application, "
            f"give them to it with `sim-mirror token recordings {record.id} --from {earlier}`"
        )
    return 0


def renew(args: argparse.Namespace, ctx: CliContext) -> int:
    renewed = ctx.tokens().renew(args.id)
    if renewed is None:
        return unknown(args.id, ctx)
    record, token = renewed
    ctx.say(token)
    ctx.complain(f"renewed {record.kind} token {record.id}; the one before is accepted no more, and this is shown once")
    if record.kind == "host":
        made, pages = len(ctx.tokens().made_by(record)), pages_of(record, ctx)
        ctx.complain(
            f"what was made with it goes on: {counted(made, 'token')} and {pages}. If somebody else had it, end them "
            f"all with `sim-mirror token revoke {record.id}`, and make a new host"
        )
    return 0


def show(_args: argparse.Namespace, ctx: CliContext) -> int:
    records = ctx.tokens().records()
    if not records:
        ctx.say("no scoped tokens")
    for record in records:
        label = f"  {record.label}" if record.label else ""
        maker = f"  (made by host {record.host})" if record.host else ""
        ctx.say(f"{record.id}  {record.kind}  {', '.join(record.scopes)}{label}{maker}")
    return 0


def give_recordings(args: argparse.Namespace, ctx: CliContext) -> int:
    """Give a host what a revoked one kept, or the sight of what was recorded while all hosts had one folder."""
    store = ctx.tokens()
    host = store.find(args.id)
    if host is None or host.kind != "host":
        ctx.complain(f"there is no host {args.id}")
        return 1
    if args.source == SHARED:
        store.show_shared(host.id)
        ctx.say(f"{host.id} sees the films of when all hosts had one folder")
        return 0
    if store.find(args.source) is not None:
        ctx.complain(f"{args.source} is not revoked: what it recorded is its own")
        return 1
    earlier = next((name for name, left in left_in(folder_of(ctx)) if left == args.source), None)
    if earlier is None:
        ctx.complain(f"no revoked host {args.source} left recordings in {folder_of(ctx)}")
        return 1
    of, to = f"{earlier} ({args.source})", f"{', '.join(host.namespaces)} ({host.id})"
    if earlier not in host.namespaces and not args.yes:
        ctx.complain(f"what {of} recorded would go to {to}, which has another name; add --yes if that is meant")
        return 1
    moved = hand_over(folder_of(ctx), args.source, host)
    ctx.say(f"gave {to} what {of} recorded: {counted(moved, 'file')}")
    return 0


def revoke(args: argparse.Namespace, ctx: CliContext) -> int:
    store = ctx.tokens()
    record = store.find(args.id)
    if record is None:
        return unknown(args.id, ctx)
    made = [each.id for each in store.records() if each.host == args.id]
    # A daemon that runs also lets go of the devices the token's client has on its screens.
    ctx.client().revoke(args.id)
    store.revoke(args.id)
    also = f", and the tokens it made: {', '.join(made)}" if made else ""
    ctx.say(f"revoked {args.id}{also}")
    if record.kind == "host" and (folder_of(ctx) / host_folder(record.namespaces[0], record.id)).is_dir():
        ctx.complain(
            "what it recorded is kept, and is on this Mac's own pages. A new token for the same application does not "
            "bring it back by itself; `sim-mirror token renew`, instead of revoking, leaves an application all it has"
        )
    return 0


def unknown(token_id: str, ctx: CliContext) -> int:
    ctx.complain(f"there is no token {token_id}")
    return 1


def folder_of(ctx: CliContext) -> Path:
    """Where the daemon keeps recordings."""
    return default_folder(ctx.config().get(SERVER_SCOPE))


def left_by_earlier(record: TokenRecord, folder: Path) -> list[tuple[str, str]]:
    """The hosts before this one that had its name and left recordings: each one's name and id."""
    left = left_in(folder)
    return [(name, earlier) for name, earlier in left if name in record.namespaces and earlier != record.id]


def left_in(folder: Path) -> list[tuple[str, str]]:
    """Each host with recordings in the folder, by its name and id."""
    return [host for one in kept_by(folder) if any(one.iterdir()) and (host := host_named(one)) is not None]


def pages_of(host: TokenRecord, ctx: CliContext) -> str:
    """The pages of a host that are let in, counted where the daemon answers: it alone knows of them."""
    try:
        return counted(ctx.client().get(f"/api/v1/admin/tokens/{host.id}/pages")["pages"], "page")
    except DaemonUnavailable:
        return "the pages it let in"


def counted(count: int, one: str) -> str:
    return f"{count} {one}{'' if count == 1 else 's'}"
