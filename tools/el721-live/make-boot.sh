#!/bin/bash
# Rebuild a Samsung ABL boot.img (v4) exactly as boot/build-bundle.sh does:
# kernel Image.gz + appended DTB, empty cmdline, AVB hash footer.
# Usage: make-boot.sh <Image.gz> <dtb> <out.img>
set -euo pipefail
R=$HOME/src/x810-fedroid
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
cat "$1" "$2" > "$tmp/Image.gz-dtb"
python3 -I "$R/tools/mkbootimg.py" --kernel "$tmp/Image.gz-dtb" --cmdline '' \
  --header_version 4 --os_version 13 --os_patch_level 2025-07 -o "$3"
salt=$(sha256sum "$3" | cut -d' ' -f1)
python3 -I "$R/tools/avbtool" add_hash_footer --image "$3" --partition_name boot \
  --partition_size 100663296 --salt "$salt"
