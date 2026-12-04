#!/usr/bin/env python3
"""The manual promote-stable workflow and the on-device checklist behind it."""

from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
PROMOTE = ROOT / ".github/workflows/promote-stable.yml"
CHECKLIST = ROOT / "docs/STABLE-CHECKLIST.md"
README = ROOT / "README.md"
MAIN = ROOT / ".github/workflows/x810-fedora.yml"


def load():
    doc = yaml.safe_load(PROMOTE.read_text())
    return doc, doc.get(True, doc.get("on"))


def script():
    doc, _ = load()
    return "\n".join(step.get("run", "") for job in doc["jobs"].values() for step in job["steps"])


class PromoteStableTests(unittest.TestCase):
    def test_dispatch_only_with_tag_input(self):
        _, on = load()
        self.assertEqual(list(on), ["workflow_dispatch"])
        self.assertTrue(on["workflow_dispatch"]["inputs"]["tag"]["required"])

    def test_refuses_bad_tag_and_incomplete_release(self):
        run = script()
        edit = run.index('gh release edit "$TAG"')
        self.assertLess(run.index("^x810-fedora-port-build-[1-9][0-9]*$"), edit)
        self.assertLess(run.index("python3 tools/x810-release-retention.py check-assets"), edit)

    def test_promotes_and_verifies_latest(self):
        run = script()
        edit = run.index('gh release edit "$TAG" --prerelease=false --latest')
        self.assertGreater(run.index("releases/latest", edit), edit)

    def test_refuses_build_whose_run_did_not_succeed(self):
        run = script()
        edit = run.index('gh release edit "$TAG"')
        check = run.index('actions/runs/$run_id')
        self.assertLess(check, edit)
        for needle in ('.conclusion', '"success"', '.event', '"push"', ".github/workflows/x810-fedora.yml"):
            self.assertIn(needle, run[check:edit])

    def test_permissions_minimal(self):
        doc, _ = load()
        self.assertEqual(doc["permissions"], {"actions": "read", "contents": "write"})

    def test_checklist_mentions_core_items(self):
        text = CHECKLIST.read_text().lower()
        for item in ("arranque", "wi-fi", "bluetooth", "audio", "carga", "suspensión",
                     "cámaras", "rotación", "teclado", "s pen"):
            self.assertIn(item, text)

    def test_readme_explains_channels(self):
        text = README.read_text()
        self.assertIn("Promote stable", text)
        self.assertIn("docs/STABLE-CHECKLIST.md", text)
        self.assertIn("python3 tools/test-x810-promote-stable.py", MAIN.read_text())


if __name__ == "__main__":
    unittest.main()
