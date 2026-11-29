# X810 FOD touch bridge (FTS1BA90A) — draft

Status: **draft, first on-device test passed (2026-11-28).** Not built into
any release. Groundwork for issue #15; it touches only the touchscreen
controller's sponge (RAM) and never SPSS/QTEE, trustlets or credentials.

## Why

The EL721 libfprint backend (`specs/libfprint-el721/`) needs a touch-side
contact source: it arms an FOD rectangle, waits for a finger in it and keeps
that finger away from the desktop. On the SM-X910 this is a Goodix bridge at
`13-005d`. The X810's ST FTS1BA90A (`11-0049`) only exposed
`double_tap_to_wake`. The panel side already exists on X810
(`/sys/class/backlight/ae94000.dsi.0`: `fod_mode`, `fod_ready`, `fod_circle`,
`fod_brightness`, `cell_id`), so the touch bridge is the missing piece.

## What the draft adds to `kernel/files/fts1ba90a.c`

Same sysfs contract as the X910 Goodix bridge, on the I2C device:

| Attribute | Mode | Content |
|---|---|---|
| `fod_rect` | root rw | `left top right bottom`, raw controller coordinates (X 0–1751, Y 0–2799) |
| `fod_property` | root rw | Samsung press policy 0–3 (default 3) |
| `fod_enable` | root rw | writes rect, sets sponge PRESS mode bit, writes press property |
| `fod_state` | ro, pollable | `<idle|pressed|released|out|vi> <x> <y> <sequence>` |

- Generalised sponge write (`0xAA` + BE offset + data, then `0xC0` notify — the
  framing the driver already used for double tap). The sponge mode byte is
  cached so FOD and double-tap-to-wake no longer overwrite each other's bit.
- FOD gesture frames (eid 2, Samsung feature, sponge type 3; id 1/2/3/4 =
  press/release/out/vi) are published and never reach the input device.
- Contacts that start inside the rectangle while FOD is enabled are withheld
  from the desktop until their physical release (also across FOD disable), and
  the first in-rectangle PRESS is published for firmware that omits the FOD
  gesture. These semantics mirror the three X910 follow-up patches.
- Suspend closes the FOD session (mode bit cleared while powered, state reset,
  pollers woken); userspace must re-arm after resume.

## FOD rectangle

`egis_el721` exposes `position` = `13.30,0.00,9.10,9.10,14.80,14.80,12.00,12.00,5.00`
(currently the driver default; its provenance is not recorded). Field 1 is the
sensor centre's distance from the bottom edge in mm, field 2 the horizontal
offset, field 5/6 the touch-area size in mm. Applying that reading to the X910
string (`16.70,…`, 196×313 mm, 1848×2960) gives `854 2731 993 2871`, within one
pixel of its physically validated `854 2732 994 2872`. For the X810 panel
(167×267 mm, 1752×2800):

```
fod_rect = 798 2582 953 2737   (centre 876,2660)
```

## On-device location test (2026-11-28)

Read-only for the touch path: with `fod_mode=1` + `fod_circle=1` (the panel
DDIC draws its own circle over the physical sensor; HBM, refreshed every 5 s,
watchdog-bounded) the FTS1BA90A input device was grabbed for 25 s and each
finger-down converted back to raw coordinates (`raw_x = 1751 - Y`,
`raw_y = X`, from `touchscreen-inverted-x` + `touchscreen-swapped-x-y`).
Script: `tools/x810-fod-locate.py` (root; lights nothing itself).

- 39 taps on the lit circle: mean raw centre **(894, 2596)**, spread roughly
  x 795–1008, y 2548–2720 (taps were not precise).
- Orientation confirmed: the sensor sits near raw Y max and centred in X.
- The `13.30` position predicts (876, 2660); the circle is ~64 px (~6 mm)
  further from the edge, i.e. about 19.4 mm. 24/39 taps fell inside the
  predicted rectangle. The `13.30` default is therefore probably wrong for
  the X810 (its provenance is unrecorded).
- Provisional rectangle from the measurement (14.8 mm square):
  `816 2518 972 2674`. Repeat with careful, centred taps before relying on it.

## On-device FOD state test (2026-11-28)

Test boot image with this driver flashed to the X810 (`boot`, sha256
`9697a287…`); fw 0x0079, config 0x0016, main 0x2716. The driver probed with no
errors, the four `fod_*` attributes appeared on `11-0049` and normal touch kept
working. `tools/x810-fod-state-test.sh` (root) wrote rect
`744 2446 1044 2746` (300 raw units around the measured centre), enabled FOD,
polled `fod_state` every 50 ms for 60 s and then disabled it.

- All writes returned 0; read-back `enable=1`, `property=3`.
- 26 `pressed`/`released` pairs from fingers on the sensor, coordinates
  x 813–894, y 2520–2687, mean about **(855, 2577)**, consistent with the
  location test.
- Disable returned 0 and left `idle 0 0 79`; no kernel log messages.
- `sequence` advances by 3 per press/release pair, so one intermediate
  publication per pair was not seen by the 50 ms poll. Check with `poll()` on
  `fod_state`.
- No `out` state was seen. It is not known whether a touch outside the
  rectangle was made during the run, so the `out` path is still untested.

## Not yet verified

1. Sponge offsets `0x14` (press property) and `0x4b` (FOD rect), mode bit 4 and
   the FOD gesture ids are Samsung's common `sec_input` layout as used on the
   X910; confirm against Samsung's SM-X810 `stm_ts` source.
2. ~~Raw Y orientation~~ — confirmed by the location test above.
3. The `13.30` position value: contradicted by the location test (~19.4 mm
   measured); check Samsung's X810 device tree `etspi-position`.
4. ~~On-device behaviour~~ — press/release confirmed by the state test above.
   Still open: the `out` and `vi` states, the extra sequence step, suspend and
   resume with FOD armed, and the EL721 backend driving it end to end.

Build check: linux 7.2 + `kernel/prepare.sh`, running config, clang 22.1.8,
`make W=1 drivers/input/touchscreen/fts1ba90a.o` with no warnings;
`checkpatch.pl --strict` clean.
