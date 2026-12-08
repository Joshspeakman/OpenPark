#!/bin/bash
# The two updaters' "--check" against stand-ins for GitHub (no network):
#   platform/setup/update.sh (the downloaded app): a local web server's release list. The newest release with this app's
#   download is offered (a newer release without it, e.g. a PC build, is passed over); "(missing)" when none has it;
#   a failure when GitHub can't be reached; a download that 404s says so.
#   tools/build_app.sh's generated updater (an app built from source): a local bare repository as origin. The branch's
#   commit; "(missing)" when the branch isn't there; a failure when the remote can't be reached.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; T="$(mktemp -d)"; PORT=$((20000 + RANDOM % 20000)); SRV=""
cleanup() { [ -z "$SRV" ] || kill "$SRV" 2>/dev/null || true; mv "$T" "$HOME/.Trash/check-updaters-$(date +%s)-$RANDOM" 2>/dev/null || true; }
trap cleanup EXIT
fail() { echo "FAIL: $*"; exit 1; }

# ---- the downloaded app's updater
mkdir -p "$T/web/repos/o/r" "$T/app/Test.app/Contents/Resources"
sed 's/@REPO@/o\/r/; s/@ASSET@/OpenPark-macOS.zip/' "$ROOT/platform/setup/update.sh" > "$T/app/Test.app/Contents/Resources/update"
U="$T/app/Test.app/Contents/Resources/update"
(cd "$T/web" && exec python3 -m http.server "$PORT" --bind 127.0.0.1 >/dev/null 2>&1) & SRV=$!
for i in $(seq 1 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.1; done
export DS_UPDATE_API="http://127.0.0.1:$PORT" DS_UPDATE_WEB="http://127.0.0.1:$PORT"
releases() { printf '%s' "$1" > "$T/web/repos/o/r/releases"; }
releases '[{"tag_name":"pc-beta-1","assets":[]},{"tag_name":"pc-beta-0","assets":[{"name":"OpenPark-windows.zip"}]},
           {"tag_name":"beta-1.4","assets":[{"name":"notes.txt"},{"name":"OpenPark-macOS.zip"}]},{"tag_name":"beta-1.3","assets":[{"name":"OpenPark-macOS.zip"}]}]'
[ "$(bash "$U" --check)" = beta-1.4 ] || fail "release: expected beta-1.4, got $(bash "$U" --check)"
releases '[{"tag_name":"pc-beta-1","assets":[]},{"tag_name":"beta-1","assets":[]}]'
[ "$(bash "$U" --check)" = "(missing)" ] || fail "release: expected (missing), got $(bash "$U" --check)"
out="$(bash "$U" 2>&1)" && fail "release: an update with nothing to download succeeded"
grep -q "== no release on GitHub has OpenPark-macOS.zip yet" <<<"$out" || fail "release: no message for a missing download: $out"
releases '[{"tag_name":"beta-2","assets":[{"name":"OpenPark-macOS.zip"}]}]'              # listed, but the file isn't there
out="$(bash "$U" 2>&1)" && fail "release: a download that failed counted as done"
grep -q "== the download of OpenPark-macOS.zip from beta-2 failed" <<<"$out" || fail "release: no message for a failed download: $out"
kill "$SRV"; wait "$SRV" 2>/dev/null || true; SRV=""
bash "$U" --check >/dev/null 2>&1 && fail "release: an unreachable GitHub didn't fail the check"
echo "update.sh: newest release with the download, (missing), unreachable, failed download: ok"

# ---- the source build's updater (its --check, from build_app.sh's template)
git init -q --bare "$T/origin.git"
git init -q "$T/src"; git -C "$T/src" -c user.name=t -c user.email=t@t commit -q --allow-empty -m one
git -C "$T/src" push -q "$T/origin.git" HEAD:refs/heads/nightly
git -C "$T/src" remote add origin "$T/origin.git"
TEMPLATE="$(sed -n '/<<UPDATE$/,/^UPDATE$/p' "$ROOT/tools/build_app.sh" | sed '1d;$d')"
[ -n "$TEMPLATE" ] || fail "updater template not found"
gen() {   # the updater build_app.sh writes, for branch $1
  local NAME=Test UPD_BRANCH="$1" U_REPO="$T/src" U_PY=python3
  eval "cat > \"\$T/update-\$1\" <<UPDATE
$TEMPLATE
UPDATE"
}
gen nightly; gen gone
[ "$(bash "$T/update-nightly" --check)" = "$(git -C "$T/src" rev-parse HEAD)" ] || fail "source: expected the branch's commit"
[ "$(bash "$T/update-gone" --check)" = "(missing)" ] || fail "source: expected (missing), got $(bash "$T/update-gone" --check)"
git -C "$T/src" remote set-url origin "$T/no-such-remote.git"
bash "$T/update-nightly" --check >/dev/null 2>&1 && fail "source: an unreachable remote didn't fail the check"
echo "build_app.sh updater: commit, (missing), unreachable: ok"
