#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Write the built viewer to the branch build/viewer, so that it can be installed from a commit before there is a release:
#
#     (cd viewer && npm ci && npm run build) && sh scripts/preview_viewer.sh
#     git push origin build/viewer
#
# npm cannot install a folder of a repository, and installs what a package needs to build itself each time it installs one
# from a repository. So the branch holds the package alone, built, and its package.json says nothing of building.
# What is given besides goes to `git commit-tree`: another `-m` is another paragraph of the commit's message.
#
# Your checkout, and the branch it is on, stay as they are, and nothing is pushed.
set -eu
cd "$(dirname "$0")/.."

BRANCH=build/viewer

refuse() {
  echo "preview_viewer: $1" >&2
  exit 1
}

[ -z "$(git status --porcelain)" ] || refuse "commit or put away what you changed first: a build is of a commit"
[ -f viewer/dist/index.js ] && [ -f viewer/dist/index.d.ts ] || refuse "viewer/dist is not built: run \`npm run build\` in viewer/"
newer=$(find viewer/src viewer/package.json viewer/vite.config.ts viewer/tsconfig.build.json -newer viewer/dist/index.js -type f | head -n 1)
[ -z "$newer" ] || refuse "viewer/dist is older than $newer: run \`npm run build\` in viewer/"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/package"
cp -R viewer/dist viewer/fonts viewer/README.md LICENSE "$stage/package/"
node -e '
  const { readFileSync, writeFileSync } = require("node:fs")
  const { scripts, devDependencies, ...said } = JSON.parse(readFileSync("viewer/package.json", "utf8"))
  writeFileSync(process.argv[1], JSON.stringify(said, null, 2) + "\n")
' "$stage/package/package.json"

export GIT_INDEX_FILE="$stage/index"
git --work-tree="$stage/package" add --all --force .
tree=$(git write-tree)

# On from the build before it, here or where it was pushed, so that the branch is never forced.
before=$(git rev-parse --verify --quiet "refs/remotes/origin/$BRANCH" || true)
here=$(git rev-parse --verify --quiet "refs/heads/$BRANCH" || true)
if [ -n "$here" ] && { [ -z "$before" ] || git merge-base --is-ancestor "$before" "$here"; }; then before=$here; fi

if [ -n "$before" ] && [ "$(git rev-parse "$before^{tree}")" = "$tree" ]; then
  commit=$before
else
  commit=$(git commit-tree "$tree" ${before:+-p "$before"} -m "The viewer of $(git rev-parse --short=12 HEAD)" "$@")
fi
git update-ref "refs/heads/$BRANCH" "$commit"

echo "$BRANCH is at $commit. Once it is pushed (git push origin $BRANCH):"
echo "  npm install 'git+https://github.com/AndrewKochulab/sim-mirror.git#$commit'"
