# The web component and the viewer library

The npm package `@andrewkochulab/sim-mirror` is the viewer: a `<sim-mirror>` custom element for pages that would rather
write markup, and a `createViewer` function for applications that manage their own DOM. Both draw a scope's live
screen, take a person's input, and show the agent's cursor.

[examples/web-component](../../examples/web-component/) is a complete page.

## Install

It is [on npm](https://www.npmjs.com/package/@andrewkochulab/sim-mirror):

```sh
npm install @andrewkochulab/sim-mirror@3.14.0
```

It is an ES module with TypeScript types and no runtime dependencies; its styles are built in.
`index.js` is all a page needs to show a device; `places.js`, beside it, is loaded the first time something is opened over
or beside the device, such as the settings, or a film that was kept. A bundler takes both along; a page that serves the files itself serves both
from one folder.

## The element

```html
<sim-mirror server="http://127.0.0.1:7466" scope="demo" token="…" placement="page"></sim-mirror>

<script type="module">
  import { defineSimMirrorElement } from '@andrewkochulab/sim-mirror'
  defineSimMirrorElement()   // or defineSimMirrorElement('my-simulator')
</script>
```

| Attribute | Meaning |
|---|---|
| `server` | The SimMirror server, such as `http://127.0.0.1:7466`; the page's own origin when absent |
| `scope` | The scope whose simulator it shows; nothing is shown without one |
| `token` | A viewer token for the scope, sent as `Authorization: Bearer`; absent where the page's own origin or cookie lets it in |
| `placement` | `page` (the default), `dock` or `window` -- where the host shows it, which decides the buttons offered |
| `device` | One of the scope's devices, by UDID, to show instead of the scope's own; absent, it follows the scope's own device |
| `usage` | `host` for a page that says itself who uses the device; the viewer then leaves its own line about it out |

Changing `server`, `scope`, `token`, `device` or `usage` starts the viewer afresh; changing `placement` does not reconnect.
Removing the element closes its socket. It draws in an open shadow root.

| Event | `detail` |
|---|---|
| `sim-mirror:state` | `{device, connector, capabilities, viewOnly, connected}` whenever one of them changes |
| `sim-mirror:place` | `{placement}`: a person asked to move the viewer to a dock or a window (not offered on a page) |
| `sim-mirror:device` | `{udid}`: a person picked what it shows -- a device's UDID, or `null` to follow the scope's own again. The `device` attribute is set or removed to match, without starting afresh |
| `sim-mirror:saved` | `{id, kind, file}`: a film or a picture made in this viewer is kept; `kind` is `film` or `picture`, and `file` the name its transport's `recordingFile` reads |
| `sim-mirror:close` | `null`: a person closed the viewer |

Events bubble and cross the shadow boundary.

### What the page brings of its own

A page that already shows who works on what says so in its own words: with `usage="host"` the viewer has no line on who
uses the device. The agent's pointer still shows where it presses.

The `actions` property adds to the viewer's menus what the page can do. Each stands behind the dots of the device, and
behind those of each film and picture kept:

```js
const viewer = document.querySelector('sim-mirror')
viewer.actions = [{
  id: 'attach', label: 'Attach to the note', icon: 'link',
  async run(pressed) {
    // Behind the dots of the device there is no file.
    if (pressed) note.attach(await pressed.read(), pressed.file.name)
  },
}]
```

`icon` is one of `ICON_NAMES`, and may be left out. `pressed` has the `recording`, its first `file` -- a film at its full
size, or the picture -- and `read()`, which answers it as a `Blob`. Other actions can be set at any time, without
starting the viewer again.

### One device per view

A scope has a device of its own: the one its agents start on and a person's pick replaces. A view follows it -- when
a person or an agent moves the scope to another device, the view comes back on the new one by itself. Several agents of
one scope can each work on a device of their own, though, and a view can show any of them: give it `device`. It
then shows that device, comes back to it after a restart, and never moves the scope's own device or its agents, so two
elements side by side show two devices:

```html
<sim-mirror scope="demo" token="…" device="00000000-0000-0000-0000-000000000001"></sim-mirror>
<sim-mirror scope="demo" token="…" device="00000000-0000-0000-0000-000000000002"></sim-mirror>
```

Its list of devices says which agents work on each. Picking one opens it in this view alone, in a tab beside those
already open; closing a tab lets nothing go. Behind the dots of the bar, *Use for the project* makes the device shown
the scope's own, which the views following the scope's own -- and the agents working on the old one -- move to, and
*Follow the project* drops the view's own device.

### What stands where

| Part | What is there |
|---|---|
| The top | The devices open in this view, a plus that opens another, who works on the one shown, how long it has been recorded, the settings, [all that is kept](../recording.md#all-that-is-kept) beside the device, and *Close* where the page listens for it |
| The stage | The device in its frame, as large as the room lets it be. A note stands above it and takes its room there, so it covers nothing. Without a picture, the reason stands on the device's own screen, with a way on ([what the viewer says](../what-the-viewer-says.md)) |
| The bar | What a hand does often: the device's own buttons, a recording of it, how it looks and where it is. Everything else is behind the dots |
| The foot | How the device stands, what it is, whether a person can only look at it, and how large it is drawn: a press makes it larger than the room, and fits it in again |

A button the device cannot press is not there, nor one the transport has no call for. With `placement` `dock` or
`window`, and on a page narrower than 700 px, one device's name stands in place of the tabs, and what the bar has no
room for is behind the dots.

**Under a finger** -- on a phone, or on an iPad -- each button is at least 44 px to press, and two fingers never make the
page larger, wherever in the view they are. On a phone's page a menu, a dialog and the settings are sheets at the foot;
drawn down by its top edge, a sheet closes. The text of a field is 16 px there, as a phone's browser makes the page
larger for anything smaller. A page that keeps its browser from that, such as an app's own web view, sets
`--sim-mirror-font-size`, and fields are written in that size.

All of it works from the keyboard: the arrow keys walk the tabs, the bar and each menu, a letter goes to the next row
that begins with it, and Escape closes a menu and gives focus back to its button.

### Getting a token without putting one in the page

The page's backend mints a one-shot [embed ticket](iframe.md#2-mint-a-ticket-on-your-backend); the page spends it for
a viewer token that lives only in its memory:

```js
const { server, scope, ticket } = await (await fetch('/api/embed-ticket', { method: 'POST' })).json()
const exchanged = await fetch(`${server}/api/v1/auth/exchange`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ code: ticket }),
})
const { data } = await exchanged.json()
element.setAttribute('server', server)
element.setAttribute('token', data.token)
element.setAttribute('scope', scope)
```

The daemon must allow the page's origin, for its API and its screen socket:

```toml
[security]
allowed_origins = ["https://my-app.example"]
```

## Theming

The viewer has a look of its own, dark and light. It is as the system is, and changes with it, unless the scope's
`viewer.appearance` says `dark` or `light`. Your page can set any of it: custom properties pass into the shadow root,
so set them on the element or on anything around it. **What your page sets always wins, in dark and in light.**

```css
sim-mirror {
  --sim-mirror-surface: #ffffff;
  --sim-mirror-surface-sunken: #f3f4f6;
  --sim-mirror-border: rgb(0 0 0 / 0.1);
  --sim-mirror-text: #1f2937;
  --sim-mirror-text-muted: #4b5563;
  --sim-mirror-accent: #2563eb;
}
```

Those six and `--sim-mirror-on-accent` are enough for a page with colours of its own. Each finer name follows one of
them while you do not set it, as the last column says, so nothing dark is left in a light page.

| Property | Styles | Not set, it follows |
|---|---|---|
| `--sim-mirror-surface` | The bar, a menu, a dialog | |
| `--sim-mirror-surface-sunken` | The stage behind the screen, and what stands beside it | `surface` |
| `--sim-mirror-ground` | Behind everything | `surface-sunken`, then `surface` |
| `--sim-mirror-lift`, `--sim-mirror-field`, `--sim-mirror-hover` | A box inside any of them, where one writes, a row under the pointer | a little of `text` |
| `--sim-mirror-border` | Edges of what floats | |
| `--sim-mirror-border-subtle`, `--sim-mirror-border-strong` | Between rows; around a field | `border` |
| `--sim-mirror-text`, `--sim-mirror-text-muted` | What one reads, and what explains it | |
| `--sim-mirror-text-quiet`, `--sim-mirror-text-off` | The smallest notes; what cannot be pressed | `text-muted` |
| `--sim-mirror-accent`, `--sim-mirror-on-accent` | The button that matters and a switch that is on, and text on them | |
| `--sim-mirror-accent-text`, `--sim-mirror-focus` | A link; the outline of where the keyboard is | `accent` |
| `--sim-mirror-cursor`, `--sim-mirror-cursor-text` | The agent's pointer, its label, its rings and the pill that names it, and text on them. A scope's `agent.cursor_color` wins over both, with white or near-black text chosen to read on it | `accent`, `on-accent` |
| `--sim-mirror-success`, `--sim-mirror-warning`, `--sim-mirror-danger` | The device's state | |
| `--sim-mirror-screen-text` | The boxes around text read from the screen's pixels, while `perception.ocr_overlay` is on | |
| `--sim-mirror-shadow` | Under what floats | |
| `--sim-mirror-radius`, `--sim-mirror-radius-full` | Corners | |
| `--sim-mirror-space-1` to `--sim-mirror-space-7` | Spacing, 2px to 24px | |
| `--sim-mirror-font`, `--sim-mirror-font-mono` | Letters, and letters of one width | |
| `--sim-mirror-font-size`, `--sim-mirror-font-size-small` | What one reads, 13.5px; what explains it, 12.5px | |
| `--sim-mirror-weight-medium`, `--sim-mirror-weight-strong` | 500 and 600 | |
| `--sim-mirror-ease`, `--sim-mirror-ease-settle`, `--sim-mirror-ease-sheet` | How things move: what appears, what goes to its place, a sheet on a phone | |

### Its letters

The viewer is drawn in Geist and Geist Mono where the page has them, and in the system's letters where it does not: it
never loads a font into your page. To have them, import the sheet the package brings, once, anywhere in your page:

```js
import '@andrewkochulab/sim-mirror/fonts.css'
```

### The look of 3.14

Up to 3.14 the viewer was always dark, with a blue accent and the system's letters. To keep that, set what it was:

```css
sim-mirror {
  --sim-mirror-surface: #1c1c1e;
  --sim-mirror-surface-sunken: #111113;
  --sim-mirror-border: rgb(255 255 255 / 0.12);
  --sim-mirror-text: #f5f5f7;
  --sim-mirror-text-muted: #a1a1a6;
  --sim-mirror-accent: #0a84ff;
  --sim-mirror-success: #30d158;
  --sim-mirror-warning: #ffd60a;
  --sim-mirror-danger: #ff453a;
  --sim-mirror-radius: 8px;
  --sim-mirror-font: -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif;
  --sim-mirror-font-size: 13px;
}
```

For anything more, style its parts: `sim-mirror::part(top)`, `::part(stage)`, `::part(screen)`, `::part(bar)` and
`::part(foot)`. The bar is the one under the device; up to 3.14 it was the row above the stage.

## The function

```ts
import { createHttpTransport, createViewer } from '@andrewkochulab/sim-mirror'

const view = createViewer(document.querySelector('#simulator')!, {
  transport: createHttpTransport({ baseUrl: 'http://127.0.0.1:7466', scope: 'demo', token: () => viewerToken }),
  placement: 'page',
  onState: (state) => console.log(state.device?.state, state.viewOnly),
})
view.setActive(true)
```

`createViewer(host, options)` draws into an element or a shadow root and answers a handle.

| Option | Meaning |
|---|---|
| `transport` | How it reaches its server (required) |
| `placement` | `page`, `dock` or `window` |
| `onPlace(next)` | Offer moving between a dock and a window |
| `pageHref` | Offer opening the viewer on a page of its own |
| `onClose()` | Offer closing it |
| `onState(state)` | Told whenever the device, the connector's offer or the connection changes |
| `reducedMotion()` | Whether the agent's cursor jumps instead of gliding; the system setting when absent |
| `canDecodeH264()` | Whether to ask for H.264; WebCodecs in a secure page when absent |
| `icon(name)` | Draws the viewer's icons; Lucide's, inline, when absent |
| `frames` | Told about each picture of the screen -- `received()`, `decoded(ms)`, `drawn()`, `dropped(count)`, each optional -- to measure how smoothly it draws; nothing of the picture itself is passed |
| `device` | One of the scope's devices, by UDID, to show instead of its own, told to the transport's `use`; it follows the scope's own when absent, or with a transport that has no `use` |
| `usage` | `host` for a page that says itself [who uses the device](#what-the-page-brings-of-its-own); `viewer` when absent |
| `actions` | [What the page can do](#what-the-page-brings-of-its-own), behind the dots |
| `onSaved(saved)` | Told of each film and picture made in this view once it is kept: `{id, kind, file}` |
| `terminal` | Whether the page was opened from a terminal, so the viewer may give a command that helps there; false when absent |
| `onDevice(udid)` | Told when a person picks what the view shows: a UDID, or `null` to follow the scope's own again -- to keep it in a page's address |

| Handle | Does |
|---|---|
| `el` | The viewer's root element, which a host may move between containers without reconnecting |
| `device`, `hello`, `encoding` | The device, what the server offered, and the encoding in use |
| `connected()` | Whether the screen socket is open |
| `setActive(on)` | Connect while active; let the screen go while not |
| `setPlacement(placement)`, `focus()` | Change where it is shown; focus the screen for keys |
| `destroy()` | Close the socket and remove the viewer |

A picture is drawn on the next animation frame, one per frame (`PAINT_QUEUE_MAX`, 2): pictures come over the socket
in bursts, and two drawn within one display frame showed only the second. A third waiting drops the oldest, so the
screen is never more than two frames behind.

## Transports

`createHttpTransport(options)` talks to a SimMirror daemon, or to any host that mounts SimMirror's routers:

| Option | Meaning |
|---|---|
| `scope` | The scope (required) |
| `baseUrl` | The server; the page's origin when empty |
| `token()` | The bearer token for each request, asked for every time so it can change; none when absent |
| `prefix` | Where the scope routes are mounted: `/api/v1/scopes` on the daemon |
| `fetch`, `origin` | A `fetch` of your own, and the origin a relative `baseUrl` resolves against |
| `device` | One of the scope's devices, by UDID, that its calls are about instead of the scope's own (`?udid=`), until `use` says otherwise |

A refusal rejects with a `TransportError` carrying the server's message and status.

A host with its own API client passes an object of this shape instead:

```ts
interface SimMirrorTransport {
  status(): Promise<ScopeStatus>
  start(): Promise<Started>                 // brings the device up and mints a screen socket ticket
  stop(shutdown: boolean): Promise<boolean>
  devices(): Promise<DeviceChoice[]>
  choose(udid: string): Promise<void>      // makes this device the scope's own
  socketUrl(ticket: string): string
  use?(udid: string | null): void | Promise<void>  // optional: show this device from now on, or the scope's own
}
```

Every other call is optional, and what it is for is offered only with it: `startRecording`, `stopRecording` and
`recordingFile` for *Record*; `recordings`, or `kept`, for the list of all that is kept -- `recordings` lists it, and
`kept` also has the pictures, deletes with a way back, makes a small copy and shows one in the Finder
([the calls behind them](../recording.md#all-that-is-kept)); `turn` for *Turn it*, and `keepPicture`, answering the
picture's id, for *Take a picture*.

`use` is what lets a view show a device of its own: after it, every call is about that device -- the HTTP transport
adds `?udid=` to the scope's routes -- so the next `start` mints a ticket for its screen. A transport without it shows
the scope's own device and has no tabs, and its list picks the scope's own device (`choose`), as before 3.9.

## Encodings and view-only

On connecting, the server says what it offers and the viewer answers with what it decodes: H.264 first where WebCodecs
can decode it in a secure page (HTTPS, `http://127.0.0.1` or `http://localhost`) and it has not failed on this page,
then JPEG. A connector that cannot touch the screen makes the viewer a mirror: it says so, offers no buttons it cannot
press, and sends no input.

## A person's input

A click on the screen is a tap, and a press held and dragged is a finger dragged. Keys go to the device: named keys by
name, text in bursts, and Cmd/Ctrl+V pastes the Mac's clipboard as text.

On a touch screen -- a simulator, an iPhone, an Android device -- two fingers on a Mac's trackpad, or a mouse's wheel,
work the way they do in iPhone Mirroring:

- **Scrolling** puts a finger down where the pointer is and moves it with the content, up and down and sideways, as far
  as the content moved on the page. The trackpad's momentum keeps it moving; once the wheel has been still for 120 ms
  the finger lifts where it stopped, still, so the device adds no fling of its own to the one the Mac already played.
  A finger that reaches the edge of the screen lifts and goes down again where it started.
- **Nothing is tapped by a brush of the trackpad**: no finger goes down until the wheel has moved 12 of the device's
  points. Away from the left edge a finger goes down at least 6% in from every edge, clear of the swipes iOS keeps for
  itself there.
- **Swiping right from the left edge goes back.** A swipe to the right that starts within the left 10% of the screen
  goes down on the edge itself -- iOS's swipe back -- and lifts once it has crossed the screen.
- **Pinching is two fingers** either side of the pointer. Ctrl and the wheel (how Chromium and Firefox report a
  trackpad pinch) and Safari's gesture events put two fingers down side by side, a quarter of the screen's narrower
  side apart, and move them apart or together as the trackpad zooms -- one `multi_touch` message a move
  (`protocol/v1/client-input`). They lift when Safari's gesture ends, or once the wheel has been still for 120 ms. The
  page never zooms over the screen. On a touch screen the two fingers go down on the device where they are, and each
  moves as it moves. A pinch goes only to a device whose connector says it takes two fingers at once
  (`input_multitouch`); on any other the viewer says it cannot pinch there, and sends nothing.
- **The page scrolls as it did** wherever the pointer is not over the device's screen -- the bars beside it, a view-only
  mirror -- and while a menu is open over the screen.

A macOS app takes the wheel as a wheel (`input_pointer`). A person's finger, from a trackpad or a press, is the same
input to the server as before -- `touch` down, moves and up -- so the server's rule that an agent waits for a person
who is touching the device holds for it unchanged.

Which devices take a pinch:

| Connector | Pinch |
|---|---|
| `native` (a simulator) | Yes, while the helper sends through Indigo -- `connectors.native.hid_transport` `indigo`, or `auto` beside Simulator.app. dtuhid's digitizer message carries one point, so a helper sending through it offers no pinch. |
| `android` with scrcpy | Yes: two pointers. Through adb alone, no. |
| `idb`, `iphone` (WebDriverAgent), `mac`, `simctl` | No: one finger at a time. |

