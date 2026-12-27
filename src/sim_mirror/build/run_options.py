# SPDX-License-Identifier: Apache-2.0
"""What a test run can be asked for beside which tests to run: coverage, a checker, repeats and a language.

`sim_test` takes them as they stand here, xcodebuild is told them (`arguments`), and a toolchain that has no such
thing refuses them by name (`RunOptions.asked`). None is asked for unless the call says so: each makes a run slower,
and a checker builds the whole app anew.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

#: The checkers, each with the flag xcodebuild turns it on with. One at a time: Xcode runs no app with both.
CHECKERS = {"memory": "-enableAddressSanitizer", "threads": "-enableThreadSanitizer"}
#: How many goes a test may be given to fail: two is the least that repeats it.
UNTIL_FAILURE_BOUNDS = (2, 100)
#: A language as a project's folders name it (``de``, ``zh-Hans``, ``pt-BR``), and a region as two capitals.
LANGUAGE = r"^[a-z]{2,3}(-[A-Za-z]{2,8}){0,2}$"
REGION = r"^[A-Z]{2}$"
#: The most reports of a checker listed.
REPORTS_MAX = 10
_REPORT_MAX = 300
#: The line a checker closes each report with: ``SUMMARY: ThreadSanitizer: data race Counter.swift:12 in add()``.
_REPORT = re.compile(r"SUMMARY: (?:Address|Thread)Sanitizer: (?P<said>\S.*?)\s*\Z")


@dataclass(frozen=True)
class RunOptions:
    """What one test run is asked for beside its tests; every field is off as it stands."""

    coverage: bool = False
    #: One of `CHECKERS`; "" for none.
    checker: str = ""
    #: How many goes each test is given to fail; 0 runs it once.
    until_failure: int = 0
    language: str = ""
    region: str = ""

    def asked(self) -> tuple[str, ...]:
        """The names of what is asked for, for a refusal that has to say which."""
        return tuple(field.name for field in fields(self) if getattr(self, field.name))

    def arguments(self) -> tuple[str, ...]:
        """What xcodebuild is told."""
        return (
            *(("-enableCodeCoverage", "YES") if self.coverage else ()),
            *((CHECKERS[self.checker], "YES") if self.checker else ()),
            *(("-run-tests-until-failure", "-test-iterations", str(self.until_failure)) if self.until_failure else ()),
            *(("-testLanguage", self.language) if self.language else ()),
            *(("-testRegion", self.region) if self.region else ()),
        )


#: Nothing asked for beside the tests.
PLAIN = RunOptions()


def run_options(args: Mapping[str, Any]) -> RunOptions:
    """What a call asks for, held to what each may be. Raises ValueError with the reason."""
    coverage, checker, goes = args.get("coverage", False), args.get("checker", ""), args.get("until_failure", 0)
    if not isinstance(coverage, bool):
        raise ValueError("coverage is true or false")
    if checker != "" and not (isinstance(checker, str) and checker in CHECKERS):
        raise ValueError(f"checker is one of {', '.join(CHECKERS)}")
    low, high = UNTIL_FAILURE_BOUNDS
    if goes != 0 and (isinstance(goes, bool) or not isinstance(goes, int) or not low <= goes <= high):
        raise ValueError(f"until_failure is a whole number from {low} to {high}")
    language, region = args.get("language", ""), args.get("region", "")
    if language != "" and not (isinstance(language, str) and re.fullmatch(LANGUAGE, language)):
        raise ValueError("language is a language code, such as de or zh-Hans")
    if region != "" and not (isinstance(region, str) and re.fullmatch(REGION, region)):
        raise ValueError("region is a region code of two capital letters, such as DE")
    return RunOptions(coverage, checker, goes, language, region)


def reports(log: Path) -> tuple[str, ...]:
    """What a checker reported in a run's log, each thing once, in order: what it was and where."""
    found: dict[str, None] = {}
    try:
        with log.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if (report := _REPORT.search(line)) is not None:
                    found.setdefault(report["said"][:_REPORT_MAX])
    except OSError:
        return ()
    return tuple(found)
