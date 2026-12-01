#!/bin/sh
# Uso: pkexec flash-part.sh <boot|vendor_boot> <imagen-nueva|-> <ruta-copia>
# Con "-" solo hace la copia de seguridad.
set -eu
case "$1" in boot|vendor_boot) ;; *) echo "particion no permitida"; exit 1;; esac
DEV=$(readlink -f /dev/disk/by-partlabel/$1); IMG="$2"; BK="$3"; SIZE=100663296
[ "$(blockdev --getsize64 $DEV)" = "$SIZE" ] || { echo "tamano de $DEV inesperado"; exit 1; }
dd if=$DEV of="$BK" bs=4M status=none; sync; chown 1000:1000 "$BK"
L=$(sha256sum $DEV | cut -d' ' -f1); B=$(sha256sum "$BK" | cut -d' ' -f1)
[ "$L" = "$B" ] || { echo "la copia no coincide; no flasheo"; exit 1; }
echo "copia OK $1 $DEV $B"
[ "$IMG" = "-" ] && exit 0
[ "$(stat -c %s "$IMG")" = "$SIZE" ] || { echo "tamano de imagen inesperado"; exit 1; }
dd if="$IMG" of=$DEV bs=4M conv=fsync status=none; sync
N=$(sha256sum $DEV | cut -d' ' -f1); I=$(sha256sum "$IMG" | cut -d' ' -f1)
echo "imagen  $I"; echo "releido $N"
if [ "$N" = "$I" ]; then echo FLASH_OK; else echo "RELECTURA NO COINCIDE: restaurando copia"; dd if="$BK" of=$DEV bs=4M conv=fsync status=none; sync; sha256sum $DEV; exit 2; fi
