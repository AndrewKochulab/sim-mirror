# SPDX-License-Identifier: Apache-2.0
"""The built viewer on a branch of its own, for a package manager that installs only whole repositories."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "preview_viewer.sh"
WHO = {
    f"GIT_{role}_{what}": said
    for role in ("AUTHOR", "COMMITTER")
    for what, said in (("NAME", "Robin"), ("EMAIL", "robin@example.com"))
}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="the script writes package.json with node")


def git(repo: Path, *arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=repo, env={**os.environ, **WHO}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A checkout with the viewer built, on a branch of its own."""
    repo = tmp_path / "checkout"
    package = {"name": "viewer", "version": "1.0.0", "scripts": {"build": "x"}, "devDependencies": {"vite": "1"}}
    write(
        repo,
        {
            ".gitignore": "viewer/dist/\n",
            "LICENSE": "Apache\n",
            "viewer/README.md": "# Viewer\n",
            "viewer/package.json": json.dumps(package),
            "viewer/vite.config.ts": "",
            "viewer/tsconfig.build.json": "{}",
            "viewer/src/index.ts": "export {}\n",
            "viewer/fonts/fonts.css": "@font-face {}\n",
            "scripts/preview_viewer.sh": SCRIPT.read_text(),
        },
    )
    git(repo, "init", "-q", "-b", "work")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "First")
    write(repo, {"viewer/dist/index.js": "export {}\n", "viewer/dist/index.d.ts": "export {}\n"})
    return repo


def preview(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = ["sh", "scripts/preview_viewer.sh", *arguments]
    return subprocess.run(command, cwd=repo, env={**os.environ, **WHO}, capture_output=True, text=True)


def test_the_branch_holds_the_built_package_alone_and_the_checkout_stays_as_it_was(repo: Path) -> None:
    done = preview(repo, "-m", "Asked for by Robin")
    assert done.returncode == 0, done.stderr
    commit = git(repo, "rev-parse", "build/viewer")
    assert f"sim-mirror.git#{commit}" in done.stdout
    assert git(repo, "ls-tree", "-r", "--name-only", commit).split() == [
        "LICENSE", "README.md", "dist/index.d.ts", "dist/index.js", "fonts/fonts.css", "package.json",
    ]  # fmt: skip
    assert json.loads(git(repo, "show", f"{commit}:package.json")) == {"name": "viewer", "version": "1.0.0"}
    head = git(repo, "rev-parse", "--short=12", "HEAD")
    assert git(repo, "log", "-1", "--format=%B", commit) == f"The viewer of {head}\n\nAsked for by Robin"
    assert (git(repo, "status", "--porcelain"), git(repo, "branch", "--show-current")) == ("", "work")


def test_the_next_build_goes_on_from_the_one_before_and_the_same_build_is_the_same_commit(repo: Path) -> None:
    preview(repo)
    first = git(repo, "rev-parse", "build/viewer")
    assert preview(repo).returncode == 0 and git(repo, "rev-parse", "build/viewer") == first
    write(repo, {"viewer/dist/index.js": "export const next = 1\n"})
    preview(repo)
    assert git(repo, "rev-parse", "build/viewer^") == first


def test_it_goes_on_from_what_was_pushed_when_there_is_no_branch_here_or_an_older_one(repo: Path) -> None:
    preview(repo)
    first = git(repo, "rev-parse", "build/viewer")
    write(repo, {"viewer/dist/index.js": "export const pushed = 1\n"})
    preview(repo)
    pushed = git(repo, "rev-parse", "build/viewer")
    git(repo, "update-ref", "refs/remotes/origin/build/viewer", pushed)
    for older in (first, None):
        git(repo, "update-ref", *(["refs/heads/build/viewer", older] if older else ["-d", "refs/heads/build/viewer"]))
        write(repo, {"viewer/dist/index.js": f"export const next = '{older}'\n"})
        preview(repo)
        assert git(repo, "rev-parse", "build/viewer^") == pushed


@pytest.mark.parametrize(
    ("spoil", "why"),
    [
        (lambda repo: write(repo, {"LICENSE": "Mine\n"}), "commit or put away what you changed first"),
        (lambda repo: write(repo, {"new.txt": "new\n"}), "commit or put away what you changed first"),
        (lambda repo: shutil.rmtree(repo / "viewer" / "dist"), "viewer/dist is not built"),
        (lambda repo: (repo / "viewer" / "dist" / "index.d.ts").unlink(), "viewer/dist is not built"),
        (lambda repo: os.utime(repo / "viewer" / "dist" / "index.js", (0, 0)), "viewer/dist is older than viewer/"),
    ],
)
def test_it_refuses_what_is_not_a_commits_own_build(repo: Path, spoil: object, why: str) -> None:
    assert callable(spoil)
    spoil(repo)
    refused = preview(repo)
    assert refused.returncode == 1 and why in refused.stderr
    assert subprocess.run(["git", "rev-parse", "-q", "--verify", "build/viewer"], cwd=repo).returncode != 0
