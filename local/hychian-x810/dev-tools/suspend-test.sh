#!/bin/bash
# Prueba supervisada de suspension en la X810.
# Uso: pkexec ~/src/fod-test/suspend-test.sh <s2idle|deep> [segundos-rtc|0] [ciclos]
#   segundos-rtc: alarma RTC de despertar (por defecto 30; 0 = solo boton/tactil)
# No desenmascara suspend.target: escribe directamente en /sys/power/state.
set -u
MODE=${1:?modo s2idle|deep}; WAKE=${2:-30}; CYCLES=${3:-1}
case $MODE in s2idle|deep) ;; *) echo "modo invalido"; exit 1;; esac
EXPECT=66378b5093bb2fefd7be8279fbf6a4a25dd1e2a2d1b4b07e7975f7af4c204510
BOOT=$(sha256sum /dev/sda21 | cut -d' ' -f1)
[ "$BOOT" = "$EXPECT" ] || echo "AVISO: boot activo no es boot-ipcc-susp (${BOOT:0:8})"

OUT=/home/hychian/src/fod-test/susp-logs/$(date +%Y%m%d-%H%M%S)-$MODE
mkdir -p "$OUT"; chown -R 1000:1000 /home/hychian/src/fod-test/susp-logs
snap() { # $1 = prefijo
  d="$OUT/$1"; mkdir -p "$d"
  cat /proc/interrupts > "$d/interrupts"
  cat /sys/kernel/debug/wakeup_sources > "$d/wakeup_sources" 2>/dev/null
  for f in /sys/power/suspend_stats/*; do echo "$(basename $f)=$(cat $f)"; done > "$d/suspend_stats" 2>/dev/null
  cat /sys/power/pm_wakeup_irq > "$d/pm_wakeup_irq" 2>/dev/null
  cat /sys/power/mem_sleep > "$d/mem_sleep"
}

echo "${PRINT_TIMES:-0}" > /sys/power/pm_print_times
echo 1 > /sys/power/pm_debug_messages
echo "${PM_TEST:-none}" > /sys/power/pm_test
# CONSOLE_SUSPEND=N keeps consoles (sec_log -> /proc/last_kmsg) logging through suspend.
OLD_CS=$(cat /sys/module/printk/parameters/console_suspend)
echo "${CONSOLE_SUSPEND:-$OLD_CS}" > /sys/module/printk/parameters/console_suspend
# PM_ASYNC=0 suspends devices one at a time so the last "calling" line names the culprit.
OLD_ASYNC=$(cat /sys/power/pm_async)
echo "${PM_ASYNC:-$OLD_ASYNC}" > /sys/power/pm_async
OLD_MS=$(sed -E "s/.*\[([a-z0-9]+)\].*/\1/" /sys/power/mem_sleep)
echo "$MODE" > /sys/power/mem_sleep
uname -a > "$OUT/info"; echo "boot=$BOOT pm_test=${PM_TEST:-none} mode=$MODE wake=$WAKE cycles=$CYCLES" >> "$OUT/info"
cat /proc/sys/kernel/random/boot_id >> "$OUT/info"

# SDLOG=<dir>: stream the kernel log live to a non-UFS disk (microSD), fsync'd every second.
if [ -n "${SDLOG:-}" ]; then
  mkdir -p "$SDLOG"; SDF="$SDLOG/$(basename "$OUT").log"
  cp "$OUT/info" "$SDF"
  dmesg -w >> "$SDF" & DPID=$!
  ( while kill -0 $DPID 2>/dev/null; do sync -f "$SDF"; sleep 1; done ) & SPID=$!
  trap 'kill $DPID $SPID 2>/dev/null; sync -f "$SDF"' EXIT
  sleep 2; echo "log en microSD: $SDF"
fi

# UNBIND="/sys/bus/i2c/drivers/x:2-000c ...": unbind these devices for the test, rebind at the end.
for e in ${UNBIND:-}; do
  echo "${e#*:}" > "${e%%:*}/unbind" && echo "desvinculado ${e#*:}" | tee -a "$OUT/info"
done

for i in $(seq 1 "$CYCLES"); do
  echo "== ciclo $i/$CYCLES ($MODE) =="
  snap "c$i-antes"
  TAG=$(basename "$OUT")-c$i
  echo "x810-susp-test: $TAG entrada" > /dev/kmsg
  journalctl --sync; sync
  if [ "$WAKE" -gt 0 ]; then
    echo 0 > /sys/class/rtc/rtc0/wakealarm
    echo "+$WAKE" > /sys/class/rtc/rtc0/wakealarm
  fi
  T0=$(date +%s.%N)
  if echo mem > /sys/power/state; then RC=ok; else RC="error $?"; fi
  T1=$(date +%s.%N)
  echo 0 > /sys/class/rtc/rtc0/wakealarm 2>/dev/null
  echo "x810-susp-test: ciclo $i salida ($RC)" > /dev/kmsg
  snap "c$i-despues"
  dmesg | sed -n "/x810-susp-test: $TAG entrada/,\$p" > "$OUT/c$i-dmesg"
  # comprobaciones de salud
  if touch /var/tmp/x810-susp-rw && sync && rm -f /var/tmp/x810-susp-rw; then RW=ok; else RW=FALLO; fi
  UFS=$(grep -ciE "ufs.*(err|fail|timeout)|PCS_READY|-110" "$OUT/c$i-dmesg")
  EXIT=$(grep -c "PM: suspend exit" "$OUT/c$i-dmesg")
  IRQ=$(cat "$OUT/c$i-despues/pm_wakeup_irq" 2>/dev/null)
  IRQN=$(awk -v n="$IRQ:" '$1==n{print $NF, $(NF-1)}' /proc/interrupts)
  printf 'resultado=%s duracion=%.1fs exit=%s root_rw=%s errores_ufs=%s wake_irq=%s (%s)\n' \
    "$RC" "$(echo "$T1 - $T0" | bc)" "$EXIT" "$RW" "$UFS" "$IRQ" "$IRQN" | tee -a "$OUT/resumen"
  grep -E "Wakeup pending|Abort|PM: .*(suspend|resume) of devices|PM: late|PM: noirq|PSCI|failed" "$OUT/c$i-dmesg" | head -20 >> "$OUT/resumen"
  [ "$RW" = ok ] || { echo "root no escribible: PARO"; break; }
  [ "$i" -lt "$CYCLES" ] && sleep 10
done
for e in ${UNBIND:-}; do echo "${e#*:}" > "${e%%:*}/bind" && echo "revinculado ${e#*:}"; done
echo none > /sys/power/pm_test
echo 0 > /sys/power/pm_print_times
echo 0 > /sys/power/pm_debug_messages
echo "$OLD_MS" > /sys/power/mem_sleep
echo "$OLD_CS" > /sys/module/printk/parameters/console_suspend
echo "$OLD_ASYNC" > /sys/power/pm_async
chown -R 1000:1000 "$OUT"
echo "logs: $OUT"
