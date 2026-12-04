#!/usr/bin/env python3
"""Check and repin the Fedora 44 composes the X810 build is pinned to.

kojipkgs keeps only a few weeks of updates composes, so a pin silently rots:
the build then fails deep inside dnf, or only works while a DNF cache lasts.

  check --workflow PATH   exit 1 if a pinned compose is gone (HTTP 404) or
                          could not be checked (any other error)
  bump  --workflow PATH   repin FEDORA_UPDATES_COMPOSE to the newest updates
                          compose that kojipkgs still serves
"""

import argparse
import os
import re
import sys
import urllib.error
import urllib.request

KOJI = "https://kojipkgs.fedoraproject.org/compose"
REPOMD = "compose/Everything/aarch64/os/repodata/repomd.xml"
NAME = re.compile(r"^Fedora-44-(updates-)?(\d{8})\.(\d+)$")
BASE_PIN = re.compile(r"^(\s*FEDORA_BASE_COMPOSE:\s*)(Fedora-44-\d{8}\.\d+)\s*$", re.M)
UPDATES_PIN = re.compile(r"^(\s*FEDORA_UPDATES_COMPOSE:\s*)(Fedora-44-updates-\d{8}\.\d+)\s*$", re.M)
UPDATES_ENTRY = re.compile(r"Fedora-44-updates-\d{8}\.\d+")


def repomd_url(compose):
    match = NAME.match(compose)
    if not match:
        raise ValueError(f"not a Fedora 44 compose name: {compose}")
    tree = "updates" if match.group(1) else "44"
    return f"{KOJI}/{tree}/{compose}/{REPOMD}"


def _http_status(url):
    request = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def _default_fetch():
    fake = os.environ.get("X810_COMPOSE_FAKE_STATUS")
    if fake:
        return lambda url: int(fake)
    return _http_status


def probe(compose, fetch):
    try:
        status = fetch(repomd_url(compose))
    except (OSError, ValueError):
        return "unknown"
    if status == 200:
        return "present"
    if status == 404:
        return "gone"
    return "unknown"


def read_pins(workflow_text):
    bases = BASE_PIN.findall(workflow_text)
    updates = UPDATES_PIN.findall(workflow_text)
    if len(bases) != 1 or len(updates) != 1:
        raise ValueError("expected exactly one FEDORA_BASE_COMPOSE and one "
                         "FEDORA_UPDATES_COMPOSE pin")
    return bases[0][1], updates[0][1]


def _sort_key(compose):
    match = NAME.match(compose)
    return match.group(2), int(match.group(3))


def updates_candidates(index_html):
    return sorted(set(UPDATES_ENTRY.findall(index_html)), key=_sort_key, reverse=True)


def rewrite_updates_pin(workflow_text, new):
    if not NAME.match(new) or not new.startswith("Fedora-44-updates-"):
        raise ValueError(f"not a Fedora 44 updates compose: {new}")
    result, count = UPDATES_PIN.subn(lambda m: m.group(1) + new, workflow_text)
    if count != 1:
        raise ValueError("expected exactly one FEDORA_UPDATES_COMPOSE pin")
    return result


def check(path, fetch):
    failed = False
    for compose in read_pins(open(path, encoding="utf-8").read()):
        state = probe(compose, fetch)
        if state == "gone":
            print(f"Fedora compose {compose} is gone from kojipkgs; run: python3 "
                  "tools/x810-fedora-composes.py bump --workflow "
                  ".github/workflows/x810-fedora.yml", file=sys.stderr)
            failed = True
        elif state == "unknown":
            print(f"Could not reach kojipkgs to check {compose}; retry later", file=sys.stderr)
            failed = True
        else:
            print(f"{compose}: present")
    return 1 if failed else 0


def bump(path, fetch):
    text = open(path, encoding="utf-8").read()
    _, old = read_pins(text)
    with urllib.request.urlopen(f"{KOJI}/updates/", timeout=60) as response:
        index = response.read().decode("utf-8", "replace")
    for candidate in updates_candidates(index):
        if probe(candidate, fetch) == "present":
            if candidate != old:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(rewrite_updates_pin(text, candidate))
            print(f"{old} -> {candidate}")
            return 0
    print("No Fedora 44 updates compose on kojipkgs answered", file=sys.stderr)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "bump"))
    parser.add_argument("--workflow", required=True)
    args = parser.parse_args(argv)
    fetch = _default_fetch()
    return check(args.workflow, fetch) if args.command == "check" else bump(args.workflow, fetch)


if __name__ == "__main__":
    raise SystemExit(main())
