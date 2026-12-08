#!/bin/bash
# The app's updater (Contents/Resources/update, put there by tools/make_dropin.sh). "update --check" prints the newest release's tag; "update" downloads it and
# swaps it in. Saves and game files live outside the app, and the next launch rebuilds the game only if its code changed.
set -euo pipefail
REPO="@REPO@"; ASSET="@ASSET@"
API="${DS_UPDATE_API:-https://api.github.com}"; WEB="${DS_UPDATE_WEB:-https://github.com}"   # tests point these at a local server
APP="$(cd "$(dirname "$0")/../.." && pwd)"
# the newest release that has this app's download, betas (pre-releases) included: GitHub's "latest" leaves pre-releases
# out, and the newest release can be for another platform (the PC builds) or have no download at all. Prints nothing
# when none has it; fails when GitHub can't be reached.
newest() {
  local j n k a
  j="$(curl -fsSL -m 20 "$API/repos/$REPO/releases?per_page=30")" || return 1
  for ((k = 0; k < 30; k++)); do
    n="$(printf '%s' "$j" | /usr/bin/plutil -extract "$k.assets" raw -o - - 2>/dev/null)" || break
    for ((a = 0; a < n; a++)); do
      if [ "$(printf '%s' "$j" | /usr/bin/plutil -extract "$k.assets.$a.name" raw -o - - 2>/dev/null)" = "$ASSET" ]; then
        printf '%s\n' "$j" | /usr/bin/plutil -extract "$k.tag_name" raw -o - -; return 0
      fi
    done
  done
}
# --check: the tag, or "(missing)" when GitHub answered but no release has the download (the launcher says so instead
# of offering an update it can't make)
if [ "${1:-}" = --check ]; then TAG="$(newest)" || exit 1; echo "${TAG:-(missing)}"; exit 0; fi
[ -w "$(dirname "$APP")" ] || { echo "== can't write to $(dirname "$APP"): drag the new version in from the download page instead"; exit 1; }
T="$(mktemp -d)"; trap 'rm -rf "${T:?}"' EXIT
TAG="$(newest)" || { echo "== couldn't reach the download page"; exit 1; }
[ -n "$TAG" ] || { echo "== no release on GitHub has $ASSET yet"; exit 1; }
echo "== downloading $TAG"
curl -fsSL -m 1800 -o "$T/new.zip" "$WEB/$REPO/releases/download/$TAG/$ASSET" || { echo "== the download of $ASSET from $TAG failed"; exit 1; }
echo "== unpacking"
/usr/bin/ditto -x -k "$T/new.zip" "$T/x"
NEW="$(/usr/bin/find "$T/x" -maxdepth 2 -name '*.app' -type d | /usr/bin/head -1)"
# (a release app: its updater where make_dropin.sh puts it; Contents/MacOS/update in the other ports' layout)
[ -n "$NEW" ] && { [ -x "$NEW/Contents/Resources/update" ] || [ -x "$NEW/Contents/MacOS/update" ]; } || { echo "== that download doesn't look right"; exit 1; }
echo "== installing"
mv "$APP" "$T/old.app"
mv "$NEW" "$APP" || { mv "$T/old.app" "$APP"; echo "== couldn't replace the app"; exit 1; }
echo "== done"
