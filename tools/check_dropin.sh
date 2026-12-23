#!/bin/bash
# tools/check_dropin.sh <Theme Park.app> <game folder>: the drag-and-drop app's own build of the game (its tools, toolkit
# and block list, nothing from this Mac's Xcode or this tree), run by hand on a copy of the game, against this tree's
# source build in work/: the translated C and the sound drivers have to be the same. make_dropin.sh runs it last.
set -euo pipefail
A="$(cd "${1:?usage: tools/check_dropin.sh <Theme Park.app> <game folder>}" && pwd)/Contents"
GAME="$(cd "${2:?usage: tools/check_dropin.sh <Theme Park.app> <game folder>}" && pwd)"
cd "$(dirname "$0")/.."; T="$PWD/build/dropin-check"
rm -rf "${T:?}"; mkdir -p "$T/tools"; cp -Rc "$GAME" "$T/game"
rm -f "$T/game/GAME/sndsetup.inf"                      # (setup adds it: the owned copy has none)
/usr/bin/tar -xf "$A/Resources/setup/toolkit.tar.xz" -C "$T/tools"
env -i PATH=/usr/bin:/bin HOME="$T" PYTHONDONTWRITEBYTECODE=1 "$T/tools/python/bin/python3" "$A/Resources/setup/tools/dropin_build.py" \
  --game "$T/game" --out "$T/out" --work "$T/work" --setup "$A/Resources/setup" --llvm "$T/tools/llvm/bin" --runner "$A/MacOS/tp-headless" > "$T/setup.log" 2>&1 \
  || { tail -5 "$T/setup.log"; echo "check_dropin: the app's setup failed ($T/setup.log)"; exit 1; }
codesign -v "${A%/Contents}"                           # (setup wrote nothing into the app)
W="$T/work/openpark/work"; n=0
for d in app-release app-release-intro; do
  diff <(cd "work/$d" && ls ./*.c ./*.h 2>/dev/null) <(cd "$W/$d" && ls ./*.c ./*.h 2>/dev/null) || { echo "check_dropin: other files in $d"; exit 1; }
  for f in "work/$d"/*.[ch]; do cmp "$f" "$W/$d/$(basename "$f")"; n=$((n + 1)); done
done
for f in work/drv-*; do cmp "$f" "$W/$(basename "$f")"; n=$((n + 1)); done
for f in libgame.dylib MAIN.TPIMG INTRO.TPIMG; do [ -s "$T/out/$f" ] || { echo "check_dropin: setup made no $f"; exit 1; }; done
rm -rf "${T:?}"
echo "check_dropin: the app builds the same game from the player's copy as this tree ($n files compared)"
