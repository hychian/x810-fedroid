#!/usr/bin/env python3
"""The pogo keyboard must not look like a pointer to udev/libinput (GNOME #5/#25).

Mirrors the systemd v258 udev-builtin-input_id pointer heuristics for a device
with only EV_KEY/EV_LED/EV_SW on BUS_I2C, over the key codes the driver
registers. A keyboard that udev tags ID_INPUT_MOUSE makes mutter leave touch
mode, which hides GNOME's auto-rotate toggle.
"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "kernel/files/samsung_stm32_pogo.c"

BTN_MISC, BTN_MOUSE, BTN_JOYSTICK, BTN_DIGI = 0x100, 0x110, 0x120, 0x140
KEY_OK, KEY_MAX = 0x160, 0x2FF
BTN_DPAD_UP, BTN_DPAD_RIGHT = 0x220, 0x223
BTN_TRIGGER_HAPPY, BTN_TRIGGER_HAPPY40 = 0x2C0, 0x2E7
NAMES = {
    "BTN_MISC": BTN_MISC, "KEY_OK": KEY_OK, "BTN_DPAD_UP": BTN_DPAD_UP,
    "BTN_DPAD_RIGHT": BTN_DPAD_RIGHT, "BTN_TRIGGER_HAPPY": BTN_TRIGGER_HAPPY,
    "BTN_TRIGGER_HAPPY40": BTN_TRIGGER_HAPPY40,
}


def registered_codes() -> set[int]:
    src = DRIVER.read_text()
    start = src.index("static int samsung_pogo_register_input(")
    body = src[start:src.index("input_register_device(input)", start)]
    loop = re.search(r"for \(code = 1; code <= KEY_MAX; code\+\+\)(.*?)input_set_capability\(input, EV_KEY, code\);",
                     body, re.S)
    if not loop:
        raise SystemExit("pogo keyboard key-capability loop not found")
    ranges = []
    for lo_op, lo, hi_op, hi in re.findall(
            r"code (>=) (\w+) && code (<=|<) (\w+)", loop.group(1)):
        lo_v, hi_v = NAMES[lo], NAMES[hi]
        ranges.append((lo_v, hi_v if hi_op == "<=" else hi_v - 1))
    return {c for c in range(1, KEY_MAX + 1)
            if not any(lo <= c <= hi for lo, hi in ranges)}


def udev_class(keys: set[int]) -> dict:
    has_mouse_button = any(c in keys for c in range(BTN_MOUSE, BTN_JOYSTICK))
    joystick_buttons = 0
    if (BTN_JOYSTICK - 1) not in keys:
        joystick_buttons += sum(c in keys for c in range(BTN_JOYSTICK, BTN_DIGI))
        joystick_buttons += sum(c in keys for c in range(BTN_TRIGGER_HAPPY, BTN_TRIGGER_HAPPY40 + 1))
        joystick_buttons += sum(c in keys for c in range(BTN_DPAD_UP, BTN_DPAD_RIGHT + 1))
    is_joystick = joystick_buttons > 0  # no ABS axes on this device
    is_mouse = not is_joystick and has_mouse_button
    return {"mouse": is_mouse, "pointingstick": is_mouse, "joystick": is_joystick}


def main() -> int:
    before = udev_class(set(range(1, KEY_MAX + 1)))
    assert before["mouse"], "heuristic mirror no longer reproduces the original bug"
    keys = registered_codes()
    for required in (1, 30, 0x3A, 0x8E, KEY_OK, KEY_MAX):  # ESC, A, CAPSLOCK, SLEEP, ...
        if required not in keys:
            raise SystemExit(f"keyboard lost key code {required:#x}")
    after = udev_class(keys)
    if any(after.values()):
        raise SystemExit(f"pogo keyboard still classified as {after}")
    print("PASS: pogo keyboard advertises no BTN_* codes; udev sees a keyboard, not a pointer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
