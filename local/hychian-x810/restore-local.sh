#!/bin/sh
# Reapply this tablet's local /etc changes after a reinstall.
# Run as root:  pkexec sh local/hychian-x810/restore-local.sh [stock-sensors-dir]
#
# stock-sensors-dir: the etc/sensors tree from the stock EZI2 vendor
# (dev-tools/extract-stock-sensors.sh, or the microSD copy
# x810-fod-test/sensores-stock-ezi2/sensors).  Only needed while /vendor in
# super is a non-stock build that lacks sensor configs.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
E="$here/etc"

install -m 0644 "$E/x810-power-profile-tuning.json" /etc/
install -D -m 0644 "$E/tuned/profiles/x810-performance/tuned.conf" \
    /etc/tuned/profiles/x810-performance/tuned.conf
[ -f /etc/tuned/ppd.conf.bak-local ] || cp -a /etc/tuned/ppd.conf /etc/tuned/ppd.conf.bak-local 2>/dev/null || true
install -m 0644 "$E/tuned/ppd.conf" /etc/tuned/ppd.conf

# Power key: lock + blank while suspend is masked (until the RPM ships it).
install -D -m 0755 "$repo/rootfs/overlay/usr/libexec/x810-powerkey" /usr/local/libexec/x810-powerkey
install -D -m 0644 "$E/systemd/system/x810-powerkey.service.d/50-local-lock-blank.conf" \
    /etc/systemd/system/x810-powerkey.service.d/50-local-lock-blank.conf

# GNOME idle suspend off while suspend is masked.
install -m 0644 "$repo/rootfs/overlay/etc/dconf/db/local.d/91-x810-no-idle-suspend" \
    /etc/dconf/db/local.d/
dconf update

if [ $# -ge 1 ]; then
    src=$1
    N=/var/lib/x810-stock-sensors.new/etc/sensors
    rm -rf /var/lib/x810-stock-sensors.new
    mkdir -p "$N/config"
    install -m 0644 "$src"/config/*.json "$N/config/"
    install -m 0644 "$src/sns_reg_config" "$N/"
    install -m 0644 "$src/hals.conf" "$N/" 2>/dev/null || true
    # Match the mtimes cached in this tablet's persist registry.
    python3 -I - "$N/config" <<'PY'
import json, os, sys
d = sys.argv[1]
c = json.load(open('/mnt/vendor/persist/sensors/registry/registry/sns_reg_config'))['sns_reg_config']
p = '/vendor/etc/sensors/config/'
for k, v in c.items():
    if k.startswith(p) and k.endswith('.json') and os.path.exists(os.path.join(d, k[len(p):])):
        t = int(v['data']); os.utime(os.path.join(d, k[len(p):]), (t, t))
PY
    rm -rf /var/lib/x810-stock-sensors
    mv /var/lib/x810-stock-sensors.new /var/lib/x810-stock-sensors
    install -D -m 0644 "$E/systemd/system/gts9wifi-sensor-registry-perms.service.d/50-stock-sensors.conf" \
        /etc/systemd/system/gts9wifi-sensor-registry-perms.service.d/50-stock-sensors.conf
fi

restorecon -R /etc/tuned /etc/systemd/system /usr/local/libexec /var/lib/x810-stock-sensors 2>/dev/null || true
systemctl daemon-reload
systemctl restart tuned x810-powerkey 2>/dev/null || true
echo "local x810 changes restored; reboot to start the sensor chain"
