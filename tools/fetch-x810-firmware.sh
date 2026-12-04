#!/bin/bash
# Download the pinned X810 firmware payload from a private release and verify it.
#
# The payload holds Samsung/Qualcomm blobs, so it lives in a private
# repository; the public nacht20-de/gts9wifi-fedora asset it replaces is gone.
#
# Env: X810_FIRMWARE_TOKEN (read access to the firmware repository),
#      FIRMWARE_REPO, FIRMWARE_TAG, FIRMWARE_ASSET, FIRMWARE_SHA256.
# Usage: tools/fetch-x810-firmware.sh OUTPUT
set -euo pipefail

out="${1:?usage: fetch-x810-firmware.sh OUTPUT}"
: "${FIRMWARE_REPO:?}" "${FIRMWARE_TAG:?}" "${FIRMWARE_ASSET:?}" "${FIRMWARE_SHA256:?}"
if [ -z "${X810_FIRMWARE_TOKEN:-}" ]; then
    echo "X810_FIRMWARE_TOKEN is not set: add a read-only token for $FIRMWARE_REPO" \
         "as the repository secret X810_FIRMWARE_TOKEN." >&2
    exit 1
fi

api=https://api.github.com
auth=(-H "Authorization: Bearer $X810_FIRMWARE_TOKEN" -H "X-GitHub-Api-Version: 2022-11-28")
asset_url="$(curl -sfL "${auth[@]}" -H "Accept: application/vnd.github+json" \
    "$api/repos/$FIRMWARE_REPO/releases/tags/$FIRMWARE_TAG" |
    python3 -c 'import json,sys; n=sys.argv[1]; print(next(a["url"] for a in json.load(sys.stdin)["assets"] if a["name"]==n))' \
    "$FIRMWARE_ASSET")"
mkdir -p "$(dirname "$out")"
curl -sfL "${auth[@]}" -H "Accept: application/octet-stream" "$asset_url" -o "$out"
echo "$FIRMWARE_SHA256  $out" | sha256sum -c -
