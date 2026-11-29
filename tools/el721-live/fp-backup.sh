#!/bin/bash
# Read-only backup of partitions the fingerprint/SPU stack may touch.
set -u
U=hychian
OUT=/home/$U/src/fp-backup/$(date +%Y%m%d-%H%M%S)
SD=/run/media/$U/0DAA-2024/x810-fp-backup/$(basename $OUT)
mkdir -p "$OUT"
for p in efs sec_efs persist persistent keymaster; do
  dd if=/dev/disk/by-partlabel/$p of="$OUT/$p.img" bs=1M status=none conv=fsync && echo "ok $p"
done
# LP metadata header area of super (first 8 MiB), to see which dynamic partitions exist
dd if=/dev/disk/by-partlabel/super of="$OUT/super-head-8M.img" bs=1M count=8 status=none && echo "ok super-head"
(cd "$OUT" && sha256sum *.img > SHA256SUMS)
chown -R $U:$U /home/$U/src/fp-backup
mkdir -p "$SD" && cp "$OUT"/* "$SD"/ && sync && (cd "$SD" && sha256sum -c --quiet SHA256SUMS) && echo "sd copy verified: $SD"
echo "$OUT"
