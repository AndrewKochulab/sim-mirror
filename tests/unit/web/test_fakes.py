# SPDX-License-Identifier: Apache-2.0
"""The made-up inspectors and web content tests read pages through: what they do at the edges a real test seldom
reaches."""

from __future__ import annotations

import struct

import pytest

from sim_mirror.testing import web as fakes
from sim_mirror.testing.web import CannedWeb, FakeWir, wir_app
from sim_mirror.web.content import Device
from sim_mirror.web.page import PageInfo

FRONT = PageInfo("PID:1/1", "App", "", 1, "", "", True)


def masked(opcode: int, payload: bytes, length_bytes: bytes) -> bytes:
    mask = b"\x01\x02\x03\x04"
    body = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
    return bytes([0x80 | opcode]) + length_bytes + mask + body


def test_a_clients_frame_is_read_whatever_its_length_is_written_in_and_waited_for_until_whole() -> None:
    assert fakes._client_frame(bytearray(b"\x81")) is None
    short = masked(1, b"hi", bytes([0x80 | 2]))
    assert fakes._client_frame(bytearray(short)) == (1, b"hi")
    middle = masked(1, b"x" * 200, bytes([0x80 | 126]) + struct.pack(">H", 200))
    assert fakes._client_frame(bytearray(middle)) == (1, b"x" * 200)
    assert fakes._client_frame(bytearray(middle[:3])) is None
    long = masked(2, b"y" * 70000, bytes([0x80 | 127]) + struct.pack(">Q", 70000))
    assert fakes._client_frame(bytearray(long)) == (2, b"y" * 70000)
    assert fakes._client_frame(bytearray(long[:6])) is None
    assert fakes._client_frame(bytearray(long[:100])) is None


async def test_an_inspector_waits_for_a_whole_message_and_a_closed_writer_sends_nothing() -> None:
    fake = FakeWir({"PID:1": wir_app("App")})
    _, writer = await fake.opener("/sock")
    writer.write(b"\x00\x00")
    assert fake.sent == []
    writer.close()
    writer.write(b"\x00\x00\x00\x01x")
    assert fake.sent == [] and writer.is_closing()
    await writer.wait_closed()


async def test_canned_web_content_answers_as_it_was_told() -> None:
    web = CannedWeb([FRONT])
    page = await web.open(Device("SIM", "simulator"))
    web.value = ValueError("boom")
    with pytest.raises(ValueError, match="boom"):
        await page.evaluate("1")
    await page.highlight(0, 0, 1, 1)
    await page.hide()
    web.forget("SIM")
    web.moved("SIM")
    assert web.forgotten == ["SIM"] and web.turned == ["SIM"]
    with pytest.raises(AssertionError, match="asks no simctl"):
        fakes._no_simctl("")
