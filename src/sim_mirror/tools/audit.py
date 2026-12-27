# SPDX-License-Identifier: Apache-2.0
"""`sim_audit`: layout and accessibility problems on the screen now, measured (`perception.audit`).

Native checks read the agent's snapshot of the screen -- read now, and kept as its last look, so its refs are the
ones `sim_act` takes. Web checks read the page of the app in front, when it has an inspectable one, through
`sim_web`'s inspector; a device with none is said, and its native checks still run. A marked screenshot outlines each
finding listed, numbered as the list is.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sim_mirror.connectors.base import Capability
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.audit import Finding, marked, native_findings, ordered, web_findings, without_repeats
from sim_mirror.perception.orientation import Interface
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, whole_arg
from sim_mirror.tools.results import Result, ToolRefused, images, text
from sim_mirror.tools.schemas import AUDIT_CHECKS, AUDIT_FINDINGS, AUDIT_MIN_TARGET
from sim_mirror.web import scripts
from sim_mirror.web.content import NOT_INSPECTABLE, WEB_KINDS, Device
from sim_mirror.web.geometry import Viewport
from sim_mirror.web.page import WebInspectorError, listed, mapping, measured, one_line

#: The smallest a control should be: Apple's 44 points, and Android's 48 density-independent pixels.
MIN_TARGET = {"android": 48}
MIN_TARGET_DEFAULT = 44
#: How wide a marked screenshot is.
MARKED_WIDTH = 600
#: The most findings a page is heard on: its own script may answer more than it was asked for.
FINDINGS_MAX = 1000
SEVERITIES = ("error", "warning", "info")


async def _web(
    ctx: ToolContext, instance: DeviceInstance, wanted: str | None, min_target: int, most: int
) -> tuple[list[Finding], list[str]]:
    """The page's findings, and what to say of how it was read."""
    web = ctx.actions.web
    if web is None or instance.kind not in WEB_KINDS:
        return [], [f"web checks not run: a {instance.kind} device's web content is not read"]
    device = Device(instance.udid, instance.kind, instance.developer_dir)
    try:
        pages = await web.pages(device)
        if not pages or (wanted is None and not pages[0].active):
            return [], ["web checks not run: the app in front has no inspectable web content -- " + NOT_INSPECTABLE]
        page = await web.open(device, wanted)
    except WebInspectorError as exc:
        return [], [f"web checks not run: {exc}"]
    notes = []
    try:
        found = mapping(await web.run(page, scripts.AUDIT, {"min_target": min_target, "max_findings": most}))
        layout = None
        if instance.session is not None and instance.screen is not None:
            try:
                viewport = Viewport.of(found.get("viewport"))
                layout = await web.layout(
                    device, page, viewport, instance.session.screen, Interface(instance.screen, instance.orientation)
                )
            except WebInspectorError as exc:
                notes.append(f"{exc}; web findings have no place on the screen")
    except WebInspectorError as exc:
        return [], [f"web checks not run: {exc}"]
    finally:
        await page.close()
    findings = web_findings(listed(found.get("findings"))[:FINDINGS_MAX], layout)
    overflow = found.get("page_overflow")
    if isinstance(overflow, int | float) and measured(overflow) and overflow > 0:
        findings.append(
            Finding(
                "page_overflow",
                "warning",
                "document",
                "",
                f"the page is {overflow:g}px wider than its viewport: it scrolls sideways",
                None,
                {"overflow_px": overflow},
                "web",
            )
        )
    notes.insert(0, f"web: {page.info.line()}, {one_line(found.get('checked', 0))} elements checked")
    return findings, notes


@dataclass(frozen=True)
class Audited:
    """What one audit of the screen found, in order of severity, and how it was read."""

    findings: list[Finding]
    notes: list[str]
    min_target: int

    def counts(self) -> dict[str, int]:
        return {severity: sum(1 for f in self.findings if f.severity == severity) for severity in SEVERITIES}

    def head(self) -> str:
        counts = self.counts()
        if not self.findings:
            return f"no findings (min_target {self.min_target})"
        return (
            f"{len(self.findings)} findings: {counts['error']} errors, {counts['warning']} warnings, "
            f"{counts['info']} info (min_target {self.min_target})"
        )


async def audit(
    ctx: ToolContext,
    instance: DeviceInstance,
    *,
    checks: str = "all",
    wanted: str | None = None,
    min_target: int | None = None,
    most: int = 50,
) -> Audited:
    """Audit the screen of a ready device now: the page in front's web checks and the snapshot's native ones, as
    `checks` asks. `sim_matrix` audits each cell with it too."""
    target = MIN_TARGET.get(instance.kind, MIN_TARGET_DEFAULT) if min_target is None else min_target
    findings: list[Finding] = []
    notes: list[str] = []
    web: list[Finding] = []
    if checks in ("all", "web"):
        web, said = await _web(ctx, instance, wanted, target, most)
        notes += said
    if checks in ("all", "native"):
        snapshot = await ctx.actions.read(instance, ctx.caller, ctx.config.snapshot_max_elements)
        assert instance.screen is not None
        interface = Interface(instance.screen, instance.orientation).screen
        native = native_findings(snapshot, interface.width_pt, interface.height_pt, target)
        findings += without_repeats(native, web)
        notes.append(f"native: {len(snapshot.elements)} elements of the snapshot checked")
    return Audited(ordered([*findings, *web]), notes, target)


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    checks = args.get("checks", "all")
    if checks not in AUDIT_CHECKS:
        raise ToolRefused(f"checks is one of {', '.join(AUDIT_CHECKS)}")
    most = whole_arg(args.get("max_findings"), 50, AUDIT_FINDINGS, "max_findings")
    return_image = flag_arg(args.get("return_image"), "return_image")
    wanted = args.get("page")
    if wanted is not None and (not isinstance(wanted, str) or not 0 < len(wanted) <= 200):
        raise ToolRefused("page is a page's id from sim_web pages, or its app's name, bundle id or pid")
    instance = await ready_device(ctx)
    default = MIN_TARGET.get(instance.kind, MIN_TARGET_DEFAULT)
    min_target = whole_arg(args.get("min_target"), default, AUDIT_MIN_TARGET, "min_target")
    audited = await audit(ctx, instance, checks=checks, wanted=wanted, min_target=min_target, most=most)
    findings, notes = audited.findings, audited.notes
    shown = findings[:most]
    lines = [audited.head(), *(finding.line(number) for number, finding in enumerate(shown, 1)), *notes]
    if len(findings) > len(shown):
        lines.insert(len(shown) + 1, f"… {len(findings) - len(shown)} more not shown")
    data = {"findings": [finding.data() for finding in shown], "min_target": min_target, "notes": notes}
    if not return_image:
        return text("\n".join(lines), data=data)
    session, screen = instance.session, instance.screen
    assert session is not None and screen is not None
    face = Interface(screen, instance.orientation)
    shot = await face.upright(
        await session.screen.screenshot(max_width=face.device_width(MARKED_WIDTH, None), quality=80)
    )
    picture = marked(shot.jpeg, shown, face.screen.width_pt)
    result = images("\n".join(lines), [picture])
    result["structuredContent"] = data
    return result


TOOL = make_tool("sim_audit", (Capability.ELEMENT_TREE,), run)
