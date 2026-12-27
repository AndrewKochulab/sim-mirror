# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror mcp``: SimMirror's tools for one project, over stdio, backed by the local daemon.

1. **The daemon**: asked whether it is up (``/healthz``) -- with a fresh nonce and no credential, and believed only when
   it proves it holds the admin token (`daemon.health`). When nothing answers, it is started detached and waited for,
   up to `HEALTH_WAIT_S`; when something else answers on its port, that is refused and sent nothing. A daemon of an
   older SimMirror -- still running after the plugin was updated -- is stopped and this version's started in its place,
   so the tools the client is offered are this version's; its viewers and other clients reconnect by themselves.
2. **A token**: the CLI runs as the person who installed SimMirror, so it reads the admin token and mints an agent token
   for this project's scope -- naming the folders its builds and installs may reach (``--root``). The token reaches the
   relay in its environment, never argv, and is revoked when the client goes.
3. **The relay** (`mcp.relay`), in this process, talking to ``/api/v1/agent``. It passes on the folders the client
   says it works in (its MCP roots), so a build runs in the one the agent is in -- the same project's git worktree,
   say -- when its token may build there (`build.checkouts`). A label for the session -- ``--label``, else
   ``SIM_MIRROR_AGENT_LABEL`` -- goes along in ``X-SimMirror-Label``, read from the relay's environment, never its
   argv, so viewers and other agents tell this session from another of the same client (`daemon.auth`).
4. **A lease** (`LeaseKeeper`): taken at the client's first tool call and renewed every `RENEW_S` while calls keep
   coming, so the reaper leaves the project's device alone between them. A client that has made none for
   ``device.agent_idle_minutes`` -- which each renewal's answer says, from the scope's settings in the daemon -- stops
   renewing, so an idle session does not keep a device, and the WebDriverAgent on a phone, up for ever; its next call
   takes the lease again. A token the daemon refuses -- revoked -- is not renewed again, and revoking it when the
   client goes lets the lease go at once.
5. **The daemon back** (`reviver`): a call that finds nothing listening -- the daemon stopped, or gone -- starts it
   again as step 1 does and is sent once more, its token still good. After ``sim-mirror stop --daemon`` the first such
   call only answers that a person stopped it, and the next starts it. Two relays starting a daemon at once start one:
   each start waits for the run folder's start lock. A daemon started again may listen on another port -- its config
   changed -- so where it listens is read again each time it is looked for (`daemon.json`, else the config), and the
   relay's calls follow it there once what answers proved it is this user's daemon (`follower`).
6. **The daemon's version** (`VersionWatch`): every `VERSION_CHECK_S`, at a tool call, the daemon is asked which
   SimMirror it runs. One older than this relay -- an older relay started it again after this one launched -- is
   stopped and this version's started in its place, as at launch, and the call's answer starts by saying so: otherwise
   this client would be offered the older daemon's tools under this version's name. A newer daemon is used as it is.
"""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import IO, Any
from urllib.parse import quote

from sim_mirror._version import __version__
from sim_mirror.daemon import health, lifecycle
from sim_mirror.daemon.lease import RENEW_S
from sim_mirror.mcp import relay
from sim_mirror.protocol import PROTOCOL_VERSION
from sim_mirror.scope import Scope
from sim_mirror.storage.private import file_lock

HEALTH_WAIT_S = 10.0
#: How seldom a relay asks the daemon which SimMirror it runs, at a tool call.
VERSION_CHECK_S = 15.0
HEALTH_POLL_S = 0.2
REQUEST_TIMEOUT_S = 5.0
AGENT_PATH = "/api/v1/agent"
URL_ENV, TOKEN_ENV, SCOPE_ENV = "SIM_MIRROR_URL", "SIM_MIRROR_TOKEN", "SIM_MIRROR_SCOPE"
TOKEN_HEADER, SCOPE_HEADER, CLIENT_HEADER = "X-SimMirror-Token", "X-SimMirror-Scope", "X-SimMirror-Client"
ROOTS_HEADER = "X-SimMirror-Roots"
#: The header a session's label goes in, and the variable that carries it to the relay -- and that a person or a tool
#: starting the client may set to name the session.
LABEL_HEADER, LABEL_ENV = "X-SimMirror-Label", "SIM_MIRROR_AGENT_LABEL"
#: The longest label passed on; the daemon keeps fewer characters still (`daemon.auth.LABEL_MAX`).
LABEL_MAX = 200
#: What a probe of the daemon's port found: this user's daemon, something else, or nothing listening.
OURS, OTHER, NOTHING = "ours", "other", "nothing"
#: What the lease route answers a token it will not take: unknown or revoked, or not an agent's or this scope's.
REFUSED_TOKEN = (401, 403)
#: How long a client may go without a tool call before its lease is no longer renewed, until a renewal's answer says
#: what the scope's ``device.agent_idle_minutes`` is.
AGENT_IDLE_S = 30 * 60.0
#: The variable that says how a person reconnects this MCP server in their client -- the Claude plugin sets
#: ``run /mcp reconnect`` -- said wherever a reconnect is what helps; else `RECONNECT_HINT`.
RECONNECT_ENV = "SIM_MIRROR_RECONNECT_HINT"
RECONNECT_HINT = "reconnect this MCP server"
#: The most characters of a client's hint said.
RECONNECT_MAX = 120
STOPPED_ON_PURPOSE = (
    "SimMirror was stopped by `sim-mirror stop --daemon`, so this call was not made. Call again to start it, or "
    "reconnect this MCP server."
)
#: Where a daemon of this version runs beside an older or incompatible one other sessions still use: its run and log
#: folders' name, under the usual ones.
SIDE_FOLDER = f"v{__version__}"
#: The admin route that says which scopes a daemon serves now.
IN_USE_PATH = "/api/v1/admin/in-use"


def reconnect_hint(env: Mapping[str, str]) -> str:
    """How a person reconnects this MCP server, as their client says it, else in general words."""
    hint = " ".join(env.get(RECONNECT_ENV, "").split())[:RECONNECT_MAX]
    return hint or RECONNECT_HINT


def stopped_on_purpose(env: Mapping[str, str]) -> str:
    return STOPPED_ON_PURPOSE.removesuffix("reconnect this MCP server.") + reconnect_hint(env) + "."


def version_of(server: object) -> tuple[int, ...] | None:
    """A SimMirror version from what a daemon calls itself -- ``sim-mirror/2.0.0`` -- or None."""
    if not isinstance(server, str) or not server.startswith("sim-mirror/"):
        return None
    try:
        return tuple(int(part) for part in server.removeprefix("sim-mirror/").split("+")[0].split("."))
    except ValueError:
        return None


def newer(server: object, mine: str = __version__) -> bool:
    """Whether a daemon calling itself `server` runs a newer SimMirror than this one."""
    theirs, ours = version_of(server), version_of(f"sim-mirror/{mine}")
    return theirs is not None and ours is not None and theirs > ours


def compatible(protocol: object, mine: int = PROTOCOL_VERSION) -> bool:
    """Whether a daemon speaking `protocol` serves this version's clients: the same protocol major. One that says no
    protocol is taken as compatible, as every daemon before the protocol was said was."""
    if protocol is None:
        return True
    try:
        return int(str(protocol).split(".")[0]) == mine
    except ValueError:
        return False


def older(server: object, mine: str = __version__) -> bool:
    """Whether a daemon calling itself `server` runs an older SimMirror than this one. One that says no version is
    not called older: it is left as it is."""
    theirs, ours = version_of(server), version_of(f"sim-mirror/{mine}")
    return theirs is not None and ours is not None and theirs < ours


class DaemonUnavailable(Exception):
    """The daemon could not be reached or started, said so a person knows what to do."""


class NotTheDaemon(ValueError):
    """Something answered on the daemon's port without proving it is this user's daemon."""


class LeaseRefused(Exception):
    """The daemon refused an agent token's lease for the token itself -- revoked, or not an agent's."""


def impostor(url: str, status: int | None = None) -> str:
    if status is not None and status >= 500:
        return (
            f"something on {url} answered HTTP {status} rather than proving it is your SimMirror daemon, so nothing "
            "was sent to it. A SimMirror daemon that fails as it starts answers so: read its log "
            "(`sim-mirror doctor` says where), and stop it with `sim-mirror stop --daemon --force`"
        )
    return (
        f"something on {url} answered that is not your SimMirror daemon, so nothing was sent to it: stop it, or move "
        "SimMirror to another port with `sim-mirror config set server.port <port>`"
    )


class DaemonClient:
    """The local daemon, as the CLI talks to it: a credential goes only to a listener that proved it is the daemon.

    The CLI holds the admin token, and the daemon proves it holds that too. A host holds only a scoped token, so it
    names the token's id (`token_id`) and the daemon proves it knows that token's digest instead.
    """

    def __init__(
        self, url: str, token: str, *, token_id: str | None = None, opener: relay.Opener | None = None
    ) -> None:
        self.url = url.rstrip("/")
        self._token = token
        self._token_id = token_id
        self._open = opener or relay.direct_opener()
        #: The URL whose listener last proved it is this user's daemon; a credential goes nowhere else.
        self._proven: str | None = None
        #: What the daemon called itself when it last proved it is this user's: ``sim-mirror/<version>``.
        self.server: str | None = None
        #: The protocol it said it speaks then.
        self.protocol: object = None
        #: The HTTP status something on the port answered the last probe with, when it was an error.
        self.status: int | None = None

    def twin(self) -> DaemonClient:
        """A client of the same daemon with the same credential, for another thread."""
        return DaemonClient(self.url, self._token, token_id=self._token_id, opener=self._open)

    def move(self, url: str) -> None:
        """Look for the daemon at `url` from now on -- one started again may listen on another port. What answers there
        proves itself before it is sent a credential."""
        self.url = url.rstrip("/")

    def _send(
        self,
        method: str,
        path: str,
        payload: object,
        headers: Mapping[str, str],
        url: str,
        timeout: float = REQUEST_TIMEOUT_S,
    ) -> Any:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{url}{path}", data=data, method=method, headers={"Content-Type": "application/json", **headers}
        )
        with self._open(request, timeout) as response:
            answer = json.loads(response.read().decode("utf-8"))
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            raise ValueError(f"the daemon answered {path} with something unexpected")
        return answer.get("data")

    def probe(self) -> str:
        """`OURS`, `OTHER` or `NOTHING`: a fresh nonce and no credential, so a listener that is not the daemon learns
        nothing it could use."""
        return self._probe(self.url)

    def _probe(self, url: str) -> str:
        nonce = health.new_nonce()
        asked = f"/healthz?nonce={nonce}" + (f"&token_id={quote(self._token_id, safe='')}" if self._token_id else "")
        found = OTHER
        self.status = None
        try:
            data = self._send("GET", asked, None, {}, url)
        except urllib.error.HTTPError as exc:
            data, self.status = None, exc.code  # something answered, and not as the daemon does
        except ValueError:
            data = None
        except (urllib.error.URLError, OSError):
            data, found = None, NOTHING
        if isinstance(data, dict):
            if self._token_id is None:
                ours = health.proves(self._token, nonce, data.get("proof"))
            else:
                ours = health.token_proves(self._token, nonce, data.get("token_proof"))
            if ours:
                server = data.get("server")
                self.server = server if isinstance(server, str) else None
                self.protocol = data.get("protocol")
                found = OURS
        self._proven = url if found == OURS else None
        return found

    def healthy(self) -> bool:
        return self.probe() == OURS

    def request(
        self,
        method: str,
        path: str,
        payload: object = None,
        *,
        token: str | None = None,
        timeout: float = REQUEST_TIMEOUT_S,
    ) -> Any:
        """A request with a credential, sent only to a listener that has proved it is this user's daemon -- answered
        within `timeout` seconds."""
        url = self.url
        if self._proven != url:
            found = self._probe(url)
            if found == NOTHING:
                raise urllib.error.URLError(f"nothing answers at {url}")
            if found == OTHER:
                raise NotTheDaemon(impostor(url))
        try:
            return self._send(method, path, payload, {"Authorization": f"Bearer {token or self._token}"}, url, timeout)
        except (urllib.error.URLError, OSError):
            # The daemon may have gone; whatever answers on the port next must prove itself again.
            self._proven = None
            raise

    def admin(self, method: str, path: str, payload: object = None, *, timeout: float = REQUEST_TIMEOUT_S) -> Any:
        """A request with the admin token, answering its data. Raises `DaemonUnavailable` with what the daemon said."""
        try:
            return self.request(method, path, payload, timeout=timeout)
        except NotTheDaemon as exc:
            raise DaemonUnavailable(str(exc)) from exc
        except urllib.error.HTTPError as exc:
            raise DaemonUnavailable(f"the daemon refused {path}: {relay.refusal(exc)}") from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise DaemonUnavailable(f"the daemon could not be reached: {exc}") from exc

    def get(self, path: str) -> Any:
        return self.admin("GET", path)

    def post(self, path: str, payload: object) -> Any:
        return self.admin("POST", path, payload)

    def put(self, path: str, payload: object) -> Any:
        return self.admin("PUT", path, payload)

    def mint_agent_token(self, scope_id: str, roots: Sequence[str], label: str) -> tuple[str, str]:
        """A new agent token for this scope: its id, and the token."""
        data = self.post(
            "/api/v1/admin/tokens", {"kind": "agent", "scopes": [scope_id], "roots": list(roots), "label": label}
        )
        return str(data["id"]), str(data["token"])

    def revoke(self, token_id: str) -> None:
        """Stop the daemon accepting a token; a daemon already gone has nothing to revoke."""
        try:
            self.request("DELETE", f"/api/v1/admin/tokens/{token_id}")
        except (urllib.error.URLError, OSError, ValueError):
            return

    def lease(self, token: str) -> Mapping[str, Any] | None:
        """Renew an agent token's lease on its scope, answering what the daemon said -- or None when it could not be
        reached. Raises `LeaseRefused` when the daemon refused the token itself: renewing it again is no use."""
        try:
            answer = self.request("POST", f"{AGENT_PATH}/lease", {}, token=token)
        except urllib.error.HTTPError as exc:
            if exc.code in REFUSED_TOKEN:
                raise LeaseRefused(relay.refusal(exc)) from exc
            return None
        except (urllib.error.URLError, OSError, ValueError):
            return None
        return answer if isinstance(answer, dict) else {}

    def renew_lease(self, token: str, scope_id: str) -> bool:
        """Whether the lease was renewed."""
        try:
            return self.lease(token) is not None
        except LeaseRefused:
            return False


def ensure_daemon(
    client: DaemonClient,
    start: Callable[[], object],
    *,
    wait_s: float = HEALTH_WAIT_S,
    poll_s: float = HEALTH_POLL_S,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    retire: Callable[[], object] | None = None,
    locate: Callable[[], str] | None = None,
) -> None:
    """This user's daemon, running: started when nothing answers, and waited for. Something else on its port is
    refused rather than started over or trusted. With `retire`, a daemon of an older SimMirror is stopped by it and
    this version's started instead; a newer one is used as it is. With `locate`, the daemon is looked for each time
    where it says the daemon listens now: one started again may have read another port."""

    def look() -> str:
        if locate is not None:
            client.move(locate())
        return client.probe()

    found = look()
    if found == OURS and retire is not None and older(client.server):
        retire()
        deadline = clock() + wait_s
        while (found := look()) == OURS:
            if clock() >= deadline:
                raise DaemonUnavailable(
                    f"the older SimMirror daemon ({client.server}) did not stop within {wait_s:g}s; stop it, and "
                    "this version starts in its place"
                )
            sleep(poll_s)
    if found == OURS:
        return
    if found == OTHER:
        raise DaemonUnavailable(impostor(client.url, client.status))
    start()
    deadline = clock() + wait_s
    while (found := look()) != OURS:
        if found == OTHER:
            raise DaemonUnavailable(impostor(client.url, client.status))
        if clock() >= deadline:
            raise DaemonUnavailable(
                f"the SimMirror daemon did not start within {wait_s:g}s; run `sim-mirror serve` to see why"
            )
        sleep(poll_s)


def held(client: DaemonClient) -> bool:
    """Whether another session uses the daemon now -- an agent's lease on one of its scopes, or a build -- so it may
    not be stopped under it. One whose answer cannot be read is taken to be used."""
    try:
        data = client.admin("GET", IN_USE_PATH)
    except (DaemonUnavailable, NotTheDaemon, OSError, ValueError):
        return True
    scopes = data.get("scopes") if isinstance(data, dict) else None
    if not isinstance(scopes, list):
        return True
    return any(isinstance(scope, dict) and (scope.get("agent") or scope.get("building")) for scope in scopes)


def needs_side(client: DaemonClient, mine: str = __version__) -> str | None:
    """Why this version's clients need a daemon of their own beside the one running -- one that speaks another
    protocol, or an older one that other sessions still use -- else None: that one serves them, or is replaced. Asks
    only a daemon that proved it is this user's (`probe`)."""
    if client.probe() != OURS:
        return None
    theirs = (client.server or "sim-mirror/?").removeprefix("sim-mirror/")
    if not compatible(client.protocol):
        return f"the SimMirror daemon running ({theirs}) speaks protocol {client.protocol}, not this version's"
    if older(client.server, mine) and held(client):
        return f"the SimMirror daemon running ({theirs}) is older than {mine}, and other sessions still use it"
    return None


def retire_if_unused(client: DaemonClient, retire: Callable[[], object]) -> bool:
    """Stop a daemon run beside another (`needs_side`) once no session uses it: its last client has left. Whether it
    was asked to stop."""
    if client.probe() != OURS or held(client):
        return False
    retire()
    return True


def starting(run_dir: Path | None) -> contextlib.AbstractContextManager[None]:
    """The run folder's start lock, held while a daemon is found or started; nothing without a run folder."""
    return contextlib.nullcontext() if run_dir is None else file_lock(run_dir / lifecycle.START_LOCK_FILE)


def reviver(
    client: DaemonClient,
    start: Callable[[], object],
    run_dir: Path | None = None,
    locate: Callable[[], str] | None = None,
    stopped: str = STOPPED_ON_PURPOSE,
) -> relay.Revive:
    """What the relay asks when a call finds nothing listening: the daemon started again, as on first launch, and None
    -- or why not. A daemon a person stopped (`lifecycle.mark_stopped`) is said to be stopped, once for each stop,
    before a call starts it again. With `locate`, the daemon is looked for where it listens now (`ensure_daemon`), so
    a relay that waited for another's start finds the daemon that one started, on whatever port it listens."""
    told: set[str] = set()

    def revive() -> str | None:
        mark = lifecycle.stopped_mark(run_dir) if run_dir is not None else None
        if mark is not None and mark not in told:
            told.add(mark)
            return stopped
        try:
            with starting(run_dir):
                ensure_daemon(client, start, locate=locate)
        except DaemonUnavailable as exc:
            return f"The SimMirror daemon is not running, and could not be started again: {exc}"
        return None

    return revive


def follower(client: DaemonClient, locate: Callable[[], str]) -> relay.Locate:
    """Where the relay's calls go now: the agent routes of the daemon where `locate` says it listens, once what answers
    there proved it is this user's daemon -- else None, and calls stay where they went."""

    def where() -> str | None:
        client.move(locate())
        return client.url + AGENT_PATH if client.healthy() else None

    return where


class VersionWatch:
    """Keeps the daemon a relay talks to at least the relay's own version: one an older relay started again since is
    replaced at the next tool call, at most every `every_s` -- and the call is told."""

    def __init__(
        self,
        client: DaemonClient,
        start: Callable[[], object],
        retire: Callable[[], object],
        run_dir: Path | None = None,
        locate: Callable[[], str] | None = None,
        *,
        every_s: float = VERSION_CHECK_S,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        mine: str = __version__,
        hint: str = RECONNECT_HINT,
    ) -> None:
        # A client of its own: the lease keeper's thread uses the relay's.
        self._client = client.twin()
        self._start = start
        self._retire = retire
        self._run_dir = run_dir
        self._locate = locate
        self._every_s = every_s
        self._clock = clock
        self._sleep = sleep
        self._mine = mine
        self._hint = hint
        self._asked = clock()
        #: The notes this relay already gave, so each is said once.
        self._said: set[str] = set()

    def _once(self, key: str, note: str) -> str | None:
        if key in self._said:
            return None
        self._said.add(key)
        return note

    def check(self) -> str | None:
        """What a call should start with: that an older daemon was replaced by this version, or could not be -- else
        None, and nothing is asked more often than every `every_s`."""
        now = self._clock()
        if now - self._asked < self._every_s:
            return None
        self._asked = now
        if self._locate is not None:
            self._client.move(self._locate())
        if self._client.probe() != OURS:
            return None
        theirs = (self._client.server or "").removeprefix("sim-mirror/")
        if newer(self._client.server, self._mine):
            return self._once(
                f"newer:{theirs}",
                f"the SimMirror daemon now runs {theirs}, newer than this MCP server's {self._mine}: its tools are "
                f"served as {self._mine} lists them. {self._hint[0].upper()}{self._hint[1:]} for {theirs}'s.",
            )
        if not older(self._client.server, self._mine):
            return None
        if held(self._client):
            return self._once(
                f"older:{theirs}",
                f"the SimMirror daemon runs {theirs}, older than this MCP server's {self._mine}, and other sessions "
                f"use it, so it was left running and its tools may not be {self._mine}'s. Once they are done, "
                f"{self._hint} to use {self._mine}'s.",
            )
        try:
            with starting(self._run_dir):
                ensure_daemon(
                    self._client,
                    self._start,
                    retire=self._retire,
                    locate=self._locate,
                    clock=self._clock,
                    sleep=self._sleep,
                )
        except DaemonUnavailable as exc:
            return (
                f"the SimMirror daemon runs {theirs}, older than this MCP server's {self._mine}, so its tools may not "
                f"be this version's; it could not be replaced: {exc}"
            )
        return (
            f"the SimMirror daemon ran {theirs}, older than this MCP server's {self._mine} -- an older client started "
            f"it again -- so it was replaced by {self._mine}"
        )


class LeaseKeeper:
    """The scope's lease, held while the client is at work: taken at its first tool call, renewed every `every_s` while
    calls come within the scope's ``device.agent_idle_minutes`` of the last, and left to lapse after. `run` is the
    thread that renews it; the relay says when a call is handed on (`called`)."""

    def __init__(
        self,
        client: DaemonClient,
        token: str,
        *,
        every_s: float = RENEW_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._token = token
        self._every_s = every_s
        self._clock = clock
        #: How long after a call the lease is still renewed: the scope's setting, once a renewal has said it.
        self.idle_s = AGENT_IDLE_S
        self._last_call: float | None = None
        #: When it is renewed next while calls come; at once the first time.
        self._due = 0.0
        self._stopped = False
        self._wake = threading.Condition()

    def called(self) -> None:
        """A tool call was handed on: the lease is held from now -- taken at once when it was not."""
        with self._wake:
            self._last_call = self._clock()
            self._wake.notify_all()

    def stop(self) -> None:
        with self._wake:
            self._stopped = True
            self._wake.notify_all()

    def wait_s(self) -> float | None:
        """How long until the lease is renewed next: 0 for now, or None when it is not until another call comes --
        none yet, or none for `idle_s`."""
        now = self._clock()
        if self._last_call is None or now - self._last_call >= self.idle_s:
            return None
        return max(0.0, self._due - now)

    def renew(self) -> bool:
        """Renew it now, learning the scope's idle window from the answer. False once the daemon refused the token --
        revoked -- so it is not renewed again; a daemon that could not be reached is asked again next time."""
        try:
            answer = self._client.lease(self._token)
        except LeaseRefused:
            return False
        idle_s = answer.get("agent_idle_s") if answer is not None else None
        if isinstance(idle_s, (int, float)) and not isinstance(idle_s, bool) and idle_s > 0:
            self.idle_s = float(idle_s)
        self._due = self._clock() + self._every_s
        return True

    def run(self) -> None:
        """Hold the lease as calls come, until `stop` -- or until the daemon refuses the token."""
        while True:
            with self._wake:
                while not self._stopped and (wait := self.wait_s()) != 0:
                    self._wake.wait(wait)
                if self._stopped:
                    return
            if not self.renew():
                return


def session_label(given: str | None, env: Mapping[str, str]) -> str:
    """The label this session goes by: the one given with ``--label``, else ``SIM_MIRROR_AGENT_LABEL``, on one line;
    empty for none."""
    label = given if given is not None and given.strip() else env.get(LABEL_ENV, "")
    return " ".join(label.split())[:LABEL_MAX]


def relay_argv(*, labelled: bool = False, fields: bool = False) -> list[str]:
    """The relay's flags. A labelled session's relay also sends ``X-SimMirror-Label``, from its environment; one asked
    for `fields` has every answer in fields too."""
    label = ["--header", f"{LABEL_HEADER}={LABEL_ENV}"] if labelled else []
    return [
        *label,
        *(["--fields"] if fields else []),
        "--url-env",
        URL_ENV,
        "--header",
        f"{TOKEN_HEADER}={TOKEN_ENV}",
        "--header",
        f"{SCOPE_HEADER}={SCOPE_ENV}",
        "--client-header",
        CLIENT_HEADER,
        "--roots-header",
        ROOTS_HEADER,
        "--server-version",
        __version__,
    ]


def run(
    scope: Scope,
    roots: Sequence[Path],
    *,
    client: DaemonClient,
    start_daemon: Callable[[], object],
    retire_daemon: Callable[[], object] | None = None,
    env: Mapping[str, str] | None = None,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
    every_s: float = RENEW_S,
    opener: relay.Opener | None = None,
    run_dir: Path | None = None,
    locate_daemon: Callable[[], str] | None = None,
    label: str | None = None,
    fields: bool = False,
) -> int:
    """Serve MCP for this scope until the client closes stdin. `label` names the session, else
    ``SIM_MIRROR_AGENT_LABEL`` does (`session_label`). With `run_dir`, a daemon is started under its start
    lock, and one a person stopped is said to be (`reviver`). With `locate_daemon` -- the daemon's URL as its run
    folder and config say now -- the daemon is followed to another port when it is started again on one. With `fields`,
    every answer carries its fields beside its text, for a client that is a script."""
    with starting(run_dir):
        ensure_daemon(client, start_daemon, retire=retire_daemon, locate=locate_daemon)
    token_label = f"sim-mirror mcp (pid {os.getpid()})"
    token_id, token = client.mint_agent_token(scope.id, [str(root) for root in roots], token_label)
    lease = LeaseKeeper(client, token, every_s=every_s)
    keeper = threading.Thread(target=lease.run, name="sim-mirror-lease", daemon=True)
    keeper.start()
    environment = os.environ if env is None else env
    named = session_label(label, environment)
    relay_env = {
        **environment,
        URL_ENV: client.url + AGENT_PATH,
        TOKEN_ENV: token,
        SCOPE_ENV: scope.id,
        **({LABEL_ENV: named} if named else {}),
    }
    try:
        revive = reviver(client, start_daemon, run_dir, locate_daemon, stopped_on_purpose(environment))
        locate = follower(client, locate_daemon) if locate_daemon is not None else None
        watch = (
            VersionWatch(client, start_daemon, retire_daemon, run_dir, locate_daemon, hint=reconnect_hint(environment))
            if retire_daemon is not None
            else None
        )

        def on_call() -> str | None:
            lease.called()
            return watch.check() if watch is not None else None

        return relay.main(
            relay_argv(labelled=bool(named), fields=fields),
            env=relay_env,
            stdin=stdin,
            stdout=stdout,
            opener=opener,
            revive=revive,
            locate=locate,
            on_call=on_call,
        )
    finally:
        lease.stop()
        keeper.join(timeout=REQUEST_TIMEOUT_S)
        # Revoking the token lets go of its lease too, so the device can idle out without waiting for it to lapse.
        client.revoke(token_id)
