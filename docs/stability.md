# What SimMirror promises not to break

SimMirror is used in ways that outlive a single version: an agent calls its **tools**, a page speaks its **protocol**
and embeds its **viewer**, a host application embeds its **Python API** or shares its daemon, and a script runs its
**command line**. Each of those is a promise to somebody who is not in this repository, so each is written down here —
what is covered, what is not, and what happens when one has to change.

This page is the policy. The surface check holds the code to it, and [the changelog](../CHANGELOG.md) says what each
version added.

## Versions

SimMirror has two version numbers, and they mean different things.

| Number | Where | What it counts |
|---|---|---|
| Package version | `sim-mirror` on PyPI, `@andrewkochulab/sim-mirror` on npm, the git tag | The code: [semantic versioning](https://semver.org/spec/v2.0.0.html) |
| Protocol version | `PROTOCOL_VERSION`, the `v` in every hello | The wire between a viewer and a server |

They move independently on purpose: a package release that changes nothing a viewer can see leaves the protocol
where it is, and a viewer built against protocol `v1` keeps working across those releases.

## Before 1.0

`0.x` promised nothing: it was the period for getting these shapes right while there were few enough users that fixing
one was cheaper than living with it, and 0.1.1 and 0.2.0 did change some. If you are still on a `0.x` release, read the
changelog up to 1.0.0 before moving.

## From 1.0

Six surfaces are stable, and semantic versioning means what it says: nothing below breaks in a `1.x` release, nor in
a `2.x` or a `3.x` one. 2.0.0 was a major release for what it brought -- real devices and recording -- and broke nothing
1.x promised; 3.0.0 likewise, for macOS apps and the CEF host adapter, and broke nothing 2.x promised.

**It is checked, not only written.** [`compat/surface-v3.json`](../compat/surface-v3.json) records the whole surface as
3.0 has it -- 1.0's, and all that 1.x, 2.x and 3.0 added: names, parameters, fields, schemas, constants, close codes,
tool arguments, settings, commands, flags and the viewer package's exports -- and `scripts/surface.py`, run by the
tests, fails when the code no longer keeps any of it. An addition passes; a break is named. The file is written once for
each major version and never regenerated to let a break through: a break is version 4.
[`compat/surface-v2.json`](../compat/surface-v2.json) and [`compat/surface-v1.json`](../compat/surface-v1.json) keep
what 2.0 and 1.0 promised.

### The agent tools

The tool **names** (`sim_device`, `sim_snapshot`, `sim_screenshot`, `sim_act`, `sim_app`, `sim_build_run` and
`sim_test`), their **arguments**, the kinds of `sim_act` step and what each takes, and the **shape** of what they
answer.

An agent reads results as text, so the exact words are *not* part of the promise -- they are tuned as models change,
and a summary getting clearer is not a break. What is promised is that a call that worked keeps working: an argument is
not removed, made required or narrowed, and a tool does not quietly start doing something else.

Every tool is listed whatever the device's **capabilities** are now: a call to one the device's connector cannot
serve -- `sim_act` on a view-only connector, or on a real device whose cable came out -- is refused with the cause and
what puts it right. Until 2.4 a tool the connector could not serve was left out of the list instead; a client that
read a missing tool as "cannot be used now" reads that refusal now. A tool added later, such as `sim_record`, is
covered from the release that adds it, as are the new actions of `sim_device` and its optional `default`, and
`sim_record`'s optional `steal`; `sim_motion` and `sim_mirror.api.analyse_motion` from 3.10, and the shape of
the report they answer with. Since 3.14: `sim_web`, `sim_audit`, `sim_matrix`, `sim_compare`, `sim-mirror compare`
(with its exit codes) and `sim_mirror.api.compare_images`, and the reports they answer with; `sim_device state` and
its `baseline`; `timeline` on `sim_act` and `sim_motion`; the `press` step's `hold_ms` and `capture` and the `pressed`
list `sim_act` answers with, `sim_screenshot`'s `press` and `hold_ms`, `sim_motion`'s `{"ref": ...}` tracks, `app`,
the `no_layout_shift`, `jank_pct`, `max_frame_ms` and `max_long_task_ms` checks, and the report's `timings`.

[Answers in fields](answers-in-fields.md) are covered from the release that adds them: the fields and what they mean,
and the codes of a refusal. A field or a code may be added; the sentence beside a code may be worded anew.

Since 3.9 a device belongs to the agent connection that chose it, not to every agent of its scope
(`device.selection = "agent"`): `sim_device choose` moves the agent that calls it, and every agent's other calls act
on its own device. An agent alone in its scope sees what it saw before, and `device.selection = "scope"` gives every
agent of a scope its shared device again, exactly as it was. `device.exclusive` is re-tuned to `all` in the same
release, as a default may be; `real_devices` is the old one. The MCP server's name in the Claude
Code plugin, `device`, is part of the promise: its tools are `mcp__plugin_sim-mirror_device__sim_*`.

### The protocol

Everything in [`protocol/v1/`](../protocol/README.md): the screen socket's messages, the binary frame tags, the close
codes and the constants, and what the HTTP routes answer -- a scope's status, devices and settings, embed tickets, the
health check, a host's tokens, and the agent routes' manifest and results. The types and constants
`sim_mirror.protocol` and the viewer package generate from it are covered with it. Within `v1`:

- a field is **never removed** and never changes meaning or type, and a field that is always sent stays always sent;
- a new field is **safe to ignore** -- every receiver already ignores what it does not know -- and a server never needs
  a client to send one it did not send before;
- a value a server accepts is never refused later: no enum member, type or length it took is taken away;
- a new enum member (a capability, an encoding, a kind of token) may appear, so read enums as open. A client says what
  it can handle in its hello and gets only that.

A change that cannot be made this way gets `v2`, a folder beside `v1`, and a server that speaks both while `v1` is
supported. A server that cannot speak a client's version closes the socket with `4406`, which is why the version is
in the hello rather than assumed.

The routes a host's backend uses -- a scope's, a host's own, and the agent routes -- are stable at their paths. The
admin routes (`/api/v1/admin/…`) are the command line's, and the command line is their stable interface.

### The Python embedding API

Every name exported by [`sim_mirror.api`](../src/sim_mirror/api.py) -- the `Runtime`, the seams a host implements,
the router factories, `relay_command`, the settings router and its seams, `DaemonHost` for a host sharing the daemon,
and the helpers beside them. `tests/unit/test_api.py` writes that list down, and the surface check holds each name to
what it was:

- **What a host calls** -- a function, a constructor, a method -- keeps every parameter, in its position and by its
  name. A new parameter has a default; a parameter that had one keeps it.
- **What a host implements** -- `ConfigSource`, `StateStore`, `DeviceMemory`, `UsageProbe`, `InputPause`, `Policy`,
  `Authenticator`, `SettingsStore`, `SettingsAuthenticator`, `Confirmations`, `FrameTimingSource` -- never gains a method or changes how
  SimMirror calls one. Something new a host may answer is a new seam beside it, optional to pass, as `InputPause` is.
- **What a host reads** -- `Person`, `Caller`, `Scope`, `SettingsEditor`, `AgentAccess`, a refusal's `status` and
  `message`, every attribute of `SimConfig` -- keeps each field.

`Runtime` is made by `Runtime.build`, never from its fields, and what is promised of it is what a host does: `build`
with `config`, `state`, `policy`, `memory`, `copy`, `usage`, `may_share`, `pause`, `mac` and `frame_timings`; then `start`, `reconcile`, `refusal`,
`manifest`, `call` and `close`. What `manifest` and `call` answer is promised too, since 3.5: MCP's own shapes --
`manifest` a `tools` list of `name`, `description` and `inputSchema` with an `instructions` string, `call` a result's
`content` (text and image parts), `isError` and, for some tools, `structuredContent` -- so a host can serve them from an MCP server of its own
(`tests/unit/core/test_runtime.py` holds them to it). `build`'s other parameters (`registry`, `claims`, `tools`, `builds`, `xcrun`,
`keyboard_is_us`, `hierarchy`, `clock`, `sleep`, `platform`) and `Runtime`'s fields are how SimMirror's own tests put
one together, and are not. `SimConfig` is made by `SimConfig.defaults`, `from_flat`, `overlay` and `with_values`.

**Nothing else in the package is public.** `sim_mirror.core`, `sim_mirror.connectors`, `sim_mirror.daemon` and the
rest are the implementation and change freely. If you need something that is not on `api`, that is a hole in the
surface and worth [an issue](https://github.com/AndrewKochulab/sim-mirror/issues) -- reaching in instead is how an
upgrade nobody called breaking breaks your application.

`sim_mirror.testing` is offered to hosts for their own tests and follows the same rule as the API, one release
behind: it may change in a minor release when the thing it fakes does.

### The viewer package

What `@andrewkochulab/sim-mirror` exports -- `createViewer`, `createHttpTransport`, `TransportError`, the
`<sim-mirror>` element and `defineSimMirrorElement`, the icons, `VIEWER_CSS` and the protocol's types -- the element's
attributes (`server`, `scope`, `token`, `placement`), its `sim-mirror:state`, `sim-mirror:place` and
`sim-mirror:close` events, the `bar`, `stage` and `screen` parts, and the `--sim-mirror-*` custom properties.

`ViewerOptions` and `HttpTransportOptions` never gain a member a page has to give; `SimMirrorTransport`, which a host
with its own API client implements, never gains one it has to write; and `ViewHandle` and `ViewerState` keep each
member a page reads.

### Settings and the command line

**Settings** keep their paths (`stream.fps`), their environment variables (`SIM_MIRROR_STREAM_FPS`), whether they can
be set for one scope, and every value they accepted: a choice keeps its options, a number its range, a text its length.
A setting may take more; a **default** may be re-tuned (see below).

**The command line** keeps its commands, their flags and arguments, and their exit codes. A new flag or argument is
optional.

### What is not covered

- **The words.** A tool's text, a refusal's message, the CLI's output: tuned freely. Use `--json` where a program needs
  to read a result, and a status code or a field rather than a message.
- **Configuration defaults.** A default may be re-tuned in a minor release -- frame rates, timeouts, how long a device
  sits idle. Set what you depend on.
- **The viewer's DOM and CSS class names.** Style it through the custom properties and `::part()`; the markup inside,
  the settings panel's included, is not stable.
- **Connectors.** The `sim_mirror.connectors` entry point and the `Connector` protocol are not stable in 1.x: a native
  helper, real devices and Android reshaped them, and more devices will. A connector outside this repository pins a minor version.
- **What an agent sees of a screen.** Which elements a snapshot holds, how they are named, and what reading Xcode's UI
  hierarchy adds, improve as the readers do.
- **The app SDK.** SimMirrorKit's Swift API and its wire format, `protocol/app-sdk/v1`, are a preview with a
  version of their own, outside `compat/surface-v3.json`: a change that would break an app speaking version 1 gets
  version 2, which SimMirror reads beside it, and an app's SDK says which it speaks.
- **What a real device can do.** A real device's capabilities come from Xcode's `devicectl`, the device itself and
  WebDriverAgent, and change when they do: an iOS or Xcode update may take one away, and that is not a break. The
  pinned WebDriverAgent release may change in any release.
- **The `build_preview` capability.** It stays in protocol `v1`, reserved: no connector offers it, and no server sends
  it.

## Deprecation

Nothing stable is removed in a minor release. When something has to go:

1. It is **deprecated** in a minor release: still working, warning where a warning can be seen, and the changelog says
   what to use instead.
2. It keeps working for **at least one further minor release**, so there is a version where both the old and the new
   way work and you can move without a flag day.
3. It is removed in the next **major** release, listed under **Removed**.

Security is the exception. If keeping something working would keep a vulnerability open, it changes as fast as the
fix needs, and [SECURITY.md](../SECURITY.md) says how that is communicated.

## Supported versions

The latest minor release gets fixes. The previous minor release gets security fixes for three months after its
successor. `0.x` releases are no longer supported once 1.0.0 is out.
