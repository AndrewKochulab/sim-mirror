# SPDX-License-Identifier: Apache-2.0
"""`sim_snapshot`: the screen as short lines with refs, or what changed since the agent last looked."""

from __future__ import annotations

from typing import Any

from sim_mirror.connectors.base import Capability
from sim_mirror.tools.answers import device_fields, screen_fields
from sim_mirror.tools.context import ToolContext, answer, make_tool, ready_device
from sim_mirror.tools.results import Result, ToolRefused

#: The fewest and the most lines a call may ask for: the most is `agent.snapshot_max_elements`' own.
MAX_ELEMENTS = (1, 400)


def _max_elements(args: dict[str, Any], most: int) -> int:
    """How many lines a call asks for, within what its scope lists at most."""
    value = args.get("max_elements", most)
    low, high = MAX_ELEMENTS
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ToolRefused(f"max_elements must be a whole number from {low} to {high}")
    return min(value, most)


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    mode = args.get("mode", "diff")
    if mode not in ("diff", "full"):
        raise ToolRefused("mode is diff or full")
    max_elements = _max_elements(args, ctx.config.snapshot_max_elements)
    instance = await ready_device(ctx)
    before = ctx.actions.seen(instance, ctx.caller)
    said = await ctx.actions.snapshot(instance, ctx.caller, mode=mode, max_elements=max_elements)
    now = ctx.actions.seen(instance, ctx.caller)
    assert now is not None, "a snapshot is remembered as the agent's last look"
    # The whole screen, whatever the mode: a script compares what it wants of it.
    changed = before is None or before.digest != now.digest
    return answer(ctx, said, {"device": device_fields(instance), "changed": changed, "screen": screen_fields(now)})


TOOL = make_tool("sim_snapshot", (Capability.ELEMENT_TREE,), run)
