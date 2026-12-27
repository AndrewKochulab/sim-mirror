# SPDX-License-Identifier: Apache-2.0
"""Building and testing a scope's app on the scope's device, with an answer an agent can read.

`sim_build_run` and `sim_test` (`build/provider.py`) come here. A build is

    xcrun xcodebuild (-workspace W | -project P) -scheme S -configuration C
        -destination platform=iOS Simulator,id=<udid>          (platform=iOS for a real device)
        -derivedDataPath <StateStore.derived_data(scope), or its checkout's beside it (`derived`)>
        -resultBundlePath <StateStore.builds_dir(scope)>/<stamp>-<id>.xcresult
        build | test

with its output written to a log beside the bundle, and its answer read from the bundle (`xcresult.py`) -- never
scraped from the log, whose format is Xcode's to change. A built app's path and bundle id come from
``-showBuildSettings``, so it can be installed and launched straight after. The answer and the head of the log name
the source built: the folder, and its branch and commit (`source.py`).

**Which project**: the one the build folder holds -- a workspace before the project inside it -- or the one named,
which must be inside that folder. A folder with several asks the agent to name one; a project with several schemes
asks for a scheme.

**Which configuration**: the one the call names, else ``build.configuration``, else the one the scheme's own Run
action builds with -- its Test action for tests -- as Xcode does (`schemes.py`), else Debug.

**Which app tests run in**: xcodebuild installs a test run's host app itself, so a test run held to an expected bundle
id reads its test hosts from ``-showBuildSettings test`` first (`host_apps`), and is not started when one is another.
Only targets the run's test plan turns on count (`xctestplan.py`).

Running a build -- one at a time in a DerivedData folder, waited on, timed out, cancelled -- is `runner.Runner`'s, for
any toolchain; this is the toolchain for Apple's devices, `XcodeToolchain`, and `BuildRunner`, the runner with it.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from sim_mirror.build import stamp, xcresult
from sim_mirror.build.coverage import Coverage, before, compared, coverage, keep, render_coverage
from sim_mirror.build.project_files import project_files, source_paths
from sim_mirror.build.run_options import REPORTS_MAX, reports
from sim_mirror.build.runner import (
    KINDS,
    STOP_GRACE_S,
    TEST_ID_MAX,
    TESTS_MAX,
    After,
    Build,
    BuildRefused,
    Place,
    Project,
    Request,
    Runner,
    Toolchain,
    test_ids,
)
from sim_mirror.build.schemes import DEFAULT_CONFIGURATION, scheme_configuration, scheme_files
from sim_mirror.build.source import SourceReader, read_source
from sim_mirror.build.xctestplan import planned_targets
from sim_mirror.host_copy import HostCopy
from sim_mirror.platform.codesign import resign_adhoc
from sim_mirror.platform.identifiers import build_destination, is_device_udid, is_mac_id
from sim_mirror.platform.process import signal_group as signal_process_group
from sim_mirror.platform.xcrun import CANNOT_RUN, XCRUN_MISSING, XcrunRunner, run_xcrun, start_xcrun
from sim_mirror.protocol import DeviceKind
from sim_mirror.scope import Scope
from sim_mirror.seams import StateStore
from sim_mirror.validation import is_xcode_name

__all__ = [
    "DERIVED_DATA",
    "KINDS",
    "STOP_GRACE_S",
    "TESTS_MAX",
    "TEST_ID_MAX",
    "After",
    "Build",
    "BuildRefused",
    "BuildRunner",
    "Project",
    "XcodeToolchain",
    "source_paths",
]

#: Xcode's own DerivedData, where an app built outside SimMirror usually is.
DERIVED_DATA = Path("~/Library/Developer/Xcode/DerivedData").expanduser()
LIST_TIMEOUT_S = 60.0
SETTINGS_TIMEOUT_S = 120.0
RESULT_TIMEOUT_S = 60.0
#: The longest project or workspace name a call may give.
PATH_MAX = 500

#: A workspace's references to the projects it builds, relative to the folder the workspace is in.
_PROJECT_REF = re.compile(r'location\s*=\s*"(?:group|container):([^"]+\.xcodeproj)"')
#: A development team a build setting names -- ``DEVELOPMENT_TEAM = ABCDE12345;``, for any SDK -- in a project file or
#: an `.xcconfig`.
_TEAM = re.compile(r'\bDEVELOPMENT_TEAM(?:\[[^\]\n]*\])?"?[ \t]*=[ \t]*"?([A-Z0-9]{10})\b')


class Starter(Protocol):
    """How a long xcrun call is started; `xcrun.start_xcrun`, or a fake."""

    async def __call__(self, *args: str, log_path: Path, developer_dir: str = ..., cwd: Path | None = ...) -> Any:
        """Start ``xcrun <args>`` in its own process group, its output appended to `log_path`."""
        ...


@dataclass(frozen=True)
class Listing:
    """What ``xcodebuild -list`` says a project or a workspace has. A workspace lists no configurations of its own."""

    schemes: tuple[str, ...] = ()
    configurations: tuple[str, ...] = ()


def _names(values: object) -> tuple[str, ...]:
    return tuple(value for value in values if isinstance(value, str)) if isinstance(values, list) else ()


def _named(value: object, what: str, known: Sequence[str] = ()) -> str:
    """A scheme, build configuration or test plan as a call names it -- and every name a refusal lists passes here, or
    an agent told to use one would be refused for it."""
    if not is_xcode_name(value):
        there = f"; it is one of {', '.join(known)}" if known else ""
        raise BuildRefused(
            f"{what} must be a name as Xcode shows it, like Debug or App (Staging), not {value!r}{there}"
        )
    return value


def _listed(names: Sequence[str]) -> str:
    return ", ".join(names) or "none"


def _test_ids(values: object, what: str) -> list[str]:
    """Tests as a failure names them (`xcresult.runnable_id`), each reaching xcodebuild as ``-only-testing:<id>``."""
    return test_ids(
        values,
        what,
        "a target, AppTests/LoginTests, AppTests/LoginTests/testLogin or AppTests/ParsingTests/countsTrips()",
    )


def _stamp(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _schemes(folder: Path) -> list[tuple[str, int]]:
    try:
        return sorted((str(path), _stamp(path)) for path in folder.rglob("*.xcscheme"))
    except OSError:
        return []


def _configs(folder: Path) -> list[tuple[str, int]]:
    """Every `.xcconfig` under ``folder`` -- where a bundle id or product name can be set -- and when it changed."""
    return [
        (os.path.join(root, name), _stamp(Path(root) / name))
        for root, files in project_files(folder)
        for name in files
        if name.endswith(".xcconfig")
    ]


def changed(project: Project) -> tuple[Any, ...]:
    """How a project stands in the ways its schemes or its app could change.

    Its file and every scheme in it: schemes live in `xcshareddata` or a person's own `xcuserdata`, levels below the
    project, so each is looked at. A workspace holds none of that itself, so each project it names is looked at the
    same way; and so is every `.xcconfig` in the folder the project or workspace is in, where build settings such as
    a bundle id live. A project's folder is small (DerivedData is elsewhere, and build output is skipped).
    """
    stamps: list[Any] = [
        _stamp(project.path / "project.pbxproj"),
        _stamp(project.path / "contents.xcworkspacedata"),
        *_schemes(project.path),
    ]
    for named in _members(project):
        stamps += [(str(named), _stamp(named / "project.pbxproj")), *_schemes(named)]
    return (*stamps, *_configs(project.path.parent))


def _members(project: Project) -> list[Path]:
    """The projects a workspace names; none for a project."""
    if project.path.suffix != ".xcworkspace":
        return []
    try:
        contents = (project.path / "contents.xcworkspacedata").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [project.path.parent / location for location in _PROJECT_REF.findall(contents)]


def project_team(project: Project) -> str | None:
    """The development team a project signs its builds with, as its own settings name it: the one named most across
    its project files -- a workspace's too -- and the `.xcconfig` files beside it. None when none is named."""
    files = [
        *(folder / "project.pbxproj" for folder in (project.path, *_members(project))),
        *(Path(path) for path, _ in _configs(project.path.parent)),
    ]
    named: Counter[str] = Counter()
    for path in files:
        try:
            named.update(_TEAM.findall(path.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return named.most_common(1)[0][0] if named else None


def find_project(folder: Path, *, project: object = None, workspace: object = None) -> Project:
    """The project or workspace a build uses, from the build folder or as named."""
    for value, what in ((project, "project"), (workspace, "workspace")):
        if value is not None and (not isinstance(value, str) or "\x00" in value or len(value) > PATH_MAX):
            raise BuildRefused(f"{what} is the name of an Xcode {what} in {folder}")
    if project and workspace:
        raise BuildRefused("name a project or a workspace, not both")
    named = project or workspace
    if isinstance(named, str) and named:
        flag, suffix = ("-project", ".xcodeproj") if project else ("-workspace", ".xcworkspace")
        path = (folder / named).resolve()
        if path.suffix != suffix or not path.is_dir():
            there = _listed([found.name for found in projects(folder)])
            raise BuildRefused(f"{named} is not an Xcode {flag[1:]} in {folder}; it has {there}")
        if not path.is_relative_to(folder.resolve()):
            raise BuildRefused(f"the {flag[1:]} must be inside {folder}")
        return Project(flag, path)
    everything = projects(folder)
    workspaces = [path for path in everything if path.suffix == ".xcworkspace"]
    found = workspaces or everything
    if len(found) == 1:
        return Project("-workspace" if workspaces else "-project", found[0])
    if not found:
        raise BuildRefused(
            f"there is no Xcode project or workspace in {folder}, the folder builds run in; "
            "name one inside it with project or workspace"
        )
    raise BuildRefused(f"this folder has several; name one: {_listed([path.name for path in found])}")


def projects(folder: Path) -> list[Path]:
    """The workspaces, then the projects, at the top of a folder."""
    return [
        path for suffix in (".xcworkspace", ".xcodeproj") for path in sorted(folder.glob(f"*{suffix}")) if path.is_dir()
    ]


def _scheme(target: Project, listing: Listing, scheme: object) -> str:
    """The scheme named, or the only one there is."""
    schemes = listing.schemes
    if scheme is not None:
        name = _named(scheme, "scheme", schemes)
        if name not in schemes:
            raise BuildRefused(f"{target.path.name} has no scheme {name}; it has {_listed(schemes)}")
        return name
    if len(schemes) == 1:
        return schemes[0]
    if not schemes:
        raise BuildRefused(
            f"{target.path.name} has no schemes to build: make one in Xcode (Product > Scheme > New Scheme) and tick "
            "Shared under Manage Schemes, so it is kept with the project"
        )
    raise BuildRefused(f"{target.path.name} has several schemes; name one: {_listed(schemes)}")


def _configuration(target: Project, listing: Listing, configuration: object, scheme: str = "") -> str:
    """The build configuration named -- by the call or the settings, or by the `scheme` it was read from -- when the
    project has it. A workspace's are its projects', which it does not list, so there the name is xcodebuild's to
    find."""
    known = listing.configurations
    name = _named(configuration, "configuration", known)
    if known and name not in known:
        whose = f", which the scheme {scheme} builds with" if scheme else ""
        raise BuildRefused(
            f"{target.path.name} has no build configuration {name}{whose}; it has {_listed(known)} "
            "(name one with configuration, or change build.configuration)"
        )
    return name


def _targets(settings: object) -> list[tuple[str, dict[str, Any]]]:
    """Each target ``-showBuildSettings -json`` names, with its build settings."""
    return [
        (str(entry.get("target") or ""), entry["buildSettings"])
        for entry in (settings if isinstance(settings, list) else [])
        if isinstance(entry, dict) and isinstance(entry.get("buildSettings"), dict)
    ]


def _wraps(values: dict[str, Any], extension: str) -> bool:
    wrapper = values.get("WRAPPER_NAME")
    return isinstance(wrapper, str) and wrapper.endswith(extension)


def _host(values: dict[str, Any], apps: Sequence[tuple[str, dict[str, Any]]]) -> tuple[str, str] | None:
    """The app target a test bundle runs in, and its bundle id: the app its ``TEST_HOST`` is inside -- a unit test's,
    ``…/App.app//App`` as Xcode resolves it -- or the one its ``TEST_TARGET_NAME`` names, a UI test's. None for a
    bundle with neither, which runs in no app of the project's, or for a host the settings do not list."""
    test_host, test_target = values.get("TEST_HOST"), values.get("TEST_TARGET_NAME")
    for target, app in apps:
        path = os.path.normpath(os.path.join(str(app.get("TARGET_BUILD_DIR") or ""), app["WRAPPER_NAME"]))
        hosted = isinstance(test_host, str) and os.path.normpath(test_host).startswith(path + os.sep)
        if hosted or (test_target and test_target == target):
            bundle_id = app.get("PRODUCT_BUNDLE_IDENTIFIER")
            return (target, bundle_id) if isinstance(bundle_id, str) and bundle_id else None
    return None


def host_apps(settings: object) -> list[tuple[str, str, str]]:
    """Each test bundle ``-showBuildSettings test`` names that runs in an app of the project -- the test target, the
    app target and that app's bundle id -- which xcodebuild installs on the device to run it. A logic test bundle,
    hosted by no app, installs nothing and is not listed."""
    targets = _targets(settings)
    apps = [(target, values) for target, values in targets if _wraps(values, ".app")]
    hosts = []
    for target, values in targets:
        host = _host(values, apps) if _wraps(values, ".xctest") else None
        if host is not None:
            hosts.append((target, *host))
    return hosts


def _runs(target: str, only: Sequence[str], skip: Sequence[str]) -> bool:
    """Whether a run with these ``-only-testing`` and ``-skip-testing`` ids runs any of a test target's tests: each id
    begins with its target's name, and a target's alone names all of them."""
    return (not only or any(test.split("/")[0] == target for test in only)) and target not in skip


def _planned(target: str, planned: frozenset[str] | None, only: Sequence[str]) -> bool:
    """Whether a run's test plan runs a test target: when the plan is known, a target it turns on -- or one
    ``-only-testing`` names, which is checked all the same, as whether xcodebuild runs it then is Xcode's to say."""
    return planned is None or target in planned or bool(only)


def _scheme_configuration(target: Project, scheme: str, kind: str) -> str | None:
    """The configuration a scheme's own action builds this kind of run with, when its file says (`schemes.py`)."""
    return scheme_configuration(scheme_files([target.path, *_members(target)], scheme), kind)


def _settings_key(build: Build) -> tuple[str, ...]:
    """What a run's build settings are kept under while its project is unchanged. A real device's app is built into
    another folder than a simulator's: each is its own."""
    platform = build_destination(build.udid, catalyst=build.catalyst).split(",id=", 1)[0]
    return (
        str(build.project.path),
        build.developer_dir,
        build.scheme,
        build.configuration,
        str(build.derived),
        platform,
    )


def signing(udid: str, team: str, own_team: str | None = None) -> tuple[str, ...]:
    """What xcodebuild is told to sign a build for this device with: nothing for a simulator, which needs no signing.
    For a real device, Xcode may register it and make the profile it needs through the account signed in to it, as
    Xcode does when you run on a device; the project's own team signs it, and `team` only a project that names none --
    so several projects, each with its team, build for one device side by side."""
    if not is_device_udid(udid):
        return ()
    return ("-allowProvisioningUpdates", *(() if own_team or not team else (f"DEVELOPMENT_TEAM={team}",)))


def _checked(checker: str, found: Sequence[str]) -> list[str]:
    """What the checker said, for the answer: each report, or that the log has none."""
    if not found:
        return [f"{checker} checker: no report in the log"]
    more = [f"… {len(found) - REPORTS_MAX} more reports in the log"] if len(found) > REPORTS_MAX else []
    return [*(f"{checker} checker: {report}" for report in found[:REPORTS_MAX]), *more]


class XcodeToolchain:
    """xcodebuild, building and testing for a simulator or a real iPhone, its answer read from the result bundle."""

    name = "xcodebuild"

    def __init__(
        self, *, xcrun: XcrunRunner = run_xcrun, start: Starter = start_xcrun, copy: HostCopy | None = None
    ) -> None:
        self._xcrun = xcrun
        self._start = start
        self._copy = copy or HostCopy()
        #: What `-list` and `-showBuildSettings` answered, kept while the project is unchanged: each takes seconds,
        #: and an up-to-date rebuild that spends ten of its eleven seconds asking them again is the agent waiting.
        self._listings: dict[tuple[str, str], tuple[tuple[Any, ...], Listing]] = {}
        #: A scheme's test plans, keyed by project, scheme and Xcode, and thrown away when the project changes.
        self._plans: dict[tuple[str, str, str], tuple[tuple[Any, ...], list[str]]] = {}
        self._apps: dict[tuple[str, ...], tuple[tuple[Any, ...], Path, str | None]] = {}
        #: The apps a scheme's tests run in (`host_apps`), kept the same way as a built app.
        self._hosts: dict[tuple[str, ...], tuple[tuple[Any, ...], list[tuple[str, str, str]]]] = {}

    async def prepare(self, scope: Scope, request: Request, place: Place, state: StateStore) -> Build:
        folder, kind, developer_dir = request.folder, request.kind, request.developer_dir
        target = find_project(folder, project=request.project, workspace=request.workspace)
        only = _test_ids(request.only_testing, "only_testing")
        skip = _test_ids(request.skip_testing, "skip_testing")
        if request.options.checker == "threads" and is_device_udid(request.udid):
            raise BuildRefused("the thread checker runs on a simulator or a Mac, not on a real device")
        listing = await self._listing(target, developer_dir, folder)
        chosen = _scheme(target, listing, request.scheme)
        configuration = request.configuration
        from_scheme = _scheme_configuration(target, chosen, kind) if configuration is None else None
        chosen_configuration = _configuration(
            target,
            listing,
            configuration if configuration is not None else from_scheme or DEFAULT_CONFIGURATION,
            chosen if from_scheme else "",
        )
        plan = await self._test_plan(target, chosen, request.test_plan, developer_dir, folder)
        bundle = place.base.with_suffix(".xcresult")
        build = Build(
            id=place.build_id,
            scope=scope,
            kind=kind,
            project=target,
            scheme=chosen,
            test_plan=plan,
            configuration=chosen_configuration,
            configuration_from_scheme=from_scheme is not None,
            catalyst=request.catalyst,
            udid=request.udid,
            developer_dir=developer_dir,
            folder=folder,
            derived=request.derived if request.derived is not None else state.derived_data(scope),
            bundle=bundle,
            log=bundle.with_suffix(".log"),
            started=place.started,
            schemes=listing.schemes,
            warnings=request.warnings,
            device=request.device,
            signing=signing(request.udid, request.team, project_team(target) if is_device_udid(request.udid) else None),
            retries=request.retries,
            options=request.options,
            only=tuple(only),
            skip=tuple(skip),
        )
        if kind == "test" and is_mac_id(request.udid):
            settings = await self._settings(
                build, "test", refuse="cannot verify that this macOS scheme runs only unit tests"
            )
            targets = list(_targets(settings))
            test_bundles = [values for _, values in targets if _wraps(values, ".xctest")]
            if (
                not test_bundles
                or any(
                    values.get("PRODUCT_TYPE") != "com.apple.product-type.bundle.unit-test" or values.get("TEST_HOST")
                    for values in test_bundles
                )
                or any(
                    values.get("PRODUCT_TYPE") == "com.apple.product-type.bundle.ui-testing" for _, values in targets
                )
            ):
                raise BuildRefused(
                    "macOS UI tests move the real pointer and are refused in app-scoped mode; "
                    "hosted tests can take focus; use an unhosted unit-test-only scheme"
                )
        if kind == "test" and request.expected_bundle_id:
            await self._hold_to(build, request.expected_bundle_id, only, skip)
        return build

    async def launch(self, build: Build, request: Request) -> Any:
        argv = [
            "xcodebuild",
            *build.project.args,
            "-scheme",
            build.scheme,
            "-configuration",
            build.configuration,
            "-destination",
            build_destination(build.udid, catalyst=build.catalyst),
            "-derivedDataPath",
            str(build.derived),
            "-resultBundlePath",
            str(build.bundle),
            *(("-testPlan", build.test_plan) if build.test_plan else ()),
            # Left to Xcode, a test run with a failure goes on to `simctl diagnose --timeout=600` before it ends
            # (measured on Xcode 26.6), which the answer does not need: its failures are in the result bundle.
            *(
                ("-collect-test-diagnostics", "on-failure" if request.test_diagnostics else "never")
                if build.kind == "test"
                else ()
            ),
            # `-test-iterations` counts the first run too, and on its own it would re-run the tests that
            # passed as well; `-retry-tests-on-failure` is what confines the repeats to the ones that failed.
            *(("-retry-tests-on-failure", "-test-iterations", str(build.retries + 1)) if build.retries else ()),
            *build.options.arguments(),
            *(f"-only-testing:{test}" for test in build.only),
            *(f"-skip-testing:{test}" for test in build.skip),
            *build.signing,
            build.kind,
        ]
        return await self._start(*argv, log_path=build.log, developer_dir=build.developer_dir, cwd=build.folder)

    async def _listing(self, target: Project, developer_dir: str, folder: Path) -> Listing:
        """The project's schemes and configurations, asked for again only once the project has changed."""
        stamp = changed(target)
        known = self._listings.get((str(target.path), developer_dir))
        if known is not None and known[0] == stamp:
            return known[1]
        listed = await self._json(
            ("xcodebuild", "-list", "-json", *target.args),
            developer_dir,
            folder,
            LIST_TIMEOUT_S,
            refuse=f"xcodebuild could not list {target.path.name}",
        )
        body = (listed.get("workspace") or listed.get("project")) if isinstance(listed, dict) else None
        found = body if isinstance(body, dict) else {}
        listing = Listing(_names(found.get("schemes")), _names(found.get("configurations")))
        self._listings[(str(target.path), developer_dir)] = (stamp, listing)
        return listing

    async def _test_plan(self, target: Project, scheme: str, wanted: object, developer_dir: str, folder: Path) -> str:
        """The test plan to run, or "" for a scheme that has none.

        A scheme either has test plans or has the older test action, and `xcodebuild -showTestPlans` answers
        ``{"testPlans": null}`` for the second (measured on Xcode 26.6; both answers are fixtures). Naming a plan a
        scheme does not have is refused with the ones it does, because an agent cannot see the scheme and guessing
        again is the only other thing it can do. Naming none leaves the choice to Xcode, which runs the scheme's
        default -- the same thing that happened before this argument existed.
        """
        if wanted is None:
            return ""
        stamp = changed(target)
        known = self._plans.get((str(target.path), scheme, developer_dir))
        if known is not None and known[0] == stamp:
            plans = known[1]
        else:
            listed = await self._json(
                ("xcodebuild", "-showTestPlans", "-scheme", scheme, "-json", *target.args),
                developer_dir,
                folder,
                LIST_TIMEOUT_S,
                refuse=f"xcodebuild could not list the test plans of {scheme}",
            )
            entries = listed.get("testPlans") if isinstance(listed, dict) else None
            plans = [str(entry["name"]) for entry in entries or [] if isinstance(entry, dict) and entry.get("name")]
            self._plans[(str(target.path), scheme, developer_dir)] = (stamp, plans)
        name = _named(wanted, "test_plan", plans)
        if name in plans:
            return name
        if not plans:
            raise BuildRefused(
                f"{scheme} has no test plans; it runs the tests its scheme names, so leave test_plan out"
            )
        raise BuildRefused(f"{scheme} has no test plan {name}; it has {', '.join(plans)}")

    async def _json(
        self, args: Sequence[str], developer_dir: str, folder: Path | None, timeout: float, *, refuse: str | None = None
    ) -> Any:
        """What an xcrun call answered as JSON -- or, when it did not, a refusal (or None when not refusing)."""
        result = await self._xcrun(*args, timeout=timeout, developer_dir=developer_dir, cwd=folder)
        try:
            document = json.loads(result.out) if result.ok else None
        except ValueError:
            document = None
        if document is None and refuse is not None:
            hint = f" {self._copy.doctor_hint}" if result.rc in (XCRUN_MISSING, CANNOT_RUN) else ""
            raise BuildRefused(f"{refuse}: {result.message}{hint}")
        return document

    async def results(self, build: Build) -> list[str]:
        bundle = str(build.bundle)
        if build.kind == "build":
            document = await self._build_results(build)
            if not isinstance(document, dict):
                build.state = "failed"
                return [f"build {build.id} ended without a result to read ({build.label}); the log says why"]
            summary = xcresult.build_summary(document)
            build.found = summary
            build.state = "succeeded" if summary.succeeded else "failed"
            if summary.succeeded:
                build.app, build.bundle_id = await self._built_app(build)
            return xcresult.render_build(summary, label=build.label, root=build.folder, warnings=build.warnings)
        report = await self._json(
            ("xcresulttool", "get", "test-results", "summary", "--path", bundle),
            build.developer_dir,
            None,
            RESULT_TIMEOUT_S,
        )
        if not isinstance(report, dict):
            build.state = "failed"
            return [f"test {build.id} ended without a result to read ({build.label}); the log says why"]
        if not xcresult.any_test_ran(report):
            document = await self._build_results(build)
            compiled = xcresult.build_summary(document) if isinstance(document, dict) else None
            if compiled is not None and not compiled.succeeded:
                build.state, build.found = "failed", compiled
                return xcresult.render_build(
                    compiled, label=build.label, root=build.folder, warnings=build.warnings, kind="test"
                )
        tests = await self._json(
            ("xcresulttool", "get", "test-results", "tests", "--path", bundle),
            build.developer_dir,
            None,
            RESULT_TIMEOUT_S,
        )
        summary_of_tests = xcresult.suite_summary(report, tests if isinstance(tests, dict) else None)
        places = source_paths(build.folder, [failure.file for failure in summary_of_tests.failures if failure.file])
        summary_of_tests = xcresult.placed(summary_of_tests, places)
        asked = build.options
        summary_of_tests = replace(
            summary_of_tests,
            coverage=await self._coverage(build) if asked.coverage else None,
            checked=await asyncio.to_thread(reports, build.log) if asked.checker else None,
        )
        build.state, build.found = "succeeded" if summary_of_tests.passed else "failed", summary_of_tests
        lines = xcresult.render_tests(
            summary_of_tests, label=build.label, root=build.folder, until_failure=asked.until_failure
        )
        if asked.until_failure and summary_of_tests.passed:
            lines.append(f"no test failed in {asked.until_failure} goes")
        if asked.coverage:
            lines += render_coverage(summary_of_tests.coverage)
        if summary_of_tests.checked is not None:
            lines += _checked(asked.checker, summary_of_tests.checked)
        return lines

    async def _coverage(self, build: Build) -> Coverage | None:
        """What a run's bundle says of the code it ran, beside the last run of the same tests, and kept for the next."""
        found = coverage(
            await self._json(
                ("xccov", "view", "--report", "--only-targets", "--json", str(build.bundle)),
                build.developer_dir,
                None,
                RESULT_TIMEOUT_S,
            )
        )
        if found is None:
            return None
        run = {
            "project": str(build.project.path),
            "scheme": build.scheme,
            "configuration": build.configuration,
            "test_plan": build.test_plan,
            "only": sorted(build.only),
            "skip": sorted(build.skip),
        }
        keep(found, build.bundle, run)
        return compared(found, before(build.bundle, run))

    async def _build_results(self, build: Build) -> Any:
        return await self._json(
            ("xcresulttool", "get", "build-results", "--path", str(build.bundle)),
            build.developer_dir,
            None,
            RESULT_TIMEOUT_S,
        )

    async def _built_app(self, build: Build) -> tuple[Path | None, str | None]:
        """Where the built app is and what it is called, from the build settings of its application target.

        Kept for the next build of the same scheme and configuration while the project is unchanged and the app is
        still where they said.
        """
        key = _settings_key(build)
        stamp = changed(build.project)
        known = self._apps.get(key)
        if known is not None and known[0] == stamp and known[1].exists():
            return known[1], known[2]
        app, bundle_id = await self._read_built_app(build)
        if app is not None:
            self._apps[key] = (stamp, app, bundle_id)
        return app, bundle_id

    async def _read_built_app(self, build: Build) -> tuple[Path | None, str | None]:
        for _, values in _targets(await self._settings(build)):
            if _wraps(values, ".app") and values.get("TARGET_BUILD_DIR"):
                app = Path(values["TARGET_BUILD_DIR"]) / values["WRAPPER_NAME"]
                return app, values.get("PRODUCT_BUNDLE_IDENTIFIER")
        return None, None

    async def _settings(self, build: Build, *action: str, refuse: str | None = None) -> Any:
        """A run's build settings for its scheme, configuration and destination: its build action's, or another
        action's -- ``test`` lists the test bundles too, which a build's leaves out (measured on Xcode 26)."""
        return await self._json(
            (
                "xcodebuild",
                "-showBuildSettings",
                *action,
                "-json",
                *build.project.args,
                "-scheme",
                build.scheme,
                "-configuration",
                build.configuration,
                "-destination",
                build_destination(build.udid, catalyst=build.catalyst),
                "-derivedDataPath",
                str(build.derived),
            ),
            build.developer_dir,
            build.folder,
            SETTINGS_TIMEOUT_S,
            refuse=refuse,
        )

    async def _hold_to(self, build: Build, expected: str, only: Sequence[str], skip: Sequence[str]) -> None:
        """Refuse a test run whose tests run in another app than `expected`. xcodebuild installs a test host itself,
        so this is the last point before a second app -- with its own data and keychain -- is on the device. Read
        again only once the project has changed; settings that cannot be read refuse the run, as nothing else would
        stop it. A target the run's test plan turns off is not checked; its plan is read each time, as a plan's
        changes are not the project's."""
        key, stamp = _settings_key(build), changed(build.project)
        known = self._hosts.get(key)
        if known is not None and known[0] == stamp:
            hosts = known[1]
        else:
            refuse = f"xcodebuild could not say which app {build.scheme}'s tests run in, for build.expected_bundle_id"
            hosts = host_apps(await self._settings(build, "test", refuse=refuse))
            self._hosts[key] = (stamp, hosts)
        places = scheme_files([build.project.path, *_members(build.project)], build.scheme)
        planned = planned_targets(places, build.test_plan)
        for test, host, bundle_id in hosts:
            if bundle_id != expected and _runs(test, only, skip) and _planned(test, planned, only):
                raise BuildRefused(
                    f"{build.scheme} ({build.configuration}) runs {test} in {host}, which is {bundle_id}, not "
                    f"{expected}, the app build.expected_bundle_id names, so the tests were not run and nothing was "
                    f"installed: name the configuration that builds {expected} with configuration, or change "
                    "build.expected_bundle_id"
                )

    async def stamped(self, build: Build) -> tuple[Path, str]:
        """The app to install for a build that succeeded, with the commit it was built from stamped in (`stamp`), and
        the line its answer says that with -- or the app as built, and why it carries no stamp."""
        assert build.app is not None, "only a build that made an app is installed"
        if is_mac_id(build.udid):
            return build.app, "not stamped: macOS app signing and sandbox entitlements are preserved"
        if is_device_udid(build.udid):
            return build.app, "not stamped: a real device's app is signed for it, and SimMirror does not sign it again"
        if build.commit is None:
            return build.app, f"not stamped: git named no commit for {build.folder}"

        async def resign(app: Path) -> str | None:
            return await resign_adhoc(app, developer_dir=build.developer_dir, xcrun=self._xcrun)

        mark = stamp.Stamp(build.commit, build.dirty)
        try:
            copy = await stamp.stamp_app(build.app, mark, resign)
        except stamp.StampRefused as exc:
            return build.app, f"not stamped: {exc}"
        return copy, f"stamped {stamp.described(mark)} into its Info.plist ({stamp.SHA_KEY})"


class BuildRunner(Runner):
    """Every scope's builds and test runs, for one process: xcodebuild for Apple's devices, and the toolchains given
    for other kinds."""

    def __init__(
        self,
        state: StateStore,
        *,
        xcrun: XcrunRunner = run_xcrun,
        start: Starter = start_xcrun,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        signal_group: Callable[[int, int], None] = signal_process_group,
        stop_grace_s: float = STOP_GRACE_S,
        copy: HostCopy | None = None,
        source: SourceReader = read_source,
        others: Mapping[DeviceKind, Toolchain] | None = None,
    ) -> None:
        xcode = XcodeToolchain(xcrun=xcrun, start=start, copy=copy)
        super().__init__(
            state,
            {"simulator": xcode, "physical": xcode, "mac": xcode, **(others or {})},
            clock=clock,
            wall=wall,
            signal_group=signal_group,
            stop_grace_s=stop_grace_s,
            copy=copy,
            source=source,
        )
