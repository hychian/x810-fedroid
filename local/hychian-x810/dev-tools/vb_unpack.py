#!/usr/bin/env python3
"""Unpack an Android vendor_boot (header v4) into ramdisk, dtb, cmdline and
bootconfig so it can be rebuilt with a different DTB.

Usage: vb_unpack.py <vendor_boot.img> <out-dir>
Only single-fragment images (as built by boot/build-bundle.sh) are supported.
"""
import os
import struct
import sys

img = open(sys.argv[1], 'rb').read()
out = sys.argv[2]
os.makedirs(out, exist_ok=True)
assert img[:8] == b'VNDRBOOT', 'not a vendor_boot image'
ver, page, kaddr, raddr, rsize = struct.unpack_from('<5I', img, 8)
assert ver == 4, f'header v{ver} unsupported'
cmdline = img[28:28 + 2048].split(b'\0')[0]
off = 28 + 2048
(tags,) = struct.unpack_from('<I', img, off); off += 4
board = img[off:off + 16].split(b'\0')[0]; off += 16
hsize, dtbsize, dtbaddr = struct.unpack_from('<IIQ', img, off); off += 16
rt_size, rt_count, rt_esize, bc_size = struct.unpack_from('<4I', img, off)
assert rt_count == 1, 'only one ramdisk fragment supported'


def align(n):
    return (n + page - 1) // page * page


p = align(hsize)
ramdisk = img[p:p + rsize]; p += align(rsize)
dtb = img[p:p + dtbsize]; p += align(dtbsize)
p += align(rt_size)
bootconfig = img[p:p + bc_size]

for name, data in (('ramdisk', ramdisk), ('dtb', dtb), ('cmdline', cmdline),
                   ('bootconfig', bootconfig)):
    with open(os.path.join(out, name), 'wb') as f:
        f.write(data)
print(f'page={page} ramdisk={rsize} dtb={dtbsize} bootconfig={bc_size} '
      f'kaddr={kaddr:#x} raddr={raddr:#x} tags={tags:#x} dtbaddr={dtbaddr:#x}')
