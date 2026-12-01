#!/usr/bin/env python3
"""Grab the FTS1BA90A input device for at most DURATION seconds and report each
finger-down position, converted back to raw controller coordinates
(DT: touchscreen-inverted-x + touchscreen-swapped-x-y => raw_x = 1751 - Y,
raw_y = X). The grab is always released on exit."""
import fcntl, os, struct, sys, time, select

DEV = "/dev/input/event3"
DURATION = min(float(sys.argv[1]) if len(sys.argv) > 1 else 25, 30)
EVIOCGRAB = 0x40044590
FMT = "llHHi"
SZ = struct.calcsize(FMT)
EV_SYN, EV_ABS = 0, 3
ABS_X, ABS_Y, TRACK = 0x35, 0x36, 0x39
RECT = (798, 2582, 953, 2737)  # predicted raw FOD rect

fd = os.open(DEV, os.O_RDONLY)
fcntl.ioctl(fd, EVIOCGRAB, 1)
print(f"capturando {DURATION:.0f}s", flush=True)
end = time.time() + DURATION
x = y = None
down = False
samples, touches = [], []
try:
    while time.time() < end:
        r, _, _ = select.select([fd], [], [], 0.5)
        if not r:
            continue
        data = os.read(fd, SZ * 64)
        for i in range(0, len(data) - SZ + 1, SZ):
            _, _, typ, code, val = struct.unpack(FMT, data[i:i + SZ])
            if typ == EV_ABS and code == TRACK:
                if val >= 0:
                    down, samples = True, []
                elif down:
                    down = False
                    if samples:
                        ex = sum(s[0] for s in samples) / len(samples)
                        ey = sum(s[1] for s in samples) / len(samples)
                        touches.append((ex, ey))
                        rx, ry = 1751 - ey, ex
                        inside = RECT[0] <= rx <= RECT[2] and RECT[1] <= ry <= RECT[3]
                        print(f"toque {len(touches)}: pantalla=({ex:.0f},{ey:.0f}) "
                              f"raw=({rx:.0f},{ry:.0f}) dentro_rect={inside}", flush=True)
            elif typ == EV_ABS and code == ABS_X:
                x = val
            elif typ == EV_ABS and code == ABS_Y:
                y = val
            elif typ == EV_SYN and down and x is not None and y is not None:
                samples.append((x, y))
finally:
    fcntl.ioctl(fd, EVIOCGRAB, 0)
    os.close(fd)
if touches:
    ex = sum(t[0] for t in touches) / len(touches)
    ey = sum(t[1] for t in touches) / len(touches)
    print(f"MEDIA: pantalla=({ex:.0f},{ey:.0f}) raw=({1751-ey:.0f},{ex:.0f}) "
          f"| predicho raw=(876,2660)")
else:
    print("sin toques")
