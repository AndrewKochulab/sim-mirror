# SPDX-License-Identifier: Apache-2.0
"""A web view's frame timings, measured inside its page through its inspector: a `seams.FrameTimingSource` that
`sim_motion` asks with ``web_timings: true``.

As the capture begins, a script starts a ``requestAnimationFrame`` loop in the page of the app in front -- or the page
``app`` names -- that keeps each frame's interval, and ``PerformanceObserver``s for the long tasks and layout shifts
its engine reports. Once the capture has settled, a second script stops them and answers what they kept: each frame's
time, the frames janky -- longer than one and a half of the page's own frame interval (`janky_frames`) -- and the long
tasks and layout shifts, timed from when measuring began.

What an engine does not report is said, never taken for none: WebKit lists neither ``longtask`` nor ``layout-shift``
in ``PerformanceObserver.supportedEntryTypes`` (measured on iOS 26.5), so a WKWebView's timings say so
(``unmeasured``), and `sim_motion`'s ``max_long_task_ms`` and ``{"no_layout_shift": true}`` are not judged from them.
Chrome's WebView on Android reports both. The scripts add nothing to the page's document: the loop and the observers
live on ``window`` while measuring and are taken away after.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sim_mirror.core.instance import DeviceInstance
from sim_mirror.web.content import UNREACHED, WEB_KINDS, Device, WebContent
from sim_mirror.web.page import WebInspectorError, mapping

SOURCE = "web"
#: The most frames, long tasks and layout shifts one measure keeps.
KEPT_MAX = 5000
#: A frame is janky when it took longer than this many of the page's own frame interval.
JANK_FACTOR = 1.5
#: The frame interval a page is taken to aim for at least: 120 frames a second.
FASTEST_MS = 1000 / 120
#: What the page's engine reports, by the name `perception.motion.timings` gives what it saw.
ENTRY_TYPES = {"long_tasks": "longtask", "layout_shifts": "layout-shift"}

BEGIN = r"""(a) => {
  const w = window;
  if (w.__simMirrorFrames) w.__simMirrorFrames.stop();
  const kinds = (typeof PerformanceObserver !== 'undefined' && PerformanceObserver.supportedEntryTypes) || [];
  const m = {t0: performance.now(), last: null, frames: [], long: [], shifts: [], running: true,
             kinds: Array.from(kinds), observers: [], raf: 0};
  const tick = (t) => {
    if (!m.running) return;
    if (m.last !== null && m.frames.length < a.max) m.frames.push(t - m.last);
    m.last = t;
    m.raf = requestAnimationFrame(tick);
  };
  m.raf = requestAnimationFrame(tick);
  const watch = (type, take) => {
    if (!m.kinds.includes(type)) return;
    try {
      const o = new PerformanceObserver((list) => { for (const e of list.getEntries()) take(e); });
      o.observe({type: type});
      m.observers.push(o);
    } catch (e) { m.kinds = m.kinds.filter((k) => k !== type); }
  };
  watch('longtask', (e) => {
    if (e.startTime >= m.t0 && m.long.length < a.max) m.long.push({at_ms: R(e.startTime - m.t0), ms: R(e.duration)});
  });
  watch('layout-shift', (e) => {
    if (!e.hadRecentInput && e.startTime >= m.t0 && m.shifts.length < a.max)
      m.shifts.push({at_ms: R(e.startTime - m.t0), score: Math.round(e.value * 10000) / 10000});
  });
  m.stop = () => { m.running = false; cancelAnimationFrame(m.raf); for (const o of m.observers) o.disconnect(); };
  w.__simMirrorFrames = m;
  return {kinds: m.kinds};
}"""

END = r"""(a) => {
  const m = window.__simMirrorFrames;
  if (!m) return {missing: true};
  m.stop();
  delete window.__simMirrorFrames;
  return {frames: m.frames.map(R), long_tasks: m.long, layout_shifts: m.shifts, kinds: m.kinds,
          elapsed_ms: R(performance.now() - m.t0)};
}"""


def janky(frames: Sequence[float]) -> int:
    """How many frames took longer than `JANK_FACTOR` of the page's own interval: the shortest tenth of its frames, so
    a page drawing at 60 or at 120 a second is held to its own rate."""
    if not frames:
        return 0
    ordered = sorted(frames)
    interval = max(FASTEST_MS, ordered[len(ordered) // 10])
    return sum(1 for frame in frames if frame > interval * JANK_FACTOR)


def timings(said: Mapping[str, Any], app: str) -> dict[str, Any]:
    """What the page answered, as `perception.motion.timings.read` takes a source's timings."""
    frames = [float(frame) for frame in said.get("frames") or [] if isinstance(frame, int | float) and frame >= 0]
    kinds = {str(kind) for kind in said.get("kinds") or []}
    unseen = [what for what, kind in ENTRY_TYPES.items() if kind not in kinds]
    note = ""
    if unseen:
        named = " or ".join(ENTRY_TYPES[what] for what in unseen)
        note = (
            f"this page's engine reports no {' or '.join(what.replace('_', ' ') for what in unseen)} "
            f"(PerformanceObserver lists no {named}): frame intervals only"
        )
    if not frames:
        note = "; ".join(filter(None, ["the page drew no frame while measured: it may be hidden", note]))

    def entries(name: str, key: str) -> list[dict[str, float]]:
        return [
            {"at_ms": float(entry["at_ms"]), key: float(entry[key])}
            for entry in said.get(name) or []
            if isinstance(entry, dict)
            and all(isinstance(entry.get(k), int | float) and entry[k] >= 0 for k in ("at_ms", key))
        ][:KEPT_MAX]

    return {
        "source": SOURCE,
        "app": app,
        "frames": len(frames),
        "janky_frames": janky(frames),
        "frame_ms": frames[:KEPT_MAX],
        "long_tasks": entries("long_tasks", "ms"),
        "layout_shifts": entries("layout_shifts", "score"),
        "note": note,
        "unmeasured": unseen,
    }


@dataclass
class WebFrameTimings:
    """The frame timings of a device's page, measured from `begin` to `end` (`seams.FrameTimingSource`)."""

    content: WebContent
    #: The page each device is measured on, by its inspector's id, and its app's name.
    measuring: dict[str, tuple[str, str]] = field(default_factory=dict)

    @staticmethod
    def _device(instance: DeviceInstance) -> Device:
        if instance.kind not in WEB_KINDS:
            raise WebInspectorError(UNREACHED.get(instance.kind, f"a {instance.kind} device's web content is not read"))
        return Device(instance.udid, instance.kind, instance.developer_dir)

    async def begin(self, device: Any, app: str | None) -> None:
        """Start measuring the page of the app in front, or the one `app` names. Raises `WebInspectorError`."""
        found = self._device(device)
        self.measuring.pop(device.udid, None)
        page = await self.content.open(found, app)
        try:
            await self.content.run(page, BEGIN, {"max": KEPT_MAX})
        finally:
            await page.close()
        self.measuring[device.udid] = (page.info.id, page.info.bundle_id or page.info.app)

    async def end(self, device: Any, app: str | None) -> Mapping[str, Any] | None:
        """Stop measuring, and what was measured; None when nothing began."""
        measured = self.measuring.pop(device.udid, None)
        if measured is None:
            return None
        page_id, name = measured
        page = await self.content.open(self._device(device), page_id)
        try:
            said = mapping(await self.content.run(page, END, {}))
        finally:
            await page.close()
        if said.get("missing"):
            raise WebInspectorError("the page was loaded again or left while it was measured, so nothing was kept")
        return timings(said, name)
