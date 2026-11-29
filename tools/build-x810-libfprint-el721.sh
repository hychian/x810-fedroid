#!/bin/bash
# Offline build of Fedora 44's libfprint (1.94.100) with the EL721 platform
# driver from the MIT-licensed SM-X910 reference port.
#
# This is the "offline only" step of docs/x810-research/FINGERPRINT-LIVE-STATUS.md:
# it fetches pinned sources, applies specs/libfprint-el721/patches, runs the
# reference protocol/lifecycle tests and compiles libfprint. It never touches
# a tablet, /dev/tee0, SPSS/QTEE, trustlets, calibration or credentials, and
# its output is NOT shipped in the rootfs or support RPM.
#
# Usage:
#   tools/build-x810-libfprint-el721.sh            # inside Fedora 44
#   tools/build-x810-libfprint-el721.sh --container  # via podman/docker fedora:44
# Env: WORK (default: ./work/libfprint-el721)
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
lock=$repo/specs/libfprint-el721/sources.lock.json
image=quay.io/fedora/fedora:44

if [ "${1:-}" = --container ]; then
	engine=$(command -v podman || command -v docker) || {
		echo 'podman or docker is required for --container' >&2; exit 1; }
	exec "$engine" run --rm -v "$repo:/src:Z" -w /src \
		-e WORK=/src/work/libfprint-el721 "$image" \
		bash -c 'dnf -y -q install git meson gcc gcc-c++ cmake patch python3 \
			glib2-devel libgusb-devel libgudev-devel nss-devel pixman-devel \
			openssl-devel systemd-devel gobject-introspection-devel binutils \
			python3-gobject python3-cairo umockdev >/dev/null && \
			git config --global --add safe.directory "*" && \
			tools/build-x810-libfprint-el721.sh'
fi

work=${WORK:-$repo/work/libfprint-el721}
step() { printf '\n== %s\n' "$1"; }
field() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))
print(d[sys.argv[2]][sys.argv[3]])' "$lock" "$1" "$2"; }

fetch_commit() {
	local dir=$1 url=$2 commit=$3
	if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$commit" ]; then
		rm -rf -- "$dir"
		git init -q "$dir"
		git -C "$dir" fetch -q --depth 1 "$url" "$commit"
		git -C "$dir" checkout -q FETCH_HEAD
	fi
	test "$(git -C "$dir" rev-parse HEAD)" = "$commit"
}

mkdir -p "$work"
step 'pinned sources'
tarball=$work/libfprint-v$(field libfprint version).tar.gz
sha=$(field libfprint sha256)
if ! printf '%s  %s\n' "$sha" "$tarball" | sha256sum -c --status 2>/dev/null; then
	curl -fsSL "$(field libfprint url)" -o "$tarball.part"
	mv "$tarball.part" "$tarball"
fi
printf '%s  %s\n' "$sha" "$tarball" | sha256sum -c
fetch_commit "$work/reference" "$(field el721_reference repository)" \
	"$(field el721_reference commit)"
fetch_commit "$work/quic-teec" "$(field quic_teec repository)" \
	"$(field quic_teec commit)"
fetch_commit "$work/qcbor" "$(field qcbor repository)" "$(field qcbor commit)"
ref=$work/reference/$(field el721_reference path)

src=$work/libfprint
rm -rf -- "$src"
mkdir -p "$src"
tar -xzf "$tarball" -C "$src" --strip-components=1

step 'patches'
patch --batch --fuzz=0 -d "$src" -p1 \
	< "$repo/specs/libfprint-el721/patches/0001-el721-platform-driver-1.94.100.patch"
install -m0644 "$ref"/el721.c "$ref"/el721.h "$ref"/el721-qtee.c \
	"$ref"/el721-qtee.h "$ref"/el721-*-wire.h "$ref"/el721-qtee-lookup.h \
	"$ref"/el721-gallery.h "$ref"/el721-match-retry.h \
	"$ref"/el721-touch-light.h "$ref"/el721-ui-lease.h \
	"$src/libfprint/drivers/"
patch --batch --fuzz=0 -d "$src" -p1 \
	< "$repo/specs/libfprint-el721/patches/0002-el721-x810-fail-closed-without-fod.patch"
patch --batch --fuzz=0 -d "$src" -p1 \
	< "$repo/specs/libfprint-el721/patches/0003-el721-x810-fts1ba90a-fod-and-model.patch"
patch --batch --fuzz=0 -d "$src" -p1 \
	< "$repo/specs/libfprint-el721/patches/0004-el721-empty-optical-blob-without-egoptbds.patch"
# The reference 0003 QTEE patch is malformed; this port carries a valid one.
git -C "$work/quic-teec" checkout -q -- .
git -C "$work/quic-teec" apply "$repo/tools/quic-teec-dmabuf-memory-object.patch"

step 'static QTEE client'
prefix=$work/qtee-prefix
rm -rf -- "$prefix" "$work/build-qcbor" "$work/build-qcomtee"
cmake -S "$work/qcbor" -B "$work/build-qcbor" -DCMAKE_BUILD_TYPE=Release \
	-DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
	-DCMAKE_INSTALL_PREFIX="$prefix" >/dev/null
cmake --build "$work/build-qcbor" -j"$(nproc)" >/dev/null
cmake --install "$work/build-qcbor" >/dev/null
cmake -S "$work/quic-teec" -B "$work/build-qcomtee" -DCMAKE_BUILD_TYPE=Release \
	-DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
	-DCMAKE_INSTALL_PREFIX="$prefix" -DQCBOR_DIR_HINT="$prefix" >/dev/null
# The library includes its own installed header; install before final build.
cmake --build "$work/build-qcomtee" -j"$(nproc)" >/dev/null
cmake --install "$work/build-qcomtee" >/dev/null
cmake --build "$work/build-qcomtee" -j"$(nproc)" >/dev/null
cmake --install "$work/build-qcomtee" >/dev/null
libdir=$(dirname "$(find "$prefix" -name libqcomtee.a | head -1)")

step 'offline protocol and lifecycle tests'
glib_cflags=$(pkg-config --cflags glib-2.0)
glib_libs=$(pkg-config --libs glib-2.0)
for t in ui-lease touch-light gallery print-wire match-retry identify-wire \
		enroll-wire hwvault-wire qtee-lookup spl-wire; do
	# shellcheck disable=SC2086
	cc -std=c11 -Wall -Wextra -Werror $glib_cflags -I"$prefix/include" \
		"$ref/el721-$t-test.c" -o "$work/el721-$t-test" $glib_libs
	"$work/el721-$t-test"
	echo "PASS el721-$t-test"
done

step 'libfprint build'
mkdir -p "$src/el721-qtee-deps/include" "$src/el721-qtee-deps/lib"
cp -a "$prefix/include/." "$src/el721-qtee-deps/include/"
cp "$libdir/libqcomtee.a" "$libdir/libqcbor.a" "$src/el721-qtee-deps/lib/"
meson setup "$src/build" "$src" --prefix=/usr -Ddrivers=default \
	-Ddoc=false -Dinstalled-tests=false \
	-Dudev_rules=enabled -Dudev_rules_dir=/usr/lib/udev/rules.d \
	-Dudev_hwdb=disabled
meson compile -C "$src/build"
so=$src/build/libfprint/libfprint-2.so.2.0.0
nm -D --defined-only "$so" | grep -q ' fp_context_new@'
grep -q 'fpi_device_el721_get_type ()' "$src/build/libfprint/fpi-drivers.c"
grep -q 'EL721_TOUCH "/fod_state"' "$src/libfprint/drivers/el721.c"
grep -q '"/sys/bus/i2c/devices/11-0049"' "$src/libfprint/drivers/el721.c"
grep -q '#define EL721_MODEL "X816"' "$src/libfprint/drivers/el721-qtee.c"

step 'upstream libfprint unit tests'
meson test -C "$src/build" --no-rebuild --print-errorlogs
echo "built $so with the el721 driver registered"
