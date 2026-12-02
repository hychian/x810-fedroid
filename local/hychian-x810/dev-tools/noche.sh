#!/bin/bash
# Medicion nocturna de consumo en suspension (X810).
#   noche.sh antes    -> guarda estado y suspende (desenchufar el cargador antes)
#   noche.sh despues  -> al despertar: calcula consumo y cuenta despertares
set -u
BAT=/sys/class/power_supply/sm5714-battery
DIR=/home/hychian/src/fod-test/noche
mkdir -p "$DIR"

snap() { # $1 = fichero
  {
    echo "epoch=$(date +%s)"
    echo "fecha=$(date '+%F %T')"
    echo "capacity=$(cat $BAT/capacity)"
    echo "voltage_uv=$(cat $BAT/voltage_now)"
    echo "status=$(cat $BAT/status)"
    echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
    echo "mem_sleep=$(cat /sys/power/mem_sleep)"
    echo "susp_success=$(cat /sys/power/suspend_stats/success)"
    echo "susp_fail=$(cat /sys/power/suspend_stats/fail)"
    for w in /sys/class/wakeup/*; do
      echo "wake $(cat $w/name) $(cat $w/wakeup_count) $(cat $w/event_count)"
    done
  } > "$1"
}
get() { sed -n "s/^$2=//p" "$1"; }

case "${1:-}" in
antes)
  if [ "$(cat $BAT/status)" != Discharging ]; then
    echo "AVISO: la bateria no esta descargando ($(cat $BAT/status)); desenchufa el cargador."
    exit 1
  fi
  snap "$DIR/antes.txt"
  echo "guardado: $(get "$DIR/antes.txt" fecha), bateria $(get "$DIR/antes.txt" capacity)%"
  echo "suspendiendo en 5 s..."
  sleep 5
  systemctl suspend
  ;;
despues)
  A="$DIR/antes.txt"; D="$DIR/despues.txt"
  [ -f "$A" ] || { echo "no hay antes.txt"; exit 1; }
  snap "$D"
  [ "$(get "$A" boot_id)" = "$(get "$D" boot_id)" ] || echo "AVISO: la tablet se reinicio durante la noche"
  t0=$(get "$A" epoch); t1=$(get "$D" epoch)
  h=$(echo "scale=2; ($t1 - $t0) / 3600" | bc)
  dc=$(( $(get "$A" capacity) - $(get "$D" capacity) ))
  # tiempo dormido y despertares segun el kernel
  K=$(journalctl -k -o cat --since "@$t0" --no-pager)
  slept=$(echo "$K" | sed -n 's/.*Timekeeping suspended for \([0-9.]*\) seconds.*/\1/p' | paste -sd+ | bc)
  cycles=$(echo "$K" | grep -c "PM: suspend entry")
  {
    echo "periodo: $(get "$A" fecha) -> $(get "$D" fecha) ($h h)"
    echo "bateria: $(get "$A" capacity)% -> $(get "$D" capacity)% (-$dc %)"
    echo "consumo medio: $(echo "scale=2; $dc / $h" | bc) %/h"
    echo "dormida segun kernel: $(echo "scale=2; ${slept:-0} / 3600" | bc) h en $cycles suspensiones"
    echo "suspensiones fallidas: $(( $(get "$D" susp_fail) - $(get "$A" susp_fail) ))"
    echo "despertares por IRQ:"
    echo "$K" | sed -n 's/.*Triggering wakeup from IRQ \([0-9]*\).*/\1/p' | sort | uniq -c | while read n irq; do
      echo "  $n x IRQ $irq ($(awk -v i="$irq:" '$1==i{print $NF}' /proc/interrupts))"
    done
    echo "fuentes de wakeup que cambiaron:"
    join <(grep '^wake ' "$A" | awk '{print $2, $3}' | sort) <(grep '^wake ' "$D" | awk '{print $2, $3}' | sort) |
      awk '$3 != $2 {print "  " $1 ": " $3 - $2}'
  } | tee "$DIR/resultado-$(date +%F).txt"
  ;;
*) echo "uso: $0 antes|despues"; exit 1 ;;
esac
