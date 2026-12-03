# Experimental SM-X810 UFS inline crypto engine clock scaling

Excluded from the default build. **Not measured on any X810.**

## Origin

The SM-X910 Ubuntu port (`agcarbajo/ubuntu-galaxy-tab-s9-ultra` 2612720,
based on John Stockdale's 21e604e for the SM-X710) found that the bootloader
leaves `GCC_UFS_PHY_ICE_CORE_CLK` on XO (19.2 MHz). The inline crypto engine
sits in the data path of every UFS transfer, encrypted or not, so it capped
UFS I/O near 300 MB/s. With the clock raised, the X910 measured sequential
reads of 708 MB/s (one reader) and 1270 MB/s (four), and writes of 1565 MB/s.

## What the patch does

`ufs-ice-clock-x810.patch` edits only the board DTS: it appends the ICE core
clock to `&ufs_mem_hc` and gives each UFS OPP a ninth rate for it (100 MHz,
then 201.5 MHz). The 403 MHz corner is left out, as upstream did: it needs CX
at nominal and measured no faster on an HS-G4 link.

## Why it is opt-in

The X810 boots its root from microSD, so UFS throughput matters less here, and
nobody has measured this change on an X810. Build with:

```sh
X810_UFS_ICE_EXPERIMENTAL=1 bash kernel/prepare.sh /path/to/linux-7.2.0
```

Before and after, compare `fio`/`dd` sequential reads on a UFS partition and
`cat /sys/kernel/debug/clk/gcc_ufs_phy_ice_core_clk/clk_rate`. Check that the
UFS partitions still mount and that a large file reads back with the same
SHA-256.

Offline checks done: the patch applies with `--fuzz=0`, and the DTB built with
`make ARCH=arm64 LLVM=1` lists 9 clocks with 9 rates in every UFS OPP.
`tools/test-x810-ufs-ice-candidate.py` checks this against the DTS source.
