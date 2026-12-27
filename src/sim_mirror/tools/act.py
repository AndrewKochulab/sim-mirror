# SPDX-License-Identifier: Apache-2.0
"""`sim_act`: a batch of steps played on the device, answered step by step and with what changed on screen -- and, when
a step failed because the device was shut down outside SimMirror, saying so.

In a scope in observe mode (``agent.observe``), a step that would tap, long-press or type into an element that reads
like it changes something -- or swipe a list row sideways, drop onto such an element, or press return on a screen with
one -- is refused (`core.refusals.ObserveGuard`) unless this call says ``confirm: true``, which counts for this call
alone.

A call whose step failed, or whose wait was not met -- it gave up, could not read the screen, or was asked for wrongly
-- is an error, though the steps before stay played and the answer says which. ``allow_stale: true`` touches refs as
the agent's last snapshot has them, without reading the screen again when it may have changed out of sight
(`core.actions`). ``steal`` is read by the runtime, before the call gets here (`core.drivers`).

``timeline`` adds, under the steps, what the app logged, crashed with or printed to a web console while each ran
(`core.timeline`).
"""

from __future__ import annotations

import base64
import time
from collections.abc import Sequence
from typing import Any

from sim_mirror.connectors.base import Capability
from sim_mirror.core.pressed import Pressed
from sim_mirror.core.refusals import ObserveGuard
from sim_mirror.core.timeline import Asked, asked, timeline
from sim_mirror.tools.answers import acted_fields
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device
from sim_mirror.tools.results import SHUT_DOWN, Result, ToolRefused, text
from sim_mirror.validation import Invalid
from sim_mirror.web.console import watch_console


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    snapshot = args.get("snapshot", "diff")
    if snapshot not in ("diff", "full", "none"):
        raise ToolRefused("snapshot is diff, full or none")
    confirmed = flag_arg(args.get("confirm"), "confirm")
    guard = ObserveGuard.of(
        ctx.config.agent_observe,
        ctx.config.agent_observe_words,
        confirmed=confirmed,
        languages=ctx.config.agent_observe_languages,
    )
    allow_stale = flag_arg(args.get("allow_stale"), "allow_stale")
    wanted = timeline_arg(args.get("timeline"))
    instance = await ready_device(ctx)
    if wanted is not None:
        await watch_console(ctx.actions.web, instance)
    started = time.time()
    acted = await ctx.actions.perform(
        instance,
        ctx.caller,
        args.get("steps"),
        wait=args.get("wait"),
        snapshot=snapshot,
        cursor=ctx.config.agent_cursor,
        lead_ms=ctx.config.cursor_lead_ms,
        max_elements=ctx.config.snapshot_max_elements,
        guard=guard,
        allow_stale=allow_stale,
    )
    answer = acted.text
    if wanted is not None:
        starts = [started + mark for mark in acted.marks]
        lines = await timeline(instance, ctx.manager.control(instance), wanted, started, starts)
        answer += "\n" + "\n".join(lines)
    if acted.failed and await ctx.manager.gone(ctx.scope, ctx.udid):
        answer += "\n" + SHUT_DOWN
    data: dict[str, Any] = {
        "completed_steps": acted.completed_steps,
        "failed_step": acted.failed_step,
        # A connector can fail after delivering part of a gesture; never promise replay is safe.
        "failed_step_may_have_run": acted.failed,
        "wait_met": None if args.get("wait") is None or acted.failed else not acted.unmet,
    }
    if ctx.fields:
        data |= acted_fields(acted)
    if acted.pressed:
        data["pressed"] = [held.to_json() for held in acted.pressed]
    result = text(answer, error=acted.failed or acted.unmet, data=data)
    result["content"].extend(pressed_blocks(acted.pressed))
    return result


def pressed_blocks(shown: Sequence[Pressed]) -> list[dict[str, Any]]:
    """Each pressed-state step's pictures, as image blocks: each pressed picture, then the element at rest beside it
    pressed. A step that captured nothing adds none."""
    blocks: list[dict[str, Any]] = []
    for held in shown:
        for picture in held.pictures:
            blocks.append(_image(picture.jpeg, "image/jpeg"))
        if held.comparison is not None:
            blocks.append(_image(held.comparison, "image/png"))
    return blocks


def _image(data: bytes, mime: str) -> dict[str, Any]:
    return {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": mime}


def timeline_arg(value: object) -> Asked | None:
    """A call's ``timeline``, checked before anything plays."""
    try:
        return asked(value)
    except Invalid as exc:
        raise ToolRefused(f"no step was played: {exc}") from None


TOOL = make_tool("sim_act", (Capability.INPUT_TOUCH,), run)
