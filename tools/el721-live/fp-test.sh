#!/bin/bash
# Root side of the live EL721 test.  Run with: pkexec <this script>
set -u
repo=/home/hychian/src/x810-fedroid
lib=$repo/work/libfprint-el721/libfprint/build/libfprint
log=/var/log/gts9u-fingerprint-secure/fp-test-$(date +%Y%m%d-%H%M%S).log
uid=${PKEXEC_UID:-1000}

# fprintd's RuntimeDirectory/StateDirectory equivalents.  The UI directory is
# owned by the desktop user: it only carries the target-visible lease.
install -d -m0755 -o root -g root /run/gts9u-fingerprint
install -d -m0755 -o "$uid" -g "$uid" /run/gts9u-fingerprint-ui
install -d -m0700 -o root -g root /var/lib/gts9u-fingerprint
rm -f /run/gts9u-fingerprint/test-status

# --settle 100,400,800: post-HBM settle per capture (EL721_SETTLE_MS, cycled).
settle=""
args=()
while [ $# -gt 0 ]; do
	case "$1" in
	--settle) settle="$2"; shift 2;;
	*) args+=("$1"); shift;;
	esac
done

echo "== secure readiness"
python3 -I /usr/libexec/x810-fingerprint-secure --wait || { echo "SECURE NOT READY"; exit 1; }
echo "== test (full libfprint log: $log)"
env LD_LIBRARY_PATH="$lib" GI_TYPELIB_PATH="$lib" G_MESSAGES_DEBUG=all EL721_TA_TEXT=1 EL721_SETTLE_MS="$settle" \
	python3 -I "$repo/work/fp-test/fp-test.py" "${args[@]}" 2>&1 | tee "$log" | grep -E --line-buffered \
	'^[0-9]{2}:[0-9]{2}:[0-9]{2} |EL721|WARNING|CRITICAL|ERROR|Traceback|Error|device:|open_sync|enrolled:|print saved|verify_sync'
rc=${PIPESTATUS[0]}
echo "== exit $rc"
for f in fod_mode fod_ready; do echo "panel $f: $(cat /sys/class/backlight/ae94000.dsi.0/$f)"; done
echo "touch fod_enable: $(cat /sys/bus/i2c/devices/11-0049/fod_enable)"
install -m0644 -o "$uid" -g "$uid" "$log" "$repo/work/fp-test/"
exit $rc
