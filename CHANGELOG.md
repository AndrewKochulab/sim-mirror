# Changelog

All notable changes to SimMirror are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The timeline of a call tells only of crashes on its own simulator. Before, one that named no app also told of an app
  that crashed on another simulator at that moment.
- **The viewer is laid out anew.** The devices open in a view stand at its top, each in a tab; the device stands in its
  frame; what a hand does often is in a bar under it; and a foot says how it stands and how large it is drawn. What is
  done now and then -- letting the device go, shutting it down, a window or a page of its own, *Use for the project* --
  is behind the dots of the bar. Nothing went away, and the element's attributes, events and parts are the same. Where a
  page styles `::part(bar)`, that is now the bar under the device; the row above the stage is `::part(top)`.
  [What stands where](docs/embedding/web-component.md#what-stands-where).
- **The viewer looks different where a page sets no colours of its own.** It is dark or light as the system is, its
  accent is violet in the dark and blue in the light, its corners are 10 px, its letters are Geist where the page has
  them, and an agent's pointer is amber. Before, it was always dark, with a blue accent (`#0a84ff`). Every
  `--sim-mirror-*` property keeps its name and its meaning, and what a page sets still wins. To keep the look of before,
  set the values listed in
  [The look of 3.14](docs/embedding/web-component.md#the-look-of-314).
- **The settings speak plain words.** Each says what it is in a few words, with what helps to choose and its name in
  `config.toml` under it. Their pages stand at the side, *Most used* first; one field finds a setting on any of them; what
  is changed is counted over all the pages and saved together; and the box for the terminal's code says how many tries
  are left. No setting, name, value or rule changed. [The settings panel](docs/settings.md).
- **The viewer says what is in the way in one sentence, with a way on.** Over the device while its picture is there, on the
  device's own dark screen while it is not, and on the empty stage where there is no device to draw. What touching a real
  device needs is said there by itself, before anybody asks, and is set up in a dialog that can be closed while it goes
  on. A page opened with a link that was used, a daemon that stopped and another program on its port say so in the viewer
  as well. A device that was let go can be shown again from the words that say so. [What the viewer says](docs/what-the-viewer-says.md).
- **On a phone and an iPad the viewer is made for a finger.** Each button is at least 44 px to press; a menu, a dialog and
  the settings are sheets at the foot of a phone, drawn down to close; two fingers on the screen pinch the device, where
  they moved one finger before, and never make the page larger; and a field's text is 16 px, or as large as
  `--sim-mirror-font-size` says. [Under a finger](docs/embedding/web-component.md#what-stands-where).
- A pinch that a device's connector cannot play is refused as *idb touches the screen with one finger at a time, so it
  cannot pinch or use two fingers*, without *The simulator did not take that* before it.
- The viewer library is two scripts now: `dist/index.js` as before, and `dist/places.js`, which it loads the first time
  something is opened over or beside the device: the settings, where the device is, a film or a picture that was kept. A
  bundler takes both along. A page that serves `index.js` by itself still shows, drives and records the device; it serves
  `places.js` beside it for the settings, and to look at and save what was recorded.
- **Hosts that share the daemon no longer share recordings.** What is recorded for a host's scopes is kept in a folder of
  its own inside `recording.folder`, and only its own pages and agents reach it. Before, every page of the daemon listed
  what all of them had recorded. A host that already shares the daemon goes on listing and playing the films there are,
  and comparing with the pictures there are; one made after the update sees only its own.
  [Recordings stay apart](docs/embedding/shared-daemon.md#what-a-host-may-do). Nothing changes for a daemon no
  host shares, nor for an application that runs SimMirror itself.
- Revoking a host ends the pages it opened, at once; they lasted up to twelve hours before. Its scopes let go of their
  devices with it.

### Added

- **`sim-mirror run` plays a walkthrough, or a folder of them,** in a terminal or on a build server, with no viewer and no
  agent. It ends with 0 when all passed, 1 when one failed, 2 when a file has a fault, 3 without a device and 4 when
  something was not judged, and keeps a results folder: `result.json`, `junit.xml`, films, pictures and logs.
  [From a terminal](docs/walkthroughs.md#from-a-terminal).
- **`sim_flow`: an agent lists, reads, writes and plays walkthroughs,** and reads why one did not pass. Where agents only
  observe it plays none until the person said so. [From an agent](docs/walkthroughs.md#from-an-agent).
- A walkthrough's `always` can hold a device's app to `no-error-in-log`, `no-layout-fault` and `not-stuck` too.
- On a real device and in a macOS app a walkthrough opens web addresses only. Whoever plays it names each other kind of
  link it may open: `--open-links notes`, `open_links` in `sim_flow` and of `DeviceDriver`.
  [A file is not a person](docs/walkthroughs.md#a-file-is-not-a-person).
- A page can say in its own words who uses the device: `usage="host"` on `<sim-mirror>`, or `usage: 'host'`, leaves the
  viewer's line about it out. Its `actions` stand behind the dots of the device and of each film and picture kept, and get
  the file they were pressed on; `sim-mirror:saved` tells it what was recorded or photographed.
  [What the page brings of its own](docs/embedding/web-component.md#what-the-page-brings-of-its-own).
- `sim-mirror token renew` puts a new token in the place of one: its client keeps its id, its recordings and the tokens it
  made. `sim-mirror token recordings` gives a host what an earlier one recorded.
  [Making a host](docs/embedding/shared-daemon.md#making-a-host).
- A `code` beside each reason the server knows, and what it speaks of (`about`): in the screen socket's status, in input
  that was refused, in the scope's status, and in a refused start. `fallback_code` says the same of `fallback_reason`. An
  older client may leave them unread, and an older server does not send them.
- The screen socket's `notice`: another agent waits for the device a person watches, or the agent on it went to another
  one. The screen goes on, and an older viewer hears nothing.
- The answers about the settings carry the plain words: `said`, `hint`, `unit`, `common` and `names` at each setting,
  `said` and `under` at each section, and `tries_left` at a change that waits for its code. An older client may leave them
  unread, and the viewer shows an older daemon's settings by their names, as before.
- **All the films and pictures kept, beside the device.** The viewer lists them together, newest first, each with a small
  picture: look at one, save it, copy a picture, show it in the Finder, make a small copy for a pull request, or delete it
  -- with ten seconds to take that back. What was just recorded, or photographed, is one press away.
  [All that is kept](docs/recording.md#all-that-is-kept).
- Record from the viewer keeps a GIF, or only a part of the screen: what is pressed next. A film that stopped by itself,
  stutters or could not be made says so, with a way on.
- `GET /recordings?pictures=true`, `DELETE /recordings/{id}` and its `back`, `copy` and `show`, and `around` in
  `POST /recording`. A recording says its `kind`, `title`, who made it (`by`) and its small picture (`small`); the list
  says what the server `offers`. Nothing that was there changed.
- *Turn it* and *Take a picture* in the viewer's bar, on a device that can be turned or photographed.
- A person's page can do what an agent can: turn the device, keep a picture, list, install, open and close its apps, open
  a link, read the log and the crashes in pages, save how the device is and put that back, read what is on the screen,
  and make the checks. The routes come with `create_http_router`, so a host has them without a change, and the server's
  hello says `apps`, `state` and `checks` where there is something to offer.
  [What a person can ask for](docs/embedding/python-fastapi.md#what-a-person-can-ask-for).
- A step of `sim_act` may say what must come of it: `{"tap": {"button": "Save"}, "expect": {"see": "Saved", "within":
  "3s"}}`. The call goes on as soon as it is so, and fails, saying what was there instead, when it is not.
  `{"scroll_to": {"row": "Berlin"}}` scrolls until something is on the screen.
  [Checks in a step](docs/screen-understanding.md#checks-in-a-step).
- An app made of web pages can be driven by name on a simulator: a page's elements say what they stand in, whether they
  are on, what is chosen and what the page draws in front of them, an icon goes by its description and a field by its
  label rather than by what is written in it. The page is read on while the keyboard is up, and every web view shown is
  read. A page nobody may inspect says how a test build is opened to it.
  [In a snapshot](docs/web-content.md#in-a-snapshot).
- `sim_app` lists the apps installed (`list`) and how the apps on its simulator crashed (`crashes`), and reads its log further
  back (`skip`).
- `sim_test` takes more of what Xcode can do: `coverage` (how much of the app's code ran, and how that changed since the
  same tests ran before), `checker` (`memory` or `threads`), `until_failure` (run a test again until it fails) and the
  `language` and `region` the tests run in. None is on unless it is asked for. [Test runs](docs/test-runs.md).
- In the viewer: more than one device open at once; where a device believes it is -- a place, a way, or none -- from the
  bar; what is copied on this computer pasted into the device; a device drawn larger than the room; a mark where a
  finger pressed, swept or pinched; and the arrow keys through the tabs, the bar and each menu.
- Every agent tool can answer in fields beside its text, for a script: `sim-mirror mcp --fields`, `"fields": true` over
  HTTP, or `runtime.call(..., fields=True)`. A screen with its elements, each step played, what a build or a test run
  found, and for a refusal a code that stays when its words change. Nobody who does not ask sees a difference
  ([answers in fields](docs/answers-in-fields.md)).
- A step of `sim_act` can name what it touches: `{"tap": {"button": "Save"}}`, by its kind and whole name, looked for as
  the step plays. Two that match are refused and both are listed; `in`, `near` or `nth` says which. Refs and points work
  as before ([Names](docs/screen-understanding.md#names)).
- `device.unchosen`: with `ask`, a call that needs a device while nobody has chosen one is refused, and names the
  devices to choose from; nothing is made or started. The default, `make`, is what happens today: the scope is given a
  device. A device chosen or used before is remembered and needs no new choice.
- `viewer.appearance`: `auto` (the default), `dark` or `light`. The viewer changes at once, without a new connection.
- More of the look can be set from a page: `--sim-mirror-ground`, `lift`, `hover`, `field`, `border-subtle`,
  `border-strong`, `text-quiet`, `text-off`, `accent-text`, `focus`, `shadow`, `font-mono`, `font-size-small`,
  `weight-medium`, `weight-strong`, `ease`, `ease-settle` and `ease-sheet`. One a page does not set follows the nearest
  of those it does.
- `@andrewkochulab/sim-mirror/fonts.css`, for a page that wants the viewer's letters. The viewer never loads a font by
  itself; the daemon's own pages do.
- The format of a walkthrough: a YAML file with steps and what must be seen, which people and programs can both write.
  `protocol/flows/` has its words and a JSON schema for editors, and `sim_mirror.flows` reads one, with a line for
  every fault, and writes one back without touching what did not change. PyYAML is now a dependency of its own; it came
  with uvicorn before.
- `FlowPlayer`, which plays a walkthrough on a driver a host writes (`FlowDriver`): by whole name and kind, waiting for
  what must be seen, with four results -- passed, failed, flaky, not judged. It needs no device and no Mac.
- `DeviceDriver`, which lets it play on a simulator, an iPhone, an Android device or a macOS app: on a device somebody
  chose and no other, with agents kept off meanwhile, and let go as soon as a person touches it.
  [On a device](docs/walkthroughs.md#on-a-device).
- A walkthrough's parts can stand in files of their own and be shared, such as signing in: `expand_walkthrough` puts them
  in, and says what is wrong in any of them with its file and line. `walkthrough_plays` answers a play for each row of
  data, by the row's name, and `tagged_walkthroughs` chooses by tags and refuses one that nothing has.
  [Parts, rows and tags](docs/walkthroughs.md#parts-rows-and-tags).
- What a walkthrough `needs` is arranged on the device before its first step and put back afterwards, however it ended: a
  clean app or a state that was kept, what the app may use, its language and region, where the device is, its look and
  text size, pictures, and a push message (`push`, new in the format). What the device had is written down first, so a
  program that was killed puts it back later. What a device cannot do is said before anything is changed, and the file is
  not judged; so are no network and a slow one, which nobody has shown to work.
  [What a file needs](docs/walkthroughs.md#what-a-file-needs).

## [3.14.0] - 2026-12-05

### Added

- `sim_device state` says how the device was left: how the app lies, appearance, text size, contrast, reduce motion,
  the status bar's overrides, a location SimMirror set, the app in front, the apps running, the permissions a
  simulator's apps were granted or denied (or an Android app's runtime permissions), which input path a simulator
  takes touches through, and a system alert waiting in front. `sim_device info` and `health` end with a short
  `state:` line. `baseline: "save"` keeps the device's look as its baseline; every agent's first call on it then
  starts with a note when the device no longer matches, and `baseline: "reset"` puts it back, saying what it could
  not (docs/device-state.md).
- `timeline` on `sim_act` and `sim_motion`: under the steps, the app's log lines, its crashes and crash reports, and
  a web console's lines that came while each step played, bounded (`max_lines`), filtered (`filter`) and for the app
  named (`bundle_id`) or launched last (docs/step-timeline.md). The app-sdk example crashes on purpose when launched
  with `-timelineDemo`, to try it.
- Sessions of different versions share the daemon without breaking each other. A newer daemon serves older clients
  of the same protocol major, and tells each once how to reconnect for its tools. An older daemon is replaced only
  when no session holds a lease on it and nothing builds; otherwise the newer session runs its own version's daemon
  beside it, with the same state and device claims, its own run and log folders and port, stopped when its last
  session leaves. Where a reconnect helps, messages say how -- the Claude plugin's server says `run /mcp reconnect`,
  and `SIM_MIRROR_RECONNECT_HINT` sets any client's words -- and a daemon whose health check answers HTTP 500 is said
  to be one failing to start, with where its log is, rather than "not your SimMirror daemon"
  (docs/installation.md#several-versions-at-once).
- A daily Release smoke workflow, and after every release: it installs SimMirror from PyPI with fresh dependency
  resolution, starts its daemon in a home of its own and checks `/healthz`, `doctor --json` and the MCP server's tools,
  failing loudly when a dependency's new release breaks an install (`scripts/release_smoke.py`).
- `sim_web` reads a hybrid app's web content through its engine's inspector: a WKWebView on an iOS simulator (the
  simulator's Web Inspector socket) and a WebView on Android (its DevTools socket, through adb). `pages` lists what can
  be read; `dom`, `style`, `text`, `box` and `console` read the app in front's page or the one `page` names, each
  element in CSS pixels and in screen points with a tap point. `text` says why a paragraph stops short -- its line
  clamp, scroll and client sizes, how many glyphs are hidden and where the last one is. `eval` runs the agent's own
  JavaScript only while the new sensitive setting `agent.web_evaluate` is on (off by default), and in observe mode only
  with `confirm: true`. A page that is not inspectable is refused with the app setting that would make it so; a real
  iPhone and a Mac app are refused saying why. To place a page on the screen, the inspector outlines a square on it for
  a moment, read in two screenshots, in whatever way the app is turned.
- `sim_audit` measures the screen for layout and accessibility glitches: from the element tree, controls under
  `min_target` (44 points, 48 on Android), overlapping, off the screen, under a bar or the keyboard, or unlabeled, and
  text cut short; from an inspectable page, text clamped or ellipsized with content hidden, content wider than its box
  or the viewport, controls another element covers, small, unlabeled or off the viewport, and fixed elements outside
  it. Each finding has its ref, kind, severity, measured values and place on the screen, and `return_image` outlines
  each on a screenshot.
- A snapshot of an app whose accessibility says nothing reads its inspectable web view's page -- controls, headings,
  text and fields, as refs -- before its pixels, while the new setting `perception.web` is on (the default).
- `examples/web-view-app`: a WKWebView app with a clamped paragraph and small, covered and overflowing controls, and
  [Web content and layout audits](docs/web-content.md).
- Pressed states can be captured. A `press` step with a target and `hold_ms` (0 to 5000) holds a finger down that
  long; with `capture` -- `true`, or `{"frames", "interval_ms", "width"}` for up to 6 pictures -- it takes pictures
  while the finger is still down, and answers with them, when each was taken after the finger went down, how much of
  the element and of the screen changed from a picture taken just before, and a PNG of the element at rest beside it
  pressed. `sim_act`'s structured answer lists them under `pressed`; the step works in `sim_motion`'s steps too, and
  `sim_screenshot` takes `press` and `hold_ms` for the same hold with its pictures cut to `region`. An iOS simulator
  (native helper, idb) and Android (adb `input motionevent`, Android 11 and later, or scrcpy) hold the finger; a real
  iPhone or iPad and a macOS app refuse it with why. A `press` step without `hold_ms` or `capture` is a key, as before.
- `sim_motion` follows an element by its bounds: `track` takes `{"ref": "e4"}`, and the screen's elements are read
  again while the pictures are taken, the element found in each read as snapshot refs are kept, and placed between
  reads in a straight line. The answer says how many reads were taken and how far apart, and a read that fails ends
  the reads with why (`bounds_error`) and keeps the pictures.
- `sim_motion` reports the app's own frame timings under `timings` and a `frames:` line. On Android, `dumpsys gfxinfo`
  is cleared before the steps and read after them for the app named in `app` (else the one in front): frames, janky
  frames and their share, the 50th to 99th percentile frame times, missed vsyncs, and each recent frame's time. A host
  gives its own through the new optional seam `sim_mirror.api.FrameTimingSource`, passed as
  `Runtime.build(frame_timings=...)`: a web view's `requestAnimationFrame` intervals, long tasks and layout shifts, or
  an app's own frame log. An iOS simulator has none of its own: Instruments' frame templates do not record there.
- New `sim_motion` checks: `jank_pct` and `max_frame_ms` from frame timings, `max_long_task_ms` from a host's long
  tasks, and `no_layout_shift` -- a region that moved by more than `tolerance_pt` outside each gesture and its
  `grace_ms`, or, with `true`, a host's layout shifts scoring more than `max_score`.
- `sim_mirror.api.analyse_motion` takes `views` (regions placed by bounds a host read itself) and `timings`.
- [`examples/motion-lab`](examples/motion-lab): an iOS app with a pressed tint, a smooth and a janky animation and a
  late layout shift, built with `swiftc` alone.
- `sim_matrix` sweeps one screen across settings: it plays the same `sim_act` steps (at most 20), waits, reads the
  screen and takes one picture in every combination of `orientation`, `text_size`, `appearance`, `contrast` and
  `reduce_motion` -- each 1 to 6 values -- and optionally on up to 4 `devices` no other agent uses, with `relaunch`
  starting an app fresh in every cell. Every setting it changed is put back to what the device had, however the sweep
  ends, and the answer says what was. Per cell it answers whether the steps passed, the snapshot digest, the saved
  picture and how much it differs from the `base` cell (a cell of another shape: from the first cell of its shape).
  A contact sheet, every cell's picture and the report are kept in the recording folder's `matrix` folder, and
  `return_image` shows the sheet. A sweep runs at most 32 cells and `max_s` seconds (default 300); cells past the time
  are skipped, and a setting the device refuses ends it there with why. On Android, orientation, font scale and night
  mode go through adb.
- `sim_compare` compares the screen, a `region` of it or a saved `image` with a `reference` picture -- a baseline or a
  design export, at any size -- brought to the same points, with up to 8 `mask`s left out: a perceptual difference
  (ΔE over `tolerance`, default 6) against `threshold_pct` (default 0.01) answers pass or fail, the share that differs,
  and boxes in points around what differs. A picture of the reference, the screen and a heat map side by side is kept
  with the report in the recording folder's `compare` folder. `save_baseline: true` records the reference instead.
- `sim-mirror compare REFERENCE IMAGE` compares two picture files with no daemon or device, for CI: it exits 0 on a
  pass, 1 on a difference and 2 when it could not compare, with `--mask`, `--scale`, `--tolerance`, `--threshold`,
  `--diff` and `--json`.
- `sim_mirror.api.compare_images` compares two encoded pictures for a host and answers the report and the evidence.
- A step timeline reads the web console: `timeline` on `sim_act` and `sim_motion` starts watching the console of the
  inspectable web view's page in front before the steps play, or keeps the watch `sim_web console` started, and
  places each of its lines under the step it came during (docs/step-timeline.md). A console watch whose page is no
  longer listed -- its app relaunched -- is started again on the page the app has now, rather than kept on a
  connection that hears nothing.
- `web_timings: true` on `sim_motion` measures the inspectable web view's page in front (or `app`'s) as a frame timing
  source, `web`: its `requestAnimationFrame` intervals and janky frames, and its long tasks and layout shifts where its
  engine reports them. WebKit reports neither, so a WKWebView's timings say so (`unmeasured`) and
  `max_long_task_ms` and `{"no_layout_shift": true}` are not judged from them; Chrome's WebView on Android reports
  both. Any timing source may now list what it could not see under `unmeasured` (docs/web-content.md).
- `audit: true` on `sim_matrix` runs `sim_audit` in every cell: each cell's findings counted by severity and kind and
  the first five listed, and the count on the contact sheet. Findings never fail a cell (docs/visual-checks.md).

### Fixed

- A drag or a held finger that is given up halfway is lifted through idb and on Android too, as it was through the
  native helper, and so are a button and a key: a device takes no other touch while a finger stays down.
- An agent that starts a macOS app anew keeps it: before, another agent could take it at that moment without being told
  who had it.
- A page that answers with thousands of elements, endless numbers or line ends in its texts can no longer hold up a
  snapshot, break a call or write lines of its own into what an agent reads.
  [What a page answers](docs/web-content.md#in-a-snapshot).
- A crash is told of although other simulators crashed more often since: before, only the 20 newest reports of the whole
  Mac were looked at.
- A screen whose accessibility holds nothing smaller than the screen -- a web view's, or a home screen read from its
  pixels -- turned `landscape_left` with `sim_device rotate` is read `landscape_left`, not `landscape_right` with its
  text and taps mirrored. The native helper could not tell left from right there and took right; it now says when it
  guessed (`orientation_guessed`), the side SimMirror last turned the device to settles it, and a guess nothing settles
  is said in the snapshot.

## [3.13.1] - 2026-12-05

### Fixed

- A simulator booted under an older SimMirror takes the native helper's taps again, and a tap it would drop is never
  answered `ok`. A booted simulator takes touches only through the input path that first reached it -- dtuhid or Indigo
  -- and silently drops the other kind until it shuts down. SimMirror 3.10.0 and earlier sent through dtuhid, and since
  3.11.0 `auto` sends through Indigo beside Simulator.app, so on a simulator an earlier version had touched every
  `sim_act` step answered `ok`, `sim_device health` said `touch: yes`, and nothing reached the app until
  `sim_device restart`. Before a helper starts, SimMirror now asks the simulator's launchd whether its dtuhid service
  has run since it booted; when it has, `auto` sends through dtuhid, which such a simulator always takes. A helper
  made to send through Indigo there (`connectors.native.hid_transport` `indigo`) has its input refused with why and how
  to clear it, and `sim_device health` says `touch: no`.

## [3.13.0] - 2026-12-05

### Added

- Several agents of one session can each have a device of their own: every tool takes an optional `lane` -- a name of
  the agent's own, such as `lane-a`, 1 to 40 letters, digits, dots, dashes or underscores -- and a call that names one
  is made by that lane's agent. Each lane has its own device binding (`sim_device choose` moves only that lane), its
  own folder for builds, snapshots, pointer and recordings, and `device.exclusive` holds lanes off each other's devices
  as it does two sessions, naming the other lane. An agent is called by its session's name and its lane --
  `Claude Code #3fa2 · lane-a` -- in viewers, refusals and `sim_device list` and `info`. Each lane goes quiet on its
  own, and the session ending lets go of every lane of it. A call without `lane` is the session's own agent, as
  before. Before, sub-agents a session started shared its one connection, and with it one device they tapped over
  each other on. The plugin's skills tell parallel sub-agents to pass a distinct `lane` on every call.
- `test.lock_file` and `build.lock_file` queue heavy runs across the Mac. With one set, each `sim_test` run -- or each
  `sim_build_run` build, not its install and launch -- holds an exclusive `flock(2)` on that file while its build tool
  runs, and a run that finds it held waits its turn, its call answering with who holds it and how long it has waited,
  until it starts; a run cancelled while it waits stops waiting, and no run keeps the lock once its build tool has
  ended. Other tools share the queue by locking the same file with `flock`, and the holder's note beside it,
  `<lock file>.holder` -- `{"pid", "tool", "label", "since"}` -- says who holds it; a note whose process has ended is
  said to be stale. Unset, the default, nothing waits.

### Fixed

- A host revoking a token it made forgets which devices that token's agent worked on and the folder it named for its
  builds, as revoking it with the admin token already did; before, only the devices it drove were let go.

## [3.12.1] - 2026-12-05

### Fixed

- A fresh install's daemon answers again. Installed today, FastAPI 0.165 came with opentelemetry-api 1.46, whose
  `get_logger` no longer takes the arguments FastAPI's built-in telemetry passes, so every request -- the health
  check included -- was a 500 and each client refused the daemon as "not your SimMirror daemon". SimMirror now
  requires opentelemetry-api below 1.46.

## [3.12.0] - 2026-12-05

### Added

- Pinching on a Mac trackpad in the viewer pinches the device: Safari's gesture events, and the ctrl+wheel Chromium
  and Firefox send for a pinch, put two fingers down either side of the pointer and move them apart or together as the
  trackpad zooms. Before, a pinch over the screen sent nothing. It goes to a simulator whose native helper sends
  through Indigo and to an Android device with scrcpy; on any other device the viewer says it cannot pinch there.
- A `multi_touch` client message -- two fingers, one phase -- and an `input_multitouch` capability that says a
  connector plays it. A client sends it only when the hello lists the capability, so an older server is never sent
  one, and a server whose device takes one finger refuses it with `input_refused` and the reason, never playing it as
  one finger.
- `sim_act` takes a `pinch` step: `{"pinch": T, "scale": 2}` spreads two fingers around T to twice their distance,
  zooming in, and a scale below 1 brings them together; `"ms"` sets how long it takes (400 by default). A connector
  that touches with one finger refuses it, saying which devices can pinch.

## [3.11.0] - 2026-12-04

### Fixed

- A simulator SimMirror booted and touched can be used by hand again. A booted simulator takes touches only the way
  the first one reached it and drops the other kind until it shuts down: the native helper sent through dtuhid, and
  Simulator.app sends SimulatorKit's Indigo messages, so once an agent had tapped, a person's clicks and drags in
  Simulator.app's window did nothing -- unless they had used the window first. With `connectors.native.hid_transport`
  `auto`, the helper now sends the way the person's app does: Indigo beside Simulator.app, dtuhid beside Xcode 27's
  Device Hub, each falling back to the other.
- A finger left down when a gesture stops early -- the call cancelled or failed mid-drag -- is lifted where it was. A
  simulator ignores every other touch, a person's too, while one stays down.
- A refused `sim_device choose` says which device the agent's calls still act on, and the agent's next call starts by
  saying it acted there rather than on the device it asked for. Before, an agent refused a device another agent held
  had its next call -- an install, say -- go silently to the device it had before.
- `sim_device stop` with no session to end says so plainly when the agent's device is still booted -- its connection
  is new, or SimMirror started again since -- and that it was not shut down, with how to shut it down, rather than
  only that nothing runs.
- An MCP server keeps the daemon it talks to at its own version. An older client could start its own older daemon
  again after a newer MCP server had launched, and the newer server then offered the older daemon's tools under its
  own version; it now replaces such a daemon at its next tool call, at most every 15 seconds, and the call's answer
  says so.
- The viewer's note over the screen -- a recording kept, a device that could not be used, input the device did not
  take -- keeps its words and its close button inside it. The close button was placed over the note's top right
  corner, so on a one-line note it hung out of the note's bottom edge, a longer note's words ran under it, and a path
  or identifier with no break ran out of the note and was cut off. The words now sit in a body beside the button and
  wrap there, at any width, and a note taller than the screen scrolls its body with the button still in reach.

### Changed

- A `sim_screenshot` answer says which part of the screen it shows in points and how many pixels each point is --
  `1 frame · 300x652px · shows 402x874pt, 0.75px per pt: taps and regions are in points` -- so a point read off the
  picture can be tapped without guessing the scale.
- A call refused on a device another agent holds or works on ends with when the device is free if that agent makes
  no call before then, or -- while one of its calls runs -- how long after that call ends.
- The viewer takes a Mac's trackpad the way iPhone Mirroring does. Two fingers scrolling over a touch screen put a
  finger down where the pointer is and move it with the content, in both directions, with the trackpad's momentum; the
  finger lifts still, so the device adds no fling of its own. A brush of the trackpad taps nothing, and a swipe to the
  right from the screen's left edge is iOS's swipe back. Each scroll the viewer sent used to be played as a short
  swipe of its own (`scroll`), which scrolled only up and down, in jerks, with a fling after each. A wheel beside the
  screen, over a view-only mirror or while a menu is open now scrolls the page; a pinch is kept from zooming the page
  over the screen and sends nothing, as the protocol's touch is one finger. See [A person's
  input](docs/embedding/web-component.md#a-persons-input).

## [3.10.0] - 2026-12-03

### Added

- `sim_motion` checks motion without anyone watching a recording. It plays steps, as `sim_act` takes them, while taking
  pictures of the screen up to 120 times a second, until the screen holds still, and answers with what moved: runs of
  motion, holds and hitches mid-motion, jumps (a change in one picture with stillness either side), when the screen
  settled, and the path of each region named in `track` -- how far, how fast, overshoot, one direction or not.
  `expect` lists checks -- `max_hitch_ms`, `min_fps`, `settles_within_ms`, `no_jump`, `responds_within_ms`,
  `moves_with`, `monotonic`, `returns`, `stays` and `still` -- each passed, failed with the picture and time it failed
  at, or not judged when the pictures came too slowly or a region was lost; any but passed makes the answer an error.
  A contact sheet and the report are kept in the recording folder's `motion/` folder. Pictures come as fast as the
  device's screenshots -- 60 a second on a simulator through the native helper, a macOS app or a phone's cable
  screen, a few a second on Android -- and the answer says how many it got. See
  [Motion checks](docs/motion-checks.md).
- `sim_mirror.api.analyse_motion` reads pictures a host took itself and returns the same report and checks.
- The capture skill says when to check motion with `sim_motion`, in a reference of its own, and the simulator skill
  points there for how something moves or scrolls.

## [3.9.0] - 2026-11-22

### Changed

- Each agent session works on a device of its own. Two sessions of one project -- one per worktree, both started in
  the main checkout -- used to share the project's one device, so one session's `sim_device choose` moved the other
  and ended its device: its screens closed, its recording stopped and what it had changed put back. Now an agent works
  on the device it chose, else on the one its first call was given, and `sim_device choose` moves only the agent that
  calls it. The project's own device -- the one the viewer shows -- moves with it only while it is the only agent at
  work in the project, or when it passes `default: true`; a person making another device the project's own still moves
  the agents on the old one. An agent alone in its project sees no change. `device.selection = "scope"` gives every
  agent of a project its shared device again, as before.
- `device.exclusive` defaults to `all`: another agent's call that would change a device -- a simulator too -- is
  refused while the agent that last changed it acted in the last 2 minutes, or while another agent at work in the
  last `device.agent_idle_minutes` works on it, unless it says `steal: true`. `real_devices` is the old default.
- An agent is told before it acts, not after. The refusal comes before the call runs, and names the other session and
  how long ago it last called; `sim_device choose` and `sim_record` start and stop are checked too. Any other call on a
  device another agent works on starts its answer with
  `note: Claude Code #3fa2 works on this device (last call 40 s ago); sim_device list shows free ones`, at most every
  2 minutes for each two agents, and every note now comes first in the answer rather than last.
- Each agent is named by its client and its session: `Claude Code · ticket-123` when the session was given a label,
  else `Claude Code #3fa2`, from its connection's token, so two sessions of one client are told apart. `sim_device
  list` marks the project's own device and each device another agent works on, and `sim_device info` names the asking
  agent and the others on its device while other agents work in the project.
- A person picking a device in the viewer, or `sim-mirror devices choose`, no longer stops the other tabs showing the
  project: they come back on the new device by themselves, as they did when an agent chose one. In the viewer's
  picker, a row now shows that device in this tab alone, and moves no agent; Use for the project is what makes it the
  project's own device.
- A folder an agent names with `folder` on a build call is kept for that agent's later builds, test runs, `sim_app
  info` and relative `sim_screenshot` `save_to` paths, until it names another or its session ends. A session working
  in a git worktree names it once.
- A build keeps its device busy from the moment it starts until its app is installed and launched, as a test run
  already did: no gesture, `sim_device choose`, restart or stop lands on the device meanwhile.
- Builds run one at a time in each DerivedData folder, not in each project, and never two for one device at once.
  With `build.derived_data = "checkout"`, two sessions' builds of different worktrees run side by side.
- A session started with `--root` builds in the first folder its own token names, not the first of any session of the
  same project.

### Added

- `device.selection`, `agent` (the default) or `scope`, and `device.agent_default`: `scope` (the default) gives an
  agent that chose nothing the project's own device, and `free` a simulator or emulator nobody uses while another agent
  works on the project's own.
- `default: true` on `sim_device choose`, which makes the chosen device the project's own too.
- `steal: true` on `sim_record`.
- `sim-mirror mcp --label`, and `SIM_MIRROR_AGENT_LABEL`, which name a session for viewers and other agents. The label
  reaches the daemon in the `X-SimMirror-Label` header, from the relay's environment, never its command line.
- Each viewer tab can show a device of its own. `sim-mirror open --device <udid>` opens `/viewer/<scope>?device=<udid>`,
  which shows that device whichever the project uses, comes back to it after a restart, and has its name in the tab's
  title, so two tabs watch two sessions' devices side by side. The picker says which agents work on each device, and
  offers Show in this tab, Use for the project and Follow the project.
- `?udid=` on a scope's status, start and stop routes and on `/capture`, `/device/settings`, `/device/touch`,
  `/recording` and `/recordings`, which act on that one of the scope's devices instead of its own; a start brings it up
  beside the scope's own and mints a ticket for its screen. A UDID that is none of the scope's devices is not found.
- `default_udid` on `ScopeStatus` and `Started`, the scope's own device, and `agents` on `DeviceChoice`, the scope's
  agents working on each device.
- In the viewer package: the `device` attribute and the `sim-mirror:device` event on `<sim-mirror>`, `device` and
  `onDevice` on `ViewerOptions`, `device` on `HttpTransportOptions`, and an optional `use(udid)` on
  `SimMirrorTransport`. A host's transport without `use` keeps the picker it had.
- `build.derived_data`: `scope` (the default) keeps one DerivedData folder per project, as before; `checkout` gives
  each checkout -- each git worktree -- a folder of its own beside it, named after the checkout, with a
  `sim-mirror-checkout.txt` marker naming it. A build deletes the project's folders whose checkout is gone.
- `Caller.home`, the folder an agent's builds find their project in where its host gives each agent its own.

### Fixed

- `sim_record stop` no longer stops a recording another agent started while that agent is still connected, unless it
  says `steal: true`.
- Choosing a device no longer ends one another agent works on or a build is running on: the old device keeps running.
- `sim_device stop` on a device another agent works on lets only the calling agent go, rather than ending the device.
- `sim_test` with a `destination` naming one of the project's own devices whose agent has gone quiet runs there,
  keeping it busy meanwhile, rather than being refused as "another project's simulator". While that device's agent is
  live, the refusal names it.

## [3.8.0] - 2026-11-22

### Added

- Pass `{"view": "e4"}` as the `region` of `sim_screenshot` to capture the visible bounds of a view from a snapshot.
  The existing full-screen, area and square-around-a-ref captures remain available.
- The HTTP capture endpoint and viewer transport return a frozen frame with the bounds and parent relationships of
  available views. A viewer can use these to select a nested view or crop an area when no hierarchy is available.

### Fixed

- The viewer shows the agent's activity in one place. With a visible pointer, the top badge keeps the agent name
  and the pointer shows the activity. When the pointer is hidden, the badge shows both.

## [3.7.0] - 2026-11-12

### Changed

- The agent's pointer no longer parks between actions. It stays where the agent last acted, barely dimmed, and three
  seconds after the agent's call ends with nothing new its label says Thinking…. It parks in the screen's corner,
  labelled Idle, only after a real break: no tool call or gesture for `agent.cursor_park_after_s` (30 seconds by
  default), and never while a call -- a build, a test run, a wait -- is still running. Any call counts, a look at the
  screen included. Measured on 44 agent sessions (2,571 pauses between one SimMirror call's answer and the next call):
  half the pauses were under 3.5 seconds and three in four under 7, but one in three ran past 5 seconds, which 3.6.0
  parked; only one in eight ran past 30 seconds, and one in fifty fell between 20 and 30. The same in the viewer and
  over a macOS app.
- A label stays at least 0.4 seconds before the next action's replaces it, the latest one winning, so a fast batch of
  steps never flickers; the next action replaces Thinking… or Idle at once.

### Added

- `agent.cursor_park_after_s`, from 5 to 3600 seconds, and `park_after_ms` on agent events.

## [3.6.0] - 2026-11-11

### Added

- The agent's pointer says what the agent is doing, in a few words -- Tapping “Add”, Typing “Groceries”, Swiping up,
  Reading the screen, Waiting for “Saved”, Launching the app, Building, Running tests -- made from what SimMirror itself
  is about to do. The viewer's pill says it with the agent's name, which its tooltip keeps whole. Agent events carry it
  as `activity`.
- An idle pointer gets out of the way: five seconds after its last gesture it moves to the screen's bottom-right corner,
  dimmed and smaller, labelled Idle (or with what the agent is doing meanwhile), and the next gesture brings it back from
  there. With reduced motion it jumps instead of gliding, and a tap's ring fades where it is without growing.
- The agent drawn over a macOS app on the Mac itself: the same pointer, tap rings, trails, labels and idle parking, in a
  transparent window of the helper's own laid just above the app's window. It ignores the mouse, never takes focus or
  activates, follows the window and hides with it, goes when the agent does, and is never in a screenshot, recording or
  stream -- those capture the app's window alone. No change to the app is needed. `mac.apps.overlay` turns it off.
- `agent.cursor_color` draws the pointer, its label, its rings and the pill that names the agent in a colour of a
  host's choosing (`#RRGGBB`), in the viewer and over a macOS app alike, with white or near-black text, whichever reads
  on it. A host embedding the viewer can also set `--sim-mirror-cursor` and `--sim-mirror-cursor-text`.

### Changed

- A new pointer, in every viewer -- iOS, Android and macOS -- and over a macOS app: a rounded arrow shaded in the
  pointer's colour with a white rim and a soft shadow, a semibold pill for its label, a tap's ring with a glow, and a
  press as the tap lands. It is SimMirror's own drawing rather than a host's `pointer` icon.
- A tap through the agent now waits for the pointer to arrive (`agent.cursor_lead_ms`) while the agent is drawn over
  a macOS app on the Mac, as it does while a viewer watches.

### Fixed

- A tap's ring swept in from the top-left of the screen, passed the spot and went on beyond it, instead of pulsing
  where the tap landed: it was placed with a transform, which the `scale` it grows by multiplies, so the ring's
  position grew with it. It is placed by its own left and top now. A long press's ring had the same fault.

## [3.5.0] - 2026-11-10

### Added

- What `Runtime.manifest` and `Runtime.call` answer is promised for 3.x: MCP's own shapes, a tool list with
  instructions and a call result, so a host can serve the simulator's tools from an MCP server of its own instead of
  through the relay. `docs/embedding/python-fastapi.md` shows how; a test holds them to it.

## [3.4.1] - 2026-11-10

### Fixed

- A host that packages SimMirror without its Swift sources answered a snapshot that needed to read the screen's text
  with an error (HTTP 500 through a host's routes): the text reader's source was missing. The snapshot now goes on
  without text and says why, as it does when the text reader cannot be compiled.

## [3.4.0] - 2026-11-10

### Added

- `sim-mirror helper sign` makes a code-signing certificate for this Mac, once, in a keychain of SimMirror's own (macOS
  asks for your password once to trust it), and signs the installed helper with it. A Screen Recording or Accessibility
  grant then names that certificate rather than one build's hash, so it is kept across upgrades. A signing identity of
  your own is used instead when `SIM_MIRROR_HELPER_SIGN_IDENTITY` names it.

### Changed

- The native helper runs from one path that stays the same across upgrades,
  `~/Library/Application Support/SimMirror/helper/sim-mirror-helper`: each version copies its helper there, replacing
  the previous copy in one rename. Before, each version ran its helper from its own package-cache folder and needed
  both permissions granted again. `sim-mirror doctor` and `sim-mirror helper status` name the path to allow, and say
  when the helper is not signed to keep a grant.

### Fixed

- A tool call that failed while the agent's pointer was shown could lose its own failure in a host that compiles
  SimMirror: ending the call awaited the cancelled pointer beat, and the caller got "No active exception to reraise"
  (an HTTP 500) instead of what went wrong. The beat is cancelled and not waited for.

## [3.3.0] - 2026-11-10

### Added

- The relay trusts a host's own certificate: `relay_command(ca_env=...)` and `--ca-env` name the variable holding the
  PEM certificate of a host that serves its routes over HTTPS with a certificate no system store holds. That
  certificate alone is trusted for the relay's calls, with the hostname, dates and signature still checked. Before,
  such a host's agents were given no tools: every call failed its certificate check. A certificate that cannot be
  read leaves the tools unusable and says so.

## [3.2.1] - 2026-11-10

### Changed

- A JPEG stream's polls keep to a schedule rather than pausing a frame after each: a screenshot slower than a frame
  is made up by shorter waits after it. On an iPad simulator, whose screenshots took 14 ms on average and 22 ms one
  time in ten, a 60 fps stream polled 55 times a second and showed 52 pictures a second while the screen moved. Measured three times each way over 10 seconds: 54.6-56.0
  polls a second before, 59.5-60.0 after.

## [3.2.0] - 2026-11-09

### Added

- The viewer's `frames` option: a host is told about each picture of the screen -- received, decoded (with how long
  the decode took), drawn, or thrown away before it was drawn -- to measure how smoothly the screen draws. Nothing of
  the picture is passed. `FrameObserver` and `PAINT_QUEUE_MAX` are exported.
- `FrameHub.stats`: the screenshots a JPEG stream asked for and the frames it sent, since the hub was made.

### Changed

- The viewer draws one picture per display frame. Pictures arrive over the socket in bursts, and two drawn within one
  display frame showed only the second: a 60 fps stream showed 44-51 pictures a second. The second now waits for the
  next frame, and only a third waiting drops the oldest, so the screen is at most two frames behind.
- A still screen streamed as JPEG is asked for 10 times a second once it has not changed for a second, and at the full
  rate again on its first change, on a person's input through the viewer and while a recording runs. Measured on an
  iPad simulator at 60 fps: the helper went from 42% of a CPU to 7%, and the daemon from 4.4% to 1.1%.

### Fixed

- An iPhone's home screen was read upside down, so every tap landed on the opposite icon (Settings opened Maps). Its
  widgets answer a hit test in their own coordinates, and the upside-down guess found the page around them, which
  holds every point. A found element as big as the screen now tells nothing about which way the screen is turned.
- The viewer's bar fits a narrow viewer, a phone's: its buttons kept their 28-pixel squares only as wide as their
  16-pixel icons. They keep their size now, the device's name shortens first (to no fewer than a few letters), and
  the bar scrolls sideways when it still does not fit.

## [3.1.0] - 2026-11-08

### Added

- `sim_act` double-taps and double-clicks: `{"tap": T, "count": 2}` (3 at most) is one gesture, so a UI that acts on a
  double click sees one -- a macOS app's page gets a real click count -- rather than two single clicks.
- Modifier keys: `"modifiers": ["command", "shift", "option", "control"]` (`cmd`, `alt`, `opt`, `ctrl` and the Mac's
  symbols too) on `press`, which now takes a character as well -- `{"press": "w", "modifiers": ["command"]}` is
  Cmd+W -- and, on a macOS app, on a tap, `long_press`, `drag`, `right_click`, `hover` and `scroll`.
- `keys` chords (`{"keys": "cmd+shift+t alt+left"}`) on the iOS Simulator and Android, not only on a macOS app.
- On a macOS app, `{"tap": T, "button": "secondary" | "middle"}`: a secondary click is a right click, and a middle
  click is new.
- The `sim_act` description lists every kind of step, the macOS app's `right_click`, `hover`, `scroll`, `keys` and
  `menu` included.
- The Debug CEF host adapter holds modifier keys on its clicks, drags, hovers and scrolls, and clicks the middle
  button; its listing offers `clicks`, `modifiers` and `middle_click`. The app input protocol (`protocol/app-sdk/v1`)
  gains `middle_click` and `modifiers`. A host embedding the adapter updates its copy of the headers for these; a
  double click works with the adapter as it shipped.

### Changed

- A step a device cannot play is refused before anything in the call plays, saying what is missing, never played as a
  plainer one: a double click, middle click or held modifier through macOS accessibility or an adapter that does not
  offer it; a secondary or middle click, hover or held modifier on a touch screen (a `long_press` opens a context
  menu there); a double tap through adb alone, whose taps arrive too far apart (scrcpy plays it); and Command, Option
  or Control through WebDriverAgent, which types text.
- Android holds Option (as Alt) and Control for a chord, as well as Command and Shift.

## [3.0.3] - 2026-11-08

### Fixed

- A macOS app that has not shown its main window yet -- one waiting on a Keychain prompt -- is no longer shown as one of
  its menu-bar or status-item strips. Only a real app window is chosen (on screen, at the normal window level, at least
  64 points each way); with none the device says "no window of this process matches; restore or open an app window",
  and the next call tries again.
- A macOS app's session no longer sticks after its window ended or the app was replaced by a new process: the helper
  stops when the window it shows ends or its process does -- it also asks the process itself, since a helper's run loop
  never learned an app had quit -- and the next call attaches the running process and a window chosen afresh. A window
  selected earlier that has ended is forgotten rather than refused forever, and `sim_device choose` on a failed device
  starts it again instead of answering "already using".
- A helper that exits as it starts says why in the refusal -- its last line -- not only its exit code and log path.

### Changed

- `sim_device restart` says plainly that a macOS app is quit and opened again.

## [3.0.2] - 2026-11-08

### Fixed

- A macOS app installed in several folders under one bundle ID -- one build per folder -- is one device that follows
  the copy that runs: `Booted` while any copy runs, attached to the frontmost visible copy (else the newest launch),
  and kept on a session's copy while that session lives. It no longer keeps the first path it saw, which listed the
  device as `Shutdown` beside a running copy and launched a stale copy that had no window to capture.

## [3.0.1] - 2026-11-02

### Changed

- The package, plugin, marketplace, MCP Registry and viewer descriptions name every kind of device SimMirror drives:
  iOS Simulators, real iPhones and iPads, Android emulators and phones, and macOS apps.

## [3.0.0] - 2026-11-02

3.0 is a major release for what it brings -- macOS apps -- and breaks nothing 2.x promised: the code keeps all of
`compat/surface-v2.json`, and `compat/surface-v3.json` is 3.x's promise, written once as 3.0 starts.

### Added

- App-scoped macOS targets: one process and window, ScreenCaptureKit capture, screenshots, recordings and viewer
  input, with no global keyboard or mouse events. Whole-Mac control remains postponed.
- Native macOS Debug SimMirrorKit support, per-process Accessibility for apps without it, and an optional Debug
  webview bridge for Tauri and Chromium/CEF content gaps. macOS and web release checks keep their servers out of Release.
- macOS and Catalyst Xcode build destinations, unit-test-only macOS test checks, window selection, pointer/chord/menu
  actions, app settings and nonprompting helper permission diagnostics.
- A Debug CEF host adapter (`sdk/cef`): renderer accessibility for VoiceOver and Mode B, and a C++ bridge whose
  trusted in-process input drives keys, chords, text, scrolls, hover, drags, long presses, context menus and menu
  paths of a background CEF window, with a synthetic CEF sample and release checks. App listings may say what their
  adapter offers (`capabilities`); `long_press` and `drag` reach adapters that hold gestures.
- `sim_act`'s right click says what a native context menu offered and takes `item` to choose one, without menu
  tracking.

### Changed

- The debug web bridge reads an open modal dialog alone, as the hierarchy's `modal`, so a palette at the end of a long
  page is never cut off by the snapshot's element budget.
- Menu paths match a title that shows a shortcut hint ("Library     g l") by its words.
- Choosing a macOS app that is not running says to open it once; a Mac window with no accessibility tree says how its
  web content can be driven.

## [2.6.0] - 2026-10-31

### Added

- Recordings at 30, 60 or 120 frames a second: `recording.fps`, and `fps` on `sim_record start`, `POST /recording`
  and `sim-mirror record start --fps`. A `pr` copy keeps the recording's rate. While a real device or an Android
  device is recorded, its stream runs at least that fast and at the screen's own width -- a cabled iPhone's recording
  is no longer capped at `stream.max_width` -- and goes back to the settings when it stops.
- `sim_record stop` says how fast the screen sent its pictures -- how many, the most in one second, the longest wait --
  as `capture` in the kept recording, and warns when the busiest second fell short of the frame rate. `start` warns
  at once when the screen is shown by screenshot.
- `region` on `sim_record start` keeps only part of the screen: a ref, for its element's frame, or a rectangle in
  points, as `sim_screenshot` takes.
- `recording.do_not_disturb` puts an Android device in Do Not Disturb while it is recorded and gives it its own mode
  back after; on an iPhone, `sim_record start` reminds you to turn on a Focus.
- `sim-mirror config scope [--folder PATH]` prints a folder's scope id, for `config set --scope`.

### Changed

- MP4s are written fast-start (`moov` before `mdat`), so a browser plays and seeks one before it has all of it. The
  `pr` preset is `medium` quality (about 440 kbps at 450 wide), where `low` left text blocky.
- Observe mode refuses a tap, long press or sideways swipe on a switch -- also a check box or a radio button, as
  iOS 26 and Android list switches -- since it changes a setting whatever it says. A touch by point is also checked
  against what the device's hit test says is there, so an unlabelled icon, or an element a capped snapshot left out,
  is refused like one listed.
- `sim_act`'s description states its 20-step limit, and a longer batch is refused with how many were sent and a hint
  to split it.
- `sim_screenshot save_to` may write into another checkout of the project's repository, such as a git worktree beside
  it.

### Fixed

- A ref stays with its element when the element is read anew in the same place with the same label or identifier:
  selecting one segment of a segmented control no longer gives both segments new refs, so a batch planned from one
  snapshot plays through. Look-alikes still in their place keep their refs when others are added or removed.
- A cabled iPhone whose live screen could not start (locked, or slow to send its first picture) is tried again by
  itself -- after 15 s, a minute, then every five minutes -- instead of staying on screenshots until
  `sim_device restart`. Swapping in the new session keeps the WebDriverAgent and log the two share.
- With WebDriverAgent driving a real device, an app that `sim_device appearance` sent to the background is brought
  back to the front, and the answer says so.
- A tool call made while WebDriverAgent is starting waits as long as `real_devices.wda.startup_timeout` allows,
  instead of refusing after 45 s; a WebDriverAgent element tree that timed out is read once more, as soon as it is
  free, before falling back to the screen's pixels.

### Documentation

- `docs/recording.md` says how smooth each connection records, measured on an iPhone 17 Pro simulator, an iPhone 17 Pro
  over its cable (about 60 pictures a second, even for `fps: 120`) and an Android emulator through scrcpy, and how to
  keep notifications out of a recording.

## [2.5.0] - 2026-10-29

### Added

- Four concise agent skills cover app interaction, setup/recovery, builds/tests and evidence capture, with
  conditional iPhone, Android and workflow references. A portable skills archive gives Codex and Cursor the same
  guidance as the Claude plugin; documentation explains installation and updates.
- Action results include completed-step, failed-step and wait outcomes. Build/test results include job state,
  installation/launch stages and source metadata while preserving their readable text.
- Skill packaging checks enforce bounded Markdown, known tools and self-contained references. Regression tests
  validate advertised action examples and partial-failure/build-polling behavior; a workflow matrix documents
  deterministic, independent-agent and live validation.
- `benchmarks/tool_budget.py --warmup N --report` separates an initial round and warmup calls from the measured
  rounds, and exports raw timing, size and token-estimate samples without storing screen contents. Existing `--json`
  output remains a list of measured summary rows.

### Fixed

- Failed tool discovery reports its cause instead of silently returning an empty successful list. Schema and
  description changes invalidate a client's tool list even when tool names stay the same.
- Failed/cancelled/timed-out build and test jobs, and apps that compiled but could not be installed/launched, return
  error results. Agents can distinguish compilation success from a working app.
- Skills explicitly reconcile uncertain submissions, recording ownership and unknown original display settings
  before retrying or changing them. The viewer command reports opening only after success.
- `make helper-build` signs both architectures just as release packaging does. Repeated cable captures using the
  signed build retain Camera consent; changed ad-hoc builds can still need new consent. Live-test and recovery
  guidance distinguish this from Apple's pending device-support update prompt.

### Documentation

- Refresh tool latency and estimated response-token measurements for 2.4.0, with retained samples and a dated
  performance report; distinguish earlier connector and recording measurements from this run.
- Align the roadmap's early milestones with their released versions, include Android in the comparison table, and
  explain real-iPhone connectivity walkthroughs through Control Center, including disconnection versus radio shutdown.

## [2.4.0] - 2026-10-27

What two days of agents testing an app on a real iPhone ran into, put right. A phone a person took back stays theirs;
a recording is as long as it ran and never half-written; a long screen no longer locks WebDriverAgent up; a wait can
ask for exactly the words it means; a tap never lands on what came up since the agent last looked, nor under iOS 27's
floating search bar; and one agent at a time drives a real device (#126).

### Fixed

- **WebDriverAgent killed on a phone stays down until an agent asks for the phone again.** The daemon brought it
  back within a minute, for as long as any agent's session was open, idle or not: a person who stopped it to take the
  phone back had it driven again. A real device whose session ends now waits for the next call, which starts it again
  and waits for it -- rather than failing for up to a minute as a call in that window did. Simulators are started
  again as before.
- **An idle agent no longer holds a device for ever.** An agent's MCP server leases its device from its first call,
  not from when it starts, and stops once it has made no call for `device.agent_idle_minutes` (30); the device is then
  let go as idle as any is. A lease ends when its agent's token is revoked, and a refused lease is no longer asked for
  again and again.
- **A recording is as long as it ran.** One of a screen that did not change was as long as its last new frame -- 0.3 s
  for minutes of a still lock screen. It now lasts until it was stopped, the last picture held to the end, and touches
  after it are drawn.
- **A recording is never readable half-written, nor lost.** It is rendered under a hidden `.partial` name and given
  its own only once finished. One that stopped by itself at its limit is answered by the next `sim_record stop` --
  `stopped by itself after 300s, its limit` -- rather than `not being recorded`. One that could not be rendered keeps
  its raw recording beside the others and says where.
- **A long screen no longer locks WebDriverAgent up.** WebDriverAgent goes on building an element tree SimMirror
  stopped waiting for, and every request after it waited behind it: each snapshot timed out in turn. A snapshot now
  reads the screen's pixels while it is still busy, and says so, until it is done. The tree is read without the
  attributes SimMirror never uses, and with at most `real_devices.wda.source_max_children` (200) children for each
  element -- a list cut there says so. A screenshot waiting behind it is taken by devicectl instead.
- **`sim_act` reads the screen again before touching a ref the screen may have moved out of sight** -- after a pause,
  another agent's tap or an app launched, or a snapshot from more than 2 seconds before the call -- and refuses a ref
  that changed or moved: a tap on an alert's OK that came up since was what it touched.
- **A bad step is refused before any step plays**, rather than once the steps before it had.
- **A wait for text matches the whole label**, not the first 60 characters a snapshot shows.
- **A wait whose reading fails reads again** until its time is up, and a wait that is not met is an error.
- **`sim_app logs` on a real device lists the app's own lines**: they are matched by its executable (`August`), not
  the last part of its bundle id (`iossapp`). A simulator's log is matched the same way. A device's log is kept across
  its cable coming out and going back in.
- **A tap is never sent late behind a tree WebDriverAgent is still building**: it waits as long as a reading would
  (`real_devices.wda.source_timeout_ms`), then is refused unsent, saying so, rather than landing seconds later.
- **WebDriverAgent started again on one device no longer holds up every other one**: each device is started over under
  its own lock, and a second call for the same device waits for the first start rather than making another.
- **Another agent's tap that lands while a snapshot is being read** makes the next touch read the screen again too.
- **A real device's first element tree after WebDriverAgent starts is given time to be read cold** -- 5.4 s on an
  iPhone 17 Pro on iOS 27.0, where the next took under one -- rather than given up on, and `sim_device health` counts
  a screen read from its pixels while the tree is still being built as read, as a snapshot does: it said a phone that
  read and touched fine was not ready to drive.
- **A row under iOS 27's floating search bar is said to be covered**, as one under a tab bar is: the toolbar the bar
  is on takes taps from 60 points above it, where a snapshot listed Settings' General row as tappable -- a tap there
  answered `ok` and opened nothing. The snapshot now says `covered by toolbar`, and a swipe brings the row clear.
- **A swipe or a drag is waited out before the screen is read after it**, by a later step or the snapshot `sim_act`
  answers with: a flicked list goes on gliding, a ref read meanwhile was where its row was passing, and on iOS a tap on
  a list still moving only stops it.
- **Two recordings started in the same second are both kept**: the second is `<id>-2`, rather than written over the
  first.
- **A note whose cause was put right goes**: a device whose cable came back no longer says it was unplugged.
- **`sim-mirror stop` names who still holds the device** when its folder held nothing, or when others share it.
- **A client that was given no tools is told when there are some.**
- **`daemon.log` has a time on every line**; leases renewed are not logged, each one started and ended is, and so is
  each time the daemon starts a device's session again, and why.

### Changed

- **One agent drives a real device at a time.** While one has a call under way on it, or has acted on it in the last
  2 minutes, another's calls that change it -- `sim_act`; `sim_app` launch, terminate, install or `open_url`;
  `sim_build_run`; `sim_test`; and `sim_device` booting, restarting, stopping, turning or setting it -- are refused,
  naming who holds it and since when; `steal: true` takes it. An agent's MCP server closing lets its device go at once.
  On a simulator the answer only notes the other agent. `device.exclusive` (`real_devices`, `all` or `off`)
  sets it -- `off` is how it was.
- **`sim_act` is listed for every device**, and a device it cannot drive refuses it saying why and what to do; so are
  the build tools.
- **A `sim_act` wait that is not met is answered as an error**, so a client sees it; one that cannot be made is
  refused before any step plays.
- **A `sim_act` wait no longer keeps others' gestures waiting**: the steps hold the device, the wait only reads it.
- **`recording.max_seconds`** goes up to 3600.
- **`sim_device health`** answers in `key: value` lines -- `verdict`, `device`, `screen`, `reading` (now read on the
  device), `touch`, `text_reader`, `note`, `last_error` -- and shows the device's note even when it can be touched.

### Added

- **Waits for exact words**: `"for"` and `"gone"` take `{"exact": "Locked"}`, `{"regex": "^Locked$"}` or
  `{"text": …, "case": true}` as well as text, which still matches any label containing it. `{"stable": {"for": …,
  "ms": N}}` waits for something to stay so for N ms.
- **Longer waits**: `timeout_ms` up to 120000 and a `pause` up to 30000. The MCP server tells a client that asked for
  progress that a long call is still going, every 10 seconds.
- **Times in `sim_act`'s answer**: each step says when it was done (`+340ms`), and a wait says in which reading after
  the last step it was seen.
- **A regex wait that could take minutes to match is refused** -- nested repeats such as `(a+)+`, overlapping
  alternatives under a repeat, and runs of repeats that match the same characters -- and a regex is matched against a
  label's first 500 characters.
- **A text reading that times out says why it may have**: whether the reader was still running, how many readings
  waited on it, when it last answered, the picture's size and how long the event loop was held -- in the daemon's log
  and in `sim_device health`'s `text_reader:` line.
- **The viewer shows a recording that took long to render once it is kept**, with its files to save.
- **`allow_stale: true`** on `sim_act`, to touch a ref where the screen has it now without reading it again.
- **`sim_screenshot save_to`** writes the screenshot to a file in the project, the client's folders or the recordings
  folder, and **`return_image: false`** leaves the picture out of the answer.
- **`sim_record start` takes `max_seconds` and `label`**, as do `POST /recording` and `sim-mirror record start
  --max-seconds --label`; `sim_record status` and `list` show a recording still being rendered, and `GET /recordings`
  lists it under `finishing`. A recording that takes more than a minute to render is answered at once, and kept when
  done.
- **`sim_snapshot max_elements`**, to list fewer lines.
- **A modal on a real iPhone**: an alert or sheet in front is said to be, as on a simulator.
- **`sim-mirror stop --device <udid>`** lets a device go for every folder holding it.
- **`sim-mirror wda status` and the doctor cover every real device the daemon runs** -- built, installed, reachable
  now and the last error -- and the doctor's `camera` check says when macOS has not let the helper use the Camera.
- **What WebDriverAgent last said went wrong** is kept for each device, and told by `sim_device choose`, `list` and
  `health`; a device still waiting for WebDriverAgent to start says how long it has been and has left. What the screen's
  helper said went wrong since it started is told too, in the device's note and a screenshot's caption.
- **`sim_device info` says SimMirror's version**, and the MCP server says it to its client.
- Settings: `device.agent_idle_minutes`, `device.exclusive`, `real_devices.wda.source_timeout_ms` and
  `real_devices.wda.source_max_children`.

## [2.3.0] - 2026-10-26

A real device whose cable comes out for a moment is touched again by itself, an agent is told why it cannot be until
it is, and `sim_device health` checks a device before an agent relies on it. The plugin's server is named `device`
(#122, #123).

### Fixed

- **A real device is attached again once its cable is back.** One attached while its cable was out -- unplugged, or
  attached again in the moment a pulled cable was not yet back -- stayed on screenshots, untouchable, until a person
  restarted its session. SimMirror now listens to usbmuxd for its cable (`DeviceSession.better`) and, as it goes back
  in, attaches a second session beside the first, live and driven by WebDriverAgent, which takes the first one's place
  once it is up. A device not yet reachable the moment its cable is back keeps the session it had; one a build or a
  test run is using is left until the run is done.
- **A slow reading no longer locks the text reader out.** A reading that did not answer within
  `perception.ocr_timeout_ms` ended the reader, and three of those in a minute were counted as a reader that "keeps
  stopping", refusing every snapshot for a minute. A reader ended for being slow is now started again for the next
  reading and never counted as stopping; the message says so, and how to give readings longer.
- **A session lets go only of the log it kept**, so a session replaced by another no longer ends the device log the
  new one reads.
- **A device whose cable came out with nothing else to reach it by is said to be not connected**, with what to do,
  rather than failing on devicectl's "A connection to this device could not be established" -- which devicectl says
  while it still lists the device for a while after.

### Changed

- **The plugin's MCP server is named `device`**, so Claude Code and Claude Desktop show it as
  `plugin:sim-mirror:device` rather than `plugin:sim-mirror:sim-mirror`. Its tools are named
  `mcp__plugin_sim-mirror_device__sim_snapshot` and so on: a permission rule or a hook that names
  `mcp__plugin_sim-mirror_sim-mirror` names `mcp__plugin_sim-mirror_device` now. An install without the plugin
  (`claude mcp add sim-mirror …`) is named as before.

- **`sim_act` stays listed for a real device while WebDriverAgent is on**, though it cannot drive the device now --
  not set up yet, or its cable out -- and a call is refused saying why and what to do. A client that keeps the tools
  it was first given still has it once touch is back. With `real_devices.wda.enabled` off it is not listed, as before.
- **An agent sees the device's note.** `sim_device info`, `boot`, `choose` and `restart` end with `note:` and what the
  device's connector says it cannot do; a snapshot read only from the screen's pixels starts with it, and one that
  fails ends with it -- so an agent can tell the person the cable came out, rather than guessing.
- **Touch is said to be ready only while WebDriverAgent answers.** The viewer's Set up touch, `sim-mirror wda status`
  and the doctor ask it, and say when it was started but does not answer now.
- **The text reader warms up as it starts** -- the first screen is read in 0.25 seconds rather than 0.57 -- and says
  how long Vision took over each reading; a reading that takes at least half its time is logged with that share.
- **A helper's log is moved aside to `<name>.1`** when it has grown past 8 MB as its program starts again, and a
  failed WebDriverAgent run's last words are read from the end of its log rather than the whole of it.

### Added

- **`sim_device health`** says whether the device can be seen, read and touched now, each checked on the device -- a
  screenshot taken, WebDriverAgent asked -- under `ready to drive` or `not ready to drive`: the preflight an agent or a
  harness runs before a run of steps.
- **`sim-mirror wda status` says whether WebDriverAgent touches the running device now**, and why not, when a daemon
  runs the scope's real device: a `device:` line, and a `device` field with `--json`. Its exit code is unchanged.
- **The doctor's `touch now` check** says the same of this folder's project's running real device, and how to get
  touch back.
- **The daemon logs an event loop held up** for a second or more -- while it is, an answer that has come is not
  heard, so a reading or a request can time out though nothing it waited on was slow.

## [2.2.0] - 2026-10-25

Android emulators and phones beside the simulators, with the same viewer, agent cursor and tools (#18).

### Added

- **Android emulators and phones.** Every AVD and every phone adb reaches is listed -- in the viewer's picker under
  Android, in `sim-mirror devices`, and to an agent -- and picked like a simulator. An emulator SimMirror starts runs
  headless and is shut down when let go or idle; one started elsewhere is used as it is and left running. A phone is
  never started, restarted or shut down, a passcode is never typed, and what SimMirror changed on it is put back
  exactly when it is let go. See [Android](docs/android.md).
- **The `android` connector**, speaking adb's own protocol: screenshots, input, the element tree from UI Automator
  with the keyboard and system bars, apps, the log, dark mode, text size, contrast, reduced motion, a demo status bar,
  rotation and, on an emulator, a location and routes. With scrcpy's server 5.0.1 -- fetched only when a person sets
  it up, checked by its SHA-256 -- the screen is live H.264 and touches are sent in tens of milliseconds; nothing
  listens on the Mac.
- **Gradle builds and tests.** `sim_build_run` and `sim_test` build an Android project with its own wrapper, install
  and launch the APK, and run its instrumented tests on the device with the app left installed: failures placed in
  the project, compile errors read from the log, retries that name flaky tests, and `build.expected_bundle_id` and
  `build.stamp_source` held as for an iOS app. `examples/android-app` is a project to try it with.
- **Android's buttons** -- Back, Recents and the volume -- in `sim_act` and the viewer's toolbar, which now offers the
  buttons a device says it has (`Device.buttons`). A press a device cannot make is refused with the ones it can.
- **`sim-mirror android status|avds|setup|clean`**, and the doctor's `android sdk`, `android devices`, `scrcpy` and
  `android builds` checks. On a Mac with the Android SDK and no Xcode, a missing Xcode is a warning.
- **An Android settings tab**: `android.enabled`, `sdk_path`, `phones`, `agents_choose`, `emulator.window`,
  `emulator.gpu`, `emulator.cold_boot`, `emulator.boot_timeout`, `scrcpy.enabled`, `scrcpy.path` and `java_home`.
  Six of them are sensitive, so a page asks for a code before changing them.
- `make live-android` and `benchmarks/connector_latency.py --android`.

### Changed

- `connectors.preferred` refuses a connector that cannot show a simulator, such as `android`.
- `sim_app` `open_url` refuses `intent:` and `content:` URLs.

## [2.1.0] - 2026-10-18

Apps turned on their side, bars that cover what an agent would tap, builds of the worktree an agent works in, a
session that ends when its device stops, observe mode for walkthroughs, `sim_device rotate`, and recordings small
enough for a pull request.

### Fixed

- **`build.expected_bundle_id` holds `sim_test` to the app too**: it kept `sim_build_run` from installing another app,
  but a test run's host is installed by xcodebuild itself, so a test run in another configuration still put a second
  app, with its own data and keychain, beside the person's. With the setting set, a test run now reads the app its
  tests run in from the scheme's build settings for its Test action -- a unit test's `TEST_HOST`, a UI test's
  `TEST_TARGET_NAME` -- and is not started when that app is another, with both bundle ids named. Logic tests hosted by
  no app run as before, and with the setting unset nothing more is asked of xcodebuild.
- **A `sim_test` run held to `build.expected_bundle_id` is not refused for a target its test plan turns off**: the
  check took every test target the scheme's build settings list, and those list the targets a plan turns off too,
  and answer for the default plan whichever is named (measured on Xcode 26.6). The run's plan -- the one `test_plan`
  names, else the scheme's default -- is now read from its `.xctestplan`, and only the targets it turns on, or that
  `only_testing` names, are checked. A plan that cannot be found or read leaves every target checked, as before.
- **From a worktree, a `--separate-git-dir` main checkout that its git folder names back builds**: git leaves no link
  from the separate git folder to its main checkout, so a session started in one of its worktrees refused the main
  checkout -- a copy of its `.git` file would have looked the same. A main checkout is now known from anywhere when its
  git folder names it as git's own `core.worktree` (`git config core.worktree "$PWD"`, run once in it), a link both
  ways as a worktree's is; without it, it is still refused, and the docs say how to add it.
- **`sim-mirror doctor` finds a `--separate-git-dir` main checkout from its worktree**: the worktree settings check
  looked for the main checkout beside the git folder, found none and said the repository had no main checkout, so it
  never offered to copy that checkout's settings. It now finds the one the git folder names back (`core.worktree`), as
  builds do; when the git folder names none, it says so and gives the `git config` command that names it, and run in
  such a main checkout it knows it is one.
- **`real_devices.wda.enabled` turned off drops touch at once**: a phone being driven kept being touched through
  WebDriverAgent until its next attach, so an agent went on tapping after the setting said it should not. Now the
  phone's session is started over view only as the change is made (or by the reaper, for a file edited by hand), its
  viewers come back to a hello without touch, `sim_act` is no longer offered and is refused saying WebDriverAgent is
  off -- a batch under way stops before its next gesture. With `real_devices.screen = "wda"`, WebDriverAgent turned off
  shows the screen and no longer touches it. `sim_mirror.testing`'s `FakeConnector` for real devices does the same.
- **A real device taken by another host is called a device**, not a simulator: "Another … is already showing this
  simulator" and "That simulator is in use by a project of another host" were said of phones too. `HostCopy` gains
  `claimed_of_kind` and `in_use_elsewhere_of_kind`, which take the device's kind; a host that rewrote `claimed` or
  `device_in_use_elsewhere` keeps its own words until it rewrites the new ones, and the old methods are unchanged.
- **`sim_build_run` and `sim_test` say which source they built**: an answer named the scheme, the configuration and
  the counts, but not the folder, so a build of the wrong folder or branch read exactly like the right one. Every
  answer now ends with a `source` line beside its log -- the folder, its git branch and short commit, and `(dirty)`
  while it has changes not committed -- and the build log starts with the same line. A folder that is not a git
  checkout is still named, and git is given five seconds to answer and never fails the build.
- **`sim_build_run` and `sim_test` build the git worktree the agent works in**, not the folder `sim-mirror mcp` was
  started in: a session that moved from the main checkout into a worktree built and installed the main checkout's
  code, and said nothing. A client that offers MCP roots now says where it works (asked again on
  `notifications/roots/list_changed`), and a call may name the folder itself. A build runs in the `--root` folder, a
  folder inside it, or the same folder of another checkout of its repository -- known from its `.git` files, a
  worktree only when the repository names it back -- and a client working anywhere else is told which folder was
  built instead. A build in a worktree runs with that folder's own settings when it has some.
- **`sim_build_run` builds the configuration Xcode would**: with none named by the call or `build.configuration`, a
  build uses the one its scheme's Run action builds with, and `sim_test` its Test action's, read from the scheme's
  `.xcscheme`; Debug only for a scheme with no file to say. A scheme running Staging used to be built in Debug, which
  on a project with a bundle id for each configuration installed a second app beside the one the person uses -- signed
  out, with no data. The answer says `its scheme's` beside a configuration that came from the scheme.
- **An app turned to landscape on a simulator** is read, touched and seen as it is drawn: its snapshot, `sim_device
  info` and `sim_act`'s points are in its own points (874x402 on an iPhone 17 Pro, and the snapshot says
  `landscape`), a swipe's direction is the app's, and each touch lands where that point is on the device's screen,
  which does not turn. Touches went to the wrong place, and points past the portrait width were cut off or refused.
  The native helper finds which way the app is turned each time it reads the screen.
- **`sim_screenshot` of an app on its side** comes back upright, and its `region` is a region of the app: it showed the
  portrait screen with the app on its side, and a region was cut from the wrong place.
- **The idb connector reads an app turned to landscape as it is drawn**, as the native one does: with
  `connectors.preferred = "idb"` a turned app was read as upright -- a portrait-sized snapshot, points past 402 refused,
  and touches in the wrong place. idb_companion does not say which way an app is turned, so each read finds it the way
  the native helper does: sideways from the shape of the app's tree, and left from right by asking idb_companion what
  is at two points of the screen at once, which adds about 10 to 20 ms to a read and never more than half a second. A
  read that cannot tell keeps the way the last one found.
- **A key a swipe or a drag does not take is refused**, as the tool says: `{"drag": {"path": [...], "hold_ms": 500}}`
  played the drag without the hold. A drag's and a swipe's `ms` are now in the tool's text.
- **The viewer's pill says Starting** from the moment a start is asked for, and again after Start the simulator: it
  said Stopped for the whole boot. Letting the device go says Stopped, where the pill stayed Ready.
- **The viewer says Failed, not Stopped,** when the screen is refused here (4403, 4400, 4406), when reconnecting has
  run out of attempts, and for a device that had failed, which keeps its own reason. A reason is a sentence before
  "Reconnecting…": "…companion gone. Reconnecting…", never "…companion gone Reconnecting…" or "..".
- **A device that cannot be switched to** is said in a note, and the device in use keeps its screen.
- **The viewer's appearance button starts as the device is**, and follows a change another viewer or an agent makes:
  on a dark device it offered dark, and its first click did nothing.
- **A touch the device did not take is said** over the screen, as is one that never left a viewer whose screen is not
  connected: the device not ready, or its connector refusing the touch, was silent.
- **A tap on a ref under a tab bar** is refused with how to reach it, not played on the bar and said `ok`: a grid
  scrolled on under a tab bar listed its last row, and a tap on it switched tabs. A snapshot now says what a tab bar,
  a toolbar, a navigation bar or the keyboard covers -- `e9 button "Item 9" (201,843) covered by tab bar` -- on every
  connector that says where the bar is, and an element partly under one is tapped in the part that shows. A touch
  that would begin on a covered element is refused with a hint to scroll it into view first. Through idb_companion,
  which lists a tab bar as a group named "Tab Bar" and gives it no trait, the bar is known by that name.
- **A simulator shut down outside SimMirror** -- from Simulator.app or simctl -- has its session ended, its
  idb_companion or native helper stopped and its claim released, within a minute even while an agent holds the device.
  Its companion kept running for as long as the agent's client did, and every tool kept answering with the dead device.
  The next call starts it again, as a first one does.
- **A tool on a shut-down device** answers "The device is shut down. sim_device boot starts it." instead of simctl's
  `Unable to lookup in current state: Shutdown`, and ends the dead session at once; `sim_device info` says so too.
  `sim_app terminate` there succeeds: nothing runs on a device that is off.
- A real device is never asked to shut down, whoever lets go of it.
- **Turning `real_devices.enabled` off ends a real device's session at once**, its screens closed with why, as every
  other switch does; it stayed driven until let go.
- **A real device unplugged before what was changed on it was put back** gets it back the next time it is let go once
  it is back, not only at the next start. Driven again in between, a change made again was read as how the device had
  been, and what was written down for it could be forgotten.
- **`sim-mirror stop --shutdown` leaves a simulator another project shares running**: it shut the simulator down for
  every scope using it, as the viewer's "Shut down this device" does, ending their sessions too. It now refuses, names
  the scopes that share it and exits 1, and `--force` shuts it down anyway; without `--shutdown` only this scope lets
  go, as before. `GET /api/v1/admin/in-use` names each running scope's device's `udid` beside its name.
- **A watched simulator shut down outside SimMirror** ends its session as soon as its screen stream fails, rather
  than leaving the viewer on a frozen frame until the reaper looked, up to a minute later: the viewer is told "the
  simulator was shut down" and its companion stops. The device is asked once when the stream fails -- one `simctl
  list devices` -- and no more than every 10 seconds while the trouble lasts; a busy device is not asked about.
- **An MCP client left connected after `sim-mirror stop --daemon`** works again: every tool call answered that the
  daemon could not be reached until the client restarted `sim-mirror mcp`. The first call after the stop now answers
  "SimMirror was stopped by `sim-mirror stop --daemon`", and the next starts the daemon again as the first launch
  does and is sent; its agent token is still good. A daemon that went away unasked is started again by the next call
  without that answer. A call is sent again only when nothing was listening, so nothing the daemon may have done is
  done twice, and relays starting a daemon at once start one, under a lock in the run folder. `sim-mirror stop
  --daemon` writes `stopped` in the run folder before it signals the daemon, and a daemon removes it when it starts.
- **An MCP client follows a daemon started again on another port**: `sim-mirror mcp` kept the address it was
  started with, so after `server.port` changed every call went to the old port and failed as unreachable, and a
  second relay bringing the daemon back started another. The daemon is now looked for where `daemon.json` in the run
  folder, else the config, says it listens, and calls go there once it proves it holds the admin token; a credential
  goes only to the address that proved itself. A relay a host runs itself (`python -I relay.py`) and given the run
  folder does the same from `daemon.json` (see Added); one that cannot find the daemon answers in one line how to start
  it again, instead of `[Errno 61] Connection refused`.
- **A build after Claude Code's `EnterWorktree` runs in the worktree**: Claude Code moves its MCP roots into the
  worktree but sends no `notifications/roots/list_changed`, so the relay kept the folder the session started in and
  built the main checkout. The relay now asks a client that offers roots for them again before each tool call -- one
  local round trip -- and a call waits at most two seconds for the answer before it goes with the roots last heard; a
  client that let it wait so long is not asked before a call again.
- **Worktrees of a main checkout made with `--separate-git-dir` build**: its `.git` is a file naming a git folder
  elsewhere, so SimMirror knew no repository for the build folder and refused every worktree of it. A main checkout
  like that is now known when it is the build folder's own, and its worktrees are known as any are, from the
  repository naming them back; a copy of its `.git` file elsewhere is still no checkout.
- **A real device's build in a worktree is signed as the worktree says**: the team given to a project that names none
  came from the build folder's project, so a worktree whose branch dropped the team was signed with the main
  checkout's. It now comes from the folder built, then `real_devices.team_id`, then this Mac's only team, as before.
  A project that names its own team still signs with it.
- **A row under a bar is known in every language, and under toolbars and navigation bars too**, through idb_companion
  and the native helper: a tab bar was known only by its English name, so on a device in German a tap on `Grau` under
  Files' "Tab-Leiste" switched tabs and said `ok`. A tab bar and a toolbar are now known by any name UIKit gives them
  -- "Tab-Leiste", "Barre d’onglets", "ツールバー" -- and a navigation bar by how its role is described, which the
  native helper now reads for a group, as idb_companion does: `e3 button "Auf meinem iPhone" (201,111) covered by
  navigation bar`. A group drawn as a bar -- labelled, holding nothing, across the foot of the screen -- that no name
  says is one is a `bar`. What a reader merged in finds half under a bar -- a row the screen's pixels read -- is
  covered by it too; what it finds wholly on the bar, such as an app's own tabs, is not.
- **A button floating in front of a tab bar is tapped, and a row under a navigation bar no reader lists is not**,
  through idb_companion and the native helper. Accessibility lists elements in reading order, not drawing order, so a
  button drawn over a tab bar read as `covered by tab bar` and a tap on its ref was refused; and Settings and Health
  list no navigation bar, so a row scrolled under one read as clear and a tap on it opened nothing. Before a touch
  begins on a ref that reads as under a bar, or whose point is near the top of a screen that lists no navigation bar,
  the device's accessibility is now asked what is at that point: the element itself is touched, and anything else in
  front of it refuses the touch with how to reach it -- `under the navigation bar`, or `under the status bar` -- or,
  when part of it lower down answers, the touch goes there. It costs one round trip of a few milliseconds, only for
  such a ref, and gives up after half a second, leaving the touch as the snapshot said. The native helper gains an
  `at` request for it, and says so among the `features` of `sim-mirror-helper version`; a helper that does not is not
  asked, and every touch through it is as before.
- **Rows under Settings' search capsule are known to be under its toolbar** whichever of the two Settings lists:
  from one read to the next it lists its toolbar or only the search field on it, and while it listed only the field
  `e11 button "Passcode" (201,853)` read as clear, though a tap there opened nothing. A search field docked at the foot
  of the screen, as iOS 26 docks one in a toolbar, now says where that toolbar is -- from 15 points above the field to
  the foot -- and its dictation button is the toolbar's own.
- **A row scrolled up past a navigation bar is not tapped in the status bar**: in Files, "iCloud Drive" showed only
  above the navigation bar, in the status bar's strip, and was tapped there at (201,48), where the touch opened
  nothing. Where a reader lists a navigation bar, the strip above it -- the screen's top safe area, 62 points on an
  iPhone 17 Pro -- now covers what is under it like a bar does: an element is tapped in its largest part clear below
  the strip, and one with nothing clear there says `covered by status bar` and is refused with how to reach it. What
  is in the status bar is not under it.
- **Text in the pixels of an app on its side or upside down is read**: it was left out of the snapshot, with a note.
  The screenshot is now turned upright the way the tree says before it is read, so the text reads as the app shows it,
  merges in at the app's points and a tap on its ref lands on it; the viewer outlines it where it is on the screen.
- **A settle wait on an app on its side leaves out the focused field's row**: the caret's band was cut across the
  portrait screen, where in landscape the row runs down it, so a blinking caret held the wait to its timeout. The row
  is now the app's, turned onto the screen, upside down too.
- **A permission alert over a turned app is read as it is drawn**: accessibility gives a system alert's frames in the
  screen's portrait points whichever way the device is turned, so its snapshot was of the screen upright -- its text
  standing, its buttons below the edge of a landscape snapshot, or in the wrong place on an iPad -- and its pixels and
  screenshots were not turned. Its frames are now put in the points of the way it is drawn, told from how an alert is
  laid out, on the idb and native connectors alike; a tap on its button lands where it did.
- **Text in the pixels of a device turned in Simulator.app is read where simctl shows it**: the simctl connector's
  picture turns with the device, but its lines were placed on the portrait screen described when it was attached. They
  are now read on a screen of the picture's own shape, which the snapshot and `sim_device info` say.

### Added

- **The relay's `--run-dir`**, for a host that runs it itself -- `relay_command(run_dir=...)` and
  `DaemonHost.agent(..., run_dir=...)` add it: a call that finds nothing listening reads the port the daemon listens
  on now from `daemon.json` in that folder and goes there, still on 127.0.0.1 with its own path. The file is believed
  only when it and its folder are yours, nobody else may write to either, and the process it names is yours and
  running; a start under way in that folder is waited out first.
- **`make live-device`**, for contributors: a real device's lifecycle on a cabled phone, opt-in like `make live` --
  reconnecting, unplugging and plugging back in (it asks you to), putting back what changed after a crash -- with
  every xcrun call about the phone checked, and one that would reboot, shut down or erase it refused before it is
  sent. `SIM_MIRROR_LIVE_DEVICE_UDID` names the phone; CI and `make test` never run it.
- **A host sharing the daemon can pause agents on a device**, as a host embedding SimMirror can with `InputPause`:
  `PUT /api/v1/scopes/{scope}/pause` with `{"seconds": N}` -- `DaemonHost.pause(scope_id, seconds)` -- keeps agents'
  gestures off the device the scope uses until it is lifted (`DELETE`, `DaemonHost.resume`) or its seconds run out,
  ten minutes at most, so a host that crashed never leaves agents held back; `GET` (`DaemonHost.paused`) says how it
  stands. A host's, a viewer's or the admin's token may set it, never an agent's. Protocol v1 gains `Pause`.
- Protocol v1, all optional to read: a device's `appearance` (`light`, `dark`, or `null` until SimMirror knows) in its
  status, read once when its screen is first shown and told whenever SimMirror changes it; and `InputRefused`, a
  person's input the device did not take and why, sent only to the viewer it came from, at most once each
  `INPUT_REFUSED_EVERY_MS` (1000).
- `sim-mirror doctor` says when the folder it runs in is a git worktree whose scope has none of the settings its main
  checkout's scope has -- so SimMirror started there runs without them -- and gives the command that copies them:
  `sim-mirror config copy --from <scope> --scope <scope>`, new, which keeps any value the target sets already. The
  doctor itself still changes nothing.
- **Observe mode** for a walkthrough on an account the agent must not change: with `agent.observe` on for a scope,
  `sim_act` refuses a tap, a long press or typing into an element whose label or identifier reads like Delete,
  Remove, Reset, Sign out, Unlink, Save, Apply, Send, Buy and the like -- by its ref, or by a point that lands on it
  -- unless the call says `confirm: true`, the new `sim_act` argument, which counts for that call alone. So are a
  sideways swipe or drag on a list row (a swipe-to-delete) or on a row whose swipe actions idb_companion says delete,
  a drag that ends on the trash, and `submit` or `press: return` while a button on the screen, or the keyboard's send
  key, reads that way -- never in a search field. Swiping up or down, and back from the screen's edge, are not. Words
  are matched whole, in an identifier too (`deleteAccountButton`, an icon's `trash.fill`), and `trash`, `xmark.bin` and
  `minus.circle` -- the SF Symbols of icon-only buttons that delete -- are in the list; `agent.observe_words` replaces the English words, for an app's own. The words of German,
  Spanish, French, Italian, Japanese, Korean, Dutch, Polish, Portuguese, Russian, Turkish, Ukrainian and Chinese are
  matched beside them, all at once, since an app is not always in its device's language: `agent.observe_languages`,
  new, narrows the list. An alert's destructive button is refused by what it says: accessibility does not say it is
  destructive.
- **The app on a simulator can say which commit it was built from**: with `build.stamp_source` on, `sim_build_run`
  installs a copy of the app whose `Info.plist` holds `SIM_MIRROR_SOURCE_SHA` and `SIM_MIRROR_SOURCE_DIRTY`, signed
  again ad hoc as Xcode signs a simulator's app; the project and the app in DerivedData are untouched, and a real
  device's app is never stamped. `sim_app` `info`, new, names the installed app and its version, reads the stamp back
  and says whether it is the code in the folder now, so an agent can check before it records a walkthrough.
- `sim_build_run` and `sim_test` take `folder`, the folder to build.
- The relay passes on the client's MCP roots (`--roots-header`, and `relay_command(roots_header=...)`), and `Caller`
  has the folders the agent's client works in (`roots`).
- `build.expected_bundle_id`: the app `sim_build_run` should install. A build of another app is not installed, and
  the answer names both bundle ids.
- **`sim_device stop`** ends the agent's session on its device -- its screens closed, its companion stopped -- and
  `shutdown: true` shuts a simulator down too. An agent asked to stop the simulator no longer has to find and kill
  processes. A real device is never shut down or powered off, and a simulator another project still uses keeps
  running for it; the answer says which.
- **`sim-mirror stop`** ends a project's session on its device, as the viewer's Stop does, and `--shutdown` shuts its
  simulator down too. `--daemon` stops the daemon after it, only once the daemon serves no other project -- it names
  each project still running a device, held by an agent or building, unless `--force` -- and waits for it to stop. With
  no daemon running there is nothing to stop, and none is started. The scope's stop route answers `shut_down` beside
  `stopped`, and a new admin route, `GET /api/v1/admin/in-use`, lists the scopes the daemon serves.
- **`InputPause`**, an optional seam on `sim_mirror.api` passed to `Runtime.build(pause=...)`: a host that knows its
  person has a real phone in hand tells agents to keep their gestures off it. SimMirror sees a person's input only
  through a viewer, never a finger on the phone's own screen; while the host answers paused, a batch of `sim_act`
  steps waits two seconds for it to lift, then refuses saying why, and a batch under way stops before its next
  gesture. `sim_mirror.testing` has `FakeInputPause`. Nothing changes in the protocol.
- `tests/contract/test_physical_embedding.py`: what an embedding host can rely on of a real device, checked through
  `sim_mirror.api` alone.
- **Recordings small enough for a pull request.** `sim_record start` takes `preset: "pr"` -- an MP4 450 pixels wide,
  H.264, at a low bitrate, about 1.5 MB a minute of an iPhone's screen where full size is about 17 -- and `width` and `quality` of its
  own; `sim-mirror record start` takes `--preset`, `--width` and `--quality`. Two settings set them for every
  recording: `recording.mp4_width` (0, the default, keeps the screen's width) and `recording.mp4_quality` (`low`,
  `medium` or `high`, the default, as before), a bitrate for each pixel so a smaller movie is smaller in proportion.
- `sim_record stop` says when an MP4 is over the 10 MB a GitHub pull request takes on the free plan, and how to make
  the next one smaller.
- `sim_record` keeps a copy for a pull request beside the full-size recording when asked: `also: "pr"` on `start` or
  `stop` (and `sim-mirror record start --also pr`, `POST /recording`'s `also`) renders `<id>.pr.mp4` from the same
  recording, as the `pr` preset makes it, beside the files the settings ask for, and `stop` names it.
- **The viewer's Record button can keep a recording for a pull request**: a caret beside it chooses Full size, For a
  pull request (`preset: "pr"`) or Both (`also: "pr"`), sent in `POST /recording`'s body, and shows `PR` or `+PR` while
  it is not full size. After stop, each file's button says its pixel size beside its size, and the copy's says it is
  for a pull request. A server older than these options records at full size, and the note says when no copy was kept.
  A transport's `startRecording` takes the ask as an optional second argument.
- **`sim_device rotate` turns a simulator**, as Simulator.app's Device › Rotate does, so an agent can check a
  landscape layout without a person turning it: `to` is `portrait`, `landscape_left`, `landscape_right` or
  `upside_down` -- the way the app should lie, as snapshots name it. The answer says how the app on screen then lies,
  once it has stopped moving, and what changed: an app that runs only upright stays portrait, and an iPhone without a
  Home button is never upside down. Only the native connector can, on a simulator: the protocol gains the `rotate`
  capability and the native helper a `rotate` request and feature, and a helper built before it is used as before but
  not asked to turn. idb, simctl and real devices refuse it saying why. `sim_mirror.testing`'s `FakeConnector` gives a
  session that turns when its capabilities include `rotate`, and `FakeEngine` records each turn.
- **Observe mode refuses a button its app styles destructive, whatever it says**: a destructive alert button labeled
  "Yes", "Continue" or a word in a language with no list got through, since accessibility reads a `UIAlertAction`
  styled `.destructive` as any other button -- with the same traits as the alert's Cancel, on idb_companion and the
  native helper alike. An app built with the app SDK now marks it: `protocol/app-sdk/v1` gains the `destructive`
  trait (additive; a receiver leaves out a trait it does not know), which SimMirrorKit gives an alert's or an action
  sheet's `.destructive` actions -- SwiftUI's `.alert` and `.confirmationDialog` with a `Button(role: .destructive)`
  too -- and, while it reads SwiftUI's debug data, a `Button(role: .destructive)` drawn in place. A snapshot marks the
  element accessibility read in the same place, and observe mode refuses a tap, a long press, typing, a sideways swipe
  or a drop on it, or return where it is, saying "is a button its app styles destructive", unless the call says
  `confirm: true`. A menu's destructive item and a row's destructive swipe action are not marked: they are still
  refused by what they say.

### Changed

- `build.configuration` is empty by default, which is the configuration the scheme builds with; set it to build one
  configuration whatever the scheme says. A value already set is used as before.
- **`sim_device restart` on a real device** says what it does: it starts SimMirror's session on the device over --
  the cable screen, WebDriverAgent and the log attached again, its viewers kept -- and answers `reconnected`, saying
  the device itself was not restarted. It answered `restarted`, though no phone is ever restarted. One that cannot be
  reached is refused with why, and nothing takes its place. A simulator's restart is unchanged.
- `sim_device boot` and `info` describe a real device's session as opened, not the device as started or powered on.

## [2.0.1] - 2026-09-29

Found by driving a real app on a real iPhone through the 2.0.0 plugin.

### Fixed

- **A tap in a batch after a step that changed the screen** lands where the screen now has its ref, or is refused: a
  ref was touched where the last snapshot had it, so after a step that opened the keyboard, a tap meant for a button
  under it typed a letter. A ref after a step that touched the screen is looked up again first.
- **A plugin update takes effect at once**: `sim-mirror mcp` found a daemon of an older SimMirror still running and
  used it, so the tools stayed the old version's. It now stops a daemon older than itself and starts its own, whose
  viewers and other clients reconnect; a newer one is used as it is.
- **A screen WebDriverAgent cannot read quickly** -- a busy web page in Safari -- is read from its pixels after 5
  seconds, not after WebDriverAgent's 30-second request timeout, so a wait for the screen to settle is not spent
  waiting on one request.

### Added

- `sim_record stop` says when a GIF is over the 10 MB GitHub shows inline, and how to make the next one smaller.

### Changed

- The README, the GitHub description, the package, plugin, marketplace, registry and viewer descriptions, and the
  plugin skill's trigger say what 2.0 covers: real iPhones beside simulators, and recording.

## [2.0.0] - 2026-09-29

SimMirror 2.0: real devices. An iPhone or iPad connected to the Mac is shown and driven beside the simulators, its screen live over
the cable, and touched, typed on and read through a WebDriverAgent built with your own team. Every screen can be
recorded as an MP4 or a GIF with its touches drawn in, and a device's status bar, place, text size and contrast can be
changed and are put back. A major release for what it brings, not for what it breaks: everything 1.x promised
holds, and `compat/surface-v2.json` now promises it with all 2.0 adds.

### Added

- **Real devices, tier 1** ([#16](https://github.com/AndrewKochulab/sim-mirror/issues/16)). With
  `real_devices.enabled`, the iPhones and iPads the Mac knows are listed beside the simulators -- in the viewer's
  picker, `sim-mirror devices` and `sim_device info` -- each with how it is connected and what stands in its way, and
  a person or an agent may pick one. Through Xcode's `devicectl`, with no signing, the new `iphone` connector shows its screen a
  screenshot a second, installs, launches and quits apps, opens URLs, changes how it looks and where it is, and
  `sim_build_run` and `sim_test` build for it with the project's own signing, Xcode registering the device. Its log is read over the
  cable through the device's own lockdown with the Mac's existing pairing record, kept up to
  `real_devices.log_buffer_mb`; nothing pairs, changes trust or writes to the device. A remembered device that is
  gone is never replaced by a simulator, and letting one go never shuts it down.
- **Agents list and switch devices.** `sim_device list` shows the simulators and connected devices a project could use,
  and `sim_device choose` switches to one, whoever watches following; a real device while
  `real_devices.agents_choose` is on (sensitive; off for a host that embeds SimMirror).
  See [Real devices](docs/real-devices.md).
- **The cable screen.** `sim-mirror-helper capture` reads a cabled device's screen through AVFoundation, the way
  QuickTime does, and serves it as a simulator's: screenshots and H.264. macOS asks the Camera permission of the
  helper once. The capture runs while the screen is watched and for 30 seconds after. Measured on an iPhone 14 Pro:
  7.5 s to the first picture from cold, screenshots in 6 to 24 ms, the first H.264 unit in 28 ms and 28 fps at 30.
  `real_devices.screen` (`auto`, `usb`, `wda`, `screenshot`) chooses where a device's screen comes from.
- **Real devices, tier 2: WebDriverAgent** ([#17](https://github.com/AndrewKochulab/sim-mirror/issues/17)).
  A person sets it up once -- **Set up touch** in the viewer (`GET`/`POST /device/touch`), or `sim-mirror wda
  setup` -- which fetches WebDriverAgent 16.12.10, refuses it unless its SHA-256 is the one pinned, and builds it on the
  Mac for the device under a bundle id of SimMirror's own. It is signed by the project's own team, else
  `real_devices.team_id`, else the Mac's only team, so projects with different teams share one device; after the
  first setup a new Xcode or another device is built for by itself. `sim-mirror wda teams|status|uninstall` say and
  undo what is set up.
  Its API listens only on the device's loopback, reached through usbmuxd over the cable, and SimMirror changes its
  source so its MJPEG stream is bound there too, and so a touch's points are used as given rather than each looked up
  against the app. It is told to act at once rather than wait for the app to go idle, and a stroke is sent with at most
  four points: on an iPhone 14 Pro a tap takes 0.34 s (1.85 to 2.5 s before) and a half-second drag is done 0.85 s
  after the finger lifts (7 to 11 s before). A session it drives touches, types any text whole with no pasteboard,
  presses Home and Lock, and reads the element tree for `sim_snapshot`. `real_devices.wda.enabled` (on; off for a
  host that embeds SimMirror), `wda.path`, `wda.startup_timeout` and `wda.keep_running` set it up.
- **Recording** ([Recording](docs/recording.md)). `sim_record` (`start`, `stop`, `status`, `list`), the viewer's Record
  button and `sim-mirror record start|stop|list` keep a device's screen as an MP4 (H.264 or HEVC), an animated GIF or
  both, with each touch -- the agent's and a person's -- drawn where it landed, sped up if asked, and a demo status bar
  while it records. The native helper renders them through AVFoundation, VideoToolbox and ImageIO, with no ffmpeg.
  They are kept private in `recording.folder` (SimMirror in Movies by default); the settings panel has a Recording tab.
- **A device's look and place.** `sim_device` gains `status_bar` (a demo one, or `clear`), `location` (a place, or
  waypoints to move along), `clear_location`, `text_size`, `contrast` and `reduce_motion`, each only where the device
  can; the viewer's Display menu and `sim-mirror device appearance|status-bar|location|clear-location|text-size|
  contrast|reduce-motion` make the same changes. `device.status_bar = "demo"` shows the demo status bar while
  SimMirror drives a device.
- **What SimMirror changes is put back.** A device's appearance, status bar, text size, contrast, reduced motion and
  location are read first and put back when the device is let go, before its session closes -- on real devices by
  default (`device.restore_changes`: `real_devices`, `all` or `off`). Each change is written down in a private file in
  the run folder, and the next start puts back what a run that crashed or was killed left changed.
- **Routes**: `POST` and `DELETE /recording`, `GET /recordings`, `GET /recordings/{name}` (only files the recordings
  folder holds), `POST /device/settings`, and `GET` and `POST /device/touch`.
- **The doctor** checks real devices, the cable screen, WebDriverAgent and recording.
- **Protocol**, additively: `Device` has `kind`, `connection` and `recording`; `DeviceChoice` has `kind`,
  `connection`, `detail` and `usable`; the capabilities `record`, `status_bar`, `location` and `accessibility`; and
  `RecordingState`, `Recording`, `RecordingList` and `TouchSetup`. A viewer from before ignores them.
- **Sensitive settings**: `real_devices.enabled`, `real_devices.agents_choose`, `real_devices.developer_dir`,
  `real_devices.team_id`, `real_devices.wda.enabled`, `real_devices.wda.path` and `recording.folder` wait for a code
  from the terminal when a page changes them.

### Changed

- Each kind of device has a backend (`core.backends`), and what SimMirror asks of a device -- installing, launching,
  URLs, the pasteboard, light and dark, the log -- goes through its `DeviceControl`; the simulator's is what simctl did
  before. Only simulators count against `device.max_booted`.
- Each `sim_app` action needs its own capability and refuses naming it, so a connector that can launch but not read
  logs is no longer asked to.
- `sim_device appearance` needs the `appearance` capability, and a person's light and dark switch is put back like any
  other change where changes are.
- The native helper's screen code reads any pixel source, a simulator's framebuffer or a cabled device's screen
  (`ScreenFeed`).

## [1.2.0] - 2026-09-17

SimMirror 1.2: deeper screen understanding. SimMirror drives simulators with its own native helper, so idb_companion is
no longer needed; a screen whose accessibility says nothing is read from its pixels, and waits settle past animations
that never stop; an app under development can share its own UIKit and SwiftUI views through SimMirrorKit; and SimMirror
installs with Homebrew. Everything 1.0 made stable holds: 1.2 only adds.

### Added

- **A native connector: SimMirror drives a simulator with its own helper, and idb_companion is no longer needed**
  ([#11](https://github.com/AndrewKochulab/sim-mirror/issues/11)). `sim-mirror-helper`, a Swift program in `helper/`,
  reads a device's framebuffer, streams H.264 from VideoToolbox's low-latency encoder or JPEG, sends touches, buttons
  and keys through the simulator's input service (dtuhid, or Indigo before CoreSimulator 1155.4) and reads the element
  tree, over a unix socket. `auto` now tries `native`, then `idb`, then `simctl`, and a device the helper cannot reach
  -- it does not start in time, or its input does not answer -- falls back to the next connector that can do as much,
  saying why. Measured with the new `benchmarks/connector_latency.py` on iOS 26.5 and 27.0, its first H.264 frame
  comes 250 to 300 ms sooner from attaching than idb's, and its screenshots, snapshots and input are as fast or faster;
  attaching takes 60 to 70 ms longer, spent warming the encoders ([Connectors](docs/connectors.md#native)). idb stays,
  used by `auto` when the helper cannot be, and always with `connectors.preferred = "idb"`.
- **The wheel carries the helper.** A release builds it for both Mac architectures, signs it ad hoc and puts it in the
  wheel, now tagged `macosx_14_0_universal2`; every wheel and the sdist carry its Swift package, and
  `sim-mirror helper build` builds it with the Xcode in use where there is no helper -- a Homebrew install, a git
  checkout. `sim-mirror helper status` says which helper is used and why. The quickstart no longer installs
  idb_companion.
- **Settings for it**, in the settings panel's Connectors tab: `connectors.native.helper_path` (sensitive, like the
  companion's), `hid_transport`, `startup_timeout` and `idle_key_frames`. `connectors.preferred` suggests the
  connectors installed. `sim-mirror doctor` checks the helper, and that it reaches a booted simulator's screen, input
  and element tree without tapping; a missing idb_companion is no longer a warning while the helper works.
- **A screen accessibility says nothing about is read from its pixels**
  ([#14](https://github.com/AndrewKochulab/sim-mirror/issues/14)). A game, a canvas, an app still loading or one whose
  accessibility stopped answering reads as the text macOS's Vision finds in it: text elements with refs to tap and
  text to wait for, and a note that says so. A device whose connector reads no tree -- simctl -- is now offered
  `sim_snapshot` and read the same way. `perception.ocr` (`fallback` by default, `merge`, `off`) says when, and
  `perception.ocr_level`, `ocr_languages`, `ocr_correction`, `ocr_min_confidence` and `ocr_timeout_ms` how; they are
  the settings panel's new **Screen reading** tab. The reader is a small Swift helper SimMirror compiles with the
  scope's Xcode on first use (about 7 seconds) and keeps under its state folder; `sim-mirror doctor` checks it compiles
  and reads. SimMirror now depends on Pillow.
- **The viewer outlines what was read** while `perception.ocr_overlay` is on, over the screen and never in it: a
  `screen_text` message (`protocol/v1/screen-text.schema.json`, `SCREEN_TEXT_MAX_BOXES`) carries each reading's boxes,
  and an empty one clears them before the screen changes. Pointing at a box says its text and how sure the reading
  was. `--sim-mirror-screen-text` themes the boxes; a viewer from before ignores the message.
- **A settle wait lets go of animations that never stop.** `perception.settle` is `perceptual` by default: a coarse
  grid of the screen's brightness is compared with the look the quiet time began with, and small places that keep
  changing -- a spinner, a pulsing dot -- stop being watched, which the answer says. A one-off change still starts the
  quiet time again, a slow fade is not taken for stillness, and a focused field's row is left out on every connector.
  `perception.settle_tolerance` and `perception.settle_grid` tune it; `exact` is 1.0's settling.

- **A Homebrew tap** ([#19](https://github.com/AndrewKochulab/sim-mirror/issues/19)):
  `brew install andrewkochulab/tap/sim-mirror`. The formula lives in
  [AndrewKochulab/homebrew-tap](https://github.com/AndrewKochulab/homebrew-tap), built from the PyPI release, and a
  daily job there updates, builds and tests it once a new release has been on PyPI for a day. The template in
  `packaging/homebrew/` is gone; the tap is the formula's one home.

- **An optional in-app debug SDK for SwiftUI and UIKit hierarchies**
  ([#13](https://github.com/AndrewKochulab/sim-mirror/issues/13)). **SimMirrorKit**, a Swift package at the top of the
  repository, is what an app under development links and starts with `SimMirror.start()`: in a Debug build on the
  simulator it answers SimMirror, on 127.0.0.1 with a new secret each launch, with its own views -- described by class,
  traits and tap gestures, labeled from what they say, the text inside them or their image, cut to what shows and what a
  modal leaves reachable. `.simMirror(...)` names a SwiftUI view, `SimMirror.register(describer:)` says what a custom
  UIKit view is, and reading SwiftUI's debug data is opt-in on iOS 26. Nothing of it is compiled into a Release build
  (`make sdk-release-check`). See [The app SDK](docs/app-sdk.md).
- **Snapshots merge what the app in front shares**, whichever connector drives the device: what accessibility leaves
  out is added -- a tappable card, a hand-drawn control, a tab bar -- and what it found without a label, or what the
  app's developer named, is named in place, so a tap lands where it did. `connectors.app.merge` (on; nothing changes
  while no app shares), `name_unlabeled`, `timeout_ms` and `max_nodes`, in the settings panel's Connectors tab. The
  viewer shows a `<app> · SDK` chip while an app shares, `sim-mirror doctor` has an **app hierarchy** check, and
  `sim-mirror app hierarchy` prints what the app in front shares. The app and SimMirror speak `protocol/app-sdk/v1`, a
  preview with its own version; `examples/app-sdk` is a sample app, and its recordings are the protocol's examples.
- **The app SDK is tested on a simulator**: `make sdk-lint`, `sdk-test`, `sdk-app-test`, `sdk-coverage` (every source
  file at 98%, merged over the package's tests and the sample app's hosted ones with llvm-cov) and
  `sdk-release-check`, and CI's App SDK job runs its tests on its own Xcode.

### Changed

- The idb connector's process handling -- pid files, process groups, ending orphans -- is shared with the native
  helper's (`connectors.helper_process`); what it does is unchanged.
- The settings schema's text rule has `suggestions`, a list a panel may offer for a text setting, or null.
- `mcpbridge`'s client speaks through `platform.json_lines`, which SimMirror's text reader uses too; a program started
  again before its readers first ran is now read rightly.
- `Runtime.build` takes `vision`, the text reader; its `hierarchy` default is now a `CombinedExtraReaders`, the one slot
  more than one kind of extra reader shares.
- Snapshot readers are read at once rather than one after another, and a later reader can name what the first found
  without a label (`NamingReader`). An element with no label that a later reader finds where an earlier one already
  says its value is not added again: Xcode's page indicator on the home screen, which repeated idb's search slider, is
  no longer listed twice.
- `scripts/check_swift_coverage.py` takes `--under`, the sources it gates, so the native helper and the app SDK share it.

## [1.0.0] - 2026-09-17

SimMirror 1.0. The agent tools, protocol v1 -- now with what the daemon's HTTP routes answer -- `sim_mirror.api`, the
viewer package, settings and the command line are stable, and `compat/surface-v1.json` holds every 1.x release to them
(see [Stability](docs/stability.md)). The settings panel's routes and the host routes leave preview, the agent's cursor
stays while the agent works, and SimMirror installs from PyPI, npm and the MCP Registry.

### Added

- **The agent's cursor stays while the agent works.** It used to leave five seconds after each gesture, so it blinked
  out while the agent thought and vanished for a whole build or test run. Now it rests, dimmed, where the agent last
  acted, and leaves `agent.cursor_linger_s` after the agent's last tool call (60 seconds; `0` for the old behaviour). A
  tool call sends a new `working` agent event when it starts, every `WORKING_EVERY_S` (10) while it runs and when it
  ends, saying whether it still runs -- a running call holds the cursor however short its linger -- and every agent
  event carries `linger_ms`; a viewer from before ignores both. The cursor is drawn by the viewer over the
  screen, so no screenshot or recording of the device shows it.

- **What 1.0 promises is written down and checked** ([#5](https://github.com/AndrewKochulab/sim-mirror/issues/5)).
  [`compat/surface-v1.json`](compat/surface-v1.json) records the surface -- `sim_mirror.api`'s names with their
  parameters and fields, protocol `v1`'s schemas, constants and close codes, the tools' arguments and `sim_act`'s steps,
  the settings and their variables, the commands and flags, and the viewer package's exports, element, events, parts,
  custom properties and option types -- and `scripts/surface.py`, run by the tests, names every way the code stops
  keeping it, while an addition passes. [Stability](docs/stability.md) says what is and is not covered.
- **What the daemon's routes answer is in the protocol**: `protocol/v1/http.schema.json` describes the health check,
  stopping and choosing a device, the device list, embed tickets, spending a code, an agent's lease, a host's token
  records, the agent manifest and a tool's result, and a refusal. A contract test drives a daemon through every route a
  host, a viewer and an agent use and validates each answer. `sim_mirror.protocol` and the viewer package export the
  new types.

- The daemon's log names the encoding each viewer is streamed, what the viewer decodes and what was offered -- `a viewer
  of <udid> streams h264: it decodes h264, jpeg, and h264, jpeg is offered` -- which is what a viewer stuck on JPEG comes
  down to ([Troubleshooting](docs/troubleshooting.md#only-jpeg-never-h264)).
- Safari is verified in the [compatibility table](docs/compatibility.md)
  ([#8](https://github.com/AndrewKochulab/sim-mirror/issues/8)): Safari 26.6.2 decoded H.264, and took a person's tap and
  an agent's, with its cursor. Firefox, Edge, Xcode 16.4, macOS 15, Codex and Cursor stay expected until a real run or
  a compatibility report checks them.

### Changed

- **The settings routes and seams, the host routes, `DaemonHost` and the names beside them are no longer preview**:
  they are stable with the rest from 1.0.
- `/healthz` always sends `proof` and `token_proof`, `null` when not asked for, as the protocol's rule that every
  property is always sent requires. A command line or host that treated a missing proof as none reads `null` the same.
- `DaemonHost`'s methods are typed with the protocol's shapes (`ScopeStatus`, `Started`, `DeviceChoice`,
  `SettingsView`, `TokenRecord`, `MadeToken`) instead of `dict[str, Any]`; they answer the same dicts.
- Only the host's parameters of `Runtime.build` are promised: `config`, `state`, `policy`, `memory`, `copy`, `usage` and
  `may_share`. The rest, and `Runtime`'s fields, are how SimMirror's own tests assemble one. The connector entry point
  is not stable in 1.x either; the [connector guide](docs/contributing/connector-guide.md) says to pin a minor version.
- **SimMirror installs from PyPI, and its viewer from npm** ([#6](https://github.com/AndrewKochulab/sim-mirror/issues/6)):
  `uv tool install sim-mirror==0.2.0`, `uvx --from sim-mirror==0.2.0 sim-mirror mcp` in client configurations and the
  plugin, and `npm install @andrewkochulab/sim-mirror@0.2.0` -- where every install named a release tag or a release
  asset. `check_distribution.py` holds those pins to the package's version as it did the tags.
- The release workflow publishes to npm by trusted publishing, as it already did to PyPI, so no npm token is stored.
- **SimMirror is in the [MCP Registry](https://registry.modelcontextprotocol.io)** as
  `io.github.AndrewKochulab/sim-mirror` ([#7](https://github.com/AndrewKochulab/sim-mirror/issues/7)): 0.2.0 was listed
  by hand, and the release workflow lists each later version once PyPI has it, signing in to the registry with GitHub
  Actions' OIDC token and a publisher pinned by version and checksum.

## [0.2.0] - 2026-09-17

Build and test leave preview; text reaches iOS 27 again; a settings panel in the viewer; Xcode 27's UI hierarchy read
through `mcpbridge`; and several applications sharing one daemon. The settings routes, the host routes and the names
they added to `sim_mirror.api` are preview until 1.0 -- see [Stability](docs/stability.md).

### Added

- **Several applications can share one daemon** ([#15](https://github.com/AndrewKochulab/sim-mirror/issues/15)), each
  with a **host token** for its namespaces instead of an admin token or a SimMirror of its own. See
  [Sharing the daemon between hosts](docs/embedding/shared-daemon.md):
  - `sim-mirror token create --kind host --scope 'notes:*' --root DIR` gives an application every scope whose id
    starts `notes:`, and no two hosts one namespace. A host reaches those scopes' person routes, embed tickets and
    settings (one scope at a time, a sensitive one confirmed at the terminal), and makes, lists and revokes `agent`
    and `viewer` tokens for them under `/api/v1/host/tokens`, naming only folders inside its own. Revoking a host
    revokes every token it made.
  - **Devices stay apart**: a scope never joins or picks a simulator another host's scope -- or the Mac's -- is
    running, and a picker leaves those out. A host's scopes are a group of their own, named for the namespace.
  - `sim_mirror.api.DaemonHost` does all of it from Python, answering `AgentAccess` -- an MCP server's command line,
    with the agent token in its environment only -- and raising `DaemonRefused` or `DaemonUnavailable`. It sends its
    token only after `/healthz` proves, with `token_proof`, that the listener knows it.
  - Scoped tokens take namespaces (`notes:*`) beside scope ids and `*`, and say which host made them.
  - `Runtime.build` takes `may_share`, whether two scopes may use one device; `SettingsEditor` has
    `may_write_every_scope`.

  Checked on 7491 with two hosts, over HTTP: each was refused the other's scopes, device and namespace, the Chrome
  embed page of one showed and took taps, Claude Code drove it through an agent token the host made, and revoking that
  host cut the agent off while the other kept working.

- **Xcode 27's UI hierarchy, through `mcpbridge`** ([#12](https://github.com/AndrewKochulab/sim-mirror/issues/12)).
  Measured on Xcode 27.0 with iOS 27.0 before it was built -- see [Connectors](docs/connectors.md#mcpbridge):
  - **A new `mcpbridge` connector**, chosen by name: the screen as simctl shows it, and snapshots read through Xcode's
    UI hierarchy, on a Mac without idb_companion. It offers no input: a tap through Xcode's tools answered after 3.3
    seconds.
  - **`connectors.mcpbridge.merge`**, off by default: a device idb drives is read both ways, and a snapshot adds what
    Xcode's hierarchy has and idb's accessibility tree does not -- Safari's heading, text and links on example.com
    (5 elements to 8, and an agent tapped the link), a widget's text, the status bar. Each snapshot takes 0.2 to 0.9
    seconds longer.
  - **`sim-mirror xcode approve`** has Xcode approve SimMirror to use its tools, which Xcode does for an agent that
    opens a project through them: it opens this folder's project, or the one named, and closes it again.
  - A simulator can be in one Xcode session at a time, so SimMirror's is ended a minute after its last read; one it
    left behind is taken back, and another agent's is named and left alone. Xcode never opens: mcpbridge reaches
    Xcode's tool service, which runs without a window, and follows `device.developer_dir` while `xcode-select` names
    Xcode 26.6.
  - `sim-mirror doctor` has an `xcode tools` check, which reads a booted simulator through Xcode when a scope does.
  - Readers merge by what an element says and where it is, whatever each reader calls it, and a snapshot says why a
    merged reader could not read. `Runtime.build` takes `hierarchy`, what snapshots merge in besides a connector's own
    tree; `ConnectorContext` carries `xcrun`; `HostCopy` has `xcode_approve_command`.
  - `sim_mirror.testing` has `FakeBridge`, Xcode's tools as Xcode 27.0 answered, and fixtures of the hierarchies and
    accessibility trees of six screens read both ways.

  **Not done, and why:** Xcode 26.6's `mcpbridge` is not used. It reaches only an Xcode that is open, and SimMirror does
  not open Xcode, so its tools were not measured.

- **A settings panel in the viewer.** `sim-mirror open --settings` puts every setting a gear away, a tab per section
  of config.toml, saved for one project or every project, checked whole and applied before it says so. It shows
  where each value comes from and when a change takes effect, and will not write a value an environment variable or
  the command line sets. A plain `sim-mirror open` page reads settings and changes none; a framed page never sees
  them. See [The settings panel](docs/settings.md).
  - **Sensitive settings wait for a person at the terminal.** A page's change to what SimMirror runs or who may
    reach it (`connectors.idb.companion_path`, `device.developer_dir`, `build.tools`, `server.*`, `security.*`) is
    held until **`sim-mirror settings confirm`** shows it and a code that confirms exactly that change, once.
  - The shapes are in the protocol (`settings.schema.json`); a host mounts `create_settings_router` with its own
    `SettingsStore`, `SettingsAuthenticator` and `Confirmations`, all new on `sim_mirror.api` and preview until
    1.0 -- or mounts nothing and changes nothing.
- The viewer's spacing scale has `--sim-mirror-space-5` to `--sim-mirror-space-7` (12px to 24px), which the settings
  panel uses to give each setting room.
- The configuration reference says, for every setting, when a change takes effect, whether a scope may have its own
  value, and whether it is sensitive.

- **Build and test leave preview.** `sim_build_run` and `sim_test` are covered by
  [the stability policy](docs/stability.md) like the other tools, and stay off by default in a standalone install,
  since they run commands. Measured with a probe project on Xcode 26.6 and 27.0:
  - **`sim_test` takes `destination`** -- `{"name": "iPhone 17"}` or `{"udid": …}`, with `"runtime"` to choose between
    simulators of one name -- to run the tests on another simulator on this Mac without changing the one the project
    shows. Not one another project is running or testing on, nor one another process has claimed; a name that
    matches none or several is refused with the ones there are. [Security](docs/security.md) says so.
  - **A failing test is named as `only_testing` takes it back** -- `ProbeTests/TripTests/testDeliberatelyFails`,
    `ProbeTests/ParsingTests/countsTrips()` -- read from the test's URL, the one place a result bundle names the
    target, so an agent can run exactly that test again.
  - **A failure's file is shown where the project has it**, `Tests/Suites/ParsingTests.swift:6` rather than the bare
    `ParsingTests.swift:6` Xcode 26.6 gives, when only one file has that name, and relative to the project folder
    where Xcode 27.0 gives the whole path.
  - **Tests that do not build are answered with the compile errors** (`test FAILED · … · the tests did not build`).
    Such a run's summary says "unknown" and no tests, and its errors are only in the build's results, so it used to
    answer "0 passed, 0 failed".
  - Both tools take **`warnings`** to list warnings beside errors, and describe `test_plan` and `retries`.
  - **`build.test_diagnostics`**, off by default: whether a failed test run also collects the simulator's diagnostics.
- `sim_test` takes **`retries`**, giving a failing test that many more goes (`-retry-tests-on-failure`), and a run
  now reports what the retries revealed:
  - a test that **failed and then passed** is named as **flaky**, with the attempt it passed on. This is the one
    worth having: a flaky test is counted among the *passed* and appears nowhere in `testFailures`, so a run that
    only went green on the second go was, until now, indistinguishable from one that went green;
  - a failure that was retried says how many attempts it had, so "failed" is not read as "failed once".
  Both are read from `Repetition` nodes, whose shape is a fixture taken from a real run of the sample app on Xcode
  26.6 (`xcresult-test-*-retries.json`) rather than from the documentation.

**Not added, and why:** attachments. They appear in neither `xcresulttool get test-results summary` nor `tests` —
checked on that same bundle, with a test that keeps one — so each would cost another `xcresulttool` call per test,
to hand an agent a file it cannot open. If something wants them, it should ask for them by name.

- `sim-mirror doctor` says which Xcode SimMirror's programs run with and what named it (`device.developer_dir`,
  `DEVELOPER_DIR` or `xcode-select`), which Xcode the rest of the Mac uses when that is another, and — in a new
  `running companions` check — which Xcode each companion already running runs with.
- Xcode 27 is verified in the [compatibility table](docs/compatibility.md): Xcode 27.0 (27A266a) with iOS 27.0, beside
  Xcode 26.6, chosen both ways: the screen, touches, keys, typing, the element tree and the agent tools.

### Fixed

- **Typed text reaches an iOS 27 device.** Text went in as a paste, which iOS 27 refuses without a prompt
  ([#27](https://github.com/AndrewKochulab/sim-mirror/issues/27)). It is now typed as key presses when every character
  is on a US keyboard and the Mac's layout is US or ABC -- measured to arrive on iOS 26.5 and 27.0, without iOS 26's
  "Allow Paste" prompt either -- and pasted only otherwise. **`device.typing`** (`auto`, `keys`, `paste`) chooses; an
  agent's step that pastes to iOS 27 says why it pasted and that the paste may have been refused. Typed text gets iOS's
  smart punctuation, as a person's does.
- **A scheme, configuration or test plan named like `App (Staging)` can be built.** A refusal listed it among the
  names there were, then refused it when an agent used it: names were held to a pattern narrower than Xcode's. Any
  one-line name that does not start with `-` is now taken, and every name a refusal offers is one a call may give.
- **A test failure on Xcode 27 says where it happened.** Xcode 27.0 took the `File.swift:6:` out of the failure's
  message and put a `sourceLocation` beside it, so every failure was listed with no place. Both are read now.
- **A failed test run no longer goes on for up to ten minutes before answering.** xcodebuild collects the simulator's
  diagnostics after a failure by default -- `simctl diagnose --timeout=600`, measured on Xcode 26.6 and 27.0 --
  which the answer never needed. `sim_test` passes `-collect-test-diagnostics never` unless
  `build.test_diagnostics` is on.
- **Build and test refusals say what to do next**: a project that is not there lists the ones that are; a
  configuration the project lacks lists its configurations; no schemes says how to share one; a missing xcrun points
  at `sim-mirror doctor`; a run stopped at its limit names `build.timeout_minutes`; an unknown `build_id` lists recent
  runs; a build with no app to launch names the other schemes; an agent with no folder to build in is told how to
  give it one.
- **idb_companion runs with the scope's Xcode.** `device.developer_dir` reached simctl and xcodebuild but not the
  companion, which used whatever `xcode-select` named — so a device booted by one Xcode was shown and touched through
  another's SimulatorKit. Its pid file now names that Xcode on a second line, which the previous release still reads.
- **A running device follows a change of Xcode**, the way it already followed a change of connector: its screens are
  told it is restarting and come back on the new one.
- **The doctor's `xcode` check reads an inherited `DEVELOPER_DIR`**, as every program SimMirror starts does.
- **The doctor's `device hub` check sees Xcode 27's Device Hub.** It looked for a process named `Device Hub`; Xcode 27.0
  runs it as `DeviceHub`, so the check said "not open" while it was. Measured with it open: a device booted then still
  took taps, so the warning now says a simulator Device Hub has taken over *can* ignore them.
- **The doctor's tap waits for a new device's screen to be readable.** On a device's very first start it failed with
  "No translation object returned for simulator" — measured on Xcode 26.6 and 27.0 alike — and passed when run again.
- **Escape closes the device picker**, and no key, text, scroll or touch reaches the device while it is open: Escape
  used to go to the device (Safari) or do nothing (Chrome). The picker's rows take the arrow keys, Home and End.
- A viewer that left while its device restarted could leave a stream stop behind that failed with `KeyError: 'h264'`
  in the log fifteen seconds later.

### Changed

- `sim_mirror.testing.guards` refuses `mcpbridge` too; `FakeBridge` stands in for it.
- The doctor's tap check, on a connector chosen by name that cannot touch the device, says to choose one that can
  instead of saying to install idb_companion.
- `sim_mirror.testing.guards` refuses `defaults` too, which SimMirror now runs to read the Mac's keyboard layout;
  `FakeKeyboard` stands in for it, and `Runtime.build` takes `keyboard_is_us` for a host that wants to answer itself.
- **Test ids in `sim_test`'s answers carry their target, and an XCTest method has no `()`**:
  `ProbeTests/TripTests/testDeliberatelyFails` where it said `TripTests/testDeliberatelyFails()`. The old form could
  not be passed back to `only_testing`. `only_testing` and `skip_testing` accept ids with a colon or spaces.
- `build.configuration` accepts any build configuration name Xcode does, such as `Beta (Internal)`; one that starts
  with `-` is refused, as before.
- `HostCopy` has `build_folder_hint` and `no_build_folder()`, for a host to say how an agent gets a folder to build in.
- **`sim-mirror config set --scope` refuses `server.*` and `security.*`.** The daemon reads those for itself alone,
  so a scope's table never changed them; setting one there used to succeed and do nothing.
- `sim-mirror config list` names where each value comes from -- the variable, the scope's table, the command line --
  instead of guessing, which called a command-line value "environment" and a file's value under `--scope` so too.
- config.toml is written under a lock, flushed to disk, and keeps its file mode; a new one is the owner's only.
- `/api/v1/auth/exchange` also answers the session's `kind`, and `TransportError` carries the server's body.
- `sim_mirror.testing.guards` refuses `xcode-select` too: a test that asks the Mac which Xcode is selected passes on
  one Mac only. A host's own suite using the guard will see such a test refused; `FakeXcodeSelect` stands in for it.

**Measured, not changed:** how `tools/list` explains a refused credential. In Claude Code 2.1.273 the reason reaches
the agent through `initialize`'s instructions when the refusal is there from the start, and through the call's own
refusal whenever a tool is called — so an agent can already tell a broken credential from a scope that is off. A refusal
that begins mid-session, announced with `list_changed`, reached the model in none of five `tools/list` shapes tried
(an empty list, a JSON-RPC error — asked for four times — a `_meta` field, a log notification, a placeholder tool), and
two of them made the model believe the server had disconnected. None is worth a change on that evidence.

## [0.1.1] - 2026-09-16

Found by embedding SimMirror in a second host application. Each of these is a place where a host had to implement or
reach for something it should have been handed.

### Changed

- **Breaking, for host applications.** `StateStore` no longer has `devices_file`, and `Runtime.build` now asks for
  `memory`. Where a scope's device is remembered belongs to the `DeviceMemory` that reads it, not to the store every
  host must implement: a host with somewhere better to keep it — a row in its database — used to have to answer a
  question about a file it never wrote. `JsonDeviceMemory` now takes the path itself, so a standalone install builds
  one with `JsonDeviceMemory(state.devices_file())` and a host with its own memory implements nothing about files at
  all. `Runtime.build` asks rather than defaulting, so a host is never given a JSON file it did not choose.

### Added

- `sim_test` takes a **`test_plan`**, one of the scheme's test plans, passed to xcodebuild as `-testPlan`. Naming one
  the scheme does not have answers with the ones it does — an agent cannot see the scheme, so the alternative is
  guessing again. A scheme with no test plans says to leave the argument out rather than failing obscurely, and
  leaving it out is what happened before: Xcode runs the scheme's default. A plan named on `sim_build_run` is
  refused, because a build runs no tests. The plans are read once per project and re-read when it changes, like its
  schemes. Both shapes `xcodebuild -showTestPlans -json` answers with are fixtures measured on Xcode 26.6 — a list,
  and `null` for a scheme that has none.
- A test run says how many tests **failed as expected** (`XCTExpectFailure`) when any did. Without it the passed,
  failed and skipped counts do not add up to the tests there were, and a passing run reads as having lost one. A run
  with none is unchanged.
- `sim_mirror.api` exports `InvalidScope`, which `Scope` raises and a host has to catch; `JsonDeviceMemory`, so a host
  need not write a `DeviceMemory` of its own; and `claims_dir`, which is how every host on one Mac sees the same device
  claims and so refuses each other's devices rather than fighting over one. All three were reachable only by importing
  past the public surface.
- [What SimMirror promises not to break](docs/stability.md): what the agent tools, the protocol and the Python
  embedding API cover, what they deliberately do not — the words a tool answers with, the CLI's output, configuration
  defaults, the viewer's markup — and how a deprecation runs. It says plainly that none of it binds while SimMirror is
  `0.x`, and takes effect at 1.0.

## [0.1.0] - 2026-09-16

### Added

- Live viewer: H.264 over WebCodecs with a JPEG fallback, in a browser tab, an iframe or the `<sim-mirror>` web
  component; touch, drag, scroll, typing, paste, hardware buttons, appearance and a device picker.
- Agent cursor: every agent gesture announced and drawn before it lands.
- MCP tools `sim_device`, `sim_snapshot`, `sim_screenshot`, `sim_act` and `sim_app`, through `sim-mirror mcp` and a
  standard-library relay.
- Screen understanding: accessibility snapshots with stable refs, digests and diffs; batched steps with waits for text
  and for the screen to settle; token estimates.
- Connectors: idb (full control) and simctl (view-only), chosen automatically with the reason shown; third-party
  connectors through the `sim_mirror.connectors` entry point.
- `sim-mirror doctor` with a real test tap, and `serve`, `open`, `config`, `devices`, `token`, `tools` and `version`.
- A local daemon with a Host allowlist, exact Origin checks, hashed scoped tokens, one-shot login codes and embed
  tickets.
- Embedding: `sim_mirror.api` with seams and router factories for Python host applications.
- Build and test tools (`sim_build_run`, `sim_test`) as an opt-in preview.
- A Claude Code plugin and marketplace, an MCP registry entry, examples, a token benchmark and a Homebrew formula
  template.
- Documentation, with the tool, configuration, command-line, protocol and compatibility references generated from the
  code.
