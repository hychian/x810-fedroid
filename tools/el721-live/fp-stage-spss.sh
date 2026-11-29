#!/bin/bash
set -eu
for f in spss1p.mdt spss1p.b00 spss1p.b01 spss1p.b02; do
  install -m0644 -o root -g root /vendor/firmware_mnt/image/$f /usr/lib/firmware/$f
done
install -m0755 -o root -g root /home/hychian/src/x810-fedroid/work/fp-provision/x810-fingerprint-secure /usr/libexec/x810-fingerprint-secure
(cd /usr/lib/firmware && sha256sum spss1p.*)
python3 -I /usr/libexec/x810-fingerprint-secure --check
