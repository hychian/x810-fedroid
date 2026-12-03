#!/usr/bin/env python3
"""Check the opt-in UFS ICE clock candidate stays consistent and opt-in."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "kernel/experimental/ufs-ice/ufs-ice-clock-x810.patch"
DTS = ROOT / "kernel/files/sm8550-samsung-gts9wifi.dts"
REL = "arch/arm64/boot/dts/qcom/sm8550-samsung-gts9wifi.dts"


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / REL
        target.parent.mkdir(parents=True)
        shutil.copy(DTS, target)
        subprocess.run(["patch", "--batch", "--fuzz=0", "--forward", "-s", "-p1", "-i", str(PATCH)],
                       cwd=tmp, check=True)
        text = target.read_text()

    block = text[text.index("&ufs_mem_hc {"):]
    block = block[:block.index("\n};\n")]
    clocks = re.search(r"\tclocks = (.*?);", block, re.S).group(1)
    names = re.search(r"\tclock-names = (.*?);", block, re.S).group(1)
    n_clocks = clocks.count("&")
    if n_clocks != 9 or names.count('"') // 2 != 9:
        raise SystemExit(f"expected 9 UFS clocks/names, got {n_clocks}")
    if not clocks.rstrip().endswith("GCC_UFS_PHY_ICE_CORE_CLK>") or not names.rstrip().endswith('"ice_core_clk"'):
        raise SystemExit("ICE core clock must be the last UFS clock")

    opp = text[text.index("&ufs_opp_table {"):]
    opp = opp[:opp.index("\n};\n")]
    rates = re.findall(r"opp-hz = /bits/ 64 <([^>]*)>", opp)
    if len(rates) != 3 or any(len(r.split()) != n_clocks for r in rates):
        raise SystemExit("every UFS OPP needs one rate per clock")
    if any(int(r.split()[-1]) > 201500000 for r in rates):
        raise SystemExit("ICE clock must not request the 403 MHz (CX nominal) corner")

    if "GCC_UFS_PHY_ICE_CORE_CLK" in DTS.read_text():
        raise SystemExit("ICE clock scaling leaked into the default DTS")
    prepare = (ROOT / "kernel/prepare.sh").read_text()
    if '"${X810_UFS_ICE_EXPERIMENTAL:-0}"' not in prepare:
        raise SystemExit("prepare.sh must gate the ICE candidate")
    print("PASS: UFS ICE candidate applies, 9 clocks with 9 rates per OPP, opt-in only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
