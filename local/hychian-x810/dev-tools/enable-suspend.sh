#!/bin/sh
# Activa (o con "undo" desactiva) la suspension en el uso diario de la X810.
# Requiere el kernel con el arreglo de dw9808-vcm (boot-vcmfix, acad1244).
# Uso: pkexec ~/src/fod-test/enable-suspend.sh [undo]
set -eu
BK=/var/lib/x810-local/suspend-backup
LID=/etc/systemd/logind.conf.d/50-x810-local-lid-suspend.conf
DCONF=/etc/dconf/db/local.d/91-x810-no-idle-suspend
mkdir -p "$BK"

if [ "${1:-}" = undo ]; then
	for t in suspend.target sleep.target; do
		ln -sfn /dev/null /etc/systemd/system/$t
	done
	rm -f "$LID" /etc/systemd/sleep.conf.d/50-x810-local-deep.conf
	[ -f "$BK/91-x810-no-idle-suspend" ] && cp -a "$BK/91-x810-no-idle-suspend" "$DCONF"
	echo "suspension desactivada otra vez"
else
	# 1. targets: the port package masks them (rootfs overlay, commit 565825c).
	for t in suspend.target sleep.target; do
		p=/etc/systemd/system/$t
		if [ -L "$p" ] && [ "$(readlink "$p")" = /dev/null ]; then
			rm -f "$p"; echo "desenmascarado $t"
		fi
	done
	# 2. cover/lid: port ignores it; suspend on close unless docked.
	cat > "$LID" <<'EOF'
# Local (hychian): suspend works since the dw9808-vcm system-sleep fix.
# Overrides the port's 10-gts9wifi-lid.conf.  Remove to go back to ignore.
[Login]
HandleLidSwitch=suspend
HandleLidSwitchExternalPower=suspend
HandleLidSwitchDocked=ignore
EOF
	echo "funda: cerrar = suspender"
	# 3. deep suspend, also for systemd (not only the kernel default)
	mkdir -p /etc/systemd/sleep.conf.d
	printf '[Sleep]\nMemorySleepMode=deep\n' > /etc/systemd/sleep.conf.d/50-x810-local-deep.conf
	echo deep > /sys/power/mem_sleep
	# 4. GNOME idle suspend
	if [ -f "$DCONF" ]; then
		cp -a "$DCONF" "$BK/"
		rm -f "$DCONF"; echo "quitado $DCONF (copia en $BK)"
	fi
fi
dconf update
systemctl daemon-reload
systemctl kill -s HUP systemd-logind
systemctl restart x810-powerkey.service
echo "suspend.target: $(systemctl is-enabled suspend.target 2>&1)"
echo "mem_sleep: $(cat /sys/power/mem_sleep)"
