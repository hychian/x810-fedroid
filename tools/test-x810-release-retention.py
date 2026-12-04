#!/usr/bin/env python3
"""Release retention: newest testing build + the two newest stable builds."""

from pathlib import Path
import importlib.util
import json
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/x810-release-retention.py"
WORKFLOW = ROOT / ".github/workflows/x810-fedora.yml"
REQUIRED = ["update.zip", "manifest.json", "boot.img", "init_boot.img",
            "vendor_boot.img", "dtbo.img", "kernel.rpm", "rootfs.tar.gz"]


def load():
    spec = importlib.util.spec_from_file_location("x810_release_retention", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rel(run, day, *, pre=True, latest=False, tag=None):
    return {"tagName": tag or f"x810-fedora-port-build-{run}", "isPrerelease": pre,
            "isLatest": latest, "publishedAt": f"2026-{day}T00:00:00Z"}


class RetentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def test_keeps_newest_testing_and_two_stables(self):
        releases = [rel(1, "10-01", pre=False), rel(2, "10-05", pre=False),
                    rel(3, "10-09", pre=False, latest=True),
                    rel(4, "10-10"), rel(5, "10-11"), rel(6, "10-12"), rel(7, "10-13"),
                    rel(8, "10-14")]
        doomed = self.m.releases_to_delete(releases, "x810-fedora-port-build-8")
        self.assertEqual(sorted(doomed), sorted(
            ["x810-fedora-port-build-1"] + [f"x810-fedora-port-build-{n}" for n in (4, 5)]))

    def test_never_deletes_current_stable_even_if_old(self):
        releases = [rel(1, "10-01", pre=False, latest=True)]
        releases += [rel(100 + n, f"11-{n + 1:02d}") for n in range(28)]
        doomed = self.m.releases_to_delete(releases, "x810-fedora-port-build-127")
        self.assertNotIn("x810-fedora-port-build-1", doomed)
        self.assertNotIn("x810-fedora-port-build-127", doomed)
        self.assertEqual(len(doomed), 25)

    def test_no_stable_yet(self):
        releases = [rel(n, f"10-0{n}") for n in (1, 2, 3, 4)]
        self.assertEqual(self.m.releases_to_delete(releases, "x810-fedora-port-build-4"),
                         ["x810-fedora-port-build-1"])

    def test_non_aggregate_component_tags_are_pruned(self):
        releases = [rel(0, "10-01", pre=False, tag="x810-kernel-0123456789abcdef"),
                    rel(0, "10-02", pre=False, tag="x810-rootfs-0123456789abcdef"),
                    rel(3, "10-03", pre=False, latest=True), rel(4, "10-04")]
        doomed = self.m.releases_to_delete(releases, "x810-fedora-port-build-4")
        self.assertEqual(sorted(doomed), ["x810-kernel-0123456789abcdef",
                                          "x810-rootfs-0123456789abcdef"])

    def test_aggregate_problems(self):
        self.assertEqual(self.m.aggregate_problems(REQUIRED), [])
        missing = self.m.aggregate_problems([n for n in REQUIRED if n != "rootfs.tar.gz"])
        self.assertTrue(any("rootfs.tar.gz" in p for p in missing))
        stale = self.m.aggregate_problems(REQUIRED + ["vbmeta.img"])
        self.assertTrue(any("vbmeta.img" in p for p in stale))

    def test_cli(self):
        ok = subprocess.run([sys.executable, str(TOOL), "check-assets", json.dumps(REQUIRED)],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        bad = subprocess.run([sys.executable, str(TOOL), "check-assets", json.dumps(REQUIRED[:-1])],
                             capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("rootfs.tar.gz", bad.stderr)
        releases = [rel(n, f"10-0{n}") for n in (1, 2, 3, 4)]
        out = subprocess.run([sys.executable, str(TOOL), "plan-prune", "--newest",
                              "x810-fedora-port-build-4", json.dumps(releases)],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.split(), ["x810-fedora-port-build-1"])

    def test_prune_job_uses_retention_tool(self):
        text = WORKFLOW.read_text()
        job = text[text.index("\n  prune_old_releases:\n"):]
        self.assertIn("Keep the newest testing build and the two newest stable builds", job)
        self.assertIn('python3 tools/x810-release-retention.py check-assets', job)
        self.assertIn('python3 tools/x810-release-retention.py plan-prune --newest "$EXPECTED_LATEST_TAG"', job)
        self.assertIn("--json tagName,isPrerelease,isLatest,publishedAt", job)
        steps = job[job.index("    steps:"):]
        self.assertLess(steps.index("actions/checkout@"), steps.index("tools/x810-release-retention.py"))
        self.assertNotIn("removing every other release", job)
        self.assertIn("python3 tools/test-x810-release-retention.py", text)

    def test_keeps_three_newest_testing_builds(self):
        releases = [rel(3, "10-09", pre=False, latest=True)]
        releases += [rel(10 + n, f"11-{n + 1:02d}") for n in range(6)]
        doomed = self.m.releases_to_delete(releases, "x810-fedora-port-build-15")
        self.assertEqual(sorted(doomed), [f"x810-fedora-port-build-{n}" for n in (10, 11, 12)])

    def test_component_reuse_also_checks_newest_aggregate(self):
        text = WORKFLOW.read_text()
        newest = 'startswith(\\"x810-fedora-port-build-\\")'
        for job, end in (("\n  plan:\n", "\n  build_kernel:\n"),
                         ("\n  resolve_rootfs:\n", "\n  build_rootfs:\n")):
            body = text[text.index(job):text.index(end)]
            self.assertIn(newest, body)
            self.assertIn('candidates="$current_latest${current_latest:+$\'\\n\'}$newest_aggregate"', body)


if __name__ == "__main__":
    unittest.main()
