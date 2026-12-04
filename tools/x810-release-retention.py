#!/usr/bin/env python3
"""Which X810 releases to keep: the three newest testing builds and two stable builds.

  check-assets NAMES_JSON                 exit 1 if an aggregate is incomplete
                                          or still carries obsolete assets
  plan-prune --newest TAG RELEASES_JSON   print the tags to delete, one per line

RELEASES_JSON is `gh release list --json tagName,isPrerelease,isLatest,publishedAt`.
"""

import argparse
import json
import re
import sys

AGGREGATE_TAG = re.compile(r"^x810-fedora-port-build-[1-9][0-9]*$")
REQUIRED_ASSETS = frozenset({
    "update.zip", "manifest.json",
    "boot.img", "init_boot.img", "vendor_boot.img", "dtbo.img",
    "kernel.rpm", "rootfs.tar.gz",
})
OBSOLETE_ASSETS = frozenset({
    "BUNDLE-SHA256SUMS", "RPM-SHA256SUMS", "SHA256SUMS",
    "rootfs-manifest.txt", "BUILD-METADATA.txt",
    "KERNEL-BUILD-KEY.txt", "ROOTFS-BUILD-KEY.txt",
    "FULL-SET-BUILD-KEY.txt", "port-release.json", "vbmeta.img",
    "x810-fedora-port.zip", "x810-release-manifest.json",
})


def _obsolete(name):
    return (name in OBSOLETE_ASSETS
            or name.startswith("x810-fedora-bootset-")
            or (name.startswith("linux-x810-") and name.endswith(".rpm"))
            or (name.startswith("x810-fedora-44-") and name.endswith("-rootfs.tar.gz"))
            or (name.startswith("x810-fedora-sm-x810-") and name.endswith("-clean-install.tar.gz"))
            or (name.startswith("x810-fedora-port-") and name.endswith(".aarch64.rpm")))


def aggregate_problems(asset_names):
    problems = []
    missing = sorted(REQUIRED_ASSETS - set(asset_names))
    if missing:
        problems.append("aggregate is incomplete: " + ", ".join(missing))
    stale = sorted(name for name in asset_names if _obsolete(name))
    if stale:
        problems.append("aggregate still has obsolete standalone assets: " + ", ".join(stale))
    return problems


def _newest(releases, prerelease, count):
    chosen = [r for r in releases
              if r.get("isPrerelease") is prerelease and AGGREGATE_TAG.match(r["tagName"])]
    chosen.sort(key=lambda r: r["publishedAt"], reverse=True)
    return [r["tagName"] for r in chosen[:count]]


def releases_to_delete(releases, newest_tag, keep_stable=2, keep_testing=3):
    # Several testing builds survive so the one being checked on a tablet is
    # still there to promote after a later push.
    keep = {newest_tag}
    keep.update(r["tagName"] for r in releases if r.get("isLatest"))
    keep.update(_newest(releases, False, keep_stable))
    keep.update(_newest(releases, True, keep_testing))
    return [r["tagName"] for r in releases if r["tagName"] not in keep]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check-assets")
    check.add_argument("names")
    prune = sub.add_parser("plan-prune")
    prune.add_argument("--newest", required=True)
    prune.add_argument("releases")
    args = parser.parse_args(argv)
    if args.command == "check-assets":
        problems = aggregate_problems(json.loads(args.names))
        for problem in problems:
            print("REFUSING: " + problem, file=sys.stderr)
        return 1 if problems else 0
    for tag in releases_to_delete(json.loads(args.releases), args.newest):
        print(tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
