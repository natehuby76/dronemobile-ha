#!/usr/bin/env bash
# Bring in what the original changed between the release we have and the given one.
# Usage: take_release.sh TAG [REPO_URL]
set -euo pipefail
cd "$(dirname "$0")/.."
new=$1; url=${2:-https://github.com/bjhiltbrand/drone_mobile_home_assistant}; old=$(cat UPSTREAM)
git fetch -q --no-tags "$url" "+refs/tags/$old:refs/upstream/old" "+refs/tags/$new:refs/upstream/new"
marked=(custom_components/drone_mobile/manifest.json README.md)
# these two carry our version and note, so start from the original's and mark them again after
git checkout -q refs/upstream/old -- "${marked[@]}"
# the original's own GitHub workflows are left out on purpose
git diff --binary refs/upstream/old refs/upstream/new -- custom_components README.md CHANGELOG.md LICENSE hacs.json info.md > /tmp/upstream.patch
[ ! -s /tmp/upstream.patch ] || git apply --3way --index /tmp/upstream.patch
echo "$new" > UPSTREAM
python3 scripts/ours.py "${new#v}.1"
git add -A UPSTREAM README.md custom_components
