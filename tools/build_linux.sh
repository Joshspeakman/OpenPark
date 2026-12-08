#!/bin/bash
# Build Theme Park for Linux from the owned package and install it for this user (the counterpart of
# tools/build_app.sh on macOS).
#   tools/build_linux.sh [package.pkg] [reference-checkout (default: the vendored copy)]
# Needs clang, SDL2 (libsdl2-dev), zlib and Python 3 with requirements.txt; FluidSynth (libfluidsynth-dev and a
# General MIDI SoundFont such as fluid-soundfont-gm) for the music, optional.
# Installs the program in ~/.local/lib/theme-park-native, a menu entry and ~/.local/bin/theme-park. Game files are
# copied from the verified extraction into ~/.local/share/ThemeParkNative/game (never into git); saves live in
# ~/.local/share/ThemeParkNative/saves. A replaced install goes to the Trash.
set -euo pipefail
cd "$(dirname "$0")/.."
PKG=${1:-$HOME/Downloads/theme_park_enUS_1_0_33010.pkg}
REF=${2:-vendor/freedom-force-recomp}            # (the pinned lifter, vendored; config/reference.json checks it)
if [[ -n ${TP_PYTHON:-} ]]; then PYTHON=$TP_PYTHON                     # (python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)
elif [[ -x .venv/bin/python3 ]]; then PYTHON=.venv/bin/python3
else PYTHON=python3; fi
DATA=${TP_DATA:-${XDG_DATA_HOME:-$HOME/.local/share}/ThemeParkNative}
DEST=${TP_INSTALL_DIR:-$HOME/.local/lib/theme-park-native}
GAMEDIR=work/extracted/payload/Contents/Resources/game
EXE=$GAMEDIR/GAME/MAIN.EXE
OUT=build/linux
CC=${TP_CC:-clang}; export CC                    # (tools/toolchain.py compiles the game with it too)
command -v "$CC" >/dev/null || { echo "$CC not found (install clang, or set TP_CC)" >&2; exit 1; }
command -v sdl2-config >/dev/null || { echo 'SDL2 not found: install libsdl2-dev (or your distribution'"'"'s SDL2 development package)' >&2; exit 1; }
[[ -f $EXE ]] || "$PYTHON" tools/prepare.py "$PKG"
[[ -f work/main-survey.json ]] || "$PYTHON" tools/survey.py "$EXE" --out work/main-survey.json
# The verified trace supplies observed block extents and the self-modified
# allocation variant; build it with tests/check_native.sh ... --park first.
TRACE=work/check-startup/trace.json
[[ -f $TRACE ]] || { echo "missing $TRACE: run tests/check_native.sh $EXE $REF --park" >&2; exit 1; }
# (the --park scenario's: a check run without --park writes the same file with a trace that never enters a park)
"$PYTHON" -c 'import json,sys; t=json.load(open(sys.argv[1])); sys.exit(0 if t.get("quantum") == 1000 and t.get("executed_blocks") == 8000000 else 1)' "$TRACE" \
  || { echo "$TRACE is not the --park trace: run tests/check_native.sh $EXE $REF --park" >&2; exit 1; }
# HMI sound drivers the game loads at run time (work/drv-ADDR-MODE-NAME.bin, see tools/dump_drivers.md):
# compiled at their load addresses. Made from the owned package on the first build; TP_NO_SOUND=1 skips them.
if [[ -z ${TP_NO_SOUND:-} ]] && ! ls work/drv-*-*-*.bin >/dev/null 2>&1; then
  echo "== making the sound driver images from the game (once, a few minutes)"
  "$PYTHON" tools/make_drivers.py "$EXE" --reference "$REF" --out work | tail -1 || echo "   (failed: building without sound)" >&2
fi
HAVE_DRIVERS=0; [[ -z ${TP_NO_SOUND:-} ]] && ls work/drv-*-*-*.bin >/dev/null 2>&1 && HAVE_DRIVERS=1
[[ $HAVE_DRIVERS == 1 ]] || echo "warning: no sound driver images; the game will run with sound off" >&2
DRV=(); [[ $HAVE_DRIVERS == 1 ]] && DRV=(--drivers work)
"$PYTHON" tools/build_game.py "$EXE" --reference "$REF" --trace "$TRACE" --survey work/main-survey.json --out work/app-release --opt=-O2 ${DRV[@]+"${DRV[@]}"} >/dev/null
# INTRO.EXE: its own image, linked beside MAIN.EXE's with an intro_ prefix.
INTRO=$GAMEDIR/GAME/INTRO.EXE
[[ -f work/intro-survey.json ]] || "$PYTHON" tools/survey.py "$INTRO" --out work/intro-survey.json
[[ -f work/intro-trace/trace.json ]] || DS_TEST=1 W32_AUDIO_MUTE=1 "$PYTHON" tools/trace_startup.py "$INTRO" --out work/intro-trace --quantum 1000 --blocks 30000000 --seconds 240 >/dev/null
"$PYTHON" tools/build_game.py "$INTRO" --reference "$REF" --trace work/intro-trace/trace.json --survey work/intro-survey.json --out work/app-release-intro --opt=-O2 --prefix intro_ ${DRV[@]+"${DRV[@]}"} >/dev/null

mkdir -p "$OUT"
NEW=$OUT/theme-park-native.new
rm -rf "$NEW"; mkdir -p "$NEW"
INC="$REF/recomp/runtime"
# FluidSynth for the General MIDI music when it is there (TP_NO_FLUIDSYNTH=1: without it).
SYNTH=(); SYNTH_LIBS=()
if [[ -z ${TP_NO_FLUIDSYNTH:-} ]] && pkg-config --exists fluidsynth 2>/dev/null; then
  SYNTH=(-DTP_FLUIDSYNTH $(pkg-config --cflags fluidsynth)); SYNTH_LIBS=($(pkg-config --libs fluidsynth))
else
  echo "warning: FluidSynth not found (libfluidsynth-dev): the music will be off" >&2
fi
RUNTIME=(runtime/host.c runtime/sb16.c runtime/verify.c runtime/view.c runtime/native_land.c runtime/native_draw.c runtime/qol.c
         runtime/walk.c runtime/bigmap.c runtime/freemode.c runtime/cinepak.c runtime/sha256.c runtime/app_spec.c
         runtime/platform_posix.c runtime/platform_pool.c)
# The app: the game's window, its sound and settings, and the launch window (launcher.c, drawn by draw.c and midway.c).
APP=(platform/sdl/main.c platform/sdl/audio.c platform/sdl/settings.c platform/sdl/launcher.c platform/sdl/draw.c platform/sdl/midway.c
     platform/sdl/card.c platform/sdl/dialog.c)
# (the commit, for the launch window's NIGHTLY label: read from .git, as MSYS2's shell may have no git of its own)
BUILD_ID=$(git rev-parse --short HEAD 2>/dev/null || "$PYTHON" tools/git_head.py 2>/dev/null || echo dev)
"$CC" -O2 -Wall -Wno-unused-function -I "$INC" -I runtime $(sdl2-config --cflags) ${SYNTH[@]+"${SYNTH[@]}"} -DTP_BUILD="\"$BUILD_ID\"" \
  "${APP[@]}" "${RUNTIME[@]}" work/app-release/game.a work/app-release-intro/game.a \
  $(sdl2-config --libs) ${SYNTH_LIBS[@]+"${SYNTH_LIBS[@]}"} -lz -lm -lpthread -o "$NEW/ThemePark"
"$PYTHON" tools/export_image.py "$EXE" "$NEW/MAIN.TPIMG" >/dev/null
"$PYTHON" tools/export_image.py "$INTRO" "$NEW/INTRO.TPIMG" >/dev/null
mkdir -p "$NEW/fonts"; cp platform/sdl/fonts/* "$NEW/fonts/"      # (the launch window's type and its licences)
"$PYTHON" tools/render_banner.py "$GAMEDIR/GAME" "$NEW/MAIN.TPIMG" work/app-release/game.a "$NEW/art/banner.png"
# GOG's store art and park pictures (keyart.jpg, logo.png, box.jpg, park-shot-*.png) for the launch window and the
# icon, from GOG's public store API into the player's data folder only (TP_NO_DOWNLOADS=1 skips it; never fails).
mkdir -p "$DATA/art"
"$PYTHON" tools/store_art.py "$DATA/art"
# The icon: the park planet (GOG's box art, else GOG's icon from the package) on the Nightly tile (tools/make_icon.c,
# the Mac's tp_icon.m) as the icon theme's sizes, in hicolor/ beside the program; GOG's own icon if that cannot be made.
ICO=$GAMEDIR/goggame-1207660423.ico
ICON_SIZE=
if [[ -f $ICO ]] && ICON_SIZE=$("$PYTHON" tools/ico_image.py "$ICO" --png "$NEW/icon.png" --bmp "$NEW/icon.bmp"); then :
else ICON_SIZE=; echo "   (no icon: GOG's could not be read)"; fi
if "$CC" -O2 -I platform/sdl -I vendor/stb tools/make_icon.c platform/sdl/draw.c -lm -o "$OUT/make_icon"; then
  ICON_ARGS=(--nightly --font platform/sdl/fonts/Poppins-Bold.ttf --hicolor "$NEW/hicolor" --bmp "$NEW/icon.bmp")
  if [[ -s $DATA/art/box.jpg ]] && "$OUT/make_icon" "$DATA/art/box.jpg" --box "${ICON_ARGS[@]}"; then :
  elif [[ -s $NEW/icon.png ]] && "$OUT/make_icon" "$NEW/icon.png" "${ICON_ARGS[@]}"; then :
  else rm -rf "$NEW/hicolor"; fi
fi

# Replaced things go to the Trash (freedesktop.org's), never deleted.
trash() {
  [[ -e $1 ]] || return 0
  if command -v gio >/dev/null && gio trash "$1" 2>/dev/null; then return 0; fi
  local bin=${XDG_DATA_HOME:-$HOME/.local/share}/Trash/files
  mkdir -p "$bin"; mv "$1" "$bin/$(basename "$1")-$(date +%s)"
}
APPDIR=$OUT/theme-park-native
trash "$APPDIR"; mv "$NEW" "$APPDIR"
# Game data: the GAME folder of the verified extraction (DATA, SAVE, drivers); the DOS executables are not
# copied (the program runs compiled code).
mkdir -p "$DATA/saves"
if [[ ! -d "$DATA/game/DATA" ]]; then
  "$PYTHON" - "$GAMEDIR/GAME" "$DATA/game" <<'PY'
import shutil, sys
shutil.copytree(sys.argv[1], sys.argv[2], ignore=shutil.ignore_patterns('*.EXE', '*.exe'), dirs_exist_ok=True)
PY
fi
# GOG's sound setup (Sound Blaster 16 at 220h/IRQ 7/DMA 1, General MIDI at 330h).
if [[ $HAVE_DRIVERS == 1 && ! -e "$DATA/game/sndsetup.inf" ]]; then
  cp "$GAMEDIR/THEME.CD/SNDSETUP.INF" "$DATA/game/sndsetup.inf"
fi
if [[ ${TP_NO_INSTALL:-0} != 1 ]]; then
  # copied in beside the installed one and swapped in only when the copy is whole: a copy that fails leaves it
  mkdir -p "$(dirname "$DEST")"; rm -rf "$DEST.new"
  cp -R "$APPDIR" "$DEST.new" || { rm -rf "$DEST.new"; echo "couldn't copy the app to $DEST: the installed one is kept" >&2; exit 1; }
  trash "$DEST"; mv "$DEST.new" "$DEST"
  BIN=$HOME/.local/bin; mkdir -p "$BIN"
  ln -sfn "$DEST/ThemePark" "$BIN/theme-park"
  APPS=${XDG_DATA_HOME:-$HOME/.local/share}/applications; mkdir -p "$APPS"
  # (every size of the made icon, else GOG's one size)
  ICON_LINE=
  ICONS=${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor
  if [[ -d $DEST/hicolor ]]; then
    mkdir -p "$ICONS"; cp -R "$DEST/hicolor/." "$ICONS/"; ICON_LINE="Icon=theme-park-native"
  elif [[ -n $ICON_SIZE ]]; then
    mkdir -p "$ICONS/$ICON_SIZE/apps"; cp "$DEST/icon.png" "$ICONS/$ICON_SIZE/apps/theme-park-native.png"; ICON_LINE="Icon=theme-park-native"
  fi
  if command -v gtk-update-icon-cache >/dev/null; then gtk-update-icon-cache -q -t "$ICONS" 2>/dev/null || true; fi
  cat > "$APPS/theme-park-native.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Theme Park
Comment=Bullfrog's Theme Park, recompiled to native code ($(git rev-parse --short HEAD))
Exec="$DEST/ThemePark"
$ICON_LINE
Categories=Game;Simulation;
Terminal=false
DESKTOP
  echo "Installed $DEST (data $DATA; run theme-park or Theme Park from the menu)"
else
  echo "Built $APPDIR (data $DATA)"
fi
