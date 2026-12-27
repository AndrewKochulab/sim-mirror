# SPDX-License-Identifier: Apache-2.0
"""Fail when the viewer's committed page bundle is not what its source builds, or a bundle is over its size budget.

Run after ``npm run build`` in viewer/ (``make viewer-bundle`` does both). The standalone page in
``src/sim_mirror/server/static/viewer`` is committed, so that an install from a git tag needs no Node -- which only
works while it is exactly what the source builds. And every script a page loads stays within its `BUDGETS` gzipped.
Standard library only.
"""

from __future__ import annotations

import gzip
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from _repo import REPO_ROOT

BUNDLE_DIR = "src/sim_mirror/server/static/viewer"
#: The most each script may weigh, gzipped, with what it loads at once from beside it: what every page loads, and what is loaded once something is opened over or
#: beside the device.
BUDGETS = {
    "viewer/dist/index.js": 45_000,
    f"{BUNDLE_DIR}/start.js": 45_000,
    "viewer/dist/places.js": 60_000,
    f"{BUNDLE_DIR}/places.js": 60_000,
}
#: What a page has loaded before it loads this one.
AFTER = {
    "viewer/dist/places.js": "viewer/dist/index.js",
    f"{BUNDLE_DIR}/places.js": f"{BUNDLE_DIR}/start.js",
}
REBUILD = "run `make viewer-bundle` and commit the result"

Git = Callable[[Sequence[str]], str]


def git(args: Sequence[str], root: Path = REPO_ROOT) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout


#: What a built script loads with itself, from beside it: `import{a}from"./shared.js"`, and not `import("./places.js")`.
LOADED_WITH_IT = re.compile(r"""\bfrom\s*["']\./([\w-]+\.js)["']""")


def loaded_with(script: Path) -> set[Path]:
    """A built script, and every one the browser loads with it."""
    found, left = {script}, [script]
    while left:
        beside = {script.parent / name for name in LOADED_WITH_IT.findall(left.pop().read_text(errors="replace"))}
        left += beside - found
        found |= beside
    return found


def gzipped_size(script: Path, after: Path | None = None) -> int:
    """What loading a script takes, gzipped; without what `after`, which was loaded before it, brought already."""
    scripts = loaded_with(script) - (loaded_with(after) if after is not None else set())
    return sum(len(gzip.compress(one.read_bytes(), compresslevel=9, mtime=0)) for one in scripts)


def weigh(root: Path, rel: str) -> int:
    first = AFTER.get(rel)
    return gzipped_size(root / rel, root / first if first else None)


def problems(root: Path, run_git: Git) -> list[str]:
    found: list[str] = []
    changed = run_git(["status", "--porcelain", "--untracked-files=all", "--", BUNDLE_DIR])
    for line in changed.splitlines():
        if line.strip():
            found.append(f"{line[3:]}: not what viewer/ builds -- {REBUILD}")
    for rel, budget in BUDGETS.items():
        if not (root / rel).is_file() or not (root / AFTER.get(rel, rel)).is_file():
            found.append(f"{rel}: not built -- {REBUILD}")
            continue
        size = weigh(root, rel)
        if size > budget:
            found.append(f"{rel}: {size / 1000:.1f} KB gzipped, over the {budget // 1000} KB budget")
    return found


def main(root: Path = REPO_ROOT, run_git: Git | None = None) -> int:
    found = problems(root, run_git or (lambda args: git(args, root)))
    if not found:
        sizes = ", ".join(f"{rel} {weigh(root, rel) / 1000:.1f} KB" for rel in BUDGETS)
        print(f"viewer bundle ok: the committed page is what viewer/ builds; gzipped {sizes}")
        return 0
    print("the viewer bundle needs attention:\n", file=sys.stderr)
    for problem in found:
        print(f"  {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
