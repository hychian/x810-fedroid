#!/bin/bash
# Rebuild vendor_boot with a new DTB, keeping ramdisk, cmdline and bootconfig
# from an existing vendor_boot image.  Samsung's ABL boots the DTB stored in
# vendor_boot, NOT the one appended to the kernel in boot.img, so every DTS
# change must go through here.
#
# Usage: make-vendor-boot.sh <current-vendor_boot.img> <new.dtb> <out.img>
# Rebuilding with the original DTB reproduces the input byte-for-byte except
# for the AVB footer salt (Algorithm NONE, not enforced when unlocked).
# EXTRA_CMDLINE="..." appends kernel parameters to the vendor cmdline.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
R=$(cd "$here/../../.." && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
python3 -I "$here/vb_unpack.py" "$1" "$tmp/vb"
python3 -I "$R/tools/mkbootimg.py" \
    --ramdisk_type platform --ramdisk_name '' \
    --vendor_ramdisk_fragment "$tmp/vb/ramdisk" \
    --dtb "$2" \
    --vendor_cmdline "$(cat "$tmp/vb/cmdline")${EXTRA_CMDLINE:+ $EXTRA_CMDLINE}" \
    --header_version 4 --vendor_boot "$3" \
    --base 0x80000000 --kernel_offset 0x8000 --ramdisk_offset 0x02000000 \
    --tags_offset 0x01e00000 --pagesize 4096 --dtb_offset 0x1f00000 \
    --vendor_bootconfig "$tmp/vb/bootconfig"
salt=$(sha256sum "$3" | cut -d' ' -f1)
python3 -I "$R/tools/avbtool" add_hash_footer --image "$3" \
    --partition_name vendor_boot --partition_size 100663296 --salt "$salt"
sha256sum "$3"
