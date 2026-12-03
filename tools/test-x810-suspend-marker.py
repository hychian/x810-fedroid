#!/usr/bin/env python3
"""Exercise the X810 suspend marker hook and its boot-time check (issue #28)."""

from pathlib import Path
import os
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "rootfs/overlay/usr/lib/systemd/system-sleep/x810-suspend-marker"
CHECK = ROOT / "rootfs/overlay/usr/libexec/x810-suspend-marker-check"
UNIT = ROOT / "rootfs/overlay/usr/lib/systemd/system/x810-suspend-marker-check.service"
PRESET = ROOT / "rootfs/overlay/usr/lib/systemd/system-preset/85-gts9wifi.preset"
SPEC = ROOT / "specs/x810-fedora-port.spec"


class SuspendMarkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.marker = t / "state/suspend-in-progress"
        self.record = t / "state/last-failed-suspend"
        self.flag = t / "run/x810-storage-failed"
        (t / "run").mkdir()
        self.mounts = t / "mounts"
        self.ext4 = t / "ext4"
        (self.ext4 / "sda34").mkdir(parents=True)
        (self.ext4 / "sda34/errors_count").write_text("0\n")
        self.rtc = t / "since_epoch"
        self.battery = t / "capacity"
        self.set_root("rw,relatime")
        self.rtc.write_text("1000\n")
        self.battery.write_text("80\n")
        bindir = t / "bin"
        bindir.mkdir()
        # Capture logger calls instead of writing to the host journal.
        self.log = t / "logger.txt"
        (bindir / "logger").write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.log}"\n')
        (bindir / "logger").chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=f"{bindir}:{os.environ['PATH']}",
            X810_SUSPEND_MARKER=str(self.marker),
            X810_SUSPEND_RECORD=str(self.record),
            X810_STORAGE_FLAG=str(self.flag),
            X810_SUSPEND_MOUNTS=str(self.mounts),
            X810_SUSPEND_EXT4=str(self.ext4),
            X810_SUSPEND_COUNTER=str(self.rtc),
            X810_SUSPEND_BATTERY=str(self.battery),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def set_root(self, options):
        self.mounts.write_text(f"/dev/sda34 / ext4 {options} 0 0\n")

    def run_sh(self, script, *args):
        return subprocess.run(["sh", str(script), *args], env=self.env, check=True,
                              capture_output=True, text=True)

    def logged(self):
        return self.log.read_text() if self.log.exists() else ""

    def test_healthy_resume_removes_marker(self):
        self.run_sh(HOOK, "pre", "suspend")
        self.assertEqual(self.marker.read_text(), "1000 80 suspend\n")
        self.run_sh(HOOK, "post", "suspend")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.flag.exists())

    def test_read_only_root_keeps_marker_and_flags(self):
        self.run_sh(HOOK, "pre", "suspend")
        self.set_root("ro,relatime")
        self.run_sh(HOOK, "post", "suspend")
        self.assertTrue(self.marker.exists())
        self.assertIn("read-only", self.flag.read_text())
        self.assertIn("did not come back", self.logged())

    def test_ext4_errors_are_reported(self):
        self.run_sh(HOOK, "pre", "suspend")
        (self.ext4 / "sda34/errors_count").write_text("3\n")
        self.run_sh(HOOK, "post", "suspend")
        self.assertIn("3 errors on sda34", self.flag.read_text())

    def test_boot_check_reports_once(self):
        self.run_sh(HOOK, "pre", "suspend")
        self.rtc.write_text("1600\n")
        self.run_sh(CHECK)
        self.assertIn("did not resume cleanly", self.record.read_text())
        self.assertIn("600s before this boot at 80%", self.record.read_text())
        self.assertNotIn("run flat", self.record.read_text())
        self.assertFalse(self.marker.exists())
        self.log.unlink()
        self.run_sh(CHECK)
        self.assertEqual(self.logged(), "")

    def test_low_battery_is_qualified(self):
        self.battery.write_text("12\n")
        self.run_sh(HOOK, "pre", "suspend")
        self.rtc.write_text("1100\n")
        self.run_sh(CHECK)
        self.assertIn("run flat", self.record.read_text())

    def test_restarted_rtc_is_not_dated(self):
        self.run_sh(HOOK, "pre", "suspend")
        self.rtc.write_text("5\n")
        self.run_sh(CHECK)
        self.assertIn("cannot date", self.record.read_text())

    def test_enablement_and_scope(self):
        unit = UNIT.read_text()
        self.assertIn("ConditionPathExists=/var/lib/x810-fedora/suspend-in-progress", unit)
        self.assertIn("enable x810-suspend-marker-check.service", PRESET.read_text())
        self.assertIn("systemctl enable x810-suspend-marker-check.service", SPEC.read_text())
        for path in (HOOK, CHECK):
            self.assertTrue(os.access(path, os.X_OK), path)
            # Diagnostics only: never switches sleep state.
            body = path.read_text()
            self.assertNotIn("mem_sleep", body)
            self.assertNotIn("/sys/power/state", body)


if __name__ == "__main__":
    unittest.main()
