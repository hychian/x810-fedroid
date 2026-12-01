#!/bin/bash
# Extract the stock SM-X810 vendor sensor configs (etc/sensors) from a Samsung
# AP firmware archive, without unpacking all of it.  The files are Samsung's
# and are not committed here.
#
# Needs: unzip (if .zip), tar, lz4, simg2img/lpunpack (android-tools),
#        fsck.erofs (erofs-utils).  Roughly 25 GB of free space.
# Usage: extract-stock-sensors.sh <AP_X810...tar.md5[.zip]> <work-dir>
# Result: <work-dir>/sensors  (config/*.json, sns_reg_config, hals.conf)
set -euo pipefail
ap=$(readlink -f "$1"); w=$(readlink -f "$2"); mkdir -p "$w"; cd "$w"
if [[ $ap == *.zip ]]; then
    unzip -p "$ap" '*.tar.md5' | tar -x super.img.lz4
else
    tar -xf "$ap" super.img.lz4
fi
lz4 -dq --rm super.img.lz4 super.sparse
simg2img super.sparse super.raw && rm super.sparse
mkdir -p parts && lpunpack -p vendor super.raw parts/ && rm super.raw
fsck.erofs --extract=vendor --preserve parts/vendor.img >/dev/null
rm -rf sensors && cp -a vendor/etc/sensors sensors
rm -rf vendor parts
ls sensors/config | wc -l
