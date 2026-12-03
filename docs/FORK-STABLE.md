# hychian fork: stable build

This fork's `main` builds a tested stable set for the SM-X810. It is
`iamSlightlyWind/x810-fedroid` main plus these fixes, each one proposed
upstream:

| PR | Fix |
|---|---|
| #2 | `CONFIG_NFT_FIB_INET=m`, so firewalld starts with `IPv6_rpfilter=strict` |
| #3 | USB-C OTG detach hang, PS5169 USB 3 mode-switch, SM5440 PPS keepalive gaps |
| #4 | dw9808 VCM: system sleep stays off the CCI bus (fixes the suspend hang) |
| #5 | `qcom,sleep-follows-active` on the touch rails (double tap wakes from deep) |
| #6 | restart the SSC sensor chain after resume (the sleep hook was refused) |

The opt-in IPCC suspend candidate (`kernel/experimental/suspend`) is **not**
enabled here. This build is the test of whether it is still needed.

The previous fork `main` is kept as `backup/main-20261202`.
