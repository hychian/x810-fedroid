#!/bin/sh
set -e
T=/sys/kernel/tracing
OUT="$1"
echo 0 > $T/tracing_on
echo nop > $T/current_tracer
: > $T/trace
printf '%s\n' sm5440_renegotiate_pps sm5440_psy_retry tcpm_psy_set_prop sm5440_wait_vbus_settled sm5440_pump_on sm5440_update_bits sm5440_work > $T/set_ftrace_filter
echo function_graph > $T/current_tracer
echo 1 > $T/options/funcgraph-abstime 2>/dev/null || true
echo 1 > $T/tracing_on
python3 -I -c "
import time
b='/sys/class/power_supply/sm5714-battery/current_now'
o=open('$OUT.cur','w');t=time.time()
while time.time()-t<15:
  o.write('%.3f %d\n'%(time.clock_gettime(time.CLOCK_MONOTONIC),int(open(b).read())//1000));time.sleep(0.05)
"
echo 0 > $T/tracing_on
cat $T/trace > "$OUT.trace"
echo nop > $T/current_tracer
: > $T/set_ftrace_filter
chown 1000:1000 "$OUT".*
