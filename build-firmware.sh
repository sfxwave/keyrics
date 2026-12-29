#!/usr/bin/env bash
# Build QMK firmware with keyrics in it. It never flashes anything.
#   ./build-firmware.sh keychron/q2/ansi_encoder            starts from the board's default keymap
#   ./build-firmware.sh keychron/q2/ansi_encoder my_keymap  starts from yours
# VIA support is switched on; VIA=no leaves it as the keymap has it.
# Needs the QMK command line tool, set up once with `qmk setup`. QMK_HOME picks another copy of QMK.
set -euo pipefail
[ $# -ge 1 ] || { sed -n '2,6s/^# \{0,1\}//p' "$0"; exit 1; }
kb=$1 from=${2:-default}
here=$(cd "$(dirname "$0")" && pwd)
command -v qmk >/dev/null || { echo "Install the QMK CLI first: https://docs.qmk.fm/newbs_getting_started"; exit 1; }
qmk_home=${QMK_HOME:-$(qmk env QMK_HOME)}
command -v cygpath >/dev/null && qmk_home=$(cygpath -u "$qmk_home")  # QMK MSYS on Windows
[ -d "$qmk_home/quantum" ] || { echo "QMK isn't set up yet. Run: qmk setup"; exit 1; }
[ -d "$qmk_home/modules/qmk" ] || { echo "Your copy of QMK is too old for modules. Update it: cd $qmk_home && git pull"; exit 1; }

# the keymap can live in the board's folder or any folder above it
src='' dir=$kb
while [ "$dir" != . ]; do
  [ -d "$qmk_home/keyboards/$dir/keymaps/$from" ] && { src=$qmk_home/keyboards/$dir/keymaps/$from; break; }
  dir=$(dirname "$dir")
done
[ -n "$src" ] || { echo "No keymap '$from' found for $kb. See: qmk list-keymaps -kb $kb"; exit 1; }
[ "$from" != keyrics ] || { echo "'keyrics' is the name of the keymap this script writes. Give yours another name."; exit 1; }

mkdir -p "$qmk_home/modules/sfxwave"
rm -rf "$qmk_home/modules/sfxwave/keyrics"
cp -r "$here/keyrics" "$qmk_home/modules/sfxwave/keyrics"
out=$(dirname "$src")/keyrics
rm -rf "$out"
cp -r "$src" "$out"
python3 - "$out/keymap.json" <<'PY'
import json, os, sys
path = sys.argv[1]
keymap = json.load(open(path)) if os.path.exists(path) else {}
keymap['modules'] = sorted({*keymap.get('modules', []), 'sfxwave/keyrics'})
if 'keymap' in keymap:
    keymap['keymap'] = 'keyrics'
json.dump(keymap, open(path, 'w'), indent=4)
PY
[ "${VIA:-yes}" = no ] || printf '\nVIA_ENABLE = yes\n' >> "$out/rules.mk"
cd "$qmk_home"
log=$(mktemp)
trap 'rm -f "$log"' EXIT
build() { qmk compile -kb "$kb" -km keyrics 2>&1 | tee "$log"; }
failed_with() { grep -qE "$1" "$log"; }
too_big='will not fit in region|firmware is too large'

if ! build; then
  if failed_with 'exceeds maximum set by DYNAMIC_KEYMAP_LAYER_COUNT|use more EEPROM than is available'; then
    layers=$(grep -cE '^[[:space:]]*\[[^]]+\][[:space:]]*=[[:space:]]*LAYOUT' "$out/keymap.c" || true)
    [ "$layers" -gt 0 ] || exit 1
    echo; echo "Trying again with exactly the $layers layers of this keymap in VIA."
    printf '\n#undef DYNAMIC_KEYMAP_LAYER_COUNT\n#define DYNAMIC_KEYMAP_LAYER_COUNT %s\n' "$layers" >> "$out/config.h"
    build || failed_with "$too_big" || exit 1
  fi
  # small chips: first let the compiler squeeze, then leave out what this keymap doesn't use
  if failed_with "$too_big"; then
    echo; echo "Too big. Trying again with a slower build that makes it smaller."
    printf '\nLTO_ENABLE = yes\n' >> "$out/rules.mk"
    build || failed_with "$too_big" || exit 1
  fi
  if failed_with "$too_big"; then
    unused=''
    leave_out() { grep -qE "$2" "$out/keymap.c" || { printf '%s = no\n' "$1" >> "$out/rules.mk"; unused="$unused $1"; }; }
    leave_out SPACE_CADET_ENABLE '\b(SC_|KC_LSPO|KC_RSPC)'
    leave_out GRAVE_ESC_ENABLE '\b(QK_GESC|QK_GRAVE_ESCAPE)'
    leave_out MAGIC_ENABLE '\b(QK_MAGIC|CL_|AG_|CG_|LAG_|RAG_|LCG_|RCG_|GU_|GE_|BS_|EC_|EH_|NK_)'
    echo; echo "Still too big. Trying again without:$unused"
    build || failed_with "$too_big" || exit 1
  fi
  if failed_with "$too_big"; then
    leave_out MOUSEKEY_ENABLE '\b(KC_MS|KC_BTN|KC_WH|KC_ACL|MS_|QK_MOUSE)'
    echo; echo "Still too big. Trying again without:$unused (so VIA can't give a key a mouse action)"
    build || { echo; echo "keyrics doesn't fit on this keyboard."; exit 1; }
  fi
  ! failed_with '\[ERRORS\]' || exit 1
fi
cat <<MSG

Built. Before you flash it:
  1. In VIA or Vial, save your layout to a file. Flashing can reset it.
  2. Know how to get back: keep your maker's firmware file, and how to enter the bootloader, at hand.
Then: cd "$qmk_home" && qmk flash -kb $kb -km keyrics
MSG
