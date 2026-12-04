#!/usr/bin/env python3
"""Pinned Fedora composes: detect pruned ones early and repin the updates compose."""

from pathlib import Path
import importlib.util
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/x810-fedora-composes.py"
WORKFLOW = ROOT / ".github/workflows/x810-fedora.yml"
WATCH = ROOT / ".github/workflows/fedora-compose-watch.yml"
CHECK_CMD = "python3 tools/x810-fedora-composes.py check --workflow .github/workflows/x810-fedora.yml"


def load():
    spec = importlib.util.spec_from_file_location("x810_fedora_composes", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ComposeToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = load()

    def test_repomd_url_for_base_and_updates(self):
        self.assertTrue(self.m.repomd_url("Fedora-44-20260422.1").endswith(
            "/compose/44/Fedora-44-20260422.1/compose/Everything/aarch64/os/repodata/repomd.xml"))
        self.assertIn("/compose/updates/Fedora-44-updates-20261203.0/",
                      self.m.repomd_url("Fedora-44-updates-20261203.0"))
        with self.assertRaises(ValueError):
            self.m.repomd_url("Fedora-45-20261028.1")

    def test_probe_distinguishes_gone_from_unreachable(self):
        name = "Fedora-44-updates-20261203.0"
        self.assertEqual(self.m.probe(name, lambda url: 200), "present")
        self.assertEqual(self.m.probe(name, lambda url: 404), "gone")
        self.assertEqual(self.m.probe(name, lambda url: 503), "unknown")

        def timeout(url):
            raise TimeoutError("slow")
        self.assertEqual(self.m.probe(name, timeout), "unknown")

    def test_read_pins_from_real_workflow(self):
        base, updates = self.m.read_pins(WORKFLOW.read_text())
        self.assertEqual(base, "Fedora-44-20260422.1")
        self.assertRegex(updates, r"^Fedora-44-updates-\d{8}\.\d+$")

    def test_updates_candidates_sorted_newest_first(self):
        html = "".join(f'<a href="{n}/">{n}/</a>\n' for n in (
            "Fedora-44-updates-20261130.0", "Fedora-44-updates-20261204.0",
            "Fedora-44-updates-20261204.1", "Fedora-45-updates-20261204.0",
            "Fedora-44-updates-20261130.0"))
        self.assertEqual(self.m.updates_candidates(html), [
            "Fedora-44-updates-20261204.1", "Fedora-44-updates-20261204.0",
            "Fedora-44-updates-20261130.0"])

    def test_rewrite_updates_pin_touches_only_that_line(self):
        text = WORKFLOW.read_text()
        new = self.m.rewrite_updates_pin(text, "Fedora-44-updates-20991231.9")
        changed = [(a, b) for a, b in zip(text.splitlines(), new.splitlines()) if a != b]
        self.assertEqual(len(changed), 1)
        self.assertIn("FEDORA_UPDATES_COMPOSE: Fedora-44-updates-20991231.9", changed[0][1])

    def test_cli_check_messages(self):
        for status, message in (("404", "is gone from kojipkgs"), ("503", "Could not reach kojipkgs")):
            env = dict(os.environ, X810_COMPOSE_FAKE_STATUS=status)
            result = subprocess.run([sys.executable, str(TOOL), "check", "--workflow", str(WORKFLOW)],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(message, result.stderr)
        env = dict(os.environ, X810_COMPOSE_FAKE_STATUS="200")
        result = subprocess.run([sys.executable, str(TOOL), "check", "--workflow", str(WORKFLOW)],
                                env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_plan_job_checks_composes_before_planning(self):
        text = WORKFLOW.read_text()
        plan = text[text.index("\n  plan:\n"):text.index("\n  build_kernel:\n")]
        self.assertIn(CHECK_CMD, plan)
        self.assertLess(plan.index(CHECK_CMD), plan.index("id: plan"))
        self.assertIn("python3 tools/test-x810-fedora-composes.py", text)

    def test_weekly_watch_workflow(self):
        import yaml
        self.assertTrue(WATCH.exists())
        doc = yaml.safe_load(WATCH.read_text())
        on = doc.get(True, doc.get("on"))
        self.assertTrue(on["schedule"][0]["cron"])
        self.assertIn("workflow_dispatch", on)
        self.assertEqual(doc["permissions"], {"contents": "read"})
        runs = [step.get("run", "") for job in doc["jobs"].values() for step in job["steps"]]
        self.assertIn(CHECK_CMD, [r.strip() for r in runs])
        self.assertFalse(any("bump" in r or "git push" in r for r in runs))


if __name__ == "__main__":
    unittest.main()
