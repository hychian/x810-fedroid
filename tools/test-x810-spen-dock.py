#!/usr/bin/env python3
"""The WEZ01 driver must expose S Pen garage state like the SM-X910 driver."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = (ROOT / "kernel/files/wacom-wez01.c").read_text()
DTS = (ROOT / "kernel/files/sm8550-samsung-gts9wifi.dts").read_text()


def main() -> int:
    node = DTS[DTS.index('compatible = "wacom,w90xx";'):]
    node = node[:node.index("};")]
    if "pdct-gpios = <&tlmm 137 GPIO_ACTIVE_HIGH>;" not in node:
        raise SystemExit("digitizer node lost its garage-detect GPIO")
    for required in (
        'devm_gpiod_get_optional(dev, "pdct", GPIOD_IN)',
        "input_set_capability(input, EV_SW, SW_PEN_INSERTED);",
        "input_report_switch(w->input, SW_PEN_INSERTED, docked);",
        'sysfs_notify(&w->client->dev.kobj, NULL, "pen_docked");',
        "static DEVICE_ATTR_RO(pen_docked);",
        ".dev_groups = wacom_wez01_groups,",
        "IRQF_TRIGGER_RISING |",
        "IRQF_TRIGGER_FALLING,",
    ):
        if required not in DRIVER:
            raise SystemExit(f"WEZ01 S Pen dock support missing: {required}")
    # The switch must only be advertised when the GPIO exists.
    cap = DRIVER.index("input_set_capability(input, EV_SW, SW_PEN_INSERTED);")
    if "if (w->pdct)" not in DRIVER[cap - 40:cap]:
        raise SystemExit("SW_PEN_INSERTED advertised without a pdct GPIO")
    print("PASS: WEZ01 exposes pen_docked and SW_PEN_INSERTED from the garage GPIO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
