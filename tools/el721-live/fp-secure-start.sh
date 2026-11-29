#!/bin/bash
set -u
install -m0755 -o root -g root /home/hychian/src/x810-fedroid/work/fp-provision/x810-fingerprint-secure /usr/libexec/x810-fingerprint-secure
install -m0755 -o root -g root /home/hychian/src/x810-fedroid/work/fp-owner/el721-secure-owner /usr/libexec/x810-fingerprint-secure-owner
echo "== preflight (read-only)"
python3 -I /usr/libexec/x810-fingerprint-secure --check || { echo PREFLIGHT_FAILED; exit 1; }
echo "== start"
systemd-run --unit=x810-fingerprint-secure --description="X810 EL721 secure startup (boot-only)"   -p Restart=no -p KillMode=none -p StandardOutput=journal -p StandardError=journal   /usr/bin/python3 -I /usr/libexec/x810-fingerprint-secure --boot
for i in $(seq 1 120); do
  st=$(cat /run/gts9u-fingerprint-secure/status.json 2>/dev/null)
  case "$st" in *ready*|*failed*) break;; esac
  sleep 1
done
echo "== status: $st"
echo "== journal"; journalctl -u x810-fingerprint-secure -b --no-pager -o cat | tail -20
for f in sec_nvm spdaemon owner; do echo "== $f.log"; tail -c 3000 /var/log/gts9u-fingerprint-secure/$f.log 2>/dev/null | tail -25; done
for r in /sys/class/remoteproc/*; do echo "$r $(cat $r/name) $(cat $r/state)"; done
