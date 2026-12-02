#!/bin/sh
# Reapply this tablet's local changes after a reinstall (state of 2026-12-01).
# Run as root from the desktop session:
#   pkexec sh local/hychian-x810/restore-local.sh [stock-sensors-dir]
#
# Flash the boot images FIRST (REINSTALL.md step 2): the suspend and firewalld
# parts below assume the stable kernel (dw9808 fix, NFT_FIB_INET, touch rails).
#
# stock-sensors-dir: only needed while /vendor in super is a non-stock build
# that lacks sensor configs (dev-tools/extract-stock-sensors.sh, or the
# microSD copy x810-fod-test/sensores-stock-ezi2/sensors).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
E="$here/etc"
KVER=7.2.0-gts9wifi

# --- Performance profile without CPU boost (stops the "Cannot enable BOOST" flood)
install -m 0644 "$E/x810-power-profile-tuning.json" /etc/
install -D -m 0644 "$E/tuned/profiles/x810-performance/tuned.conf" \
    /etc/tuned/profiles/x810-performance/tuned.conf
[ -f /etc/tuned/ppd.conf.bak-local ] || cp -a /etc/tuned/ppd.conf /etc/tuned/ppd.conf.bak-local 2>/dev/null || true
install -m 0644 "$E/tuned/ppd.conf" /etc/tuned/ppd.conf

# --- Power key: short press suspends (locks + blanks if suspend is ever masked)
install -D -m 0755 "$repo/rootfs/overlay/usr/libexec/x810-powerkey" /usr/local/libexec/x810-powerkey
install -D -m 0644 "$E/systemd/system/x810-powerkey.service.d/50-local-lock-blank.conf" \
    /etc/systemd/system/x810-powerkey.service.d/50-local-lock-blank.conf

# --- Suspend: unmask, lid = suspend, deep, GNOME idle suspend back on
sh "$here/dev-tools/enable-suspend.sh"

# --- Sensors after resume: the port's system-sleep 'post' hook is refused by
# systemd inside the suspend transaction, so restart the chain after suspend.target
install -m 0644 "$E/systemd/system/gts9wifi-sensors-after-resume.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable gts9wifi-sensors-after-resume.service

# --- firewalld: nft_fib_inet module for the stable kernel, rpfilter strict
if ! modinfo nft_fib_inet >/dev/null 2>&1; then
    (cd "$here/modules" && sha256sum -c nft_fib_inet.ko.sha256)
    install -D -m 0644 "$here/modules/nft_fib_inet.ko" \
        /lib/modules/$KVER/updates/nft_fib_inet.ko
    depmod $KVER
fi
if modprobe nft_fib_inet 2>/dev/null; then
    F=/etc/firewalld/firewalld.conf
    [ -f $F.bak-local ] || cp -a $F $F.bak-local
    sed -i 's/^IPv6_rpfilter=.*/IPv6_rpfilter=strict/' $F
    systemctl restart firewalld || true
else
    echo "AVISO: nft_fib_inet no carga (kernel distinto?); firewalld necesita IPv6_rpfilter=no"
fi

# --- Waydroid (only if installed): real /dev/binder nodes, hide host /vendor
if [ -e /usr/lib/systemd/system/waydroid-container.service ]; then
    install -D -m 0644 "$E/systemd/system/waydroid-container.service.d/50-x810-no-binderfs.conf" \
        /etc/systemd/system/waydroid-container.service.d/50-x810-no-binderfs.conf
    systemctl mask dev-binderfs.mount 2>/dev/null || true
    firewall-cmd --permanent --zone=trusted --add-interface=waydroid0 >/dev/null 2>&1 || true
    firewall-cmd --reload >/dev/null 2>&1 || true
fi

# --- Double tap to wake and fast charge on (persisted by the port helper, re-applied at boot)
/usr/libexec/gts9wifi-device-control set double-tap-to-wake 1 || true
# --- PPS fast charging on (SM5440 direct charge; persisted the same way)
/usr/libexec/gts9wifi-device-control set fast-charge 1 || true

# --- Launcher "Controles de la tablet" for the desktop user
if [ -n "${PKEXEC_UID:-}" ]; then
    user_home=$(getent passwd "$PKEXEC_UID" | cut -d: -f6)
    D="$user_home/.local/share/applications"
    install -D -m 0644 -o "$PKEXEC_UID" "$here/home/x810-controles-tablet.desktop" \
        "$D/x810-controles-tablet.desktop"
    chown "$PKEXEC_UID" "$user_home/.local/share/applications" 2>/dev/null || true
fi

# --- Boot-set guard: keeps Tab Companion's saved Fedora set on the approved
# kernel and warns at login if an old one came back (e.g. via Android).
# "approve" records the RUNNING boot/vendor_boot, so flash the stable images
# and reboot into them before running this script.
G="$here/bootset-guard"
install -m 0755 "$G/x810-bootset-guard" /usr/local/libexec/x810-bootset-guard
install -m 0755 "$G/x810-bootset-guard-notify" /usr/local/bin/x810-bootset-guard-notify
install -m 0644 "$G/x810-bootset-guard.service" /etc/systemd/system/x810-bootset-guard.service
install -D -m 0644 "$G/x810-bootset-guard-notify.desktop" /etc/xdg/autostart/x810-bootset-guard-notify.desktop
/usr/local/libexec/x810-bootset-guard approve
systemctl daemon-reload
systemctl enable --now x810-bootset-guard.service || true

# --- Stock sensor configs (only with a non-stock /vendor)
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

restorecon -R /etc/tuned /etc/systemd /etc/firewalld /usr/local/libexec \
    /lib/modules/$KVER/updates /var/lib/x810-stock-sensors 2>/dev/null || true
systemctl daemon-reload
systemctl restart tuned x810-powerkey 2>/dev/null || true
echo "cambios locales de la X810 restaurados; reinicia para aplicarlo todo"
