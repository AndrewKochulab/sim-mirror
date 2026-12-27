# Sharing the daemon between hosts

An application can use SimMirror without running one of its own: it shares the local daemon (`sim-mirror serve`) with
the command line and with other applications. Each gets a **host token** for its **namespaces**, and reaches only the
scopes in them, the devices those scopes run, and the tokens it made.

Choose this over [running SimMirror inside your process](python-fastapi.md) when several applications on one Mac show
simulators, and one daemon should decide how many are booted and who has which.

## Making a host

The person who installed SimMirror makes the token once, and hands it to the application's backend:

```sh
sim-mirror token create --kind host --scope 'notes:*' --root ~/Projects --label "Notes app"
```

It prints the token once, on stdout, and its id on stderr. The host now has every scope whose id starts `notes:` --
`notes:42`, `notes:checkout` -- and its agents may be given folders inside `~/Projects`. No two hosts share a
namespace. `sim-mirror token revoke <id>` revokes the host and every token it made.

To change a host's token from time to time, **renew** it: `sim-mirror token renew <id>` prints a new one, and the one
before is accepted no more. The host stays the same one, with its id and its recordings, and so do the tokens it made and
the pages it opened; the command says how many go on.

**When somebody else saw the token, revoke it**, and make a new host: what was made with it ends too. The new host is
another one, which has nothing of the earlier one's until [you give it to it](#what-a-host-may-do).

## What a host may do

| In its namespaces | Not at all |
|---|---|
| A scope's status; bring its device up and let it go; its devices, and choosing one | Another host's scopes, or the Mac's own |
| Embed tickets, for a page to frame a scope's screen | The admin routes: login codes, reload, anyone's tokens |
| Its scopes' settings, one scope at a time; a sensitive one waits for `sim-mirror settings confirm` | Settings for every scope, or the daemon's own |
| Make `agent` and `viewer` tokens for its scopes, with folders inside its own; list and revoke those | Make `admin` or `host` tokens |

**Devices stay apart.** A scope never joins or picks a simulator a scope of another host -- or of the Mac itself -- is
running, and another host's running simulators are left out of its picker. Once one is let go, anyone may use it.

**A host's scopes are its own group**, named for the namespace, so `device.mode = "shared"` gives each host one device,
apart from the Mac's.

**Recordings and pictures stay apart.** What is recorded for a host's scopes is kept in a folder of the host's own,
`hosts/<namespace>-<the host's id>` inside the person's [recordings folder](../recording.md#privacy). Only that host's
pages and agents reach it; `sim-mirror token list` says the id.

- **What was there before.** Up to 3.14.0 all hosts and the Mac kept what they recorded in one folder, and every page
  listed all of it. A host whose token is from that time still lists and plays the films of that time, beside its own, and
  its agents still compare with a picture of that time. None of it says whose it is, so a host changes nothing there:
  only the Mac's own pages delete a film or copy it. A host made since sees none of it. When it was is noted beside the
  tokens, in `hosts-apart-since`. Going back to an older SimMirror for a while loses who was there by then: `--from
  shared`, below, says it again.
- **A host that is revoked** ends with its pages: they are refused at once, and its scopes let go of their devices. What
  it recorded is listed on the Mac's own pages from then on. A host made later is not given it, also when it has the
  same namespace.
- **To give a host recordings**, `sim-mirror token recordings <host's id> --from <revoked host's id>` moves what an
  earlier host kept to it -- with `--yes` when the two have different namespaces -- and `--from shared` lets it see the
  films of when all had one folder.

**What stays shared** is the daemon itself: `device.max_booted` counts every host's devices, `server.*` and
`security.*` are the daemon's, and settings a scope has not set come from config.toml, as for any scope.

## From Python

`sim_mirror.api.DaemonHost` is the whole of it, over the standard library's HTTP:

```python
from sim_mirror.api import DaemonHost

host = DaemonHost("http://127.0.0.1:7466", token=NOTES_TOKEN, token_id=NOTES_TOKEN_ID)

host.start("notes:42")                       # bring the device up
page_url = host.embed_url("notes:42")        # frame this; its ticket works once, within a minute
host.change_settings("notes:42", {"stream.fps": 20})

access = host.agent("notes:42", label="Notes agent", roots=["/Users/me/Projects/Notes"])
# Give an MCP client access.argv as the server's command and access.env as its environment:
# the token is in the environment only. Renew its lease while it runs, and revoke it after.
host.keep(access)
host.revoke(access.token_id)

host.pause("notes:42", seconds=60)           # the person has the phone in hand: agents keep their hands off
host.resume("notes:42")                      # or let it run out
```

`host.agent(..., run_dir=...)`, given the daemon's run folder (`~/.sim-mirror/run`), lets the agent's relay follow a
daemon that is started again on another port ([Running the relay
yourself](../clients/other-mcp.md#running-the-relay-yourself)).

Before its first request, `DaemonHost` sends `/healthz` a fresh nonce and its token's id, and sends its token only when
the answer proves the listener knows that token -- the daemon keeps its digest; nothing else on the port has it. A
refusal raises `DaemonRefused` with the status and what the daemon said; a daemon that is not there, or that did not
prove itself, raises `DaemonUnavailable`.

## The routes

For a backend in another language, the same, with `Authorization: Bearer <host token>`:

| Route | Does | Answers |
|---|---|---|
| `GET /healthz?nonce=N&token_id=ID` | `token_proof`: HMAC-SHA256 of `sim-mirror/healthz:` + N, keyed by the hex SHA-256 of the token | `Health` |
| `GET, POST, DELETE /api/v1/scopes/{scope}` | Status, start (with a screen ticket), stop (`?shutdown=true`) | `ScopeStatus`, `Started`, `Stopped` |
| `GET /api/v1/scopes/{scope}/devices`, `PUT …/device` | The picker's devices, and choosing one | `DeviceList`, `Chosen` |
| `POST /api/v1/scopes/{scope}/embed-tickets` | A frame's URL, with a one-shot ticket in its fragment | `EmbedTicket` |
| `GET, PUT, DELETE /api/v1/scopes/{scope}/pause` | Whether agents are paused on its device; pause them for `{"seconds": N}`, at most 600; lift it | `Pause` |
| `GET, PATCH /api/v1/scopes/{scope}/settings` | Settings, with `"target": "scope"` | `SettingsView` |
| `GET /api/v1/host` | This host's record: namespaces, folders, label | `TokenRecord` |
| `POST, GET /api/v1/host/tokens`, `DELETE …/tokens/{id}` | Make, list and revoke its `agent` and `viewer` tokens | `MadeToken`, `TokenList`, `Revoked` |

Each answers `{"ok": true, "data": …}` with the shape named, as [`protocol/v1/`](../../protocol/README.md) defines it,
and refuses with an HTTP status and a `Refusal`, `{"detail": "why"}` -- a settings change, with a `SettingsRefusal`.

An agent token a host made works like any other: `/api/v1/agent/manifest`, `call` and `lease`, with the scope in
`X-SimMirror-Scope`.

The host routes, what they answer, `DaemonHost` and the names beside it are stable from 1.0: see
[Stability](../stability.md).

## A person's pause

SimMirror sees a person's input only through a viewer, so an agent's tap can land while someone holds the real phone.
A host that embeds SimMirror says when its person has it in hand with an `InputPause`
([embedding](python-fastapi.md#real-devices)); a host sharing the daemon says it with `PUT
/api/v1/scopes/{scope}/pause` -- `DaemonHost.pause`. While it holds, an agent's gestures on the device that scope uses
wait up to two seconds and then are refused, saying a person paused agents, and a batch under way stops before its
next gesture ([Real devices](../real-devices.md#a-person-comes-first)).

A pause **lifts by itself** when its seconds run out -- ten minutes at most -- so a host that crashed or forgot never
leaves agents held back for good: set it again before it runs out to keep it, as an agent renews its lease, and
`DELETE` it (`DaemonHost.resume`) to lift it early. It is the daemon's, in its memory: a restart lifts every pause. The
host's token, a viewer's for the scope and the admin's may pause and lift it; an agent's may not.
