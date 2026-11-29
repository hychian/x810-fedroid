#!/bin/bash
set -eu
install -d -m0755 /usr/lib/ubuntu-gts9u/fingerprint
install -m0644 /home/hychian/src/x810-fedroid/work/fp-shim/*.so /usr/lib/ubuntu-gts9u/fingerprint/
modprobe erofs || true
python3 -I /home/hychian/src/x810-fedroid/work/fp-provision/x810-fingerprint-provision --force
echo "== check"; python3 -I /home/hychian/src/x810-fedroid/work/fp-provision/x810-fingerprint-provision --check
