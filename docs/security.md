# Security

SimMirror runs a daemon on your Mac that can boot simulators, touch their screens, install and launch apps, drive an
iPhone or iPad you connect and pick, record screens, and -- when build tools are on -- run `xcodebuild`. This page is
what it defends against, and how.

## What is trusted

- **You**, the macOS user who installed SimMirror, and anything running as you: it can read the admin token, as the
  CLI does.
- **The agents you give tools to**, within their scope: an agent token reaches one scope's device and the folders it
  was given.

## What is not

- **Web pages in your browser.** A server on `127.0.0.1` is reachable from every page you have open: a page can post to
  it, frame it, open sockets to it, or point its own domain at `127.0.0.1` and read it as its own.
- **Other processes' URLs and logs.** A secret in a URL or a process's arguments can leak into logs, history and `ps`.
- Anything on the network: v0.1 listens on loopback only.

Out of scope: an attacker already running code as your user, and denial of service from the local machine.

## The daemon

| Defence | Against |
|---|---|
| Listens on `127.0.0.1` only (`server.host` accepts only `127.0.0.1` in this version) | The network |
| **Host allowlist**: answers only for `127.0.0.1:<port>` and `localhost:<port>` | DNS rebinding |
| **Exact Origin allowlist** on state-changing requests and every WebSocket: its own origin and `security.allowed_origins`, compared by scheme, host and port | Cross-site requests and WebSocket hijacking |
| **CORS** headers only for listed origins, never `*` | Pages reading its answers |
| **`frame-ancestors`**: itself and `security.frame_ancestors` | Clickjacking |
| `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` | Content sniffing; codes leaving in a referrer |

A request with no `Origin` is not from a page -- it is a CLI or a backend -- and its token decides it. The rules are read
on every request, so a changed setting applies at once.

**The CLI checks it is talking to your daemon.** A port on `127.0.0.1` is anyone's to listen on -- another account on
the Mac, or a program started first. So before `sim-mirror` sends the admin token or an agent token anywhere, it asks
`/healthz` with a fresh nonce and no credential, and goes on only when the answer proves the listener holds the admin
token (an HMAC-SHA256 of the nonce keyed by it). Something else on the port is refused and sent nothing.

## Credentials

| Credential | Is | Lives |
|---|---|---|
| **Admin token** | Made on the daemon's first start; may do everything | A file readable only by you, in Application Support |
| **Scoped tokens** (`agent`, `viewer`, `admin`, `host`) | For a kind of client and a list of scopes, namespaces (`notes:*`) or `*`; an agent or host token may name folders; a token a host made names that host | Only their SHA-256, in `tokens.json` (0600); shown once when made; compared in constant time |
| **Login codes and embed tickets** | One-shot, 60 seconds, for one scope | In a URL **fragment**, which browsers never send to a server; spent at `/api/v1/auth/exchange` for a viewer token |
| **Viewer sessions** | A viewer token from a code, 12 hours; one from `sim-mirror open --settings` may change settings, for 1 hour | In the page's memory and the daemon's; never on disk |
| **Settings confirmation codes** | One-shot, 5 minutes, bound to one waiting settings change, dropped after 5 wrong tries | In the daemon's memory; shown only to the admin token, by `sim-mirror settings confirm` |
| **Screen socket tickets** | One-shot, 60 seconds, for one scope and -- when minted for a page -- that page's origin | Minted only by an authenticated start |

- An agent's routes take only an agent token, for the scope it names; a person's routes take the admin token or a
  viewer credential for the scope.
- `sim-mirror mcp` passes its agent token to the relay in the environment, never argv, and revokes it when the client
  goes.
- Tokens and tickets in a query string are redacted from the server's logs.
- A viewer credential for a scope may also do on its device what the scope's agents can: read its log and its screen,
  open an app or a link, and install a built app -- only from the folders its agents may install from. It never runs
  script in a web page, builds nothing, and reads and saves pictures only where an agent's may be.
- A viewer credential for a scope may choose any simulator on the Mac from the device picker, including one another
  scope uses: the picker is the person's whole Mac. The same goes for showing one with `?udid=`, which is refused only
  for a device the scope could not pick. A viewer session spent from an embed ticket lasts its 12 hours even
  if the viewer token that minted the ticket is revoked -- but never longer than the host whose scope it is for.

## Settings from a page

The viewer's settings panel changes `config.toml`, which decides what SimMirror runs and who may reach it -- so a
page, which is untrusted, gets as little as does the job:

| Caller | Reads settings | Changes settings | Changes a sensitive setting |
|---|---|---|---|
| A session from `sim-mirror open --settings` | yes | yes | only with a code from the terminal |
| A session from `sim-mirror open`, or a viewer token | yes | no | no |
| A framed viewer from an embed ticket, or an agent | no | no | no |
| The admin token from outside a page (the CLI) | yes | yes | yes |

- **Only from the daemon's own pages.** A request with any other `Origin` is refused, including one
  `security.allowed_origins` lets call the API -- such an origin gets CORS answers on every route -- as is a browser's
  cross-site `Sec-Fetch-Site`. `PATCH` is also not among the methods CORS allows.
- **Sensitive settings wait for a person.** `connectors.native.helper_path`, `connectors.idb.companion_path`,
  `device.developer_dir`, `real_devices.enabled`, `agents_choose`, `developer_dir`, `team_id`, `wda.enabled` and
  `wda.path`, `build.tools`, `recording.folder`, `server.*` and `security.*` decide what runs, what reaches a real
  device, where recordings go or who may reach the daemon. A page's change to one is held until
  `sim-mirror settings confirm` -- with the admin token, which no page holds -- shows it as it would be written and
  gives a code; the code confirms that exact change, once. A page cannot learn a code, so a script that got into a
  settings session still cannot turn on commands or widen the origins.
- **A value a variable or the command line sets is not written**: the change would not take effect, so it is refused
  rather than silently ignored.
- A host that mounts `create_settings_router` decides all of this through its own `SettingsAuthenticator`; one that
  mounts nothing exposes no settings to a page.

## Hosts sharing the daemon

A **host token** is for an application sharing the daemon, made by the admin for one or more namespaces that no other
host has. With it, the application:

- reaches the person routes, embed tickets and settings of scopes in its namespaces only -- settings one scope at a
  time, and a sensitive one only once a person confirms it at the terminal;
- makes, lists and revokes `agent` and `viewer` tokens for those scopes, naming only folders inside its own; never an
  `admin` or `host` token, and never a token another host made;
- pauses agents' gestures on its scopes' devices, for ten minutes at most at a time; an agent's token cannot lift a
  pause;
- never reaches the admin routes, an agent's routes, or a scope outside its namespaces.

**Devices stay apart**: a scope joins or picks a simulator only when every scope running it belongs to the same host
-- or all of them to the Mac -- and a picker leaves out the simulators another host's scopes are running. What is still
shared: the daemon's booted-device limit, and a simulator's name, which says the scope it was made for, in the list of a
host whose scopes are not running it.

**Revoking a host revokes every token it made**, at once, and ends its pages: a viewer session or a code for one of its
scopes is refused from then on, also once another host has the namespace, and its scopes let go of their devices, which
closes the screens still open. While `tokens.json` is there and cannot be read, no scope with a namespace is served to
anyone: whose it is, and so which recordings it may see, cannot be told.

**Renewing a host's token** (`sim-mirror token renew`) ends the token before it and nothing else: pages it opened and
tokens it made go on, and the command says how many. When a token was in the wrong hands, revoke it.

**A host checks the daemon before sending its token**: `/healthz` answers a host's nonce with a proof keyed by the
SHA-256 of its token, which only the daemon -- keeping that digest -- and the host itself can make.

## What an agent can reach

- **Its scope's device only**, through the tool whitelist; the screen socket accepts only the protocol's input
  messages. The one exception is where tests run: `sim_test`'s `destination` may send them to another available iOS
  simulator on this Mac for the scope's Xcode -- never one another scope is running, one another scope's tests are
  running on, or one another process on the Mac has claimed -- and SimMirror neither shows nor drives it.
- **URLs**: `sim_app open_url` refuses `file:`, `data:`, `javascript:` and `about:` URLs and the device's settings
  URLs.
- **Installs**: a built `.app` inside a folder its token names, the scope's DerivedData or Xcode's -- with every link
  followed before the check.
- **Commands**: builds and tests run `xcodebuild` only while `build.tools` is on (off by default), in the folder its
  token names, with a timeout, one at a time per scope. Scheme, configuration and test plan names reach it as single
  arguments, never through a shell, and a name that starts with `-` is refused, so none can become an option. A
  configuration read from a scheme's `.xcscheme` is held to the same rule; the file is read with the standard
  library's XML parser, which fetches nothing, and one that declares an entity is not read at all. Which source a run
  built is read with one `git status` that changes nothing and takes no lock. With `build.stamp_source` on (off by
  default), the commit goes into a copy of a simulator's app beside the one Xcode built, which `codesign` signs again
  ad hoc -- no certificate, as Xcode signs every simulator app -- before it is installed and removed. A real device's
  app is never re-signed.
- **A real device only while the settings let agents pick one**: `sim_device choose` switches to a connected iPhone
  or iPad while `real_devices.agents_choose` is on (on by default, off for a host that embeds SimMirror, and sensitive),
  never to one another scope is using; a real device that is gone is never replaced by a simulator. An agent cannot
  set WebDriverAgent up: a person does, once.
- **Nothing outside the device**: every gesture is drawn by the viewer's own cursor, never the Mac's pointer.
- **What changes an account, only when confirmed, in observe mode**: with `agent.observe` on, a tap or typing on what
  reads like Delete, Save, Send or Sign out or on a switch, a sideways swipe on a list row, a drop onto the trash, and
  submit where such a button is, are refused unless that `sim_act` call says `confirm: true`
  ([Acting](screen-understanding.md#acting-sim_act)). So is a button an app built with the [app SDK](app-sdk.md)
  styles destructive -- an alert's `.destructive` action, a SwiftUI `Button(role: .destructive)` -- whatever it says;
  accessibility does not tell such a button from any other, so without the SDK it is refused by what it says. It
  catches slips, not intent: an agent can confirm, the words are matched in English and a dozen other languages chosen
  by hand, and what no label, identifier or app SDK names is not caught.

## Xcode's tools

SimMirror runs `xcrun mcpbridge` only for a scope that asks -- `connectors.preferred = "mcpbridge"` or
`connectors.mcpbridge.merge` -- and `sim-mirror xcode approve` when you run it. Through it, it calls three of Xcode's
tools: it opens a device-interaction session, captures the screen with no command, and ends the session. It never sends
a tap or a key through them. The approval Xcode gives is yours to give: nothing asks for it but that command, which
opens only the project you name, or the one in the folder you run it in.

A capture writes the hierarchy, a screenshot, a thumbnail and a log to Xcode's temporary folder. SimMirror reads the
hierarchy and removes those files -- only ones in the folder the hierarchy was written to and named for its own
session. The hierarchy's text is the app's: a label worded to look like more of the hierarchy can misname that one
element, as the app could by showing it.

## Web content

[`sim_web`](web-content.md) and `sim_audit` reach a page only through the inspector its app chose to open: a WKWebView
marked `isInspectable` in a simulator, whose Web Inspector socket `simctl` names, or an Android WebView with debugging
on, whose DevTools socket is reached through adb. Neither changes an app's setting, and a page that is not inspectable
is refused with the setting that would make it so. The scripts SimMirror runs in a page read the DOM, styles and
geometry, and change nothing but a highlight drawn for a moment to find the page on the screen. JavaScript of an
agent's own runs only while `agent.web_evaluate` is on -- off by default, and sensitive, so a page cannot turn it on --
and, in observe mode, only in a call that says `confirm: true`; its answer is cut to 8000 characters. A page's text
and console are the page's words: data, as an app's labels are.

## Apps that share their hierarchy

An app built with [SimMirrorKit](app-sdk.md) answers SimMirror with its own view hierarchy, only in a Debug build on the
simulator; a Release build holds none of it (`make sdk-release-check`). The app listens on 127.0.0.1 only, with a new
random secret each launch, which it writes with its port to a listing in the simulator's data folder readable by the Mac
user alone (0600). It checks the secret before anything else, never logs it, and refuses a request from a web page (an
`Origin` header) or addressed to another host, so a page in a browser cannot read it even by guessing the port.

SimMirror reads a listing only when it is a regular file, not a link, owned by the Mac user and readable by nobody else,
at most 16 KB, naming this device and a process still running; it never deletes one. It sends the secret only in a
request's `Authorization` header, never in a URL or a log, reads at most 8 MB of an answer within
`connectors.app.timeout_ms`, and treats what it reads as the app's words: a label worded to look like more of the
hierarchy can misname that one element, as the app could by showing it. What an app shares is what an agent driving the
simulator could see on its screen.

## Real devices

A real device is usually someone's own phone. Real devices are off for a host that embeds SimMirror, and turning them
on from a page takes a code from the terminal. See [Real devices](real-devices.md#safety).

- **The Mac's pairing, reused.** SimMirror reaches a device through Xcode's `devicectl` and the Mac's usbmuxd, and
  reads its log through its lockdown service with the pairing record the Mac already has. It never pairs, unpairs,
  changes trust or touches the passcode. While TLS loads the record's certificate and key they are written to a
  temporary folder only you can open (0700, each file 0600), removed at once.
- **WebDriverAgent is fetched pinned and checked.** Setting it up -- the viewer's Set up touch, or `sim-mirror wda
  setup` -- downloads one release by its commit and refuses it unless its SHA-256 matches the one in SimMirror and
  every entry of the archive stays in its folder. It is built on your Mac, signed by the team your project signs with
  (or the one set, or this Mac's only one), under a bundle id of SimMirror's own. Once a person has set it up for a
  team, SimMirror builds it again by itself for a new Xcode or another device; nothing is fetched again.
- **WebDriverAgent listens only on the device's loopback.** Its API is told to (`USE_IP=127.0.0.1`) and its MJPEG
  stream, which upstream binds to every interface, is changed to bind there too; the change is made by exact text and a
  source that does not match is refused. The Mac reaches both through usbmuxd over the cable, so nothing on the
  device's network can.
- **Changes are put back.** What SimMirror changes on a device is read first and put back when it is let go; each
  change is written to `device-changes.json` in the run folder (0600) as it is made, so a start after a crash puts it
  back.

## Recordings

A recording shows whatever was on the screen. Recordings are kept in `recording.folder`, which only you can open
(0700), each file readable only by you (0600); moving the folder takes a code from the terminal. The routes that
list, download and delete recordings take a file's name alone and reach only a file the folder holds, never a path or a
link that leads out of it, and delete only what SimMirror made. Each host sharing the daemon has a folder of its own
inside it, which another host's pages and agents do not reach, nor do the Mac's own while the host is there: an agent
that names a file in it is refused, whatever folders it says it works in, and so is a host's agent that names one of the
Mac's own. Two things are shown wider, and both are the
Mac's: [what was there before](embedding/shared-daemon.md#what-a-host-may-do) hosts had folders, which the hosts of that
time still play and compare with, and what a revoked host left, which the Mac's own pages list. A viewer credential for one of the Mac's own
scopes lists, plays and deletes what all of those scopes kept: they are one person's.
See [Recording](recording.md#privacy).

## The relay

The MCP relay is one standard-library file. It reads its URL and credentials from the environment, talks only to
loopback addresses, and ignores proxy settings, so a tool call never leaves the machine. When the daemon it talked to
is gone, it goes to another port only as told by something it trusts: under `sim-mirror mcp`, a listener there that
proved it holds the admin token; run by a host with `--run-dir`, the daemon's `daemon.json` -- only the port, from a
file and folder that are yours and nobody else may write to, naming a process of yours still running.

## What leaves your Mac

Nothing, from SimMirror itself, but one download you ask for: setting WebDriverAgent up fetches its pinned release
from GitHub, once. What an agent sees -- snapshots, screenshots, logs -- goes to the agent's model provider
as the agent's client sends it.

## Reporting

See [SECURITY.md](../SECURITY.md) for how to report a vulnerability privately.
