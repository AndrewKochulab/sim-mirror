# SPDX-License-Identifier: Apache-2.0
"""What a walkthrough changed, put back when its program was ended in the middle: at the next start, or before the
device is shown again."""

from __future__ import annotations

from pathlib import Path

from sim_mirror.core.conditions import DeviceConditions
from sim_mirror.core.device_changes import ChangeJournal, Left
from sim_mirror.core.instance import READY
from sim_mirror.storage.claims import Claims
from sim_mirror.testing.fakes import BOOTED_UDID, PHONE_UDID, FakePhoneBackend
from sim_mirror.testing.rig import DeviceRig, scope


def left(folder: Path, udid: str = PHONE_UDID) -> DeviceConditions:
    ChangeJournal(folder / f"{udid}.json").write(udid, Left("/X", {"appearance": "light"}))
    return DeviceConditions(folder)


def rig_with(root: Path, phones: FakePhoneBackend) -> DeviceRig:
    rig = DeviceRig(root, phones=phones)
    rig.config.set(real_devices=True, wda_enabled=True, real_devices_team_id="TEAM123456")
    return rig


async def test_the_next_start_puts_it_back_but_not_under_a_program_that_still_plays(tmp_path: Path) -> None:
    phones = FakePhoneBackend()
    rig = rig_with(tmp_path / "rig", phones)
    rig.manager.conditions = left(tmp_path / "left")
    rig.alive_pids.add(9999)

    async def started(pid: int) -> str | None:
        return f"started-{pid}"

    other = Claims(tmp_path / "rig" / "claims", owner="Host", pid=9999, pid_alive=lambda pid: True, start_time=started)
    await other.acquire(PHONE_UDID)
    assert await rig.manager.put_back_left() == [] and phones.control_for.calls == []
    await other.release(PHONE_UDID)
    assert await rig.manager.put_back_left() == [PHONE_UDID]
    assert phones.control_for.calls == [("appearance", PHONE_UDID, "light")]
    assert rig.manager.conditions.waiting() == [] and await rig.claims.holder(PHONE_UDID) is None
    rig.manager.conditions = left(tmp_path / "left", "nobody-knows-it")
    assert await rig.manager.put_back_left() == []


async def test_a_device_gets_it_back_before_it_is_shown(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path / "rig")
    rig.xcrun.on("simctl", "ui")
    rig.manager.directory.memory.choose(scope(), False, BOOTED_UDID)
    rig.manager.conditions = left(tmp_path / "left", BOOTED_UDID)
    instance = await rig.up()
    assert instance.state == READY and rig.manager.conditions.waiting() == []
    assert ("simctl", "ui", BOOTED_UDID, "appearance", "light") in rig.argv()
