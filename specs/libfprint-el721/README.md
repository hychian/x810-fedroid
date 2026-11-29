# libfprint EL721 (offline rebase for Fedora 44)

Offline-only groundwork for issue #15. Nothing here is shipped in the rootfs or
the support RPM, and nothing here touches a tablet.

- `sources.lock.json` pins Fedora 44's libfprint 1.94.100 tarball (same
  Source0 as `rpms/libfprint` f44), the MIT-licensed SM-X910 reference driver
  (`agcarbajo/ubuntu-galaxy-tab-s9-ultra`, `packaging/libfprint`), and the
  quic-teec/QCBOR commits it links statically.
- `patches/0001-el721-platform-driver-1.94.100.patch` is the reference
  platform-device plumbing rebased onto 1.94.100. The C hunks are unchanged;
  the meson hunks were rewritten for the `drivers_info` table, and `el721` is
  a default driver on Linux with an `el721_qtee` helper.
- `patches/0002-el721-x810-fail-closed-without-fod.patch` makes probe report
  `NOT_SUPPORTED` while the X910 Goodix FOD node (`13-005d/fod_state`) is
  absent. On the X810 the EL721 platform device still identifies as
  EGISTEC/EL721, so without this the reader would be exposed and `open()`
  would load the TA and write X910 FOD geometry.
- The QTEE client uses `tools/quic-teec-dmabuf-memory-object.patch` (the
  reference 0003 patch is malformed).

Build and test (Fedora 44, or any host with podman/docker):

```sh
tools/build-x810-libfprint-el721.sh --container
```

It runs the ten reference protocol/lifecycle tests (SPL callback, QTEE
lookup, enroll/identify/print wire formats, HwVault restore, gallery, match
retry, touch-light and UI lease), builds libfprint with `el721` registered,
and runs the upstream libfprint unit tests.

## Still open before any live use

- X810 touch/FOD adaptation: FTS1BA90A at `11-0049` instead of the X910 Goodix
  `13-005d` interface; X810 FOD rectangle and panel `cell_id` geometry.
- Owner-supplied X810 CYG1 TAs and calibration (`calib.dat`, `egoptbds.dat`)
  with pinned hashes, never committed.
- Boot-only SPSS/QTEE secure-owner lifetime and a separate, explicit live test
  plan (see `docs/x810-research/FINGERPRINT-LIVE-STATUS.md`).
- fprintd/PAM/GDM packaging.
