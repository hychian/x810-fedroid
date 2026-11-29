#!/bin/bash
# Root-only FOD state test for the X810 FTS1BA90A bridge.
# Usage: x810-fod-state-test.sh LOGFILE
# Arms FOD for 60 s, logs every fod_state change, then disables it.
D=/sys/bus/i2c/devices/11-0049
OUT=$1
exec >"$OUT" 2>&1
echo "rect -> 744 2446 1044 2746"; echo "744 2446 1044 2746" > $D/fod_rect; echo "rc=$?"
echo 1 > $D/fod_enable; echo "enable rc=$?"
echo "enable=$(cat $D/fod_enable) rect=$(cat $D/fod_rect) prop=$(cat $D/fod_property)"
last=""
end=$((SECONDS+60))
while [ $SECONDS -lt $end ]; do
  s=$(cat $D/fod_state)
  [ "$s" != "$last" ] && echo "$(date +%T.%N | cut -c1-12) $s" && last=$s
  sleep 0.05
done
echo 0 > $D/fod_enable; echo "disable rc=$? enable=$(cat $D/fod_enable) state=$(cat $D/fod_state)"
echo DONE
