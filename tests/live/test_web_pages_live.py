# SPDX-License-Identifier: Apache-2.0
"""An app made of web pages on a real, booted simulator: never run by CI or `make test`, only by `make live`.

    cd examples/web-view-app && ./build.sh
    xcrun simctl install <booted UDID> build/WebViewApp.app
    xcrun simctl launch <booted UDID> dev.simmirror.example.webview
    SIM_MIRROR_LIVE_UDID=<booted UDID> SIM_MIRROR_LIVE_WEB=1 make live

The sample must be in front, and its keyboard shown on the screen (I/O > Keyboard > Connect Hardware Keyboard off in
Simulator). Nothing here installs, launches or starts anything. What `sim_act` presses by name is found as it finds it:
its page's elements, placed on the screen, then the same once the keyboard is up.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
from tests.live.test_native_live import UDID, config, connector

from sim_mirror.config.model import SimConfig
from sim_mirror.connectors.base import HidEvent
from sim_mirror.connectors.native.connector import NativeConnector
from sim_mirror.core import find, gestures
from sim_mirror.core.things import Spot, things
from sim_mirror.flows.driver import FlowThing
from sim_mirror.flows.model import Target
from sim_mirror.perception.readers import ONLY_THE_KEYBOARD, DocumentReader, compose
from sim_mirror.platform.simctl import Simctl
from sim_mirror.web.content import Device, WebContent
from sim_mirror.web.reader import WebContentReader

__all__ = ["config", "connector"]

pytestmark = [
    pytest.mark.live,
    pytest.mark.allow_subprocess,
    pytest.mark.skipif(
        not UDID or not os.environ.get("SIM_MIRROR_LIVE_WEB"),
        reason="SIM_MIRROR_LIVE_UDID names no booted simulator, or SIM_MIRROR_LIVE_WEB does not say the sample is open",
    ),
]


async def pressed(x: float, y: float) -> AsyncIterator[HidEvent]:
    began = 0.0
    for at, event in gestures.tap(x, y):
        await asyncio.sleep(at - began)
        began = at
        yield event


async def test_the_sample_s_page_is_read_by_name_also_behind_its_keyboard(
    connector: NativeConnector,
    config: SimConfig,
) -> None:
    session = await connector.attach(UDID, config)
    web = WebContent(lambda developer_dir: Simctl(developer_dir=developer_dir))
    try:
        screen = await session.screen.describe()
        assert session.reader is not None and session.input is not None
        reader = compose(
            structured=[DocumentReader(session.reader, "native", screen=screen)],
            pixels=None,
            mode="off",
            screen=screen,
            web=WebContentReader(web, Device(UDID, "simulator", config.developer_dir), session.screen, screen),
        )
        assert reader is not None

        async def look() -> tuple[list[FlowThing], tuple[str, ...]]:
            tree = await reader.read()
            return things(tree, screen), tree.notes

        async def tap(thing: FlowThing) -> None:
            assert isinstance(thing.key, Spot)
            assert session.input is not None
            await session.input.hid(pressed(thing.key.x, thing.key.y))
            await asyncio.sleep(1.0)

        seen, _notes = await look()
        first = find.one(seen, Target("Remove", "button"), Target("Milk"))
        second = find.one(seen, Target("Remove", "button"), Target("Bread"))
        assert first.box is not None and second.box is not None and first.box[1] < second.box[1]
        with pytest.raises(find.NotFound, match="covered by the page"):
            find.one(seen, Target("Covered", "button"))
        await tap(find.one(seen, Target("Note", "field")))
        seen, notes = await look()
        assert ONLY_THE_KEYBOARD in notes, "the keyboard is not on the screen: turn the hardware keyboard off"
        assert find.one(seen, Target("Note", "field")) and find.every(seen, Target("Milk", "text"))
        await tap(find.one(seen, Target("More", "button")))
    finally:
        await web.close()
        await session.close()
