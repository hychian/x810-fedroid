# Experimental SM-X810 UFS PHY resume candidate

Excluded from the default kernel patch glob. **Not validated on any X810.**
It changes storage PHY power sequencing, so a wrong result can leave the root
filesystem read-only or require a forced reboot.

## Origin

The SM-X910 Ubuntu port (`agcarbajo/ubuntu-galaxy-tab-s9-ultra`, MIT) carries
two opt-in candidates for an intermittent `PCS_READY` timeout when the UFS PHY
is recalibrated on resume (its `docs/resume-recovery.md`):

- `qmp-ufs-reset-serdes-before-power-down-gts9u.patch`: set
  `RX_INTERFACE_MODE` bit 6 (TX pull-down) before the PHY rails collapse and
  clear it on power-on, as Qualcomm's Kalama downstream driver does;
- `qmp-ufs-assert-pcs-reset-before-calibration-gts9u.patch`: assert PCS
  `SW_RESET` before the calibration tables.

`qmp-ufs-kalama-resume-x810.patch` combines both and scopes them to
`samsung,gts9pwifi` at runtime (the X910 pull-down change was unscoped).

## Why it is opt-in

The X810 failure captured so far (see `../suspend/README.md` and
`docs/x810-research/SUSPEND-WAKE.md`) stops at `PM: suspend entry (deep)` and
has no UFS error lines, so there is no X810 evidence yet that this path is
involved. Test only under supervision, ideally with the root on removable
storage or with a recovery path ready, and capture the resume trace first.

```sh
X810_UFS_EXPERIMENTAL=1 bash kernel/prepare.sh /path/to/linux-7.2.0
```

Offline checks done: applies with `patch --fuzz=0` after the default patch
set, and `phy-qcom-qmp-ufs.o` builds for arm64 with `LLVM=1 W=1` without
warnings.
