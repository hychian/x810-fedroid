#!/bin/sh
# Uso: pkexec flash-boot.sh <imagen-nueva> <ruta-copia-del-boot-actual>
set -eu
IMG="$1"; BK="$2"; DEV=/dev/sda21; SIZE=100663296
[ "$(blockdev --getsize64 $DEV)" = "$SIZE" ] || { echo "tamano de $DEV inesperado"; exit 1; }
[ "$(stat -c %s "$IMG")" = "$SIZE" ] || { echo "tamano de imagen inesperado"; exit 1; }
dd if=$DEV of="$BK" bs=4M status=none; sync; chown 1000:1000 "$BK"
L=$(sha256sum $DEV | cut -d' ' -f1); B=$(sha256sum "$BK" | cut -d' ' -f1)
[ "$L" = "$B" ] || { echo "la copia no coincide; no flasheo"; exit 1; }
echo "copia OK $B"
dd if="$IMG" of=$DEV bs=4M conv=fsync status=none; sync
N=$(sha256sum $DEV | cut -d' ' -f1); I=$(sha256sum "$IMG" | cut -d' ' -f1)
echo "imagen  $I"; echo "releido $N"
if [ "$N" = "$I" ]; then echo FLASH_OK; else echo "RELECTURA NO COINCIDE: restaurando copia"; dd if="$BK" of=$DEV bs=4M conv=fsync status=none; sync; sha256sum $DEV; exit 2; fi
